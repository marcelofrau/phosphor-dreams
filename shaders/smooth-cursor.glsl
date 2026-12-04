// Smooth caret glide for Noctty/Ghostty custom shaders.
// References:
// https://gist.github.com/thdxg/e43956748b9f685492011c2e8754080d
// https://github.com/chrisintheshell/ghostty-shaders/blob/main/smooth_cursor_movement.glsl
// The native cursor stays enabled as a fallback when shaders are unavailable.

const float DURATION = 0.16;
const float EDGE_SOFT = 1.25;
const float HIDE_MATCH = 0.08;

vec3 sRGBToLinear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

float easeOutCubic(float t) {
    return 1.0 - pow(1.0 - t, 3.0);
}

float sdfRect(vec2 p, vec2 center, vec2 halfSize) {
    vec2 d = abs(p - center) - halfSize;
    return length(max(d, vec2(0.0))) + min(max(d.x, d.y), 0.0);
}

vec2 rectCenter(vec4 cursor) {
    return vec2(cursor.x + cursor.z * 0.5, cursor.y - cursor.w * 0.5);
}

void mainImage(out vec4 fragColor, in vec2 fragCoord) {
    fragColor = texture(iChannel0, fragCoord / iResolution.xy);

    if (iCursorVisible == 0 || iFocus == 0) return;
    if (iCurrentCursorStyle == CURSORSTYLE_BLOCK_HOLLOW || iCurrentCursorStyle == CURSORSTYLE_LOCK) return;

    vec4 current = iCurrentCursor;
    vec4 previous = iPreviousCursor;
    if (dot(previous.zw, previous.zw) == 0.0) previous = current;

    float elapsed = iTime - iTimeCursorChange;
    float progress = clamp(elapsed / DURATION, 0.0, 1.0);
    if (progress >= 1.0) return;

    vec2 currentCenter = rectCenter(current);
    vec2 previousCenter = rectCenter(previous);
    if (distance(currentCenter, previousCenter) < 0.5) return;

    float eased = easeOutCubic(progress);
    vec2 center = mix(previousCenter, currentCenter, eased);
    vec2 halfSize = mix(previous.zw, current.zw, eased) * 0.5;
    vec3 cursorColor = sRGBToLinear(mix(iPreviousCursorColor.rgb, iCurrentCursorColor.rgb, eased));

    float sdfCurrent = sdfRect(fragCoord, currentCenter, current.zw * 0.5);
    float sdfAnimated = sdfRect(fragCoord, center, halfSize);

    // Suppress the native destination cursor only while it is outside the glide.
    if (sdfCurrent <= 0.0 && sdfAnimated > 0.0) {
        float cursorMatch = 1.0 - smoothstep(0.0, HIDE_MATCH, distance(fragColor.rgb, cursorColor));
        vec4 background = vec4(sRGBToLinear(iBackgroundColor.rgb), fragColor.a);
        fragColor = mix(fragColor, background, cursorMatch);
    }

    float coverage = 1.0 - smoothstep(-0.5 * EDGE_SOFT, 0.5 * EDGE_SOFT, sdfAnimated);
    if (coverage > 0.001) {
        fragColor = mix(fragColor, vec4(cursorColor, 1.0), coverage);
    }
}
