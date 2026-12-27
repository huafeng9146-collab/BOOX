import json
import wave
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pytest
from PIL import Image

from boox import api
from boox.engine import load, save
from boox.media import probe, sec


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOX_HOME", str(tmp_path / "test"))
    store = tmp_path / "drafts"
    store.mkdir()
    monkeypatch.setenv("BOOX_DRAFT_ROOT", str(store))


@pytest.fixture
def img(tmp_path):
    p = tmp_path / "源图.png"
    Image.new("RGB", (320, 180), (100, 200, 255)).save(p)
    return str(p)


@pytest.fixture
def sound(tmp_path):
    path = tmp_path / "a.wav"
    a = np.zeros(3 * 16000, dtype="<i2")
    a[:16000] = a[32000:] = np.random.default_rng(4).integers(-2000, 2001, 16000, dtype="<i2")
    with wave.open(str(path), "wb") as fp:
        fp.setparams((1, 2, 16000, 0, "NONE", ""))
        fp.writeframes(a.tobytes())
    return str(path)


def new():
    return api.create_draft(
        "新工程",
        width=320,
        height=180,
        fps=30,
        tracks=[
            {"name": "画面", "id": "v", "kind": "video"},
            {"name": "声音", "id": "a", "kind": "audio"},
            {"name": "字幕", "id": "t", "kind": "text"},
        ],
    )["project_id"]


def test_atomic_history(img):
    p = new()
    clip = api.add_video_segment(p, "v", img, 0, 2, expected_revision=1)
    assert api.get_project(p)["tracks"][0]["clips"][0]["image"]
    with pytest.raises(ValueError, match="Overlap"):
        api.add_segments(
            p, "v", [{"path": img, "start": 2, "duration": 1}, {"path": img, "start": 1, "duration": 1}]
        )
    assert api.validate_draft(p)["clips"] == 1
    assert api.get_project(p)["revision"] == 2
    with pytest.raises(ValueError, match="Stale"):
        api.create_track(p, "video", "旧", expected_revision=1)
    snapshot = load(p)
    cid = clip["clip_id"]
    r = api.edit_timeline(p, [{"op": "split", "clip_id": cid, "at": 1.25}])
    assert r["clips"] == 2 and r["duration"] == 2
    with pytest.raises(ValueError, match="Concurrent"):
        save(snapshot, "competing")
    api.edit_timeline(
        p,
        [{"op": "remove", "clip_id": cid}, {"op": "move", "clip_id": r["new_clip_ids"][0], "start": 0}],
    )
    assert api.restore_revision(p, 2)["revision"] == 5
    assert len(api.revision_history(p)["revisions"]) == 5
    assert api.get_project(p, 3)["tracks"][0]["clips"][1]["duration"] == 0.75
    assert api.list_projects()["projects"][0]["clips"] == 1


def test_subtitles(tmp_path):
    p = new()
    src = tmp_path / "中.srt"
    src.write_text(
        "1\n00:00:00,080 --> 00:00:01,250\n早上好\n第二行\n\n2\n00:00:01,250 --> 00:00:02,510\n再见\n",
        encoding="gb18030",
    )
    assert api.import_srt(p, "t", str(src), 0.04)["clips"] == 2
    out = api.export_srt(p)
    text = Path(out["path"]).read_text(encoding="utf8")
    assert "00:00:00,120" in text and "00:00:02,550" in text and "第二行" in text
    assert api.import_timeline(api.export_timeline(p)["path"], "副本")["clips"] == 2
    assert api.list_projects(limit=1)["has_more"]
    assert "早上好" not in Path(api.export_review(p)["path"]).read_text(encoding="utf8")


