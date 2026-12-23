// Trail + City Night (animated): distant night skyline in three hazy layers of building silhouettes with
// scattered lit windows that slowly turn on and off and a faint blinking antenna light, behind the
// terminal text (only on the plain background), plus cursor-trail.
// Needs custom-shader-animation = true.

// ---- city
const float SCENE_OPACITY = 1.0; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;         // window flicker / blink speed multiplier
const float SOFTNESS = 0.5;      // 0 = crisp, higher = softer
const float HAZE = 0.16;         // sky haze / glow over the city (0 = off)

// ---- cursor trail
const float LEAD = 0.08;
const float TAIL = 0.24;
const float TRAIL_OPACITY = 0.8;
const float TAIL_FADE = 0.75;
const float SHUTTER = 1.0 / 60.0;
const int SAMPLES = 6;

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

vec3 hash3(vec2 p) {
    vec3 q = vec3(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)), dot(p, vec2(419.2, 371.9)));
    return fract(sin(q) * 43758.5453);
}

// One skyline layer composited over the scene. p in units of screen height.
vec3 cityLayer(vec3 scene, vec2 p, float w, float baseH, float varH, float seed, vec3 sil, float winAmt, float blur, float antennaId) {
    float cid = floor(p.x / w);
    vec3 h = hash3(vec2(cid, seed));
    float height = baseH + varH * h.x * h.x + (cid == antennaId ? varH * 0.5 : 0.0);
    float edge = 0.004 + blur + SOFTNESS * 0.012;
    float mask = smoothstep(height + edge, height - edge, p.y);
    scene = mix(scene, sil, mask);

    float ww = w / 4.0;
    float wh = w / 3.0;
    vec2 g = p / vec2(ww, wh);
    vec2 wid = floor(g);
    vec2 f = fract(g);
    vec3 hw = hash3(wid + seed * 17.0);
    float sm = 0.18 + SOFTNESS * 0.2 + blur * 12.0;
    float box = smoothstep(0.1, 0.1 + sm, f.x) * smoothstep(0.9, 0.9 - sm, f.x)
              * smoothstep(0.1, 0.1 + sm, f.y) * smoothstep(0.9, 0.9 - sm, f.y);
    float on = smoothstep(0.0, 0.5, sin(iTime * 0.08 * SPEED * (0.5 + hw.y) + hw.x * 6.2831853));
    float lit = step(0.55, hw.z) * on;
    float inside = mask * smoothstep(height - wh * 0.8, height - wh * 1.6, p.y) * smoothstep(0.0, 0.02, p.y);
    vec3 wc = mix(sRGBToLinear(vec3(1.0, 0.78, 0.42)), sRGBToLinear(vec3(0.60, 0.80, 1.0)), step(0.85, hw.x));
    scene += wc * box * lit * inside * winAmt;

    if (cid == antennaId) {
        vec2 a = p - vec2((cid + 0.5) * w, height + 0.035);
        float blink = pow(0.5 + 0.5 * sin(iTime * 2.0 * SPEED), 6.0);
        scene += sRGBToLinear(vec3(1.0, 0.15, 0.1)) * (exp(-dot(a, a) / 0.00004) + 0.12 * exp(-dot(a, a) / 0.0006)) * blink * 0.45;
    }
    return scene;
}

// ------------------------------------------------------------------ cursor trail (from cursor-trail.glsl)
float easeOutCubic(float t) {
    t = 1.0 - clamp(t, 0.0, 1.0);
    return 1.0 - t * t * t;
}

vec2 rectCenter(vec4 cursor) {
    return vec2(cursor.x + cursor.z * 0.5, cursor.y - cursor.w * 0.5);
}

float edgeDistance(vec2 a, vec2 b, vec2 p) {
    vec2 e = b - a;
    float len = length(e);
    return len < 0.001 ? 1000000.0 : (e.x * (p.y - a.y) - e.y * (p.x - a.x)) / len;
}

