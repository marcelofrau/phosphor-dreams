// Cursor sparks: a few embers fly off behind the cursor whenever it moves.
// Needs the real cursor to be visible (Claude Code: CLAUDE_CODE_ACCESSIBILITY=1).

const int COUNT = 24;         // sparks per move
const float LIFE = 0.55;      // seconds a spark lives
const float REACH = 64.0;     // how far the sparks fly, in pixels
const float SIZE = 3.4;       // spark radius in pixels
const float GRAVITY = 90.0;   // pixels per second squared the sparks fall
const float INTENSITY = 1.6;

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

float hash(float n) {
    return fract(sin(n * 127.1 + 311.7) * 43758.5453);
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    fragColor = texture(iChannel0, fragCoord / iResolution.xy);

    if (iCursorVisible == 0 || iFocus == 0) return;

    float elapsed = iTime - iTimeCursorChange;
    if (elapsed >= LIFE) return;

    vec4 cur = iCurrentCursor;
    vec4 prev = iPreviousCursor;
    if (dot(prev.zw, prev.zw) == 0.0) prev = cur;
    vec2 center = vec2(cur.x + cur.z * 0.5, cur.y - cur.w * 0.5);
    vec2 before = vec2(prev.x + prev.z * 0.5, prev.y - prev.w * 0.5);
    vec2 move = center - before;
    if (length(move) < 0.5) return;  // color change only: no sparks

    float behind = atan(-move.y, -move.x);  // sparks fly the way the cursor came from
    float seed = mod(floor(iTimeCursorChange * 97.0), 1024.0);  // wrapped so the hash keeps its precision late in a session
    float t = elapsed / LIFE;
    float life = 1.0 - t;

    vec3 acc = vec3(0.0);
    for (int i = 0; i < COUNT; i++) {
        float n = float(i) + seed * 0.37;
        float angle = behind + (hash(n) - 0.5) * 2.4;
        float reach = REACH * (0.35 + 0.65 * hash(n + 17.0));
        float travel = reach * (1.0 - exp(-5.0 * t)) / (1.0 - exp(-5.0));
        vec2 pos = center + vec2(cos(angle), sin(angle)) * travel - vec2(0.0, GRAVITY * elapsed * elapsed);
        float radius = SIZE * (0.5 + hash(n + 5.0)) * (0.35 + 0.65 * life);
        float d = length(fragCoord - pos);
        float spark = (1.0 - smoothstep(radius * 0.25, radius, d)) + 0.45 * exp(-d / (radius * 1.8));  // bright core plus a soft halo
        vec3 hot = mix(vec3(1.0, 0.35, 0.12), vec3(1.0, 0.88, 0.5), life);
        acc += sRGBToLinear(hot) * spark * life * life;
    }
    fragColor.rgb += acc * INTENSITY;
}
