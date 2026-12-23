// Trail + Rain Window (animated): rainy night seen through a window, with blurred city bokeh lights behind the
// glass and soft drops sliding down, each leaving a faint clear trail and refracting the lights, plus cursor-trail.
// Only drawn on the plain background so text stays sharp; kept dark and out of focus.
// Needs custom-shader-animation = true.

// ---- rain window
const float SCENE_OPACITY = 0.5; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;          // drop speed multiplier
const float SOFTNESS = 0.6;       // 0 = crisp, higher = softer
const float RAIN_AMOUNT = 0.6;    // fraction of window columns with a drop (0 = none)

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

vec3 bokehTint(float h) {
    if (h < 0.30) return sRGBToLinear(vec3(1.00, 0.62, 0.25));
    if (h < 0.55) return sRGBToLinear(vec3(1.00, 0.85, 0.55));
    if (h < 0.78) return sRGBToLinear(vec3(0.30, 0.65, 1.00));
    return sRGBToLinear(vec3(0.95, 0.30, 0.55));
}

vec3 bokehLayer(vec2 p, float cell, float rad, float seed) {
    vec2 id = floor(p / cell);
    float h = hash21(id + seed);
    if (h > 0.5) return vec3(0.0);
    vec2 h2 = vec2(hash21(id * 1.7 + seed + 3.0), hash21(id * 2.3 + seed + 9.0));
    float r = rad * (0.6 + 0.7 * h2.x);
    float pad = r * 1.7 / cell;
    vec2 c = (id + mix(vec2(pad), vec2(1.0 - pad), h2)) * cell;
    float w = r * (0.25 + SOFTNESS * 0.75);
    float disc = 1.0 - smoothstep(r - w, r + w, length(p - c));
    float tw = 0.75 + 0.25 * sin(iTime * (0.4 + h2.y) + h * 40.0);
    return bokehTint(fract(h * 9.7 + h2.y)) * disc * tw * (0.5 + 0.5 * h2.y);
}

vec3 bokeh(vec2 p) {
    return bokehLayer(p, 150.0, 34.0, 5.0) * 0.8 + bokehLayer(p, 96.0, 20.0, 21.0) * 0.6;
}

// x = drop mask, y = trail, zw = offset from drop centre
vec4 drops(vec2 fc, float colW, float seed) {
    float col = floor(fc.x / colW);
    float h1 = hash21(vec2(col, seed));
    float h2 = hash21(vec2(col, seed + 5.0));
    if (h1 > RAIN_AMOUNT) return vec4(0.0);
    float H = iResolution.y;
    float span = H + 420.0;
    float y = H + 120.0 - mod(iTime * SPEED * (22.0 + 34.0 * h1) + h2 * span, span);
    float x = (col + 0.35 + 0.3 * h2) * colW + 3.0 * sin(y * 0.02 + col);
    vec2 d = vec2(fc.x - x, fc.y - y);
    float r = 7.0 + 5.0 * h2;
    float w = r * (0.35 + SOFTNESS * 0.5);
    float m = 1.0 - smoothstep(r - w, r + w, length(d * vec2(1.0, 0.8)));
    float tr = exp(-abs(d.x) / (3.0 + SOFTNESS * 4.0)) * smoothstep(0.0, 14.0, d.y) * (1.0 - smoothstep(0.0, 300.0, d.y));
    return vec4(m, tr, d);
}

vec3 scene(vec2 fc, vec2 uv) {
    vec4 a = drops(fc, 72.0, 1.0);
    vec4 b = drops(fc, 110.0, 2.0);
    float mask = max(a.x, b.x);
    float trail = max(a.y, b.y);
    vec2 off = a.zw * a.x + b.zw * b.x;
    vec3 lights = bokeh(fc - 2.0 * off);
    lights *= (1.0 - 0.6 * trail) * (1.0 + 0.7 * mask);
    vec3 haze = sRGBToLinear(vec3(0.10, 0.20, 0.32)) * (0.10 + 0.14 * (1.0 - uv.y)) * (1.0 - 0.3 * trail);
    vec3 glint = vec3(0.6, 0.75, 1.0) * 0.12 * (mask + trail * 0.3);
    return (lights * 0.2 + haze + glint) * SCENE_OPACITY;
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
