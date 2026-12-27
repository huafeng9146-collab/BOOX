"""End-to-end checks against decoded MP4 pixels and samples, no external assets."""

import copy
import shutil
import subprocess
import wave

import numpy as np
import pytest
from PIL import Image

from boox.render import render_mp4

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg tools required"
)


def _ff(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", *args])


def _project(*tracks):
    return {
        "name": "本地渲染",
        "width": 160,
        "height": 90,
        "fps": 20,
        "tracks": [{"kind": kind, "clips": clips} for kind, clips in tracks],
    }


def _frames(path):
    buf = _ff("-i", path, "-map", "0:v:0", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1")
    return np.frombuffer(buf, np.uint8).reshape(-1, 90, 160, 3)


def _samples(path):
    data = _ff("-i", path, "-map", "0:a:0", "-ac", "1", "-ar", "48000", "-f", "f32le", "pipe:1")
    return np.frombuffer(data, "<f4")


def _rms(data, start, end):
    block = data[round(start * 48000) : round(end * 48000)]
    return np.sqrt(np.mean(block**2))


def test_render_timeline(tmp_path):
    video = tmp_path / "原始 clip's.mp4"
    sticker = tmp_path / "图层.png"
    output = tmp_path / "本地成片.mp4"
    source = (
        "color=c=red:size=160x90:rate=20:duration=1[r];"
        "color=c=blue:size=160x90:rate=20:duration=1[b];[r][b]concat=n=2:v=1"
    )
    _ff(
        "-f",
        "lavfi",
        "-i",
        source,
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        video,
    )
    Image.new("RGB", (40, 40), "#00ff00").save(sticker)
    original = video.read_bytes()
    p = _project(
        (
            "video",
            [
                {
                    "id": "base",
                    "path": str(video),
                    "source_start": 0.5,
                    "start": 0.2,
                    "duration": 0.75,
                    "speed": 2,
                }
            ],
        ),
        (
            "video",
            [
                {
                    "id": "pip",
                    "path": str(sticker),
                    "image": True,
                    "start": 0.4,
                    "duration": 0.45,
                    "transform": {"scale_x": 0.4, "scale_y": 0.4, "rotation": 45},
                    "keyframes": [
                        {"property": "position_x", "time": 0, "value": -0.5},
                        {"property": "position_x", "time": 0.4, "value": 0.5},
                    ],
                }
            ],
        ),
        (
            "text",
            [
                {
                    "id": "title",
                    "start": 1,
                    "duration": 0.3,
                    "text": "中文 BOOX",
                    "style": {
                        "font": "微软雅黑",
                        "bold": True,
                        "size": 18,
                        "color": "#ffff00",
                        "background_alpha": 0.5,
                        "background_color": "#0000ff",
                        "stroke_color": "#101020",
                        "stroke_width": 30,
                        "underline": True,
                    },
                    "transform": {"y": 0},
                }
            ],
        ),
    )
    before = copy.deepcopy(p)
    result = render_mp4(p, output)
    assert p == before and video.read_bytes() == original
    assert result["path"] == str(output) and result["has_audio"]
    assert result["frames"] == 26 and result["fps"] == 20
    frames = _frames(output)
    assert len(frames) == 26
    assert frames[:4].max() < 10 and frames[19].max() < 10  # gaps
    assert frames[4, 10, 10, 0] > 220
    assert frames[8, 10, 10, 0] > 220 and frames[9, 10, 10, 2] > 220
    for index, x in ((8, 40), (12, 80), (16, 120)):
        assert frames[index, 45, x, 1] > 200
        assert frames[index, 45, 6, 1] < 70
    assert frames[17, 45, 120, 1] < 70
    caption = frames[23, 27:63]
    assert ((caption[:, :, 0] > 160) & (caption[:, :, 1] > 160)).sum() > 30
    samples = _samples(output)
    assert _rms(samples, 0.01, 0.17) < 0.001
    assert _rms(samples, 0.25, 0.8) > 0.03
    assert _rms(samples, 1, 1.25) < 0.001


def test_audio_envelope_and_overlap(tmp_path):
    source = tmp_path / "tone.wav"
    output = tmp_path / "mix.mp4"
    tone = (5000 * np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)).astype("<i2")
    with wave.open(str(source), "wb") as wav:
        wav.setparams((1, 2, 48000, 48000, "NONE", "NONE"))
        wav.writeframes(tone.tobytes())
    clip = {
        "id": "a",
        "start": 0.1,
        "duration": 1,
        "path": str(source),
        "fade_in": 0.2,
        "fade_out": 0.2,
        "volume": 0.5,
    }
    clip2 = {
        "id": "b",
        "start": 0.5,
        "duration": 0.25,
        "path": str(source),
        "keyframes": [
            {"property": "volume", "time": 0, "value": 0},
            {"property": "volume", "time": 0.2, "value": 1},
        ],
        "effects": [{"kind": "audio_effect", "name": "混响"}],
    }
    result = render_mp4(_project(("audio", [clip]), ("audio", [clip2])), output)
    assert any("混响" in s for s in result["warnings"])
    samples = _samples(output)
    plateau = _rms(samples, 0.32, 0.45)
    assert plateau > 0.02
    assert _rms(samples, 0.11, 0.14) < plateau * 0.3
    assert _rms(samples, 1.06, 1.09) < plateau * 0.3
    assert _rms(samples, 0.68, 0.73) > plateau * 2.2
    assert _rms(samples, 0.51, 0.55) < plateau * 1.7


def test_mask_and_transition(tmp_path):
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    Image.new("RGB", (160, 90), "red").save(a)
    Image.new("RGB", (160, 90), "blue").save(b)
    project = _project(
        (
            "video",
            [
                {
                    "id": "a",
                    "path": str(a),
                    "image": True,
                    "start": 0,
                    "duration": 0.5,
                    "effects": [{"kind": "transition", "name": "叠化", "params": {"duration": 0.2}}],
                },
                {
                    "id": "b",
                    "path": str(b),
                    "image": True,
                    "start": 0.5,
                    "duration": 0.5,
                    "effects": [
                        {"kind": "mask", "name": "圆形", "params": {"size": 0.8}},
                        {"kind": "video_effect", "name": "彩虹"},
                    ],
                },
            ],
        )
    )
    output = tmp_path / "test.mp4"
    result = render_mp4(project, output)
    assert not result["has_audio"]
    assert all(any(name in w for w in result["warnings"]) for name in ("叠化", "圆形", "彩虹"))
    frames = _frames(output)
    assert frames[12, 45, 80, 0] > 80 and frames[12, 45, 80, 2] > 80
    assert frames[18, 45, 80, 2] > 220 and frames[18, 5, 5, 2] < 20


def test_fractional_timing_alpha_and_scale(tmp_path):
    source = tmp_path / "dot.png"
    Image.new("RGB", (16, 9), "white").save(source)
    p = _project(
        (
            "video",
            [
                {
                    "id": "grow",
                    "path": str(source),
                    "image": True,
                    "start": 0.02,
                    "duration": 0.5,
                    "keyframes": [
                        {"property": "uniform_scale", "time": 0, "value": 0.1},
                        {"property": "uniform_scale", "time": 0.5, "value": 1},
                        {"property": "alpha", "time": 0, "value": 0},
                        {"property": "alpha", "time": 0.5, "value": 1},
                    ],
                }
            ],
        )
    )
    p["fps"] = 24
    output = tmp_path / "grow.mp4"
    result = render_mp4(p, output)
    assert result["frames"] == 13 and result["fps"] == 24
    frames = _frames(output)
    assert frames[0].max() < 10 and frames[6, 45, 15].max() < 10
    assert 90 < frames[6, 45, 80, 0] < 140
    assert frames[12, 45, 15, 0] > 225


def test_no_clobber_or_partial_output(tmp_path):
    output = tmp_path / "file.mp4"
    output.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        render_mp4(_project(), output)
    assert output.read_bytes() == b"original"
    new = tmp_path / "fail.mp4"
    invalid = _project(
        ("video", [{"id": "bad", "start": 0, "duration": 0.5, "image": True, "path": str(output)}])
    )
    with pytest.raises(OSError):
        render_mp4(invalid, new)
    assert not new.exists() and not list(tmp_path.glob(".boox-render-*"))
