"""Onset/scene checks built from local noise impulses and flat color cuts."""

import json
import shutil
import subprocess
import wave

import numpy as np
import pytest

from boox.analysis import detect_beats, detect_scenes

requires_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg tools required"
)


def _noise(path, times):
    rng = np.random.default_rng(32)
    samples = np.zeros(3 * 16000, dtype="<i2")
    for t in times:
        i = round(t * 16000)
        samples[i : i + 400] = rng.integers(-15000, 15000, 400)
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        stream.writeframes(samples.tobytes())
    return str(path)


@requires_ffmpeg
def test_transient_cues_across_blocks(tmp_path):
    times = [0.123, 0.812, 1.0, 1.506, 2.924]
    path = _noise(tmp_path / "起音 测试.wav", times)
    info = detect_beats(path, min_interval=0.1)
    assert info["times"] == pytest.approx(times, abs=0.015)
    assert info["count"] == len(times)
    assert info["duration"] == 3 and info["resolution"] == 0.01
    assert info["median_interval"] == pytest.approx(0.6, abs=0.02)
    merged = detect_beats(path)
    assert merged["count"] == 4
    assert all(gap >= 0.28 for gap in np.diff(merged["times"]))
    json.dumps(info, allow_nan=False)


@requires_ffmpeg
def test_silence_has_no_beats(tmp_path):
    path = _noise(tmp_path / "silence.wav", [])
    info = detect_beats(path)
    assert info["times"] == [] and info["median_interval"] is None
    with pytest.raises(ValueError, match="video stream"):
        detect_scenes(path)


@requires_ffmpeg
def test_scene_cut_timestamps(tmp_path):
    path = str(tmp_path / "cuts.mp4")
    colors = (
        "color=red:s=128x72:r=25:d=1[r];color=blue:s=128x72:r=25:d=0.2[b];"
        "color=black:s=128x72:r=25:d=1[k];color=white:s=128x72:r=25:d=1[w];"
        "[r][b][k][w]concat=n=4:v=1"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            colors,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            path,
        ],
        check=True,
    )
    info = detect_scenes(path, min_interval=0)
    assert info["times"] == pytest.approx([1.0, 1.2, 2.2], abs=0.001)
    assert info["count"] == 3 and info["fps"] == 25
    assert detect_scenes(path)["count"] == 2
    assert detect_scenes(path, threshold=1)["count"] == 0
    with pytest.raises(ValueError, match="audio stream"):
        detect_beats(path)


@pytest.mark.parametrize("function", [detect_beats, detect_scenes])
def test_local_paths_only(function, tmp_path):
    for path in ("https://invalid.example/a.mp4", "relative.mov", r"\\host\share\media.mp4"):
        with pytest.raises(ValueError):
            function(path)
    with pytest.raises(FileNotFoundError):
        function(str(tmp_path / "missing.mp4"))
    with pytest.raises(ValueError, match="min_interval"):
        function("ignored", min_interval=-1)


@pytest.mark.parametrize(
    "function,field,value",
    [
        (detect_scenes, "threshold", -0.01),
        (detect_scenes, "threshold", 1.1),
        (detect_beats, "sensitivity", 0),
        (detect_beats, "sensitivity", 11),
        (detect_beats, "sensitivity", True),
        (detect_scenes, "min_interval", float("nan")),
        (detect_beats, "min_interval", float("inf")),
    ],
)
def test_argument_ranges(function, field, value):
    with pytest.raises(ValueError, match=field):
        function("ignored", **{field: value})
