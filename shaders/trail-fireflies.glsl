// Trail + Fireflies (animated): summer dusk meadow with warm yellow-green fireflies drifting on slow wandering paths,
// each blinking with its own pulse (quick rise, slow fade, long dark pause), 3 depth layers and a faint
// teal-to-violet dusk haze rising from the bottom edge, only on the plain background, plus cursor-trail.
// Fireflies are gaussian blobs (min ~0.75px sigma) with a smooth halo, so they do not shimmer.
// Needs custom-shader-animation = true.

// ---- fireflies & haze
const float SCENE_OPACITY = 1.1;  // overall brightness on background (0 = off)
const float SPEED = 1.0;          // drift and blink speed multiplier
const vec3 FIREFLY_COLOR = vec3(0.78, 0.95, 0.25); // firefly glow color
const float HALO = 0.5;           // soft halo strength around each firefly (0 = off)
const float DENSITY = 0.5;        // fraction of grid cells holding a firefly (0 = none)
const float HAZE = 0.2;           // dusk haze brightness at the bottom edge (0 = off)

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

vec4 hash4(vec2 p) {
    vec4 q = vec4(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)),
                  dot(p, vec2(419.2, 371.9)), dot(p, vec2(83.7, 211.3)));
    return fract(sin(q) * 43758.5453);
}

// quick rise, slow exponential fade, long dark pause (u in 0..1 over one blink period)
float blink(float u) {
    return smoothstep(0.0, 0.05, u) * exp(-max(u - 0.05, 0.0) * 10.0) * (1.0 - smoothstep(0.35, 0.55, u));
}

vec3 fireflyLayer(vec2 fragCoord, float cell, float radius, float seed, vec3 tint) {
    vec2 id = floor(fragCoord / cell);
    float t = iTime * SPEED;
    vec3 acc = vec3(0.0);
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 cid = id + vec2(float(i), float(j));
            vec4 h = hash4(cid + seed);
            if (h.x > DENSITY) continue;
            vec4 g = hash4(cid * 1.37 + seed + 11.0);
            vec2 w = vec2(sin(t * (0.10 + 0.12 * g.x) + g.y * 6.2831853) + 0.5 * sin(t * (0.23 + 0.15 * g.z) + g.w * 6.2831853),
                          cos(t * (0.09 + 0.12 * g.y) + g.z * 6.2831853) + 0.5 * cos(t * (0.21 + 0.15 * g.w) + g.x * 6.2831853));
            vec2 center = (cid + 0.25 + 0.5 * h.yz) * cell + w * cell * 0.2;
            vec2 d = fragCoord - center;
            float r2 = dot(d, d);
            float sig = max(radius * 0.6, 0.75);
            float core = exp(-r2 / (2.0 * sig * sig));
            float halo = exp(-sqrt(r2) / (radius * 2.2)) * HALO * (1.0 - smoothstep(radius * 6.0, radius * 12.0, sqrt(r2)));
            float period = 5.0 + 5.0 * h.w;
            float u = fract(t / period + h.z * 7.31);
            acc += (core + halo) * blink(u);
        }
    }
    return acc * tint;
}

vec3 duskHaze(vec2 uv) {
    float k = pow(1.0 - uv.y, 3.0);
    vec3 teal = sRGBToLinear(vec3(0.05, 0.38, 0.40));
    vec3 violet = sRGBToLinear(vec3(0.38, 0.18, 0.62));
    float s = 0.5 + 0.5 * sin(uv.x * 3.0 + iTime * 0.03 * SPEED);
    return mix(teal, violet, s * (1.0 - uv.y)) * k;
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

    vec3 tint = sRGBToLinear(FIREFLY_COLOR);
    vec3 flies = fireflyLayer(fragCoord, 130.0, 1.6, 7.0,  tint) * 0.40
               + fireflyLayer(fragCoord, 210.0, 2.3, 19.0, tint) * 0.70
               + fireflyLayer(fragCoord, 330.0, 3.2, 37.0, tint) * 1.10;

    vec3 scene = duskHaze(uv) * HAZE + flies;
    vec3 c = base.rgb + scene * SCENE_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
