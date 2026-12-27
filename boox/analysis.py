"""Offline editing cues. The audio result is a set of onset times, not a score."""

from __future__ import annotations

import itertools
import math
import re
import statistics
import subprocess
from tempfile import TemporaryFile

from . import media


def _number(name, value, minimum=0.0, maximum=math.inf):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not minimum <= value <= maximum
    ):
        raise ValueError(f"{name} must be a finite number in [{minimum}, {maximum}]")
    return float(value)


def _input(path, stream):
    info = media.probe(media.local(path))
    if not info["has_" + stream] or info["image"]:
        raise ValueError(f"Expected a file with a {stream} stream")
    args = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        info["path"],
    ]
    return info, args


def _summarize(info, candidates, interval, **fields):
    """Prefer the stronger event when two cuts would be too close."""
    selected = []
    for t, score in candidates:
        if selected and t - selected[-1][0] < interval - 1e-9:
            if score > selected[-1][1]:
                selected[-1] = (t, score)
        else:
            selected.append((t, score))
    times = [round(float(t), 6) for t, _ in selected]
    gaps = [b - a for a, b in itertools.pairwise(times)]
    return {
        "path": info["path"],
        "duration": info["duration"],
        "times": times,
        "count": len(times),
        "min_interval": interval,
        "median_interval": round(statistics.median(gaps), 6) if gaps else None,
        **fields,
    }


def detect_scenes(path: str, threshold: float = 0.32, min_interval: float = 0.5) -> dict:
    """Find likely hard cuts in seconds. A larger threshold (0–1) is stricter."""
    threshold = _number("threshold", threshold, 0, 1)
    interval = _number("min_interval", min_interval)
    info, args = _input(path, "video")
    # Keep timestamps from the source, including for variable-frame-rate video.
    # RGB differences also catch cuts between colors with similar luma.
    filters = (
        "setpts=PTS-STARTPTS,scale='min(480,iw)':-1,format=rgb24,"
        f"select='gt(scene,{threshold:.12f})',"
        "metadata=mode=print:key=lavfi.scene_score:file=-"
    )
    result = media.run([*args, "-map", "0:V:0", "-vf", filters, "-f", "null", "-"], timeout=1800)
    pairs = re.findall(rb"pts_time:([+\-0-9.eE]+)\s+lavfi\.scene_score=([+\-0-9.eE]+)", result.stdout)
    events = [(float(t), float(score)) for t, score in pairs if float(t) > 0]
    return _summarize(
        info, events, interval, threshold=threshold, method="ffmpeg_scene", fps=info.get("fps")
    )


_RATE = 16000
_HOP = 160  # 10 ms


def _onset_curve(args, np):
    """Stream PCM in one-second blocks and retain only one novelty scalar per hop."""
    cmd = [*args, "-map", "0:a:0", "-ac", "1", "-ar", str(_RATE), "-f", "s16le", "pipe:1"]
    prev = np.zeros(_HOP, dtype=np.float32)
    window = np.hanning(2 * _HOP).astype(np.float32)
    prev_spectrum = np.zeros(_HOP + 1, dtype=np.float32)
    prev_energy = 0.0
    changes = []
    with (
        TemporaryFile() as errors,
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc,
    ):
        try:
            while data := proc.stdout.read(_RATE * 2):
                samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
                if len(samples) % _HOP:
                    samples = np.pad(samples, (0, -len(samples) % _HOP))
                joined = np.concatenate((prev, samples))
                frames = np.lib.stride_tricks.sliding_window_view(joined, _HOP * 2)[::_HOP]
                spectrum = np.log1p(np.abs(np.fft.rfft(frames * window, axis=1)))
                flux = np.maximum(0, np.diff(spectrum, axis=0, prepend=prev_spectrum[None])).mean(
                    axis=1
                )
                rms = np.sqrt(np.mean(samples.reshape(-1, _HOP) ** 2, axis=1))
                energy = np.log1p(rms * 100)
                attack = np.maximum(0, np.diff(energy, prepend=prev_energy))
                changes.append(flux + 0.4 * attack)
                prev, prev_spectrum, prev_energy = samples[-_HOP:], spectrum[-1], energy[-1]
            if proc.wait():
                errors.seek(max(0, errors.tell() - 1200))
                raise ValueError(errors.read().decode("utf-8", "replace") or "Audio decoding failed")
        finally:
            if proc.poll() is None:
                proc.kill()
    if not changes:
        raise ValueError("No audio samples were decoded")
    return np.concatenate(changes)


def detect_beats(path: str, min_interval: float = 0.28, sensitivity: float = 1.5) -> dict:
    """Return transient candidates, not guaranteed downbeats. Raise sensitivity for more hits."""
    interval = _number("min_interval", min_interval)
    sensitivity = _number("sensitivity", sensitivity, 0.1, 10)
    info, args = _input(path, "audio")
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("Audio analysis requires numpy") from exc
    novelty = _onset_curve(args, np)
    peaks = np.flatnonzero(
        (novelty > np.r_[0, novelty[:-1]])
        & (novelty >= np.r_[novelty[1:], 0])
        & (novelty > 0.06 / sensitivity)
    )
    events = []
    for index in peaks:
        local = novelty[max(0, index - 25) : index + 26]
        baseline = np.median(local)
        deviation = np.median(np.abs(local - baseline))
        if novelty[index] > baseline + max(0.06, 7 * deviation) / sensitivity:
            events.append((float(index) * _HOP / _RATE, float(novelty[index])))
    return _summarize(
        info,
        events,
        interval,
        sensitivity=sensitivity,
        method="spectral_flux_and_energy",
        resolution=_HOP / _RATE,
        note="检测的是声音起音候选点，可能包含语音或环境声，不保证对应强拍。",
    )
