// Atlas Core speaking ring (live, QML). Primary path is a GLSL ShaderEffect
// (orb_ring.frag.qsb); if the shader isn't compiled/available it falls back to
// a Canvas ring driven by the same `amplitude` property - so the ring is live
// and audio-reactive either way. Set `amplitude` (0..1) from Python each frame.

import QtQuick

Item {
    id: root
    property real amplitude: 0.0
    property color ringColor: "#EBC1C6"   // rose gold accent
    property real time: 0.0

    // Advance `time` for the ripple animation.
    NumberAnimation on time {
        from: 0; to: 1000; duration: 1000000; loops: Animation.Infinite; running: true
    }

    ShaderEffect {
        id: shader
        anchors.fill: parent
        visible: shader.status === ShaderEffect.Compiled
        property real amplitude: root.amplitude
        property real time: root.time
        property color ringColor: root.ringColor
        fragmentShader: "orb_ring.frag.qsb"
    }

    // Fallback when the shader isn't compiled: a Canvas ring, still live.
    Canvas {
        id: canvas
        anchors.fill: parent
        visible: shader.status !== ShaderEffect.Compiled
        onPaint: {
            const ctx = getContext("2d");
            ctx.reset();
            const cx = width / 2, cy = height / 2;
            const base = Math.min(width, height) * 0.36;
            const segments = 48;
            ctx.strokeStyle = root.ringColor;
            ctx.lineCap = "round";
            ctx.lineWidth = Math.max(2, base * 0.06);
            for (let i = 0; i < segments; i++) {
                const a = (2 * Math.PI * i) / segments;
                const ripple = 0.5 + 0.5 * Math.sin(a * 6 + root.time * 3);
                const ext = base * (0.08 + 0.5 * root.amplitude * ripple);
                const ix = cx + Math.cos(a) * base, iy = cy + Math.sin(a) * base;
                const ox = cx + Math.cos(a) * (base + ext), oy = cy + Math.sin(a) * (base + ext);
                ctx.globalAlpha = 0.35 + 0.55 * root.amplitude * ripple;
                ctx.beginPath();
                ctx.moveTo(ix, iy);
                ctx.lineTo(ox, oy);
                ctx.stroke();
            }
        }
    }

    // Repaint the Canvas fallback whenever the audio level changes.
    onAmplitudeChanged: if (canvas.visible) canvas.requestPaint()
    onTimeChanged: if (canvas.visible) canvas.requestPaint()
}
