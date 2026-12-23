// CRT-lite: scanlines, phosphor stripes, a faint color fringe and a vignette.
// A post effect: chain it after any scene (the editor's Post effects switch does that). Flat on purpose (no screen curvature), so text and mouse selection stay where they look.

const float SCANLINE = 0.22;  // how dark the gaps between lines get (0 = off)
const float PITCH = 3.0;      // pixels per scanline
const float MASK = 0.04;      // red/green/blue stripe strength (0 = off)
const float FRINGE = 0.6;     // pixels of red/blue color shift (0 = off)
const float VIGNETTE = 0.28;  // darkening towards the corners (0 = off)
const float FLICKER = 0.0;    // try 0.01 for a faint flicker; it needs custom-shader-animation = true
const float BRIGHTNESS = 1.07;  // makes up for the light the scanlines and vignette take away

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec2 shift = vec2(FRINGE, 0.0) / iResolution.xy;

    vec4 center = texture(iChannel0, uv);
    vec3 c = vec3(texture(iChannel0, uv + shift).r, center.g, texture(iChannel0, uv - shift).b);

    float scan = 1.0 - SCANLINE * (0.5 + 0.5 * cos(6.2831853 * fragCoord.y / PITCH));
    float stripe = mod(floor(fragCoord.x), 3.0);
    vec3 mask = vec3(1.0) - MASK * vec3(stripe != 0.0, stripe != 1.0, stripe != 2.0);
    vec2 d = uv - 0.5;
    float vignette = 1.0 - VIGNETTE * 2.0 * dot(d, d);
    float flicker = 1.0 + FLICKER * sin(iTime * 95.0);

    fragColor = vec4(c * scan * mask * vignette * flicker * BRIGHTNESS, center.a);
}