float coverageAt(float t, vec2 p, vec2 from, vec2 to, vec2 dir, vec4 previous, vec4 current) {
    float lead = easeOutCubic(t / LEAD);
    float tail = easeOutCubic(t / TAIL);

    vec2 signs[4] = vec2[4](vec2(-1.0, -1.0), vec2(1.0, -1.0), vec2(1.0, 1.0), vec2(-1.0, 1.0));
    vec2 corners[4];
    for (int i = 0; i < 4; i++) {
        vec2 a = from + signs[i] * previous.zw * 0.5;
        vec2 b = to + signs[i] * current.zw * 0.5;
        float facing = clamp(0.5 + 0.5 * dot(normalize(signs[i]), dir), 0.0, 1.0);
        corners[i] = mix(a, b, mix(tail, lead, facing));
    }

    float d = 1000000.0;
    for (int j = 0; j < 4; j++) {
        d = min(d, edgeDistance(corners[j], corners[(j + 1) % 4], p));
    }
    return clamp(d + 0.5, 0.0, 1.0);
}

vec3 cursorTrail(vec3 color, vec2 fragCoord) {
    if (iCursorVisible == 0 || iFocus == 0) return color;

    vec4 current = iCurrentCursor;
    vec4 previous = iPreviousCursor;
    if (dot(previous.zw, previous.zw) == 0.0) previous = current;

    float elapsed = iTime - iTimeCursorChange;
    if (elapsed >= TAIL + SHUTTER) return color;

    bool onCursor = fragCoord.x >= current.x && fragCoord.x < current.x + current.z
        && fragCoord.y >= current.y - current.w && fragCoord.y < current.y;
    if (onCursor) return color;

    vec2 from = rectCenter(previous);
    vec2 to = rectCenter(current);
    vec2 delta = to - from;
    float dist = length(delta);
    if (dist < 0.001) return color;
    vec2 dir = delta / dist;

    float coverage = 0.0;
    for (int k = 0; k < SAMPLES; k++) {
        float sampleIndex = float(k) / float(SAMPLES - 1);
        float t = max(elapsed - SHUTTER * sampleIndex, 0.0);
        coverage += coverageAt(t, fragCoord, from, to, dir, previous, current);
    }
    coverage /= float(SAMPLES);

    float along = clamp(dot(fragCoord - from, dir) / dist, 0.0, 1.0);
    coverage *= TRAIL_OPACITY * (1.0 - TAIL_FADE * (1.0 - along));
    return mix(color, sRGBToLinear(iCurrentCursorColor.rgb), coverage);
}

// ------------------------------------------------------------------ main
void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec4 base = texture(iChannel0, uv);

    float onBackground = 1.0 - smoothstep(0.01, 0.06, distance(base.rgb, sRGBToLinear(iBackgroundColor.rgb)));

    vec2 p = fragCoord / iResolution.y;

    vec3 sky = mix(sRGBToLinear(vec3(0.45, 0.28, 0.55)), sRGBToLinear(vec3(0.10, 0.12, 0.35)), smoothstep(0.0, 0.7, uv.y));
    vec3 scene = sky * HAZE * (0.25 + 1.2 * exp(-uv.y * 3.5));
    vec3 haze = sky * HAZE;

    scene = cityLayer(scene, p, 0.14, 0.26, 0.16, 1.0, haze * 0.9, 0.07, 0.010, -1.0);
    scene = cityLayer(scene, p, 0.11, 0.17, 0.18, 2.0, haze * 0.55, 0.13, 0.005, 4.0);
    scene = cityLayer(scene, p, 0.17, 0.08, 0.16, 3.0, haze * 0.25, 0.2, 0.002, -1.0);

    scene += (hash3(fragCoord).x - 0.5) / 255.0;
    scene = max(scene, 0.0) * SCENE_OPACITY;

    vec3 c = base.rgb + scene * onBackground;
    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
