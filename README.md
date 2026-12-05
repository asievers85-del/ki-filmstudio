# KI-Filmstudio

**A one-click local AI video studio for Windows.** One web app on `127.0.0.1` that wraps ComfyUI, Wan 2.2, Chatterbox,
LatentSync, MMAudio, PuLID, RIFE, Real-ESRGAN and faster-whisper behind large start tiles, so you never open ComfyUI yourself.
It also has a local agent API, so an AI agent (I use my Hermes agent) can say
"make a video about X" and get a finished MP4 back.

Everything runs on your own GPU. Nothing is uploaded and the server listens on loopback only.

> Status: a personal tool that works well on my machine (Windows 11, RTX 5060 Ti 16 GB, 32 GB RAM), not a polished installer.
> The UI text is German. Issues and PRs are welcome.

![Start screen](docs/screenshots/start.svg)

## Features

- **Start tiles** in three groups:
  - *Create:* TikTok 60 s, puppet dialog, short film, explainer, image studio, motion transfer, batch, photo to video, text to video, talking photo.
  - *Edit your own files:* restyle a video (Wan 2.2 Fun Control), enhance (1080p + RIFE up to 60 fps), extend, lip-sync, subtitles, finishing (export format, music with ducking, sound effects, intro/outro, logo), 2x upscale, restyle a photo (IPAdapter, optional exact face via PuLID).
  - *Sound & voice:* voice recording (MP3), voice cloning, sound effects for video, music, sound from text (MMAudio), transcript (`.txt` + `.srt`).
- **3-step wizard** for every mode: 1 idea & text, 2 style & characters, 3 create.
- **Expert mode** toggle for the extra options.
- **Projects** that keep scripts, settings and results together.
- **Batch queue**: many videos overnight, with cancel, ETA and a "waiting for: ..." display.
- **Character library**: figures keep their look across scenes (IPAdapter, or PuLID for real faces).
- **Script assistant** (optional): writes scripts through a local OpenAI-compatible gateway (OmniRoute, free-tier models).
- **Export presets**: TikTok / Reels / Shorts 1080x1920, YouTube 16:9, original, plus a CapCut draft export.
- The app starts ComfyUI and the voice back-ends on demand and stops them after 15 minutes idle.

| 3-step wizard | A tool tile |
|---|---|
| ![Wizard](docs/screenshots/wizard.svg) | ![Photo to video](docs/screenshots/tool-photo-to-video.svg) |

## Agent API (for Hermes or any agent)

The server accepts jobs from local agents. There is no auth because it only listens on `127.0.0.1:7870`.

```text
POST /api/v1/make     {"mode":"tiktok60","idee":"Why socks vanish in the washer","preset":"tiktok","music":"zufall"}
                      -> {"id": "...", "eta_sekunden": 700, "status_url": ".../api/v1/status/<id>"}
GET  /api/v1/status/<id>   -> status: wartet | läuft | fertig | Fehler, step, output
GET  /api/v1/jobs
```

Modes: `tiktok60`, `dialog`, `film`, `erklaervideo`, `bild`, plus every tool (`foto_video`, `text_video`, `foto_spricht`,
`video_stil`, `video_besser`, `video_laenger`, `lipsync`, `untertitel`, `fertig`, `bild_besser`, `bild_stil`, `sprache`,
`geraeusch`, `transkript`).

CLI (it starts the server if needed):

```bat
python app\filmstudio.py make --mode tiktok60 --idee "Why cats hate Mondays" --wait
python app\filmstudio.py tool foto_video --bild C:\path\photo.jpg --kamera zoom_rein --wait
python app\filmstudio.py status <id>    python app\filmstudio.py list    python app\filmstudio.py -h
```

A ready-made Hermes skill is in [`hermes-skill/SKILL.md`](hermes-skill/SKILL.md). Copy it into your Hermes skills folder.

## Requirements

- Windows 10/11, NVIDIA GPU with **16 GB VRAM** (developed and tested on an **RTX 5060 Ti 16 GB**, 32 GB RAM)
- [ComfyUI portable](https://github.com/comfyanonymous/ComfyUI) with the Wan 2.2 models and the custom nodes you want to use
- ffmpeg, plus enough disk space for the models (hundreds of GB if you install all of them)
- Optional: VoiceStudio/OmniVoice voices, a local OpenAI-compatible gateway such as OmniRoute for the script assistant

## Setup outline

The paths are currently fixed to this layout (see `app/studio_core.py`); moving it to a config file is on the to-do list.

```text
C:\AI\ComfyUI_windows_portable\          ComfyUI + Wan 2.2 models + custom nodes
C:\AI\tools\ffmpeg.exe
C:\AI\filmstudio\app\                    <- the contents of this repo's app/ folder
C:\AI\filmstudio\venvs\{chatterbox,latentsync,mmaudio,pulid}   one venv per engine
C:\AI\filmstudio\tools\{LatentSync,MMAudio,PuLID}              cloned upstream repos
```

1. Install ComfyUI portable and the Wan 2.2 models you want (I2V 14B, FLF, Fun Control, TI2V 5B, InfiniteTalk).
2. Create one venv per extra engine under `C:\AI\filmstudio\venvs`, install the engine, and create an empty `.ok` file in the venv when it works (`app/engines.py` checks for it).
3. Copy `app/` to `C:\AI\filmstudio\app` and start it with the ComfyUI Python: `python app\launch.py` (opens `http://127.0.0.1:7870`).
4. Optional script assistant: put a gateway key into the environment variable `OMNIROUTE_API_KEY`, or into `C:\AI\filmstudio\secrets\omniroute.key` (the app also looks for `OMNIROUTE_API_KEY` in `%LOCALAPPDATA%\hermes\.env`). The key is never printed or stored in this repo.
5. Output goes to `%USERPROFILE%\Videos\Filmstudio` (override with `FILMSTUDIO_OUT`). The German manual is in [`docs/LIESMICH_de.txt`](docs/LIESMICH_de.txt).

## Third-party licenses

My own code is MIT (see [LICENSE](LICENSE)). The models and tools it drives are **not** included and have their own licenses.
In short: Chatterbox is MIT and fine for commercial use, **OmniVoice/VoiceStudio is CC-BY-NC (non-commercial only)**,
PuLID depends on non-commercial InsightFace models, and ComfyUI and IPAdapter Plus are GPL-3.0.
Details are in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## About

Built by André Sievers (Duisburg, Germany) as a local-first toolchain that an AI agent can drive.

- TikTok: [@cpt.brick](https://www.tiktok.com/@cpt.brick) (satisfying physics clips) and [@horst.und.uwe](https://www.tiktok.com/@horst.und.uwe) (puppet channel)
- X: [@AndreS70566279](https://x.com/AndreS70566279)