def test_cut_and_trim(sound):
    p = new()
    assert probe(sound)["duration"] == 3
    with pytest.raises(ValueError, match="Source ends"):
        api.add_audio_segment(p, "a", sound, 0, duration=2, source_start=2)
    out = api.rough_cut(p, "a", sound, min_silence=0.5, padding=0)
    assert out["clips"] == 2
    assert abs(out["duration"] - 2) < 0.02
    a, b = out["clip_ids"]
    api.add_audio_fade(p, a, 0.1, 0.2)
    api.set_keyframes(p, b, [{"property": "volume", "time": 0, "value": 1}])
    assert api.validate_draft(p)["valid"]
    assert api.extract_audio(sound)["has_audio"]


def test_native_preserves_existing(tmp_path, img):
    p = new()
    api.montage(p, "v", [img, img], [0, 1, 2])
    c = api.get_project(p)["tracks"][0]["clips"][0]["id"]
    api.set_keyframes(
        p,
        c,
        [
            {"property": "uniform_scale", "time": 0, "value": 1},
            {"property": "uniform_scale", "time": 1, "value": 1.1},
        ],
    )
    api.add_effect(p, c, "transition", "叠化", {"duration": 0.25})
    assert api.validate_draft(p)["duration"] == 2
    one = api.install_draft(p)
    file = Path(one["path"]) / "draft_content.json"
    assert file.parent.parent == tmp_path / "drafts"
    orig = file.read_bytes()
    two = api.install_draft(p)
    assert one["path"] != two["path"] and file.read_bytes() == orig and one["structure_checked"]
    assert json.loads(orig)["fps"] == 30
    assert api.replace_material(p, img, img)["replaced"] == 2


def test_mp4_and_otio_roundtrip(tmp_path, img, sound):
    p = new()
    api.add_video_segment(p, "v", img, 0, 0.5)
    api.add_audio_segment(p, "a", sound, 0, 0.5, volume=0.4)
    api.add_text_segment(p, "t", "你好", 0, 0.5)
    video = api.export_video(p)
    assert probe(video["path"])["has_audio"]
    assert quote(Path(video["path"]).name) in Path(video["review"]).read_text(encoding="utf-8")
    assert Path(api.export_otioz(p)["path"]).is_file()
    with pytest.raises(ValueError, match="extract_audio"):
        api.add_audio_segment(p, "a", video["path"], 2)


def test_no_partial_and_invalid(img):
    p = new()
    with pytest.raises(ValueError):
        api.add_video_segment(p, "a", img, 0)
    with pytest.raises(ValueError):
        api.add_video_segment(p, "v", img, 0, transform={"typo": 5})
    with pytest.raises(ValueError):
        api.add_text_segment(p, "t", "Test", 0, 1, style={"size": -1})
    with pytest.raises(ValueError):
        api.add_video_segment(p, "v", "https://example.org/a.mp4", 0)
    assert len(api.revision_history(p)["revisions"]) == 1
    with pytest.raises(ValueError):
        api.export_video(p)
    c = api.add_video_segment(p, "v", img, 0, 1)["clip_id"]
    with pytest.raises(ValueError):
        api.set_keyframes(p, c, [{"property": "alpha", "time": 1.1, "value": 0.2}])
    with pytest.raises(ValueError):
        api.add_effect(p, c, "animation", "坏参数", {"phase": "loop"})
    api.add_effect(p, c, "transition", "叠化", {"duration": 0.2})
    with pytest.raises(ValueError, match="adjacent"):
        api.validate_draft(p)


@pytest.mark.parametrize(
    "raw,expected", [("120ms", 0.12), ("01:20:01,123", 4801.123), ("1.25s", 1.25), (0, 0)]
)
def test_time(raw, expected):
    assert sec(raw) == expected


def test_eased_keyframes(img):
    pid = new()
    cid = api.add_video_segment(pid, "v", img, 0, 2)["clip_id"]
    api.set_keyframes(
        pid,
        cid,
        [{"property": "alpha", "time": 0, "value": 0}, {"property": "alpha", "time": 1, "value": 1}],
        easing="ease_in",
    )
    keys = load(pid)["tracks"][0]["clips"][0]["keyframes"]
    assert len(keys) == 31 and keys[15]["time"] == 0.5 and keys[15]["value"] == 0.25
    assert not api.export_draft(pid)["warnings"]
