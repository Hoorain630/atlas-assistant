# Atlas Core orb assets

The orb widget (`assistant.ui.orb`) plays one looping clip per voice state and
crossfades between them, driven by the real Phase-11 voice pipeline.

## Video clips (drop in here)

Provide four short, **seamlessly looping** clips — the loop point must not
jump-cut, since each plays on infinite repeat:

```
assets/orb/idle.mp4
assets/orb/listening.mp4
assets/orb/thinking.mp4      # shown for the pipeline's 'processing' state
assets/orb/speaking.mp4
```

Until these exist the orb renders a **procedural radial-gradient glow** per
state (animated, seamless, fully demoable) — no blank space, no crash. Drop the
files in and they're picked up on next launch; missing states individually fall
back to the glow.

## Speaking ring (live, not baked into the clip)

The speaking state overlays a **voice-visualizer ring that reacts to live TTS
amplitude**, so it must not be part of `speaking.mp4`. Two implementations:

- **Default (works today):** a painter ring in `orb_widget.py`, fed via
  `OrbWidget.set_amplitude(level)`.
- **GLSL shader (`OrbRing.qml` + `orb_ring.frag`):** the QML/ShaderEffect path.
  Compile the shader once with Qt's baker, then `OrbRing.qml` uses it (and falls
  back to a live QML Canvas ring if the compiled shader is absent):

  ```
  qsb --glsl 100es,120,150 --hlsl 50 --msl 12 orb_ring.frag -o orb_ring.frag.qsb
  ```

Amplitude is a smoothed 0..1 level (`assistant.ui.orb.audio`): fast attack, slow
release, decaying to zero when speech stops.
