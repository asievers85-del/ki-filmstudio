# Third-party components and licenses

The code in this repository (`app/`, `hermes-skill/`, docs) is MIT-licensed (see `LICENSE`).
**No third-party code or model weights are included here.** KI-Filmstudio only orchestrates tools that you install yourself,
and each of them has its own license. Please check the upstream project before you use output commercially.
The table is a good-faith summary, not legal advice, and can be out of date.

| Component | Used for | License (upstream, as I understand it) |
|---|---|---|
| ComfyUI | Node-graph backend for image/video models | GPL-3.0 |
| Wan 2.2 (I2V 14B, FLF, Fun Control, TI2V 5B), Wan 2.1 + InfiniteTalk | Image-to-video, talking photo | Apache-2.0 |
| Chatterbox TTS | Voices, voice cloning | MIT (commercial use OK) |
| LatentSync 1.6 | Fast lip-sync (real faces only) | Apache-2.0 |
| MMAudio | Sound effects from text | MIT |
| PuLID | Face-consistent image generation | Apache-2.0 code; it relies on InsightFace models, which are for non-commercial research use |
| IPAdapter Plus (ComfyUI node + models) | Character consistency | GPL-3.0 (node), Apache-2.0 (models) |
| RIFE 4.9 | Frame interpolation up to 60 fps | MIT |
| Real-ESRGAN | 2x upscaling | BSD-3-Clause |
| faster-whisper (Whisper turbo) | Transcripts and subtitles | MIT |
| SDXL checkpoints (e.g. arthemyComics XL) | Cartoon image style | Each checkpoint has its own license; check its model page |
| **OmniVoice / VoiceStudio** | Alternative voices | **CC-BY-NC: non-commercial use only.** The studio marks these voices in the UI; use Chatterbox voices for commercial work. |
| OmniRoute (local gateway) | Optional script writing via free-tier LLMs | See its project; you bring your own gateway and keys |

Wan, ComfyUI, ffmpeg and the others are separate downloads and are never redistributed by this repo.
