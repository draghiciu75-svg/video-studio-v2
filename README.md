# video-studio-v2

Unified local video generator for **Not Your Church** and **What Remains Sacred** (1080×1920, 30 fps, H.264/AAC).

## Requirements (macOS)
- **Python 3.10+**
- **FFmpeg & FFprobe** (e.g. `brew install ffmpeg`)
- **Swift** with **AppKit** (built into macOS Command Line Tools, used by `make_overlays.swift`)
- **edge-tts** (only needed when generating new voiceovers; existing MP3/SRT files are reused offline)

## Commands
```bash
# Single clip (bright frame 0 + JPG cover by default)
python3 make_video.py --clip 01
python3 make_video.py --clip scr1

# One brand only
python3 make_video.py --brand not-your-church
python3 make_video.py --brand what-remains-sacred

# All 10 clips
python3 make_video.py --all

# Optional flags
python3 make_video.py --clip scr1 --fade-in       # add 0.45s fade-in from black
python3 make_video.py --clip scr1 --force-audio   # regenerate MP3 + SRT via edge-tts
```

## Structure
- `clips.json` — single manifest for all 10 clips (every entry specifies an explicit `brand`; no silent default)
- `make_video.py` — unified CLI & FFmpeg renderer (relative paths only)
- `make_overlays.swift` — Retina caption & chrome renderer (fails if `brand` is empty)
- `scripts/<brand>/` — Markdown source scripts
- `assets/{backgrounds,audio,subtitles}/` — input media
- `output/<brand>/{video,covers}/` — rendered MP4s and exported JPG covers
- `project-overview.html` — local library with poster thumbnails and inline video players
