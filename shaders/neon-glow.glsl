// Neon glow: a soft bloom around bright text, tinted by the color of the text itself.
// A post effect: chain it after any scene. Works on the whole screen and does not need animation.
// Tune the constants below.

const float THRESHOLD = 0.10;  // linear luminance where a pixel starts to glow (lower = more glow)
const float GAIN = 1.2;        // glow brightness (0 = off)
const float SPREAD = 1.0;      // 1.0 = default radius, 2.0 = twice as wide

float luma(vec3 c) {
    return dot(c, vec3(0.2126, 0.7152, 0.0722));
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec2 px = SPREAD / iResolution.xy;
    vec4 base = texture(iChannel0, uv);

    // three rings of taps (2, 4.5 and 7 px), each rotated so the taps do not line up into echoes
    vec3 glow = vec3(0.0);
    float total = 0.0;
    for (int ring = 0; ring < 3; ring++) {
        float radius = 2.0 + 2.5 * float(ring);
        float weight = 1.0 - 0.3 * float(ring);
        for (int i = 0; i < 10; i++) {
            float angle = 6.2831853 * (float(i) + 0.37 * float(ring)) / 10.0;
            vec3 s = texture(iChannel0, uv + vec2(cos(angle), sin(angle)) * radius * px).rgb;
            glow += s * smoothstep(THRESHOLD, THRESHOLD + 0.35, luma(s)) * weight;
            total += weight;
        }
    }
    glow /= total;

    // the center pixel feeds the glow too, so single bright pixels bloom as well
    glow += base.rgb * smoothstep(THRESHOLD, THRESHOLD + 0.35, luma(base.rgb)) * 0.15;

    fragColor = vec4(base.rgb + glow * GAIN, base.a);
}
