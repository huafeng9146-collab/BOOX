"""File-only media probes, time conversions, SRT and silence detection."""

from __future__ import annotations

import functools
import json
import math
import re
import subprocess
from fractions import Fraction
from pathlib import Path

MEDIA_EXT = {
    ".mp4",
    ".m4v",
    ".mov",
    ".mkv",
    ".avi",
    ".ts",
    ".mts",
    ".m2ts",
    ".webm",
    ".wmv",
    ".flv",
    ".mpg",
    ".mpeg",
    ".wav",
    ".m4a",
    ".flac",
    ".aac",
    ".mp3",
    ".ogg",
    ".opus",
    ".wma",
    ".aiff",
    ".png",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".webp",
    ".tif",
    ".tiff",
}
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}


def local(path, allowed=MEDIA_EXT):
    if (
        not isinstance(path, str)
        or not path.strip()
        or path.startswith(("\\\\", "//"))
        or "://" in path
    ):
        raise ValueError("Only local files are accepted. Supply an absolute local path.")
    p = Path(path).expanduser()
    if not p.is_absolute():
        raise ValueError(f"Expected an absolute path: {p}")
    p = p.resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in allowed or str(p).startswith(("\\\\", "//")):
        raise ValueError(f"Not a supported local file: {p.name}")
    return p


def sec(v):
    """Parse seconds, 150ms, 1.2s or 00:01:02.500; reject ambiguous or non-finite values."""
    if isinstance(v, bool):
        raise TypeError("Time must be a number")
    if isinstance(v, str):
        v = v.strip().replace(",", ".")
        if ":" in v:
            parts = v.split(":")
            if len(parts) not in (2, 3) or any(not (0 <= float(a) < 60) for a in parts[1:]):
                raise ValueError(f"Invalid timecode: {v}")
            v = sum(float(a) * 60**i for i, a in enumerate(reversed(parts)))
        elif v.endswith("ms"):
            v = float(v[:-2]) / 1000
        elif v.endswith("s"):
            v = v[:-1]
    x = float(v)
    if not math.isfinite(x) or not 0 <= x <= 604800:
        raise ValueError(f"Invalid time: {v}")
    return round(x, 6)


def run(argv, timeout=45):
    p = subprocess.run(
        argv,
        check=False,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if p.returncode:
        raise ValueError(p.stderr.decode("utf8", "replace")[-1200:] or f"{argv[0]} failed")
    return p


def probe(path):
    p = local(str(path))
    st = p.stat()
    return dict(_probe(str(p), st.st_size, st.st_mtime_ns))


@functools.lru_cache(maxsize=512)
def _probe(path, size, mtime):
    raw = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            path,
        ]
    )
    meta = json.loads(raw.stdout)
    video = next(
        (
            s
            for s in meta["streams"]
            if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        {},
    )
    audio = next((s for s in meta["streams"] if s["codec_type"] == "audio"), {})
    image = Path(path).suffix.lower() in IMAGES
    if not (video or audio):
        raise ValueError(f"No audio or video stream: {path}")

    def duration(obj):
        d = obj.get("duration")
        return round(float(d), 6) if d and d != "N/A" else None

    duration_s = (
        None if image else (duration(meta.get("format", {})) or duration(video) or duration(audio))
    )
    try:
        fps = round(float(Fraction(video.get("avg_frame_rate", "0/1"))), 6)
    except (ZeroDivisionError, ValueError):
        fps = None
    return {
        "path": path,
        "size": size,
        "duration": duration_s,
        "video_duration": duration(video),
        "audio_duration": duration(audio),
        "image": image,
        "has_video": bool(video),
        "has_audio": bool(audio),
        "width": video.get("width"),
        "height": video.get("height"),
        "fps": None if image else fps,
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "channels": audio.get("channels"),
        "sample_rate": audio.get("sample_rate"),
    }


def silence(path, threshold_db=-38.0, min_silence=0.45, padding=0.08):
    """Compute non-silent cuts in original source time. No speech recognition."""
    info = probe(path)
    if not info["has_audio"] or not info["duration"]:
        raise ValueError("Expected a file with an audio stream of known length")
    if not -100 <= threshold_db <= -1 or not 0.02 <= min_silence <= 120 or not 0 <= padding <= 2:
        raise ValueError("Check silence threshold, minimum length or padding")
    r = run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            info["path"],
            "-map",
            "0:a:0",
            "-af",
            f"silencedetect=noise={threshold_db}dB:d={min_silence}",
            "-f",
            "null",
            "-",
        ],
        600,
    )
    d = info["duration"]
    spans = []
    start = None
    for event, value in re.findall(
        r"silence_(start|end):\s*([\-+.0-9eE]+)", r.stderr.decode("utf8", "replace")
    ):
        t = min(d, max(0, float(value)))
        if event == "start":
            start = t
        elif start is not None:
            spans.append((start, t))
            start = None
    if start is not None:
        spans.append((start, d))
    keep = []
    cursor = 0
    for a, b in spans:
        a = 0 if a < 0.001 else min(d, a + padding)
        b = d if b >= d - 0.001 else max(0, b - padding)
        if b <= a:
            continue
        if a > cursor:
            keep.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < d:
        keep.append((cursor, d))
    return {
        "path": info["path"],
        "duration": d,
        "silences": spans,
        "kept": [
            {"source_start": round(a, 6), "duration": round(b - a, 6)}
            for a, b in keep
            if b - a >= 0.001
        ],
    }


def read_srt(path, offset=0):
    p = local(path, {".srt"})
    if p.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("SRT exceeds 16 MB")
    raw = p.read_bytes()
    try:
        txt = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    except UnicodeError:
        txt = raw.decode("gb18030")
    out = []
    for i, block in enumerate(
        re.split(r"\n[ \t]*\n", txt.replace("\r\n", "\n").replace("\r", "\n").strip()), 1
    ):
        if not block.strip():
            continue
        lines = block.strip().splitlines()
        if lines[0].strip().isdigit():
            lines.pop(0)
        if len(lines) < 2 or "-->" not in lines[0]:
            raise ValueError(f"Bad SRT block {i}")
        a, b = lines[0].split("-->", 1)
        start, end = sec(a), sec(b.split()[0])
        if end <= start:
            raise ValueError(f"Bad SRT times at block {i}")
        out.append(
            {
                "text": "\n".join(lines[1:]).strip(),
                "start": sec(start + offset),
                "duration": sec(end - start),
            }
        )
    if not out:
        raise ValueError("Empty SRT")
    return out


def srt_text(clips):
    def stamp(x):
        s, ms = divmod(round(x * 1000), 1000)
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    return (
        "\n\n".join(
            f"{i}\n{stamp(c['start'])} --> {stamp(c['start'] + c['duration'])}\n{c['text']}"
            for i, c in enumerate(sorted(clips, key=lambda c: c["start"]), 1)
        )
        + "\n"
    )
