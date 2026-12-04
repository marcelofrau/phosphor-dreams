// CRT + bokeh (static): soft blurred lights fixed behind the text (only on the plain background),
// flat CRT scanlines on top and a still glow around the cursor.
// Nothing depends on time, so it works with custom-shader-animation = false: Noctty redraws only when
// the screen changes, which costs almost no GPU. (The animated cursor trail needs animation, so it is
// replaced here by the halo. Use trail-bokeh-crt.glsl for the animated one.)
// Quality: fixed the undefined reversed smoothstep in the blobs, skip empty blobs early, static dither against
// banding, and the halo has a rounded peak instead of a sharp cusp. Still no iTime anywhere.

// ---- bokeh (a few big blurred blobs of light)
const float BOKEH = 0.11;        // brightness of the lights (0 = off)
const float DENSITY = 0.5;       // share of grid cells that hold a light, 0..1
const float SEED = 1.0;          // change it to get a different arrangement of lights
const vec3 TEAL = vec3(0.10, 0.80, 0.70);
const vec3 PURPLE = vec3(0.55, 0.30, 0.90);
const vec3 BLUE = vec3(0.20, 0.45, 1.00);
const float DITHER = 0.0015;        // noise that hides banding in the dark gradients (0 = off)

// ---- cursor halo
const float HALO = 0.30;         // glow around the cursor (0 = off)
const float HALO_SIZE = 20.0;    // pixels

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

// One layer of blurred blobs on a fixed grid: a smooth falloff, no hard edge.
vec3 bokehLayer(vec2 p, float cell, float radius, float seed) {
    vec2 id = floor(p / cell);
    vec3 light = vec3(0.0);
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 g = id + vec2(float(i), float(j));
            vec3 h = hash3(g + seed);
            if (h.x > DENSITY) continue;
            vec2 center = (g + 0.2 + 0.6 * h.yz) * cell;
            float r = radius * (0.7 + 0.6 * fract(h.x * 7.31 + h.y * 3.17));
            float blob = 1.0 - smoothstep(0.0, 1.0, length(p - center) / r);  // (reversed-edge smoothstep is undefined)
            blob *= blob;
            if (blob <= 0.0) continue;
            light += sRGBToLinear(pickColor(fract(h.z * 3.7 + h.x))) * blob;
        }
    }
    return light;
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec2 shift = vec2(FRINGE, 0.0) / iResolution.xy;
    vec4 center = texture(iChannel0, uv);
    vec3 c = vec3(texture(iChannel0, uv + shift).r, center.g, texture(iChannel0, uv - shift).b);

    float onBackground = 1.0 - smoothstep(0.01, 0.06, distance(center.rgb, sRGBToLinear(iBackgroundColor.rgb)));
    vec3 light = vec3(0.0);
    if (onBackground > 0.001) light = bokehLayer(fragCoord, 260.0, 90.0, SEED)
               + bokehLayer(fragCoord, 150.0, 52.0, SEED + 1.0);
    c += (light * BOKEH * mix(0.7, 1.0, uv.y) + dither(fragCoord) * DITHER) * onBackground;

    if (iCursorVisible != 0 && iFocus != 0) {
        vec2 cursorCenter = vec2(iCurrentCursor.x + iCurrentCursor.z * 0.5, iCurrentCursor.y - iCurrentCursor.w * 0.5);
        // sqrt(r^2 + s^2) - s: same falloff far away, rounded peak instead of a cusp at the cursor center
        float r = length(fragCoord - cursorCenter);
        float s = 0.5 * HALO_SIZE;
        c += sRGBToLinear(iCurrentCursorColor.rgb) * HALO * exp(-(sqrt(r * r + s * s) - s) / HALO_SIZE);
    }

    float scan = 1.0 - SCANLINE * (0.5 + 0.5 * cos(6.2831853 * fragCoord.y / PITCH));
    float stripe = mod(floor(fragCoord.x), 3.0);
    vec3 mask = vec3(1.0) - MASK * vec3(stripe != 0.0, stripe != 1.0, stripe != 2.0);
    vec2 d = uv - 0.5;
    float vignette = 1.0 - VIGNETTE * 2.0 * dot(d, d);

    fragColor = vec4(c * scan * mask * vignette * BRIGHTNESS, center.a);
}
