// Trail + Circuit (animated): a dim printed-circuit board behind the terminal text (only on the plain
// background): faint emerald Manhattan traces with 45-degree links and solder pads, plus slow glowing data
// pulses (cyan or amber, with a fading tail) travelling along them, plus cursor-trail.
// Traces are derived per grid cell from a hash of the shared lattice nodes, so neighbouring cells always connect.
// Soft look (SOFTNESS): traces, pads and pulses are blurred like out-of-focus scenery behind glass.
// Needs custom-shader-animation = true.

// ---- circuit board
const float SCENE_OPACITY = 1.0;  // overall brightness on background (0 = off)
const float PULSE_SPEED = 1.0;    // data pulse speed multiplier (0 = frozen)
const float CELL_SIZE = 56.0;     // grid cell size in px
const float SOFTNESS = 1.0;      // 0 = crisp, higher = softer, more out of focus
const float TRACE_WIDTH = 1.7;    // trace width in px
const float PAD_SIZE = 3.4;       // solder pad / via radius in px (0 = no pads)
const float TRACE_DENSITY = 0.55; // chance that a grid edge carries a trace (0 = empty board)
const float PULSE_DENSITY = 0.40; // share of traces that carry pulses (0 = no pulses)
const vec3 TRACE_COLOR = vec3(0.10, 0.55, 0.38);  // faint trace and pad color (sRGB)
const vec3 PULSE_COLOR = vec3(0.30, 0.85, 1.00);  // main data pulse color (sRGB)
const vec3 PULSE_COLOR2 = vec3(1.00, 0.70, 0.25); // occasional second pulse color (sRGB)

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

// Pulse head position along an edge in edge lengths: <0 or >1 means off the edge (gap between packets).
float headPos(vec2 id, float salt) {
    vec3 g = hash3(id + salt + 57.3);
    return fract(iTime * (0.35 + 0.65 * g.y) * PULSE_SPEED * 0.12 + g.x) * 3.2 - 0.9;
}

// Pulse brightness behind the head (s = progress along the direction of travel), fading tail.
float pulseShape(float head, float s) {
    float behind = head - s;
    return smoothstep(-0.02, 0.05, behind) * exp(-behind * 6.5) * step(s, head + 0.02);
}

// One trace segment a->b of edge (id, salt). Returns rgb light for pixel p (linear).
vec3 edgeLight(vec2 p, vec2 a, vec2 b, vec2 id, float salt, float presence) {
    vec3 h = hash3(id + salt * 3.7);
    if (h.x > presence) return vec3(0.0);

    vec2 ab = b - a;
    float s = clamp(dot(p - a, ab) / dot(ab, ab), 0.0, 1.0);
    float d = length(p - a - ab * s);
    float hw = TRACE_WIDTH * 0.5;
    float line = (1.0 - smoothstep(hw - 0.5, hw + 0.75 + 2.5 * SOFTNESS, d)) * (1.0 - 0.3 * min(SOFTNESS, 1.0));
    vec3 col = sRGBToLinear(TRACE_COLOR) * 0.16 * line;

    vec3 g = hash3(id + salt + 13.1);
    if (g.z < PULSE_DENSITY) {
        float head = headPos(id, salt);
        float prog = g.x > 0.5 ? 1.0 - s : s;
        float pu = pulseShape(head, prog);
        float core = 1.0 - smoothstep(hw * 0.5, hw + 1.0 + 2.5 * SOFTNESS, d);
        float halo = exp(-d * 0.55 / (1.0 + 0.6 * SOFTNESS)) * 0.35;
        vec3 pc = sRGBToLinear(g.y < 0.65 ? PULSE_COLOR : PULSE_COLOR2);
        col += pc * pu * (core * 0.95 + halo * 0.6);
    }
    return col;
}

// Pad at lattice node n (position q in px); lights up briefly when a pulse leaves or arrives here.
vec3 padLight(vec2 p, vec2 n) {
    if (PAD_SIZE <= 0.0) return vec3(0.0);
    vec3 hp = hash3(n + 5.5);
    if (hp.x > 0.5) return vec3(0.0);

    float d = length(p - n * CELL_SIZE);
    float r = PAD_SIZE * (0.8 + 0.4 * hp.y);
    float disc = 1.0 - smoothstep(r - 0.7 - 1.0 * SOFTNESS, r + 0.7 + 2.0 * SOFTNESS, d);
    float hole = 1.0 - smoothstep(r * 0.38 - 0.7 - 1.0 * SOFTNESS, r * 0.38 + 0.7 + 2.0 * SOFTNESS, d);
    float ring = disc - hole * 0.8;
    vec3 col = sRGBToLinear(TRACE_COLOR) * 0.30 * ring;

    // own edges: right (salt 0) and up (salt 1); node is the source when g.x <= 0.5, the target otherwise
    float lit = 0.0;
    vec3 litCol = vec3(0.0);
    for (int e = 0; e < 2; e++) {
        float salt = float(e);
        if (hash3(n + salt * 3.7).x > TRACE_DENSITY) continue;
        vec3 g = hash3(n + salt + 13.1);
        if (g.z >= PULSE_DENSITY) continue;
        float head = headPos(n, salt);
        float v = g.x > 0.5
            ? smoothstep(0.9, 1.05, head) * (1.0 - smoothstep(1.1, 1.8, head))
            : smoothstep(-0.2, 0.0, head) * (1.0 - smoothstep(0.1, 0.7, head));
        if (v > lit) {
            lit = v;
            litCol = sRGBToLinear(g.y < 0.65 ? PULSE_COLOR : PULSE_COLOR2);
        }
    }
    col += litCol * lit * (ring * 0.9 + exp(-d * 0.22) * 0.22);
    return col;
}

vec3 circuit(vec2 fragCoord) {
    vec2 q = fragCoord / CELL_SIZE;
    vec2 b = floor(q);
    vec2 p = fragCoord;
    vec2 n00 = b * CELL_SIZE;
    vec2 n10 = n00 + vec2(CELL_SIZE, 0.0);
    vec2 n01 = n00 + vec2(0.0, CELL_SIZE);
    vec2 n11 = n00 + vec2(CELL_SIZE);

    // edge keys: right edge of node = salt 0, up edge of node = salt 1
    vec3 col = edgeLight(p, n00, n10, b, 0.0, TRACE_DENSITY)                      // bottom
             + edgeLight(p, n01, n11, b + vec2(0.0, 1.0), 0.0, TRACE_DENSITY)     // top
             + edgeLight(p, n00, n01, b, 1.0, TRACE_DENSITY)                      // left
             + edgeLight(p, n10, n11, b + vec2(1.0, 0.0), 1.0, TRACE_DENSITY);    // right

    // one optional 45-degree link per cell, direction picked by hash
    float flip = hash3(b + 29.0).y > 0.5 ? 1.0 : 0.0;
    vec2 da = mix(n00, n01, flip);
    vec2 db = mix(n11, n10, flip);
    col += edgeLight(p, da, db, b, 2.0, 0.16);

    col += padLight(p, b) + padLight(p, b + vec2(1.0, 0.0))
         + padLight(p, b + vec2(0.0, 1.0)) + padLight(p, b + vec2(1.0, 1.0));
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

    vec3 c = base.rgb + circuit(fragCoord) * SCENE_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
