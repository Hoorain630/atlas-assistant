"""Atlas Core orb: state-driven looping video with a glow fallback + live ring.

The playback logic (state mapping, crossfade timing, audio-amplitude
smoothing) is pure Python and unit-tested; the Qt view (``orb_widget``)
reflects it - painting crossfaded video frames when
``assets/orb/{state}.mp4`` exist, and a procedural radial-gradient glow when
they don't. The speaking ring reacts live to real TTS amplitude.
"""

from __future__ import annotations

from assistant.ui.orb.state import ORB_STATES, CrossfadeController, map_voice_state

__all__ = ["ORB_STATES", "CrossfadeController", "map_voice_state"]
