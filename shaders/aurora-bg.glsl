// Aurora background: slow colored light that drifts behind the text, only where the background shows.
// Text and colored cells stay untouched. It animates, so keep custom-shader-animation = true;
// that makes Noctty redraw continuously (more GPU use). Lower unfocused-render-fps to save power.

const float INTENSITY = 0.16;  // brightness of the aurora (0 = off)
const float SPEED = 0.12;      // drift speed
const vec3 TEAL = vec3(0.10, 0.80, 0.70);
const vec3 PURPLE = vec3(0.55, 0.30, 0.90);
const vec3 BLUE = vec3(0.20, 0.45, 1.00);

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    vec2 uv = fragCoord / iResolution.xy;
    vec4 base = texture(iChannel0, uv);

    // 1 on the plain background, 0 on text and on cells that have their own color
    float onBackground = 1.0 - smoothstep(0.01, 0.06, distance(base.rgb, sRGBToLinear(iBackgroundColor.rgb)));

    float aspect = iResolution.x / iResolution.y;
    vec2 p = vec2(uv.x * aspect, uv.y);
    float t = iTime * SPEED;
    float w1 = sin(p.x * 3.0 + t * 2.0 + sin(p.y * 2.0 + t));
    float w2 = sin(p.x * 5.0 - t * 1.5 + p.y * 3.0);
    float w3 = sin(length(p - vec2(aspect * 0.5, 0.5)) * 4.0 - t * 2.0);

    vec3 light = sRGBToLinear(TEAL) * (0.5 + 0.5 * w1)
               + sRGBToLinear(PURPLE) * (0.5 + 0.5 * w2)
               + sRGBToLinear(BLUE) * (0.5 + 0.5 * w3);
    light *= (1.0 / 3.0) * mix(0.55, 1.0, uv.y);  // a little brighter towards the top

    fragColor = vec4(base.rgb + light * INTENSITY * onBackground, base.a);
}
