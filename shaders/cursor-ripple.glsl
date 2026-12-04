// Cursor ripple: a soft ring spreads from the cursor every time it moves.
// Pairs well with a short DURATION. Needs the real cursor to be visible (Claude Code: CLAUDE_CODE_ACCESSIBILITY=1).

const float DURATION = 0.70;     // seconds the ripple lives
const float MAX_RADIUS = 80.0;   // pixels the ring travels
const float WIDTH = 5.0;         // ring thickness in pixels
const float INTENSITY = 0.60;    // brightness of the rings
const float CORE = 0.35;         // brightness of the glow right at the cursor

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    fragColor = texture(iChannel0, fragCoord / iResolution.xy);

    if (iCursorVisible == 0 || iFocus == 0) return;

    float elapsed = iTime - iTimeCursorChange;
    if (elapsed >= DURATION) return;

    vec4 cur = iCurrentCursor;
    vec2 center = vec2(cur.x + cur.z * 0.5, cur.y - cur.w * 0.5);
    float t = elapsed / DURATION;
    float eased = 1.0 - pow(1.0 - t, 3.0);
    float fade = (1.0 - t) * (1.0 - t);

    float dist = length(fragCoord - center);
    // squared by hand: pow() with a negative base is undefined in GLSL
    float rd = (dist - eased * MAX_RADIUS) / WIDTH;
    float id = (dist - eased * MAX_RADIUS * 0.55) / (WIDTH * 0.7);
    float ring = exp(-rd * rd);
    float inner = exp(-id * id);
    float core = exp(-dist / 14.0);

    vec3 color = sRGBToLinear(iCurrentCursorColor.rgb);
    fragColor.rgb += color * (ring + 0.5 * inner + CORE * core) * fade * INTENSITY;
}
