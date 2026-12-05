// Trail + Starfield Dark + CRT (animated): 4-layer 3D parallax space starfield with diffraction glints,
// a subdued nebula behind terminal text, cursor trail, and CRT scanlines/phosphor/vignette.
// The dark space treatment preserves text contrast while retaining visible foreground stars.
// Needs custom-shader-animation = true.

// ---- starfield & nebula
const float STAR_BRIGHTNESS = 0.22; // dimmer stars preserve foreground text contrast
const float NEBULA = 0.025;         // faint cosmic cloud, kept subtle behind text
const float DRIFT_SPEED = 1.0;      // parallax flight speed multiplier

// ---- cursor trail
const float LEAD = 0.08;
const float TAIL = 0.24;
const float TRAIL_OPACITY = 0.8;
const float TAIL_FADE = 0.75;
const float SHUTTER = 1.0 / 60.0;
const int SAMPLES = 6;

// ---- CRT
const float SCANLINE = 0.18;
const float PITCH = 3.0;
const float MASK = 0.03;
const float FRINGE = 0.45;
const float VIGNETTE = 0.18;
const float BRIGHTNESS = 1.05;

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

vec3 hash3(vec2 p) {
    vec3 q = vec3(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)), dot(p, vec2(419.2, 371.9)));
    return fract(sin(q) * 43758.5453);
}

// Realistic stellar tint from cool blue-white O/B to warm amber K
vec3 starTint(float h) {
    if (h < 0.35) return vec3(0.68, 0.84, 1.00);
    if (h < 0.70) return vec3(0.95, 0.97, 1.00);
    if (h < 0.88) return vec3(1.00, 0.90, 0.68);
    return vec3(1.00, 0.72, 0.56);
}

vec3 starLayer(vec2 fragCoord, float cell, vec2 vel, float radius, bool glints, float seed) {
    vec2 field = fragCoord + vel * (iTime * DRIFT_SPEED);
    vec2 id = floor(field / cell);
    vec3 h = hash3(id + seed);
    if (h.x > 0.68) return vec3(0.0);

    float pad = (radius * 6.5) / cell;
    vec2 center = (id + mix(vec2(pad), vec2(1.0 - pad), h.yz)) * cell;
    vec2 d = field - center;
    float dist = length(d);

    float sig = max(radius * 0.6, 0.75);
    float core = exp(-dist * dist / (2.0 * sig * sig));
    float halo = exp(-dist / (radius * 1.6)) * 0.45 * (1.0 - smoothstep(radius * 3.0, radius * 6.0, dist));
    float star = core + halo;

    if (glints) {
        // Subtle 4-point diffraction cross on bright foreground stars
        float spikes = exp(-abs(d.x) * 1.1) * exp(-abs(d.y) * 0.22)
                     + exp(-abs(d.y) * 1.1) * exp(-abs(d.x) * 0.22);
        star += spikes * smoothstep(radius * 4.2, 0.0, dist) * 0.38;
    }

    float twinkle = 0.72 + 0.28 * sin(iTime * (1.4 + 2.8 * h.y) + h.z * 6.2831853);
    return sRGBToLinear(starTint(fract(h.x * 7.13 + h.z))) * star * twinkle;
}

vec3 nebulaVeil(vec2 uv) {
    float aspect = iResolution.x / iResolution.y;
    vec2 p = vec2(uv.x * aspect, uv.y);
    float t = iTime * 0.05 * DRIFT_SPEED;
    float n1 = 0.5 + 0.5 * sin(p.x * 2.4 + t + sin(p.y * 2.9 - t * 0.8));
    float n2 = 0.5 + 0.5 * sin(p.x * 3.8 - p.y * 2.2 - t * 1.1);
    vec3 c1 = sRGBToLinear(vec3(0.12, 0.36, 0.85));
    vec3 c2 = sRGBToLinear(vec3(0.58, 0.18, 0.72));
    return (c1 * n1 + c2 * n2 * 0.8) * smoothstep(0.15, 0.95, n1 * n2 * 2.2);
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
    vec4 base = texture(iChannel0, uv);
    vec3 c = vec3(texture(iChannel0, uv + shift).r, base.g, texture(iChannel0, uv - shift).b);

    float onBackground = 1.0 - smoothstep(0.01, 0.06, distance(base.rgb, sRGBToLinear(iBackgroundColor.rgb)));

    vec3 stars = starLayer(fragCoord, 58.0,  vec2( 11.0,  3.0), 1.05, false,  7.0) * 0.45
               + starLayer(fragCoord, 96.0,  vec2( 22.0,  6.0), 1.35, false, 19.0) * 0.65
               + starLayer(fragCoord, 154.0, vec2( 40.0, 11.0), 1.75, false, 37.0) * 0.85
               + starLayer(fragCoord, 250.0, vec2( 70.0, 19.0), 2.10, true,  73.0) * 1.15;

    vec3 space = nebulaVeil(uv) * NEBULA + stars * STAR_BRIGHTNESS;
    c += space * onBackground;
    c = cursorTrail(c, fragCoord);

    float scan = 1.0 - SCANLINE * (0.5 + 0.5 * cos(6.2831853 * fragCoord.y / PITCH));
    float stripe = mod(floor(fragCoord.x), 3.0);
    vec3 mask = vec3(1.0) - MASK * vec3(stripe != 0.0, stripe != 1.0, stripe != 2.0);
    vec2 d = uv - 0.5;
    float vignette = 1.0 - VIGNETTE * 2.0 * dot(d, d);

    fragColor = vec4(c * scan * mask * vignette * BRIGHTNESS, base.a);
}
