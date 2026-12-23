// Trail + Jellyfish (animated): a few translucent glowing jellyfish pulsing slowly upward through a deep
// blue sea with soft trailing tentacles and drifting marine snow behind the terminal text (only on the plain
// background), plus cursor-trail. Everything is soft and out of focus so text stays readable.
// Needs custom-shader-animation = true.

// ---- deep sea
const float SCENE_OPACITY = 1.0; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;         // animation speed multiplier
const float SOFTNESS = 0.6;      // 0 = crisp, higher = softer
const float SNOW = 0.5;          // marine snow particle brightness (0 = off)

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

// One jellyfish: p in units of screen height. Returns linear glow colour.
vec3 jelly(vec2 p, float fi, float aspect) {
    vec3 h = hash3(vec2(fi, 3.7));
    float cycle = iTime * (0.018 + 0.014 * h.x) * SPEED + h.y;
    float yy = fract(cycle);
    float cy = mix(-0.3, 1.3, yy);
    float cx = (0.12 + 0.76 * h.z) * aspect + 0.05 * sin(iTime * 0.25 * SPEED + fi * 2.1);
    float r = 0.075 + 0.045 * h.x;
    float fade = smoothstep(0.0, 0.18, yy) * smoothstep(1.0, 0.82, yy);

    float pulse = 0.5 + 0.5 * sin(iTime * 0.9 * SPEED + fi * 1.7);
    vec2 q = (p - vec2(cx, cy)) / (r * vec2(1.0 + 0.10 * pulse, 1.0 - 0.14 * pulse));
    if (abs(q.x) > 5.0 || q.y > 2.5 || q.y < -7.0) return vec3(0.0);

    float s = 0.12 + SOFTNESS * 0.25;
    float d = length(vec2(q.x, q.y > 0.0 ? q.y : q.y * 2.6));
    float body = smoothstep(1.0 + s, 1.0 - s, d) * 0.22 + exp(-d * d * 1.6) * 0.3;
    float rim = exp(-pow((d - 1.0) / (0.2 + s), 2.0)) * 0.35 * smoothstep(-0.3, 0.2, q.y);

    float ty = -q.y;
    float tent = 0.0;
    for (int t = 0; t < 4; t++) {
        float k = (float(t) - 1.5) * 0.4;
        float x = k + 0.22 * sin(ty * 1.8 - iTime * 1.3 * SPEED + fi + float(t) * 1.9) * min(ty, 1.5);
        float w = 0.10 + 0.04 * ty + s * 0.35;
        float dx = (q.x - x) / w;
        tent += exp(-dx * dx) * smoothstep(0.0, 0.3, ty) * exp(-ty * 0.75);
    }
    tent *= 0.17;

    vec3 col = mix(sRGBToLinear(vec3(0.20, 0.70, 1.00)), sRGBToLinear(vec3(0.75, 0.35, 0.95)), h.x);
    return col * (body + rim + tent) * fade;
}

float snowLayer(vec2 fragCoord, float cell, float rise, float radius, float seed) {
    vec2 field = fragCoord - vec2(0.0, rise * iTime * SPEED);
    field.x += 6.0 * sin(iTime * 0.3 + field.y * 0.01);
    vec2 id = floor(field / cell);
    vec3 h = hash3(id + seed);
    if (h.x > 0.55) return 0.0;
    vec2 center = (id + mix(vec2(0.2), vec2(0.8), h.yz)) * cell;
    vec2 d = field - center;
    float sig = max(radius, 1.1);
    return exp(-dot(d, d) / (2.0 * sig * sig)) * (0.6 + 0.4 * sin(iTime * (0.8 + h.y) + h.z * 6.28));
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

    float aspect = iResolution.x / iResolution.y;
    vec2 p = fragCoord / iResolution.y;

    vec3 sea = mix(sRGBToLinear(vec3(0.02, 0.10, 0.28)), sRGBToLinear(vec3(0.02, 0.28, 0.45)), pow(1.0 - uv.y, 2.0)) * 0.10;
    vec3 jf = vec3(0.0);
    for (int i = 0; i < 4; i++) jf += jelly(p, float(i), aspect);
    float snow = snowLayer(fragCoord, 70.0, 6.0, 1.2, 5.0) * 0.6 + snowLayer(fragCoord, 120.0, 11.0, 1.8, 29.0);
    vec3 scene = sea + jf * 0.9 + sRGBToLinear(vec3(0.55, 0.80, 1.0)) * snow * 0.35 * SNOW;
    scene += (hash3(fragCoord).x - 0.5) / 255.0;
    scene = max(scene, 0.0) * SCENE_OPACITY;

    vec3 c = base.rgb + scene * onBackground;
    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
