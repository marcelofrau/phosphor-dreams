// Trail + Matrix Rain (animated): soft, anti-aliased falling glyph streams with glowing heads, per-column
// depth blur (SOFTNESS blurs every glyph further, out-of-focus) and a faint bloom, drawn behind the terminal text (only on the plain background),
// plus the cursor-trail effect. Needs custom-shader-animation = true.

// ---- digital rain
const float RAIN_OPACITY = 0.12;            // brightness of the falling code (0 = off)
const float RAIN_SPEED = 1.0;               // fall speed multiplier
const float COLUMN_DENSITY = 0.72;          // fraction of columns active (0..1)
const vec2 CELL = vec2(16.0, 24.0);         // pixels per glyph cell
const float BLUR_NEAR = 0.34;               // glyph softness of near columns (in glyph-pixel units)
const float BLUR_FAR = 0.62;                // glyph softness of far columns: out-of-focus look
const float SOFTNESS = 1.0;                 // 0 = crisp, higher = softer, more out of focus
const float BLOOM = 0.30;                   // soft glow behind lit glyphs (0 = off)
const vec3 HEAD_COLOR = vec3(0.82, 1.00, 0.90);
const vec3 TAIL_COLOR = vec3(0.08, 0.88, 0.46);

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

float hash11(float p) {
    p = fract(p * 0.1031);
    p *= p + 33.33;
    p *= p + p;
    return fract(p);
}

float hash21(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

float cellSeed(vec2 cellId, float tick) {
    return hash21(cellId + vec2(tick * 0.17, tick * 0.31));
}

// One lit/unlit pixel of the 5x7 glyph (grid is 7x9 with a 1-pixel margin so glyphs never touch).
float glyphBit(float seed, int gx, int gy) {
    if (gx < 1 || gx > 5 || gy < 1 || gy > 7) return 0.0;
    int rowBits = int(floor(hash21(vec2(seed * 91.7, float(gy) * 13.3)) * 31.0));
    // guarantee some structure (horizontal stroke, never a solid block)
    if (gy == 4 && fract(seed * 7.3) > 0.35) rowBits |= 14;
    return float((rowBits >> (gx - 1)) & 1);
}

// Every lit pixel is a gaussian blob instead of a hard square: strokes join up, edges are anti-aliased
// and sigma doubles as a blur radius.
float softGlyph(vec2 cellLocal, float seed, float sigma) {
    vec2 g = cellLocal * vec2(7.0, 9.0);
    ivec2 p = ivec2(floor(g));
    float k = 1.0 / (2.0 * sigma * sigma);
    float sum = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            ivec2 q = p + ivec2(i, j);
            if (glyphBit(seed, q.x, q.y) > 0.0) {
                vec2 d = g - (vec2(q) + 0.5);
                sum += exp(-dot(d, d) * k);
            }
        }
    }
    return min(sum, 1.0);
}

// Glyph that cross-fades to its next shape instead of popping.
float mutatingGlyph(vec2 cellLocal, vec2 cellId, float tick, float sigma) {
    float t0 = floor(tick);
    float a = softGlyph(cellLocal, cellSeed(cellId, t0), sigma);
    float blend = smoothstep(0.65, 1.0, fract(tick));
    if (blend > 0.001) a = mix(a, softGlyph(cellLocal, cellSeed(cellId, t0 + 1.0), sigma), blend);
    return a;
}

vec3 matrixRain(vec2 fragCoord) {
    vec2 grid = fragCoord / CELL;
    float colId = floor(grid.x);

    if (hash11(colId * 17.31 + 3.7) > COLUMN_DENSITY) return vec3(0.0);

    float speed = (3.5 + 6.5 * hash11(colId * 43.17)) * RAIN_SPEED; // cells per second
    float streamPeriod = 22.0 + 20.0 * hash11(colId * 91.1);
    float trailLen = 9.0 + 12.0 * hash11(colId * 61.9);
    float near = hash11(colId * 12.7);                      // 0 = far/out of focus, 1 = near/sharp
    float depth = 0.45 + 0.55 * near;
    float sigma = mix(BLUR_FAR, BLUR_NEAR, near) * (1.0 + 0.7 * SOFTNESS);

    // y in OpenGL increases upward, so falling downward means head y decreases with time
    float rowFromTop = (iResolution.y / CELL.y) - floor(grid.y);
    float headPos = mod(iTime * speed + hash11(colId * 7.13) * streamPeriod, streamPeriod);
    // signed distance behind the head, wrapped to +-half a period so cells just ahead of it can fade in
    float rel = mod(headPos - rowFromTop + streamPeriod * 0.5, streamPeriod) - streamPeriod * 0.5;
    if (rel < -0.9 || rel > trailLen) return vec3(0.0);
    float behindHead = max(rel, 0.0);
    float lead = smoothstep(-0.9, 0.0, rel);

    vec2 cellId = floor(grid);
    vec2 cellLocal = fract(grid);

    float fade = pow(1.0 - behindHead / trailLen, 1.85);
    float isHead = (1.0 - smoothstep(0.0, 1.6, behindHead)) * lead;

    // slow mutation in the tail, fast flicker near the head, blended so nothing pops
    float glyph = mutatingGlyph(cellLocal, cellId, iTime * 1.5 + hash21(cellId) * 10.0, sigma);
    if (isHead > 0.001) glyph = mix(glyph, mutatingGlyph(cellLocal, cellId, iTime * 14.0, sigma), isHead);

    vec3 headLin = sRGBToLinear(HEAD_COLOR);
    vec3 tailLin = sRGBToLinear(TAIL_COLOR);
    vec3 glyphCol = mix(tailLin, headLin, isHead);

    // phosphor bloom: a small glow behind every lit cell, a bigger one around the head
    vec2 cd = (cellLocal - 0.5) * vec2(1.0, 1.3);
    float cd2 = dot(cd, cd);
    float bloom = BLOOM * (1.0 + 0.8 * SOFTNESS) * fade * lead * exp(-cd2 * 12.0 / (1.0 + SOFTNESS)) * (0.35 + 0.65 * hash21(cellId + 7.7));
    float headHalo = isHead * exp(-cd2 * 4.0 / (1.0 + 0.5 * SOFTNESS)) * 0.5;

    return (glyphCol * glyph * (1.0 - 0.2 * min(SOFTNESS, 1.0)) * fade * lead + tailLin * bloom + headLin * headHalo) * depth;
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
    vec3 c = base.rgb + matrixRain(fragCoord) * RAIN_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
