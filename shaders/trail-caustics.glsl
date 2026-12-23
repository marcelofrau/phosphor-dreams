// Trail + Caustics (animated): looking up from the bottom of a calm pool, drifting caustic light networks,
// faint slanted god rays and a few wobbling bubbles over a deep teal-to-navy tint behind the terminal text
// (only on the plain background), plus cursor-trail. Lines are >= ~2px wide and smooth, so nothing shimmers.
// Soft look (SOFTNESS): caustic lines and bubbles are widened and blurred like out-of-focus scenery.
// Needs custom-shader-animation = true.

// ---- water scene
const float SCENE_OPACITY = 0.36;   // overall brightness on background (0 = off)
const float SPEED = 1.0;            // animation speed multiplier
const float CAUSTICS = 0.20;        // caustic light network strength (0 = off)
const float RAYS = 0.14;            // slanted god-ray strength (0 = off)
const float BUBBLES = 0.7;          // rising bubble strength (0 = off)
const float DEPTH_TINT = 0.05;      // teal-to-navy depth gradient strength (0 = off)
const float SOFTNESS = 1.0;        // 0 = crisp, higher = softer, more out of focus
const float CAUSTIC_SCALE = 130.0;  // caustic cell size in pixels
const vec3 WATER_COLOR = vec3(0.20, 0.80, 0.85); // light color of caustics, rays and bubbles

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

vec2 hash2(vec2 p) {
    vec2 q = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
    return fract(sin(q) * 43758.5453);
}

// Domain-warped voronoi edge network: bright where F2 - F1 is small (cell borders).
float causticLayer(vec2 p, float cell, float t, float seed) {
    vec2 q = p / cell;
    q += 0.22 * vec2(sin(q.y * 1.7 + t * 0.6), sin(q.x * 1.3 - t * 0.5));
    vec2 id = floor(q);
    vec2 f = fract(q);
    float f1 = 8.0;
    float f2 = 8.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 g = vec2(float(i), float(j));
            vec2 o = hash2(id + g + seed);
            vec2 r = g + 0.5 + 0.4 * sin(t * (0.5 + 0.5 * o.yx) + 6.2831853 * o) - f;
            float d = length(r);
            if (d < f1) { f2 = f1; f1 = d; } else if (d < f2) { f2 = d; }
        }
    }
    float edge = (f2 - f1) * cell; // approx distance to border in pixels
    float line = 1.0 - smoothstep(0.0, 4.5 + 9.0 * SOFTNESS, edge);
    return mix(line * line, line, min(SOFTNESS, 1.0)) * 0.42;
}

float caustics(vec2 p, float t) {
    float a = causticLayer(p, CAUSTIC_SCALE, t * 0.7, 3.0);
    float b = causticLayer(p + vec2(97.0, 41.0), CAUSTIC_SCALE * 0.62, t * 0.9 + 5.0, 11.0);
    float c = causticLayer(p - vec2(53.0, 71.0), CAUSTIC_SCALE * 1.5, t * 0.5 + 9.0, 23.0);
    return clamp(a * 0.9 + b * 0.35 + c * 0.7, 0.0, 1.4);
}

float godRays(vec2 uv, float t) {
    float aspect = iResolution.x / iResolution.y;
    float s = uv.x * aspect + (uv.y - 1.0) * 0.45; // slanted coordinate
    float r = 0.5 + 0.5 * sin(s * 7.0 + t * 0.15 + 1.3 * sin(s * 2.3 - t * 0.1));
    r *= 0.5 + 0.5 * sin(s * 3.1 - t * 0.08);
    return smoothstep(0.25, 0.9, r) * smoothstep(0.1, 1.0, uv.y);
}

float bubbles(vec2 fc, float t) {
    const float COL = 190.0;
    float col = floor(fc.x / COL);
    vec2 h = hash2(vec2(col, 7.0));
    if (h.y > 0.75) return 0.0;
    float r = 3.0 + 4.0 * h.x;
    float span = iResolution.y + 40.0;
    float y = mod(h.x * span + t * (14.0 + 14.0 * h.y), span) - 20.0;
    float x = (col + 0.25 + 0.5 * h.y) * COL + 7.0 * sin(t * 0.9 + h.x * 20.0 + y * 0.03);
    float d = length(fc - vec2(x, y));
    float rim = exp(-(d - r) * (d - r) / (1.6 + 5.0 * SOFTNESS)) / (1.0 + 0.5 * SOFTNESS);
    float fill = (1.0 - smoothstep(r - 1.0 - 2.0 * SOFTNESS, r + 1.0 + 2.0 * SOFTNESS, d)) * 0.12;
    float shine = exp(-length(fc - vec2(x - r * 0.35, y + r * 0.35)) * 0.9 / (1.0 + 0.6 * SOFTNESS)) * 0.5;
    return rim * 0.8 + fill + shine;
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

    float t = iTime * SPEED;
    vec3 water = sRGBToLinear(WATER_COLOR);
    vec3 navy = sRGBToLinear(vec3(0.02, 0.10, 0.30));
    vec3 deep = sRGBToLinear(vec3(0.03, 0.40, 0.45));

    // light fades toward the bottom (deeper), rays come from the top
    float light = 0.45 + 0.55 * smoothstep(0.0, 1.0, uv.y);
    vec3 scene = mix(navy, deep, uv.y) * DEPTH_TINT * 4.0
               + water * (caustics(fragCoord, t) * CAUSTICS * light
                        + godRays(uv, t) * RAYS
                        + bubbles(fragCoord, t) * BUBBLES);

    vec3 c = base.rgb + scene * SCENE_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
