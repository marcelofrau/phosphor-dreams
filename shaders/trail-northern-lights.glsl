// Trail + Northern Lights (animated): slowly folding aurora ribbons over a dark mountain silhouette with a few
// faint stars, plus cursor-trail.
// Only drawn on the plain background so text stays sharp; kept dark and soft.
// Needs custom-shader-animation = true.

// ---- northern lights
const float SCENE_OPACITY = 0.6; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;         // ribbon speed multiplier
const float SOFTNESS = 0.6;      // 0 = crisp, higher = softer
const float STARS = 0.35;        // star brightness (0 = off)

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

float hash21(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float ridge(float x) {
    return 0.16 + 0.07 * sin(x * 3.1 + 1.0) + 0.04 * sin(x * 7.3 + 2.0) + 0.015 * sin(x * 13.0 + 0.5);
}

vec3 star(vec2 fc) {
    float cell = 110.0;
    vec2 id = floor(fc / cell);
    float h = hash21(id + 3.0);
    if (h > 0.3) return vec3(0.0);
    vec2 c = (id + 0.2 + 0.6 * vec2(hash21(id + 7.0), hash21(id + 11.0))) * cell;
    float d = length(fc - c);
    float tw = 0.7 + 0.3 * sin(iTime * (1.0 + 2.0 * h) + h * 50.0);
    return vec3(0.8, 0.9, 1.0) * exp(-d * d / 2.2) * tw;
}

vec3 scene(vec2 fc, vec2 uv) {
    float asp = iResolution.x / iResolution.y;
    float x = uv.x * asp;
    float t = iTime * SPEED * 0.4;
    float sky = smoothstep(ridge(x), ridge(x) + 0.012 + SOFTNESS * 0.03, uv.y);
    vec3 aur = vec3(0.0);
    for (int i = 0; i < 3; i++) {
        float fi = float(i);
        float yc = 0.62 + 0.06 * fi + 0.07 * sin(x * 1.6 + t * 0.7 + fi * 2.0) + 0.04 * sin(x * 3.7 - t * 0.5 + fi);
        float dv = (uv.y - yc) / (0.10 + 0.03 * fi);
        float prof = exp(-dv * dv * (dv < 0.0 ? 4.0 : 0.8));
        float rays = 0.6 + 0.4 * sin(x * (7.0 + 2.0 * fi) + 3.0 * sin(x * 1.8 + t * 0.5) + t);
        rays = mix(1.0, rays, 0.5 + 0.5 * (1.0 - SOFTNESS * 0.5));
        vec3 g = sRGBToLinear(vec3(0.10, 0.90, 0.45));
        vec3 p = sRGBToLinear(vec3(0.55, 0.25, 0.90));
        vec3 cc = mix(g, p, smoothstep(0.0, 2.0, dv) * 0.8 + 0.1 * fi);
        aur += cc * prof * rays * (0.26 - 0.05 * fi);
    }
    vec3 col = aur + star(fc) * STARS * (1.0 - clamp(dot(aur, vec3(3.0)), 0.0, 1.0));
    col += sRGBToLinear(vec3(0.04, 0.08, 0.16)) * 0.35 * (1.0 - uv.y) + sRGBToLinear(vec3(0.10, 0.16, 0.26)) * 0.5 * exp(-uv.y * 6.0);
    return col * sky * SCENE_OPACITY;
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

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec4 base = texture(iChannel0, uv);
    float onBackground = 1.0 - smoothstep(0.01, 0.06, distance(base.rgb, sRGBToLinear(iBackgroundColor.rgb)));
    vec3 s = scene(fragCoord, uv) + (hash21(fragCoord + fract(iTime)) - 0.5) / 255.0;
    vec3 c = base.rgb + s * onBackground;
    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
