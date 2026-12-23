// Trail + Lava Lamp (animated): slow retro lava lamp behind the terminal text (only on the plain background):
// soft magenta-to-orange metaballs that rise, stretch, merge and sink over a faint purple glow heated from the
// bottom, plus cursor-trail. Blobs are a field sum with a soft threshold and a slightly brighter rim.
// Soft look (SOFTNESS): wide blob edge falloff and a faint halo, like an out-of-focus lamp behind glass.
// Needs custom-shader-animation = true.

// ---- lava lamp
const float SCENE_OPACITY = 0.26; // overall brightness on background (0 = off)
const float SPEED = 1.0;          // motion speed multiplier
const int BLOB_COUNT = 8;         // number of blobs (max 12)
const float BLOB_SIZE = 1.0;      // blob radius multiplier
const float SOFTNESS = 1.0;       // 0 = crisp, higher = softer, more out of focus
const float GLOW = 0.5;           // purple ambient glow and bottom heater (0 = off)
const float RIM = 0.45;           // brighter edge of the blobs, fake subsurface glow (0 = off)
const float DITHER = 0.002;       // noise that hides banding in the dark gradients (0 = off)
const vec3 BLOB_COLOR_LOW = vec3(0.95, 0.35, 0.05);  // blob color near the heater (bottom)
const vec3 BLOB_COLOR_HIGH = vec3(0.90, 0.10, 0.55); // blob color near the top
const vec3 GLOW_COLOR = vec3(0.30, 0.08, 0.50);      // ambient glow color

// ---- cursor trail
const float LEAD = 0.08;
const float TAIL = 0.24;
const float TRAIL_OPACITY = 0.8;
const float TAIL_FADE = 0.75;
const float SHUTTER = 1.0 / 60.0;
const int SAMPLES = 6;

const int MAX_BLOBS = 12;

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

float hash11(float n) {
    return fract(sin(n * 127.1 + 31.7) * 43758.5453);
}

float dither(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))) - 0.5;
}

// Returns metaball field; heat = weighted vertical position (0 bottom .. 1 top) of the contributing blobs.
float lavaField(vec2 p, out float heat) {
    float aspect = iResolution.x / iResolution.y;
    float t = iTime * 0.06 * SPEED;
    float f = 0.0;
    float hw = 0.0;
    for (int i = 0; i < MAX_BLOBS; i++) {
        if (i >= BLOB_COUNT) break;
        float fi = float(i);
        float h1 = hash11(fi + 1.0);
        float h2 = hash11(fi + 17.0);
        float h3 = hash11(fi + 41.0);
        float h4 = hash11(fi + 83.0);

        float w = 0.55 + 0.9 * h1;
        float ph = 6.2831853 * h2;
        float s = sin(t * w * 6.2831853 + ph);
        float rise = 0.5 + 0.5 * s;                   // 0 sunk .. 1 risen
        float vel = abs(cos(t * w * 6.2831853 + ph)); // fastest in the middle of the trip

        float x0 = (fract(h3 * 1.7 + fi * 0.381966) - 0.5) * aspect * 0.9;
        float x = x0 + 0.05 * sin(t * 9.0 * (0.6 + h4) + ph * 2.0) + 0.04 * sin(t * 4.0 + fi);
        float y = mix(-0.40, 0.36, rise) + 0.02 * sin(t * 11.0 + fi * 2.0);

        float r = (0.095 + 0.08 * h4) * BLOB_SIZE;
        float stretch = 1.0 + 0.55 * vel;
        vec2 d = (p - vec2(x, y)) / vec2(1.0 / sqrt(stretch), stretch);
        float q = clamp(1.0 - dot(d, d) / (r * r * 2.2), 0.0, 1.0);
        float v = q * q * q;
        f += v;
        hw += v * clamp(y + 0.5, 0.0, 1.0);
    }
    heat = hw / max(f, 0.0001);
    return f;
}

vec3 lavaScene(vec2 uv, vec2 fragCoord) {
    float aspect = iResolution.x / iResolution.y;
    vec2 p = vec2((uv.x - 0.5) * aspect, uv.y - 0.5);

    // ambient glow, warmer toward the heater at the bottom
    vec3 glowC = sRGBToLinear(GLOW_COLOR);
    float heater = pow(1.0 - uv.y, 3.0);
    vec3 col = (glowC * (0.35 + 0.35 * uv.y) + sRGBToLinear(BLOB_COLOR_LOW) * heater * 0.45) * GLOW;

    float heat;
    float f = lavaField(p, heat);
    const float T = 0.5;
    float inside = smoothstep(T - 0.12 - 0.3 * SOFTNESS, T + 0.12 + 0.2 * SOFTNESS, f);
    float rim = exp(-pow((f - T - 0.12) / (0.2 * (1.0 + SOFTNESS)), 2.0)) * inside;

    float g = clamp(mix(heat, uv.y, 0.4), 0.0, 1.0);
    vec3 blob = mix(sRGBToLinear(BLOB_COLOR_LOW), sRGBToLinear(BLOB_COLOR_HIGH), g);
    blob *= 0.55 + 0.25 * smoothstep(T, 1.6, f);          // brighter core where blobs merge
    blob += blob * rim * RIM * 1.4;

    col = mix(col, blob, inside * 0.9);
    col += blob * smoothstep(0.1, T, f) * 0.15 * SOFTNESS; // faint halo around the blobs
    return col;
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

    vec3 scene = vec3(0.0);
    if (onBackground > 0.001) scene = lavaScene(uv, fragCoord) * SCENE_OPACITY + dither(fragCoord) * DITHER;
    vec3 c = base.rgb + scene * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
