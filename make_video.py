#!/usr/bin/env python3
import argparse
import json
import os
import re
import shutil
import subprocess
import textwrap
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FPS = 30
W, H = 1080, 1920
PRE_W, PRE_H = 1620, 2880  # 1.5x of 1080x1920 for smoother slow zoompan

REQUIRED_CLIP_KEYS = (
    "id",
    "brand",
    "brand_slug",
    "title",
    "footer",
    "script",
    "audio",
    "subtitles",
    "background",
    "output",
    "cover",
)


def find_bin(name: str, fallback: str | None = None) -> str:
    found = shutil.which(name)
    if found:
        return found
    if fallback and os.path.exists(fallback):
        return fallback
    raise RuntimeError(f"Required executable not found: {name}")


def parse_srt_time(ts: str) -> float:
    hh, mm, rest = ts.split(":")
    ss, ms = rest.replace(".", ",").split(",")
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + int(ms) / 1000.0


def read_srt(path: Path):
    raw = path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return []
    entries = []
    for block in re.split(r"\r?\n\s*\r?\n", raw):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) >= 3 and "-->" in lines[1]:
            s_str, e_str = [x.strip() for x in lines[1].split("-->")]
            entries.append((parse_srt_time(s_str), parse_srt_time(e_str), " ".join(lines[2:])))
    return entries


def read_script_text(path: Path) -> str:
    lines = []
    for idx, ln in enumerate(path.read_text(encoding="utf-8-sig").splitlines()):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        # Skip plain title headers like "Script 1 — What Do We Keep..."
        if idx == 0 and re.match(r"^Script\s+\d+\s*[—–\-:]", s, flags=re.IGNORECASE):
            continue
        s = re.sub(r"[*_`]+", "", s)
        lines.append(s)
    return " ".join(lines)


