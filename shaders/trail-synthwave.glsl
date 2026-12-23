// Trail + Synthwave (animated): 80s Outrun neon perspective grid, segmented sunset disc, and twinkling
// stars behind the terminal text (only on the plain background), plus the cursor-trail effect.
// Anti-aliased: grid lines use analytic pixel footprints (no fwidth, safe across the horizon branch) with
// a soft glow and moire fade, sun/horizon edges are pixel-wide, sun stripes no longer pop at the 62% cut.
// Soft look (SOFTNESS): grid lines, sun edge/stripes and horizon line are blurred like out-of-focus scenery.
// Needs custom-shader-animation = true.

// ---- synthwave scene
const float SCENE_OPACITY = 0.12; // overall brightness on background (0 = off)
const float GRID_SPEED = 0.55;    // forward scroll speed of the wireframe floor
const float HORIZON = 0.34;       // vertical horizon position (0..1 from bottom)
const float SUN_X = 0.68;         // horizontal sun position (offset right to keep left text area calmer)
const float SUN_RADIUS = 0.19;    // sun radius in screen-height units
const float SOFTNESS = 1.0;       // 0 = crisp, higher = softer, more out of focus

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

vec2 hash2(vec2 p) {
    vec2 q = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
    return fract(sin(q) * 43758.5453);
}

// ------------------------------------------------------------------ synthwave
vec3 synthwaveScene(vec2 fragCoord, vec2 uv) {
    float aspect = iResolution.x / iResolution.y;
    vec2 p = vec2((uv.x - SUN_X) * aspect, uv.y - (HORIZON + 0.07));

    vec3 col = vec3(0.0);
    float px = 1.0 / iResolution.y;
    float blur = 1.0 + 4.0 * SOFTNESS; // blur width multiplier

    // Horizon atmospheric glow
    float hDist = abs(uv.y - HORIZON);
    vec3 horizonGlow = mix(sRGBToLinear(vec3(1.00, 0.16, 0.58)), sRGBToLinear(vec3(0.32, 0.12, 0.75)), clamp(hDist * 4.0, 0.0, 1.0));
    col += horizonGlow * exp(-hDist * 11.0) * 0.65;

    if (uv.y >= HORIZON) {
        // Twinkling stars in upper sky
        vec2 starGrid = floor(fragCoord / 46.0);
        vec2 h = hash2(starGrid);
        if (h.x > 0.72) {
            vec2 starPos = (starGrid + 0.2 + 0.6 * h) * 46.0;
            float d = length(fragCoord - starPos);
            float twinkle = 0.55 + 0.45 * sin(iTime * (1.5 + 2.5 * h.y) + h.x * 6.2831853);
            float skyFade = smoothstep(HORIZON + 0.04, HORIZON + 0.28, uv.y);
            float sd = (exp(-d * d / (1.2 + 5.0 * SOFTNESS)) + 0.25 * exp(-d / (3.0 + 3.0 * SOFTNESS))) / (1.0 + 0.6 * SOFTNESS);
            col += sRGBToLinear(vec3(0.75, 0.88, 1.0)) * sd * twinkle * skyFade * 0.9;
        }

        // Segmented Outrun sun clipped at the horizon
        float r = length(p);
        float sunMask = smoothstep(SUN_RADIUS + 1.5 * px * blur, SUN_RADIUS - 1.5 * px * blur, r);
        if (sunMask > 0.0) {
            float sy = clamp((p.y + SUN_RADIUS) / (2.0 * SUN_RADIUS), 0.0, 1.0);
            vec3 sunTop = sRGBToLinear(vec3(1.00, 0.86, 0.24));
            vec3 sunBot = sRGBToLinear(vec3(1.00, 0.10, 0.52));
            vec3 sunCol = mix(sunBot, sunTop, sy);

            // Classic horizontal Venetian-blind cutouts on the lower 62% of the disc
            float stripeMask = 1.0;
            if (sy < 0.62) {
                float phase = fract(sy * 9.0 + iTime * 0.18);
                float gap = mix(0.42, 0.06, sy / 0.62);
                float aa = 1.5 * blur / max(2.0 * SUN_RADIUS * iResolution.y / 9.0, 1.0); // ~1.5px in phase units
                stripeMask = smoothstep(gap - aa, gap + aa, phase) * (1.0 - smoothstep(1.0 - aa, 1.0, phase));
                stripeMask = mix(stripeMask, 1.0, smoothstep(0.54, 0.62, sy)); // fade out, no pop at the cut
            }
            col += sunCol * sunMask * stripeMask * (1.15 + 0.45 * SOFTNESS);
        }
        // Soft sun halo
        col += sRGBToLinear(vec3(1.00, 0.22, 0.55)) * exp(-max(r - SUN_RADIUS * 0.6, 0.0) * 9.0) * 0.28;
    } else {
        // 3D perspective wireframe grid below the horizon
        float dy = HORIZON - uv.y;
        float z = 0.18 / max(dy, 0.002);
        float x = (uv.x - 0.5) * aspect * z;
        vec2 gridUV = vec2(x * 1.35, z - iTime * GRID_SPEED * 2.4);

        // analytic pixel footprint of gridUV (fwidth is undefined inside this non-uniform branch)
        float fwY = 0.18 / (max(dy, 0.002) * max(dy, 0.002)) * px;
        float fwX = 1.35 * (z * px + abs(uv.x - 0.5) * aspect * fwY);
        vec2 fw = max(vec2(fwX, fwY), vec2(0.001));
        vec2 gridDist = abs(fract(gridUV - 0.5) - 0.5) / fw;
        vec2 lineXY = (1.0 - smoothstep(0.3, 1.4 + 2.0 * SOFTNESS, gridDist) + (0.22 + 0.12 * SOFTNESS) * (1.0 - smoothstep(0.0, 4.0 + 8.0 * SOFTNESS, gridDist)))
                    * (1.0 - smoothstep(0.25, 0.5, fw)); // fade lines denser than ~2px (moire)
        float line = min(max(lineXY.x, lineXY.y), 1.0);

        // Fade near horizon to prevent moire, and gently fade at bottom edge
        float fog = smoothstep(0.004, 0.075, dy) * (0.45 + 0.55 * smoothstep(0.0, 0.22, uv.y));
        vec3 gridColor = mix(sRGBToLinear(vec3(0.12, 0.88, 1.00)), sRGBToLinear(vec3(1.00, 0.18, 0.68)), smoothstep(0.0, 0.26, dy));
        col += gridColor * line * fog * (1.25 + 0.35 * SOFTNESS);

        // Subtle reflection of the sun on the glossy floor
        float sunRefl = exp(-abs(uv.x - SUN_X) * aspect * 4.5) * exp(-dy * 6.0);
        col += sRGBToLinear(vec3(1.00, 0.18, 0.56)) * sunRefl * 0.35;
    }

    // Crisp neon horizon laser line
    col += sRGBToLinear(vec3(0.55, 0.95, 1.00)) * smoothstep(2.0 * px * blur, 0.0, hDist) * 0.85 / (1.0 + 0.5 * SOFTNESS);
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
    vec3 c = base.rgb + synthwaveScene(fragCoord, uv) * SCENE_OPACITY * onBackground;

    fragColor = vec4(cursorTrail(c, fragCoord), base.a);
}
