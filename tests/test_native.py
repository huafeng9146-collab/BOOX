"""Exercise the generated project files; no Jianying process or user drafts required."""

import copy
import json
import shutil
import subprocess
import wave

import pytest
from PIL import Image

from boox.native import export_native, list_resources


def _project(*tracks):
    return {
        "id": "p",
        "name": "原名",
        "width": 640,
        "height": 360,
        "fps": 60,
        "revision": 1,
        "tracks": list(tracks),
    }


def _track(kind, name, *clips):
    return {"id": name, "kind": kind, "name": name, "clips": list(clips)}


def _content(dest):
    return json.loads((dest / "draft_content.json").read_text(encoding="utf8"))


def _free(category):
    return list_resources(category, limit=1, vip=False)["items"][0]["name"]


def test_resource_categories_and_search():
    lookup = list_resources("MaskType", keyword="圆形")
    assert lookup["items"][0]["category"] == "mask"
    assert lookup["items"][0]["name"] == "圆形"
    assert list_resources("mask", "resource_does_not_exist")["total"] == 0
    assert all(not item["vip"] for item in list_resources("animation", vip=False)["items"])
    assert list_resources("background")["total"] == 2
    assert list_resources("audio_effect", limit=1)["total"] > 1
    with pytest.raises(ValueError):
        list_resources("missing_type")


def test_new_project_ids_empty_tracks_and_refuse_overwrite(tmp_path):
    project = _project(_track("video", "空轨"))
    dest = tmp_path / "新建草稿"
    other = tmp_path / "另存为"
    export_native(project, dest)
    original = _content(dest)
    assert original["fps"] == 60
    assert original["tracks"][0]["segments"] == []
    meta = json.loads((dest / "draft_meta_info.json").read_text(encoding="utf8"))
    assert meta["draft_name"] == dest.name
    export_native(project, other)
    assert original["id"] != _content(other)["id"]
    with pytest.raises(ValueError):
        export_native(project, dest)
    assert _content(dest) == original


def test_native_image_text_audio_and_effects(tmp_path):
    photo = tmp_path / "封面 图.png"
    Image.new("RGB", (640, 360), "orange").save(photo)
    sound = tmp_path / "静音.wav"
    with wave.open(str(sound), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(16000 * 2 * 4))
    v1 = {
        "id": "i1",
        "start": 0,
        "duration": 2,
        "path": str(photo),
        "image": True,
        "transform": {
            "x": 0.25,
            "y": -0.1,
            "alpha": 0.7,
            "scale_x": 1.3,
            "scale_y": 0.9,
            "rotation": 22,
            "flip_horizontal": True,
        },
        "keyframes": [{"property": "position_y", "time": 0.25, "value": 0.45}],
        "effects": [
            {"kind": "transition", "name": _free("transition"), "params": {"duration": 0.25}},
            {"kind": "mask", "name": "矩形", "params": {"rect_width": 0.8}},
            {"kind": "filter", "name": _free("filter"), "params": {"intensity": 50}},
            {"kind": "background", "name": "blur", "params": {"blur": 0.375}},
            {
                "kind": "animation",
                "name": _free("video_in"),
                "params": {"phase": "in", "duration": 0.5},
            },
            {
                "kind": "video_effect",
                "name": _free("video_scene"),
                "params": {"category": "video_scene"},
            },
        ],
    }
    v2 = {"id": "i2", "start": 2, "duration": 1, "path": str(photo), "image": True}
    a = {
        "id": "sound",
        "start": 0.2,
        "duration": 1.5,
        "path": str(sound),
        "source_start": 0.5,
        "speed": 2,
        "volume": 0.4,
        "fade_in": 0.1,
        "fade_out": 0.3,
        "keyframes": [{"property": "volume", "time": 0.2, "value": 0.35}],
        "effects": [{"kind": "audio_effect", "name": _free("audio_scene"), "params": {}}],
    }
    caption = {
        "id": "title",
        "start": 0.2,
        "duration": 1,
        "text": "你好，BOOX！",
        "style": {
            "color": "#FF0000",
            "size": 7,
            "stroke_width": 8,
            "bold": True,
            "background_color": "#222222",
            "background_alpha": 0.7,
        },
        "effects": [
            {"kind": "animation", "name": _free("text_in"), "params": {"phase": "in", "duration": 0.35}}
        ],
    }
    p = _project(
        _track("text", "字幕", caption), _track("video", "画面", v1, v2), _track("audio", "配音", a)
    )
    before = copy.deepcopy(p)
    dest = tmp_path / "样片"
    result = export_native(p, dest)
    assert result["warnings"] == []
    assert p == before
    assert result["duration"] == 3
    root = _content(dest)
    assert root["duration"] == 3_000_000
    assert root["canvas_config"]["height"] == 360
    video, audio, text = root["tracks"]
    assert [t["name"] for t in root["tracks"]] == ["画面", "配音", "字幕"]
    first, second = video["segments"]
    assert first["clip"]["scale"] == {"x": 1.3, "y": 0.9}
    assert first["clip"]["transform"]["x"] == 0.25
    assert first["clip"]["rotation"] == 22
    assert first["clip"]["flip"]["horizontal"]
    assert first["clip"]["alpha"] == 0.7
    assert first["common_keyframes"][0]["keyframe_list"][0]["time_offset"] == 250_000
    assert first["material_id"] == second["material_id"]
    audio_clip = audio["segments"][0]
    assert audio_clip["target_timerange"] == {"start": 200_000, "duration": 1_500_000}
    assert audio_clip["source_timerange"] == {"start": 500_000, "duration": 3_000_000}
    assert audio_clip["speed"] == 2
    assert audio_clip["volume"] == 0.4
    assert audio_clip["common_keyframes"][0]["keyframe_list"][0]["values"] == [0.35]
    assert text["segments"][0]["clip"]["transform"]["y"] == -0.72
    mats = root["materials"]
    assert len(mats["videos"]) == 1 and mats["videos"][0]["type"] == "photo"
    assert mats["transitions"][0]["duration"] == 250_000
    assert mats["audio_fades"][0]["fade_out_duration"] == 300_000
    assert mats["audio_fades"][0]["fade_in_duration"] == 100_000
    assert len(mats["material_animations"]) == 2
    for field in ("effects", "audio_effects", "video_effects", "masks", "canvases"):
        assert mats[field], field
    text_material = mats["texts"][0]
    assert text_material["background_alpha"] == 0.7
    styled = json.loads(text_material["content"])
    assert styled["text"] == caption["text"]
    assert styled["styles"][0]["size"] == 7
    assert styled["styles"][0]["bold"] and styled["styles"][0]["strokes"]