def get_duration(path: Path, ffprobe: str) -> float:
    out = subprocess.check_output(
        [
            ffprobe,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def chunk_into_phrases(entries, max_chars: int = 28):
    chunks = []
    for start, end, text in entries:
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        parts = re.split(r"(?<=[.?!;:])\s+", text) if len(text) > max_chars else [text]
        sub_phrases = []
        for p in parts:
            if len(p) <= max_chars:
                sub_phrases.append(p)
            else:
                wrapped = textwrap.wrap(p, width=max_chars, break_long_words=False)
                for i in range(0, len(wrapped), 2):
                    sub_phrases.append("\n".join(wrapped[i:i + 2]))
        total_chars = sum(max(1, len(x.replace("\n", " "))) for x in sub_phrases)
        cur = start
        dur = max(0.25, end - start)
        for i, ph in enumerate(sub_phrases):
            share = dur * (max(1, len(ph.replace("\n", " "))) / total_chars)
            nxt = end if i == len(sub_phrases) - 1 else cur + share
            chunks.append((cur, nxt, ph))
            cur = nxt
    return chunks


def ensure_audio(clip: dict, force: bool):
    audio = ROOT / clip["audio"]
    srt = ROOT / clip["subtitles"]
    audio_mode = str(clip.get("audio_source", "auto")).lower()

    has_audio = audio.exists() and audio.stat().st_size > 1000
    has_srt = srt.exists() and srt.stat().st_size > 20

    # Strict protection for human/manual recordings (never overwritten even with --force-audio)
    if audio_mode in ("human", "manual"):
        if not has_audio:
            raise FileNotFoundError(
                f"Clip '{clip['id']}' is marked audio_source='{audio_mode}', "
                f"but audio file is missing or empty: {audio}"
            )
        if not has_srt:
            raise FileNotFoundError(
                f"Clip '{clip['id']}' is marked audio_source='{audio_mode}', "
                f"but subtitle (.srt) file is missing or empty: {srt}"
            )
        print(f"  [audio] Using human/manual recording {audio.relative_to(ROOT)}")
        return audio, srt

    # Protect any existing audio file from accidental overwrite when SRT is missing
    if not force:
        if has_audio and has_srt:
            print(f"  [audio] Reusing existing {audio.relative_to(ROOT)}")
            return audio, srt
        if has_audio and not has_srt:
            raise RuntimeError(
                f"Found existing audio {audio.relative_to(ROOT)} without a matching SRT at "
                f"{srt.relative_to(ROOT)}. Refusing to overwrite audio with edge-tts. "
                f"Add the .srt file for your recording, or pass --force-audio only if this is a TTS prototype."
            )

    if not clip.get("voice") or not clip.get("rate"):
        raise ValueError(
            f"Clip '{clip['id']}' requires 'voice' and 'rate' in clips.json to generate edge-tts audio."
        )

    edge_tts = find_bin("edge-tts", str(Path.home() / ".local" / "bin" / "edge-tts"))
    text = read_script_text(ROOT / clip["script"])
    if not text:
        raise ValueError(f"Script text is empty after stripping headers: {clip['script']}")

    audio.parent.mkdir(parents=True, exist_ok=True)
    srt.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        edge_tts,
        "--voice", clip["voice"],
        f"--rate={clip['rate']}",
        "--text", text,
        "--write-media", str(audio),
        "--write-subtitles", str(srt),
    ]
    print("  [audio] Generating PROTOTYPE audio via edge-tts (not for final human-voice publication)...")
    for attempt in range(1, 5):
        print(f"  [audio] edge-tts attempt {attempt}/4...")
        res = subprocess.run(cmd)
        if (
            res.returncode == 0
            and audio.exists()
            and audio.stat().st_size > 1000
            and srt.exists()
            and srt.stat().st_size > 20
        ):
            return audio, srt
        time.sleep(4)
    raise RuntimeError(f"edge-tts failed for clip {clip['id']}")


def clean_overlay_dir(overlay_dir: Path):
    overlay_dir.mkdir(parents=True, exist_ok=True)
    for old_png in overlay_dir.glob("*.png"):
        old_png.unlink()


def render_clip(clip: dict, force_audio: bool, fade_in: bool):
    for key in REQUIRED_CLIP_KEYS:
        if not clip.get(key):
            raise ValueError(f"Missing required field '{key}' in clips.json entry: {clip}")

    bg = ROOT / clip["background"]
    if not bg.exists():
        raise FileNotFoundError(f"Missing background image for clip {clip['id']}: {bg}")
    script_path = ROOT / clip["script"]
    if not script_path.exists():
        raise FileNotFoundError(f"Missing script file for clip {clip['id']}: {script_path}")
    swift_script = ROOT / "make_overlays.swift"
    if not swift_script.exists():
        raise FileNotFoundError(f"Missing overlay helper script: {swift_script}")

    ffmpeg = find_bin("ffmpeg")
    ffprobe = find_bin("ffprobe")
    swift = find_bin("swift")

    cid = clip["id"]
    print(f"\n=== Clip {cid} [{clip['brand']}] — {clip['title']} ===")
    audio, srt = ensure_audio(clip, force=force_audio)

    out_mp4 = ROOT / clip["output"]
    cover_jpg = ROOT / clip["cover"]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cover_jpg.parent.mkdir(parents=True, exist_ok=True)

    overlay_dir = ROOT / ".build" / "overlays" / cid
    clean_overlay_dir(overlay_dir)

    audio_dur = get_duration(audio, ffprobe)
    total_dur = audio_dur + 1.0
    entries = read_srt(srt)
    phrases = []
    for idx, (s, e, txt) in enumerate(chunk_into_phrases(entries, max_chars=28)):
        phrases.append({
            "start": round(s + 0.20, 3),
            "end": round(e + 0.20, 3),
            "text": txt,
            "file": str(overlay_dir / f"cap_{idx:02d}.png"),
        })

    chrome_file = overlay_dir / "chrome.png"
    spec_path = overlay_dir / "specs.json"
    spec_path.write_text(
        json.dumps(
            [{
                "id": cid,
                "brand": clip["brand"],
                "title": clip["title"],
                "footer": clip["footer"],
                "chromeFile": str(chrome_file),
                "phrases": phrases,
            }],
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    subprocess.run([swift, str(swift_script), str(spec_path)], check=True)

    frames = int(round(total_dur * FPS))
    # No -loop 1 on [0:v]: zoompan generates all `frames` cleanly from the single still frame
    inputs = ["-i", str(bg), "-i", str(audio), "-i", str(chrome_file)]
    for ph in phrases:
        inputs += ["-i", ph["file"]]

    fg = [
        (
            f"[0:v]scale={PRE_W}:{PRE_H}:force_original_aspect_ratio=increase,"
            f"crop={PRE_W}:{PRE_H},"
            f"zoompan=z='min(zoom+0.00018,1.07)':d={frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},"
            f"drawbox=x=0:y=0:w={W}:h={H}:color=black@0.44:t=fill,"
            f"split=2[bg_base][bg_mask]"
        ),
        f"[bg_base]drawbox=x=90:y=1790:w=900:h=6:color=white@0.22:t=fill[bgv]",
        f"[bg_mask]crop=90:6:0:1790[lmask]",
        f"color=c=0xD8A24A:s=900x6:r={FPS}:d={total_dur:.3f}[bar]",
        f"[bgv][bar]overlay=x='90-900+900*min(t/{total_dur:.3f},1)':y=1790[vprog]",
        f"[vprog][lmask]overlay=x=0:y=1790[vprog2]",
        f"[vprog2][2:v]overlay=0:0[v0]",
    ]

    cur = "v0"
    for i, ph in enumerate(phrases):
        nxt = f"v{i + 1}"
        fg.append(
            f"[{cur}][{3 + i}:v]overlay=0:0:enable='between(t,{ph['start']:.3f},{ph['end']:.3f})'[{nxt}]"
        )
        cur = nxt

    fade_filter = "fade=t=in:st=0:d=0.45," if fade_in else ""
    fade_out_st = max(0.0, total_dur - 0.55)
    fg.append(f"[{cur}]{fade_filter}fade=t=out:st={fade_out_st:.3f}:d=0.55,format=yuv420p[vout]")

    # Clean 44.1 kHz stereo float audio chain (prevents QuickTime stutter from 24 kHz mono sources)
    af_out_st = max(0.0, total_dur - 0.45)
    fg.append(
        f"[1:a]aresample=44100:async=1,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"adelay=200:all=1,apad=pad_dur=1.0,afade=t=out:st={af_out_st:.3f}:d=0.45[aout]"
    )

    cmd = [
        ffmpeg, "-y", *inputs,
        "-filter_complex", ";".join(fg),
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{total_dur:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    print(f"  [render] {out_mp4.relative_to(ROOT)} ({total_dur:.1f}s, {len(phrases)} captions)")
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        print(res.stderr[-800:])
        raise RuntimeError(f"ffmpeg failed for clip {cid}")

    cover_t = min(max(1.0, float(clip.get("cover_time", 4.0))), max(1.0, total_dur - 1.0))
    subprocess.run(
        [ffmpeg, "-y", "-ss", f"{cover_t:.2f}", "-i", str(out_mp4), "-frames:v", "1", "-q:v", "2", str(cover_jpg)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"  [done] MP4: {out_mp4.relative_to(ROOT)} ({size_mb:.2f} MB) | Cover: {cover_jpg.relative_to(ROOT)}")


def main():
    parser = argparse.ArgumentParser(
        description="Unified local video generator for Not Your Church & What Remains Sacred"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--clip", help="Single clip ID from clips.json (e.g. 01, scr1)")
    group.add_argument("--brand", help="Brand slug (not-your-church | what-remains-sacred)")
    group.add_argument("--all", action="store_true", help="Render all clips in clips.json")
    parser.add_argument(
        "--force-audio",
        action="store_true",
        help="Regenerate edge-tts audio/SRT (ignored for clips with audio_source='human'/'manual')",
    )
    parser.add_argument(
        "--fade-in",
        action="store_true",
        help="Add a 0.45s fade-in from black (default: bright frame 0)",
    )
    args = parser.parse_args()

    clips = json.loads((ROOT / "clips.json").read_text(encoding="utf-8"))
    if args.clip:
        selected = [c for c in clips if c["id"] == args.clip]
    elif args.brand:
        selected = [c for c in clips if c["brand_slug"] == args.brand]
    else:
        selected = clips

    if not selected:
        raise SystemExit("No matching clips found in clips.json.")

    for c in selected:
        render_clip(c, force_audio=args.force_audio, fade_in=args.fade_in)


if __name__ == "__main__":
    main()
