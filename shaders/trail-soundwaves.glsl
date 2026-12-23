// Trail + Studio Soundwaves (animated): flowing multi-harmonic analog oscilloscope ribbons and a
// subtle bottom spectrum pulse behind the terminal text (only on the plain background), plus cursor-trail.
// Anti-aliased: trace thickness is measured perpendicular to the curve (steep parts no longer thin out or
// alias), meter cells and bar edges are pixel-wide smooth, bars get a soft glow.
// Soft look (SOFTNESS): ribbons, sheen and meter bars are wide and blurred like out-of-focus scenery.
// Needs custom-shader-animation = true.

// ---- soundwaves
const float WAVE_OPACITY = 0.12; // overall wave & spectrum brightness (0 = off)
const float WAVE_SPEED = 0.85;   // harmonic modulation speed
const float SPECTRUM = 0.55;     // subtle analyzer bar glow along bottom edge (0 = off)
const float SOFTNESS = 1.0;      // 0 = crisp, higher = softer, more out of focus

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

float harmonicWave(float x, float t, float freq, float phase) {
    float env = 0.55 + 0.45 * sin(x * 3.14159265) * (0.75 + 0.25 * sin(t * 0.7 + phase));
    float fundamental = sin(x * freq + t * 1.8 + phase);
    float secondHarm  = 0.42 * sin(x * freq * 2.03 - t * 2.5 + phase * 1.7);
    float thirdHarm   = 0.20 * sin(x * freq * 3.11 + t * 3.3 - phase * 0.8);
    return (fundamental + secondHarm + thirdHarm) * env;
}

vec3 soundwaves(vec2 fragCoord, vec2 uv) {
    float t = iTime * WAVE_SPEED;
    vec3 col = vec3(0.0);

    const vec3 PALETTE[4] = vec3[4](
        vec3(0.10, 0.88, 0.96), // studio cyan
        vec3(0.35, 0.52, 1.00), // cobalt blue
        vec3(0.76, 0.30, 0.98), // synth violet
        vec3(1.00, 0.46, 0.34)  // warm VU coral-amber
    );

    // Four flowing harmonic oscilloscope traces centered in the lower-mid screen
    float prevY = 0.0;
    for (int i = 0; i < 4; i++) {
        float fi = float(i);
        float baseLine = 0.34 + 0.035 * (fi - 1.5);
        float amp = 0.075 + 0.015 * sin(t * 0.5 + fi * 1.4);
        float yWave = baseLine + amp * harmonicWave(uv.x, t, 5.2 + fi * 1.35, fi * 1.57);

        float px = 1.0 / iResolution.y;
        float sh = (2.0 + 5.0 * SOFTNESS) * px; // sheen blur
        // perpendicular distance: divide vertical gap by sqrt(1 + slope^2) (slope in height units)
        float aspect = iResolution.x / iResolution.y;
        float ex = px / aspect;
        float yNext = baseLine + amp * harmonicWave(uv.x + ex, t, 5.2 + fi * 1.35, fi * 1.57);
        float slope = (yNext - yWave) / px;
        float dy = abs(uv.y - yWave) * inversesqrt(1.0 + slope * slope);
        float core = smoothstep((2.4 + 6.0 * SOFTNESS) * px, 0.0, dy);
        float glow = (0.0024 * (1.0 + SOFTNESS) / (dy + 0.0035 * (1.0 + 2.0 * SOFTNESS))) * 0.42;

        vec3 tint = sRGBToLinear(PALETTE[i]);
        col += tint * (core * 1.2 + glow);

        // Soft translucent ribbon sheen between adjacent harmonic traces
        if (i > 0) {
            float lo = min(prevY, yWave);
            float hi = max(prevY, yWave);
            float inside = smoothstep(lo - sh, lo + sh, uv.y)
                         * (1.0 - smoothstep(hi - sh, hi + sh, uv.y));
            col += tint * inside * 0.14;
        }
        prevY = yWave;
    }

    // Subtle 48-band studio spectrum analyzer pulse along the very bottom edge
    if (SPECTRUM > 0.0 && uv.y < 0.16) {
        float bandCount = max(floor(iResolution.x / 22.0), 24.0);
        float bandIdx = floor(uv.x * bandCount);
        float bx = fract(uv.x * bandCount);
        float barMask = smoothstep(0.08 - 0.06 * SOFTNESS, 0.16 + 0.1 * SOFTNESS, bx) * (1.0 - smoothstep(0.76 - 0.1 * SOFTNESS, 0.84 + 0.06 * SOFTNESS, bx));

        float freqNorm = bandIdx / bandCount;
        float energy = 0.35
            + 0.30 * sin(freqNorm * 11.0 - t * 2.4)
            + 0.20 * sin(freqNorm * 23.0 + t * 3.7)
            + 0.15 * cos(freqNorm * 37.0 - t * 5.1);
        float barHeight = 0.015 + 0.095 * clamp(energy, 0.05, 1.0) * (1.0 - 0.35 * freqNorm);

        // Segmented LED meter cells
        float sf = fract(fragCoord.y / 6.0);
        float seg = smoothstep(0.10, 0.30, sf) * (1.0 - smoothstep(0.90, 1.0, sf)); // no hard wrap edge
        seg = mix(seg, 0.75, 0.5 * min(SOFTNESS, 1.0)); // blur LED cell gaps
        float pxh = 1.0 / iResolution.y;
        float lit = (1.0 - smoothstep(barHeight - (1.5 + 4.0 * SOFTNESS) * pxh, barHeight + (1.5 + 4.0 * SOFTNESS) * pxh, uv.y)) * barMask * seg;
        // soft glow just above each bar
        lit += 0.35 * exp(-max(uv.y - barHeight, 0.0) / (0.012 * (1.0 + SOFTNESS))) * barMask * (1.0 - seg * 0.5) * step(0.0, uv.y);
        vec3 meterTint = mix(sRGBToLinear(PALETTE[0]), sRGBToLinear(PALETTE[3]), smoothstep(0.03, 0.10, uv.y));
        col += meterTint * lit * SPECTRUM * 0.65;
    }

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
    vec3 c = base.rgb + soundwaves(fragCoord, uv) * WAVE_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