def test_native_video_and_fractional_boundaries(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg unavailable")
    video = tmp_path / "sample.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=160x90:d=2",
            "-c:v",
            "mpeg4",
            str(video),
        ],
        check=True,
    )
    clips = [
        {
            "id": str(i),
            "start": i / 3,
            "duration": 1 / 3,
            "source_start": 0.25,
            "path": str(video),
            "speed": 1.5,
            "volume": 0,
        }
        for i in range(3)
    ]
    dest = tmp_path / "video"
    export_native(_project(_track("video", "主轨", *clips)), dest)
    root = _content(dest)
    assert root["materials"]["videos"][0]["type"] == "video"
    segments = root["tracks"][0]["segments"]
    assert all(seg["source_timerange"]["start"] == 250_000 for seg in segments)
    assert all(seg["speed"] == pytest.approx(1.5, abs=2e-6) for seg in segments)
    assert sum(seg["target_timerange"]["duration"] for seg in segments) == 1_000_000
    assert root["duration"] == 1_000_000


def test_animation_phases_and_layer_order(tmp_path):
    photo = tmp_path / "image.jpg"
    Image.new("RGB", (300, 200)).save(photo)
    first = {
        "id": "a",
        "start": 0,
        "duration": 3,
        "path": str(photo),
        "image": True,
        "keyframes": [
            {"property": "uniform_scale", "time": 0, "value": 1},
            {"property": "uniform_scale", "time": 2, "value": 1.3},
        ],
    }
    pip = {
        "id": "b",
        "start": 0,
        "duration": 2,
        "path": str(photo),
        "image": True,
        "effects": [
            {
                "kind": "video_effect",
                "name": _free("video_character"),
                "params": {"category": "video_character"},
            }
        ],
    }
    phases = [
        {"kind": "animation", "name": _free("text_" + phase), "params": {"phase": phase, **params}}
        for phase, params in (("loop", {}), ("in", {"duration": 0.5}), ("out", {"duration": 0.3}))
    ]
    text = {"id": "c", "start": 0, "duration": 2, "text": "分层", "effects": phases}
    p = _project(
        _track("video", "主画面", first), _track("text", "标题", text), _track("video", "画中画", pip)
    )
    result = export_native(p, tmp_path / "layered")
    assert result["warnings"] == []
    data = _content(tmp_path / "layered")
    assert [t["name"] for t in data["tracks"]] == ["主画面", "画中画", "标题"]
    kf = data["tracks"][0]["segments"][0]["common_keyframes"][0]
    assert [k["values"] for k in kf["keyframe_list"]] == [[1], [1.3]]
    animations = data["materials"]["material_animations"][0]["animations"]
    loop = next(a for a in animations if a["type"] == "loop")
    assert (loop["start"], loop["duration"]) == (500_000, 1_200_000)


def test_warnings_and_fatal_failure_are_distinct(tmp_path):
    caption = {
        "id": "a",
        "start": 0,
        "duration": 3,
        "text": "标题",
        "style": {"font": "不存在字体000"},
        "effects": [
            {"kind": "animation", "name": "不存在动画000", "params": {}},
            {"kind": "invalid", "name": "不支持的效果", "params": {}},
        ],
    }
    dest = tmp_path / "with-warnings"
    result = export_native(_project(_track("text", "标题", caption)), dest)
    assert len(result["warnings"]) == 3
    assert all("a" in msg for msg in result["warnings"])
    missing = {"id": "b", "path": str(tmp_path / "missing.mp4"), "start": 0, "duration": 1}
    with pytest.raises(ValueError, match="missing.mp4"):
        export_native(_project(_track("video", "视频", missing)), tmp_path / "failure")
    assert list(tmp_path.iterdir()) == [dest]
