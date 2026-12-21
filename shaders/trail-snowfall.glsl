// Trail + Snowfall (animated): quiet winter night with 4 parallax layers of soft snowflakes swaying down in a
// slow wind-gust cycle, a few large out-of-focus bokeh flakes and a faint cold blue mist near the bottom,
// behind the terminal text (only on the plain background), plus cursor-trail.
// Flakes are gaussian blobs (min ~0.75px sigma) and bokeh discs use smooth edges, so nothing shimmers.
// Needs custom-shader-animation = true.

// ---- snowfall & mist
const float SCENE_OPACITY = 0.55;  // overall brightness on background (0 = off)
const float SNOW_SPEED = 1.0;      // fall speed multiplier (0 = frozen)
const float WIND = 1.0;            // strength of the slow sideways gust cycle (0 = no wind)
const float BOKEH = 0.5;           // large out-of-focus foreground flakes (0 = off)
const float MIST = 0.14;           // cold blue mist near the bottom (0 = off)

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

// Slow global gust: displacement in px/layer-depth units, smooth and never jerky
float gust(float t) {
    return (sin(t * 0.11) + 0.6 * sin(t * 0.047 + 1.7)) * WIND;
}

// One snow layer: 3x3 neighbour cells, each cell holds at most one flake.
// depth scales fall speed and wind; bokeh = soft disc instead of gaussian dot.
float snowLayer(vec2 fragCoord, float cell, float fall, float radius, float depth, float seed, bool bokeh) {
    float t = iTime * SNOW_SPEED;
    vec2 field = fragCoord + vec2(gust(iTime) * 90.0 * depth - 6.0 * depth * t, fall * t);
    vec2 id0 = floor(field / cell);
    float acc = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 id = id0 + vec2(float(i), float(j));
            vec3 h = hash3(id + seed);
            if (h.x > (bokeh ? 0.35 : 0.6)) continue;
            float sway = sin(t * (0.5 + 0.6 * h.y) + h.z * 6.2831853) * cell * 0.22;
            float bob = sin(t * (0.37 + 0.4 * h.z) + h.y * 6.2831853) * cell * 0.05;
            vec2 center = (id + vec2(0.5) + (h.yz - 0.5) * 0.5) * cell + vec2(sway, bob);
            float r = radius * (0.7 + 0.6 * h.y);
            float d = length(field - center);
            float f;
            if (bokeh) {
                f = (1.0 - smoothstep(r - 6.0, r, d)) * 0.35 + exp(-pow(abs(d - r * 0.9) / 3.5, 2.0)) * 0.25;
            } else {
                float sig = max(r * 0.6, 0.75);
                f = exp(-d * d / (2.0 * sig * sig)) + 0.25 * exp(-d / (r * 2.0)) * (1.0 - smoothstep(r * 3.0, r * 6.0, d));
            }
            float flicker = 0.8 + 0.2 * sin(t * (0.9 + h.z) + h.x * 20.0);
            acc += f * flicker;
        }
    }
    return acc;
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

    float snow = snowLayer(fragCoord, 46.0,  22.0, 1.0, 0.35, 5.0,  false) * 0.35
               + snowLayer(fragCoord, 72.0,  38.0, 1.5, 0.6,  17.0, false) * 0.55
               + snowLayer(fragCoord, 110.0, 60.0, 2.1, 1.0,  31.0, false) * 0.8
               + snowLayer(fragCoord, 300.0, 85.0, 34.0, 1.6, 53.0, true) * BOKEH * 0.35;

    vec3 flakeColor = sRGBToLinear(vec3(0.86, 0.93, 1.0));
    float breath = 0.8 + 0.2 * sin(iTime * 0.2);
    float mist = (1.0 - smoothstep(0.0, 0.5, uv.y)) * (1.0 - smoothstep(0.0, 0.5, uv.y)) * breath;
    vec3 scene = flakeColor * snow + sRGBToLinear(vec3(0.20, 0.38, 0.75)) * mist * MIST;
    vec3 c = base.rgb + scene * SCENE_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
