// Trail + bokeh + CRT (animated): the cursor-trail effect, soft blurred lights drifting slowly behind the
// text (only on the plain background), and flat CRT scanlines on top.
// Needs custom-shader-animation = true, which makes Noctty redraw continuously (more GPU use).
// Quality: fixed the undefined reversed smoothstep in the blobs, skip empty blobs early, static dither against banding.
// Prefer crt-bokeh-static.glsl when you want the same look without animation.

// ---- bokeh (a few big blurred blobs of light)
const float BOKEH = 0.11;        // brightness of the lights (0 = off)
const float BOKEH_SPEED = 0.6;   // drift and breathing speed (0 = frozen)
const float DENSITY = 0.5;       // share of grid cells that hold a light, 0..1
const vec3 TEAL = vec3(0.10, 0.80, 0.70);
const vec3 PURPLE = vec3(0.55, 0.30, 0.90);
const vec3 BLUE = vec3(0.20, 0.45, 1.00);
const float DITHER = 0.0015;        // noise that hides banding in the dark gradients (0 = off)

// ---- cursor trail
const float LEAD = 0.08;
const float TAIL = 0.24;
const float TRAIL_OPACITY = 0.8;
const float TAIL_FADE = 0.75;
const float SHUTTER = 1.0 / 60.0;
const int SAMPLES = 6;

// ---- CRT
const float SCANLINE = 0.22;     // darkness of the gaps between lines (0 = off)
const float PITCH = 3.0;         // pixels per scanline
const float MASK = 0.04;         // red/green/blue stripe strength (0 = off)
const float FRINGE = 0.6;        // pixels of red/blue color shift (0 = off)
const float VIGNETTE = 0.28;     // darkening towards the corners (0 = off)
const float BRIGHTNESS = 1.07;   // makes up for the light the CRT part takes away

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

// ------------------------------------------------------------------ bokeh
vec3 hash3(vec2 p) {
    vec3 q = vec3(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)), dot(p, vec2(419.2, 371.9)));
    return fract(sin(q) * 43758.5453);
}

// Static blue-ish noise (interleaved gradient noise), -0.5..0.5: breaks up 8-bit banding in the dark gradients.
float dither(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))) - 0.5;
}

vec3 pickColor(float h) {
    if (h < 0.34) return TEAL;
    if (h < 0.67) return PURPLE;
    return BLUE;
}

// One layer of blurred blobs on a slowly drifting grid: a smooth falloff, no hard edge.
vec3 bokehLayer(vec2 p, float cell, float radius, vec2 velocity, float t, float seed) {
    vec2 field = p + velocity * t;
    vec2 id = floor(field / cell);
    vec3 light = vec3(0.0);
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 g = id + vec2(float(i), float(j));
            vec3 h = hash3(g + seed);
            if (h.x > DENSITY) continue;
            vec2 center = (g + 0.2 + 0.6 * h.yz) * cell;
            float r = radius * (0.7 + 0.6 * fract(h.x * 7.31 + h.y * 3.17));
            float blob = 1.0 - smoothstep(0.0, 1.0, length(field - center) / r);  // (reversed-edge smoothstep is undefined)
            blob *= blob;
            if (blob <= 0.0) continue;
            float breathe = 0.85 + 0.15 * sin(t * (0.4 + 0.8 * h.y) + 6.2831853 * h.z);
            light += sRGBToLinear(pickColor(fract(h.z * 3.7 + h.x))) * blob * breathe;
        }
    }
    return light;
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
    vec2 shift = vec2(FRINGE, 0.0) / iResolution.xy;
    vec4 center = texture(iChannel0, uv);
    vec3 c = vec3(texture(iChannel0, uv + shift).r, center.g, texture(iChannel0, uv - shift).b);

    // bokeh only where the plain background shows, so text and colored cells stay crisp
    float onBackground = 1.0 - smoothstep(0.01, 0.06, distance(center.rgb, sRGBToLinear(iBackgroundColor.rgb)));
    float t = iTime * BOKEH_SPEED;
    vec3 light = bokehLayer(fragCoord, 260.0, 90.0, vec2(4.0, 7.0), t, 1.0)
               + bokehLayer(fragCoord, 150.0, 52.0, vec2(-7.0, 12.0), t, 2.0);
    c += (light * BOKEH * mix(0.7, 1.0, uv.y) + dither(fragCoord) * DITHER) * onBackground;

    c = cursorTrail(c, fragCoord);

    float scan = 1.0 - SCANLINE * (0.5 + 0.5 * cos(6.2831853 * fragCoord.y / PITCH));
    float stripe = mod(floor(fragCoord.x), 3.0);
    vec3 mask = vec3(1.0) - MASK * vec3(stripe != 0.0, stripe != 1.0, stripe != 2.0);
    vec2 d = uv - 0.5;
    float vignette = 1.0 - VIGNETTE * 2.0 * dot(d, d);

    fragColor = vec4(c * scan * mask * vignette * BRIGHTNESS, center.a);
}
