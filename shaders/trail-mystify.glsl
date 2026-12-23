// Trail + Mystify (animated): homage to the Windows "Mystify" screensaver. Two polygons bounce off the screen
// edges, each leaving fading echoes, with slowly cycling colors, plus cursor-trail.
// Only drawn on the plain background so text stays sharp; kept dark and soft.
// Needs custom-shader-animation = true.

// ---- mystify
const float SCENE_OPACITY = 0.32; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;         // bounce speed multiplier
const float SOFTNESS = 1.6;      // 0 = crisp, higher = softer
const float ECHO_SPACING = 0.45; // seconds between echoes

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

// triangle-wave bounce in 0..1
vec2 bounce(vec2 x) {
    return abs(fract(x * 0.5) * 2.0 - 1.0);
}

vec2 vertexPos(float poly, float k, float t) {
    vec2 id = vec2(poly * 4.0 + k, 1.0);
    vec2 p0 = vec2(hash21(id), hash21(id + 17.0));
    vec2 v = (vec2(hash21(id + 31.0), hash21(id + 53.0)) * 0.5 + 0.5) * 0.06 * SPEED;
    v *= vec2(hash21(id + 71.0) > 0.5 ? 1.0 : -1.0, hash21(id + 91.0) > 0.5 ? 1.0 : -1.0);
    return bounce(p0 + v * t) * iResolution.xy;
}

float segDist(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a, ba = b - a;
    return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
}

vec3 palette(float h) {
    return 0.5 + 0.5 * cos(6.2831853 * (h + vec3(0.0, 0.33, 0.67)));
}

vec3 scene(vec2 fc) {
    float sigma = 2.5 + SOFTNESS * 5.0;
    vec3 col = vec3(0.0);
    for (int j = 0; j < 2; j++) {
        for (int n = 0; n < 5; n++) {
            float t = iTime - float(n) * ECHO_SPACING;
            float d = 1e5;
            vec2 first = vertexPos(float(j), 0.0, t);
            vec2 prev = first;
            for (int k = 1; k < 4; k++) {
                vec2 cur = vertexPos(float(j), float(k), t);
                d = min(d, segDist(fc, prev, cur));
                prev = cur;
            }
            d = min(d, segDist(fc, prev, first));
            float fade = 1.0 - float(n) / 5.0;
            fade *= fade;
            float line = exp(-d * d / (2.0 * sigma * sigma)) * 0.55 + exp(-d / 22.0) * 0.12;
            vec3 c = sRGBToLinear(palette(iTime * 0.02 * SPEED + float(j) * 0.5 - float(n) * 0.015));
            col += c * line * fade;
        }
    }
    return col * 0.3 * SCENE_OPACITY;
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
    vec3 s = scene(fragCoord) + (hash21(fragCoord + fract(iTime)) - 0.5) / 255.0;
    vec3 c = base.rgb + s * onBackground;
    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
