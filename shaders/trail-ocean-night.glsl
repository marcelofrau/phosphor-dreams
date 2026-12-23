// Trail + Ocean Night (animated): calm ocean at night with a low moon on the horizon, a soft moonlight glitter
// path on slowly rolling waves and a light haze, plus cursor-trail.
// Only drawn on the plain background so text stays sharp; kept dark and soft.
// Needs custom-shader-animation = true.

// ---- ocean night
const float SCENE_OPACITY = 0.6; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;         // wave speed multiplier
const float SOFTNESS = 0.6;      // 0 = crisp, higher = softer
const float HORIZON = 0.42;      // horizon height (0 = bottom, 1 = top)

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

vec3 scene(vec2 uv) {
    float asp = iResolution.x / iResolution.y;
    float t = iTime * SPEED;
    float x = (uv.x - 0.5) * asp;
    vec2 moon = vec2(0.28, HORIZON + 0.07);
    vec3 moonCol = sRGBToLinear(vec3(0.78, 0.86, 1.0));
    vec3 col = vec3(0.0);

    if (uv.y >= HORIZON) {
        float h = uv.y - HORIZON;
        col += sRGBToLinear(vec3(0.05, 0.09, 0.18)) * (0.4 * exp(-h * 5.0));
        float d = length(vec2(x, uv.y) - moon);
        float r = 0.035;
        float w = r * (0.3 + SOFTNESS);
        col += moonCol * (0.55 * (1.0 - smoothstep(r - w, r + w, d)) + 0.18 * exp(-d * 9.0));
    } else {
        float dy = HORIZON - uv.y;
        float z = 1.0 / (dy + 0.04);
        float wob = 0.025 * sin(z * 1.7 - t * 0.5) + 0.012 * sin(z * 3.1 + t * 0.35);
        float w = 0.02 + dy * 0.45;
        float path = exp(-pow((x - moon.x + wob) / w, 2.0));
        float s = 0.5 + 0.5 * sin(z * 5.0 - t * 0.8 + 2.0 * sin(x * z * 2.5 + t * 0.3));
        s = smoothstep(0.25 - SOFTNESS * 0.2, 1.0, s);
        col += moonCol * path * (0.08 + 0.55 * s) * (1.0 - smoothstep(0.0, 0.42, dy));
        float swell = 0.5 + 0.5 * sin(z * 2.2 - t * 0.7 + 1.5 * sin(x * 3.0 + t * 0.2));
        col += sRGBToLinear(vec3(0.05, 0.12, 0.22)) * (0.18 + 0.22 * swell) * (0.4 + 0.6 * exp(-dy * 3.0));
    }
    float haze = exp(-abs(uv.y - HORIZON) * 14.0);
    col += sRGBToLinear(vec3(0.30, 0.42, 0.60)) * haze * 0.12;
    return col * SCENE_OPACITY;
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
    vec3 s = scene(uv) + (hash21(fragCoord + fract(iTime)) - 0.5) / 255.0;
    vec3 c = base.rgb + s * onBackground;
    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
