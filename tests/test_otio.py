import copy
import json
from zipfile import ZipFile

import pytest

from boox.otio import export_otioz


@pytest.fixture
def edit(tmp_path):
    paths = []
    for volume in ("素材 A", "素材 B"):
        media = tmp_path / volume / "片头 #1.mp4"
        media.parent.mkdir()
        media.write_bytes(volume.encode())
        paths.append(str(media))
    return {
        "id": "demo",
        "name": "混剪",
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "revision": 3,
        "tracks": [
            {
                "id": "v",
                "name": "画面",
                "kind": "video",
                "clips": [
                    {
                        "id": "a",
                        "start": 1,
                        "duration": 2.5,
                        "source_start": 0.5,
                        "path": paths[0],
                        "speed": 2,
                        "volume": 0,
                        "effects": [{"kind": "filter", "name": "复古", "params": {}}],
                        "keyframes": [{"property": "rotation", "time": 0, "value": 3}],
                    },
                    {"id": "b", "start": 4, "duration": 1, "path": paths[1]},
                ],
            },
            {
                "id": "s",
                "name": "原声",
                "kind": "audio",
                "clips": [
                    {"id": "c", "start": 0, "duration": 1, "path": paths[0]},
                ],
            },
            {
                "id": "t",
                "name": "字幕",
                "kind": "text",
                "clips": [
                    {"id": "d", "start": 0.125, "duration": 2, "text": "你好\n世界！"},
                    {"id": "e", "start": 5, "duration": 1, "text": "再见"},
                ],
            },
        ],
    }


def test_otioz_portable_and_loss_report(edit, tmp_path):
    before = copy.deepcopy(edit)
    dest = tmp_path / "混剪.otioz"
    report = export_otioz(edit, dest)
    assert edit == before
    assert report["path"] == str(dest) and report["media_count"] == 2
    warnings = "\n".join(report["warnings"])
    assert all(key in warnings for key in ["filter", "复古", "变速", "静音", "关键帧", "SRT"])
    with ZipFile(dest) as package:
        assert package.testzip() is None
        otio = package.read("content.otio").decode("utf8")
        assert str(tmp_path).replace("\\", "\\\\") not in otio
        timeline = json.loads(otio)
        assert timeline["name"] == "混剪"
        video, audio, captions = timeline["tracks"]["children"]
        assert audio["kind"] == "Audio"
        gap, first, spacer, second = video["children"]
        assert gap["source_range"]["duration"]["value"] == 30
        assert spacer["source_range"]["duration"]["value"] == 15
        assert first["source_range"]["start_time"]["value"] == 15
        assert first["source_range"]["duration"]["value"] == 75
        assert first["effects"][0]["time_scalar"] == 2
        assert first["metadata"]["boox"]["effects"][0]["name"] == "复古"
        for clip, content in [(first, "素材 A"), (second, "素材 B"), (audio["children"][0], "素材 A")]:
            ref = clip["media_references"][clip["active_media_reference_key"]]
            assert ref["target_url"].startswith("media/")
            assert package.read(ref["target_url"]) == content.encode()
        assert captions["markers"][0]["marked_range"]["start_time"]["value"] == 3.75
        srt = package.read(report["subtitles"][0]).decode("utf-8-sig")
        assert "00:00:00,125 --> 00:00:02,125\n你好\n世界！" in srt
        assert "\n\n2\n00:00:05,000 --> 00:00:06,000\n再见" in srt


def test_otioz_exclusive_and_clean_failure(edit, tmp_path, monkeypatch):
    dest = tmp_path / "same.otioz"
    dest.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        export_otioz(edit, dest)
    assert dest.read_bytes() == b"existing"

    def fail_write(*args, **kwargs):
        raise OSError("test write error")

    monkeypatch.setattr(ZipFile, "write", fail_write)
    new = tmp_path / "new.otioz"
    with pytest.raises(OSError, match="test write error"):
        export_otioz(edit, new)
    assert not new.exists()


def test_otioz_rejects_overlap_and_missing_media(edit, tmp_path):
    target = tmp_path / "bad.otioz"
    last = edit["tracks"][0]["clips"][1]
    last["start"] = 2
    with pytest.raises(ValueError, match="重叠"):
        export_otioz(edit, target)
    last.update(start=4, path=str(tmp_path / "missing.mp4"))
    with pytest.raises(ValueError, match="素材"):
        export_otioz(edit, target)
    assert not target.exists()


def test_otioz_opentimelineio_reader(edit, tmp_path):
    otio = pytest.importorskip("opentimelineio")
    dest = tmp_path / "interchange.otioz"
    export_otioz(edit, dest)
    unpacked = tmp_path / "unpacked"
    unpacked.mkdir()
    tl = otio.adapters.read_from_file(str(dest), extract_to_directory=str(unpacked))
    assert isinstance(tl, otio.schema.Timeline)
    assert tl.duration().to_seconds() == pytest.approx(6)
    assert tl.tracks[0].duration().to_seconds() == pytest.approx(5)
    assert tl.tracks[0][1].source_range.start_time.to_seconds() == pytest.approx(0.5)
    assert tl.tracks[0][1].effects[0].time_scalar == 2
    assert (unpacked / tl.tracks[0][1].media_reference.target_url).read_bytes() == "素材 A".encode()
    assert tl.tracks[1].kind == otio.schema.TrackKind.Audio
    assert tl.tracks[2].markers[1].name == "再见"


def test_otioz_dissolve_and_still_images(edit, tmp_path):
    otio = pytest.importorskip("opentimelineio")
    image = pytest.importorskip("PIL.Image")
    edit["tracks"] = edit["tracks"][:1]
    clips = edit["tracks"][0]["clips"]
    for i, color in enumerate(["red", "blue"]):
        path = tmp_path / f"{i}.png"
        image.new("RGB", (160, 90), color).save(path)
        clips[i] = {"id": str(i), "start": i * 2, "duration": 2, "path": str(path), "image": True}
    clips[0]["effects"] = [{"kind": "transition", "name": "叠化", "params": {"duration": 0.4}}]
    dest = tmp_path / "still.otioz"
    report = export_otioz(edit, dest)
    assert any("标准转场" in message for message in report["warnings"])
    tl = otio.adapters.read_from_file(str(dest), extract_to_directory=str(tmp_path))
    assert tl.duration().to_seconds() == pytest.approx(4)
    first, dissolve, second = tl.tracks[0]
    assert dissolve.transition_type == otio.schema.TransitionTypes.SMPTE_Dissolve
    assert dissolve.in_offset.to_seconds() == pytest.approx(0.2)
    for clip, rgb in [(first, (255, 0, 0)), (second, (0, 0, 255))]:
        with image.open(tmp_path / clip.media_reference.target_url) as media:
            assert media.getpixel((0, 0)) == rgb
