// Trail + Sakura (animated): soft pink cherry-blossom petals tumbling and drifting diagonally in a gentle
// breeze over a dark night with a faint warm glow, in three depth layers (far ones blurrier), behind the
// terminal text (only on the plain background), plus cursor-trail.
// Needs custom-shader-animation = true.

// ---- cherry blossoms
const float SCENE_OPACITY = 1.0; // overall scene brightness on background (0 = off)
const float SPEED = 1.0;         // breeze / fall speed multiplier
const float SOFTNESS = 0.5;      // 0 = crisp, higher = softer
const float GLOW = 0.06;         // faint warm glow brightness (0 = off)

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

// One depth layer of petals. blur: extra edge softness (far layers are blurrier).
vec3 petalLayer(vec2 fragCoord, float cell, vec2 vel, float radius, float blur, float seed) {
    vec2 field = fragCoord + vel * (iTime * SPEED);
    vec2 id = floor(field / cell);
    vec3 h = hash3(id + seed);
    if (h.x > 0.5) return vec3(0.0);

    float pad = radius * 2.6 / cell;
    vec2 center = (id + mix(vec2(pad), vec2(1.0 - pad), h.yz)) * cell;
    float t = iTime * SPEED;
    center += radius * 0.5 * vec2(sin(t * 0.7 + h.z * 9.0), sin(t * 0.9 + h.y * 9.0));

    float a = t * (0.5 + h.y) * (h.x < 0.25 ? 1.0 : -1.0) + h.z * 6.2831853;
    vec2 d = field - center;
    vec2 q = vec2(cos(a) * d.x + sin(a) * d.y, -sin(a) * d.x + cos(a) * d.y) / radius;
    float squash = 0.3 + 0.7 * abs(cos(t * (0.5 + 0.6 * h.y) + h.z * 9.0));
    q.y /= squash;
    q.x += 0.15 * q.y * q.y; // slight curl

    float b = 0.1 + SOFTNESS * 0.25 + blur;
    float e = length(vec2(q.x * 0.75, q.y * 1.35));
    float alpha = smoothstep(1.0 + b, 1.0 - b, e) / (1.0 + blur * 2.0);
    vec3 col = mix(sRGBToLinear(vec3(1.0, 0.72, 0.82)), sRGBToLinear(vec3(0.95, 0.45, 0.65)), clamp(q.x * 0.5 + 0.5, 0.0, 1.0));
    return col * alpha * (0.7 + 0.3 * squash);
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

    vec3 glow = sRGBToLinear(vec3(1.0, 0.62, 0.55)) * exp(-length((uv - vec2(0.85, 0.95)) * vec2(1.4, 1.0)) * 2.4)
              + sRGBToLinear(vec3(0.55, 0.25, 0.50)) * exp(-length(uv - vec2(0.1, 0.1)) * 2.0) * 0.5;

    vec3 petals = petalLayer(fragCoord, 190.0, vec2(-18.0, 14.0), 9.0, 0.7, 3.0) * 0.30
                + petalLayer(fragCoord, 130.0, vec2(-30.0, 24.0), 13.0, 0.4, 11.0) * 0.45
                + petalLayer(fragCoord, 230.0, vec2(-48.0, 38.0), 22.0, 0.2, 23.0) * 0.60;

    vec3 scene = glow * GLOW + petals * 0.38;
    scene += (hash3(fragCoord).x - 0.5) / 255.0;
    scene = max(scene, 0.0) * SCENE_OPACITY;

    vec3 c = base.rgb + scene * onBackground;
    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
