// Atlas Core speaking ring - live audio-reactive shader (Qt 6 RHI / GLSL 440).
//
// Compile once with Qt's shader baker:
//     qsb --glsl 100es,120,150 --hlsl 50 --msl 12 orb_ring.frag -o orb_ring.frag.qsb
// OrbRing.qml references the compiled orb_ring.frag.qsb. `amplitude` is the
// live, smoothed TTS level (0..1) and `time` advances every frame, so the ring
// pulses and ripples with the actual voice - it is never baked into a clip.

#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float amplitude;   // smoothed TTS amplitude, 0..1
    float time;        // seconds, advancing
    vec4 ringColor;    // premultiplied rose-gold accent
};

const float PI = 3.14159265359;

void main() {
    vec2 uv = qt_TexCoord0 * 2.0 - 1.0;   // -1..1, centered
    float dist = length(uv);
    float angle = atan(uv.y, uv.x);

    // Ring radius breathes with amplitude; ripples travel around it.
    float ripple = 0.5 + 0.5 * sin(angle * 12.0 + time * 3.0);
    float radius = 0.72 + 0.14 * amplitude * ripple + 0.02 * sin(time * 6.0);
    float thickness = 0.03 + 0.05 * amplitude;

    // Soft band around `radius`.
    float band = smoothstep(thickness, 0.0, abs(dist - radius));
    float intensity = band * (0.35 + 0.65 * amplitude);

    fragColor = ringColor * intensity * qt_Opacity;
}
