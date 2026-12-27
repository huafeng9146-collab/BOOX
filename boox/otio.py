"""Portable OTIOZ bundles, using the public OpenTimelineIO schemas.

BOOX metadata is informational. An editor need not understand it to relink
the media or see the cuts. This module does not write native draft files.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


def _time(seconds, fps):
    # Leave subframe audio edits intact while avoiding binary addition noise.
    return {"OTIO_SCHEMA": "RationalTime.1", "rate": fps, "value": round(seconds * fps, 9)}


def _span(start, duration, fps):
    return {
        "OTIO_SCHEMA": "TimeRange.1",
        "start_time": _time(start, fps),
        "duration": _time(duration, fps),
    }


def _item(schema, name, **fields):
    return {
        "OTIO_SCHEMA": schema,
        "name": name,
        "metadata": {},
        "effects": [],
        "markers": [],
        "source_range": None,
        "enabled": True,
        **fields,
    }


def _stamp(ms):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def _add_caption(track, clip, fps, srt):
    text = clip["text"].replace("\r\n", "\n").replace("\r", "\n")
    start = clip["start"]
    duration = clip["duration"]
    track["markers"].append(
        {
            "OTIO_SCHEMA": "Marker.2",
            "name": text,
            "color": "YELLOW",
            "marked_range": _span(start, duration, fps),
            "metadata": {"boox": clip},
        }
    )
    first = round(start * 1000)
    last = max(first + 1, round((start + duration) * 1000))
    # Blank lines are cue separators in SRT. Keep the exact original in OTIO.
    lines = "\n".join(line if line.strip() else " " for line in text.split("\n"))
    srt.append(f"{len(srt) + 1}\n{_stamp(first)} --> {_stamp(last)}\n{lines}\n\n")


def _media_clip(clip, fps, files, warnings):
    source = Path(clip["path"])
    if not source.is_absolute() or not source.is_file():
        raise ValueError(f"素材路径必须是已有文件的绝对路径 {source}")
    path = source.resolve(strict=True)
    if path not in files:
        # Unique ASCII member names also work for two clips named 片头.mp4.
        ext = path.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,15}", ext):
            ext = ".bin"
            warnings.add("部分素材扩展名无法识别，已封装为 .bin，请检查导入结果。")
        files[path] = f"media/asset_{len(files) + 1:05d}{ext}"

    start = clip.get("source_start", 0)
    speed = clip.get("speed", 1)
    if not (math.isfinite(start) and start >= 0 and math.isfinite(speed) and speed > 0):
        raise ValueError(f"素材起点或速度无效 {clip['id']}")
    effects = []
    if speed != 1:
        effects.append(
            {
                "OTIO_SCHEMA": "LinearTimeWarp.1",
                "name": "",
                "effect_name": "LinearTimeWarp",
                "time_scalar": speed,
                "metadata": {},
            }
        )
        warnings.add("变速使用 OTIO LinearTimeWarp，请核对目标编辑器中的速度和出点。")
    if clip.get("volume", 1) != 1 or clip.get("fade_in") or clip.get("fade_out"):
        warnings.add("音量、静音和淡入淡出仅保留在 BOOX 元数据中，请检查导入后的声音。")
    if clip.get("transform") or clip.get("keyframes"):
        warnings.add("变换与关键帧仅保留在 BOOX 元数据中，目标编辑器可能按默认参数显示。")
    metadata = {k: v for k, v in clip.items() if k != "path"}
    reference = {
        "OTIO_SCHEMA": "ExternalReference.1",
        "name": source.name,
        "target_url": files[path],
        "available_range": None,
        "metadata": {},
    }
    # A LinearTimeWarp changes sample selection, not clip duration in the track.
    return _item(
        "Clip.2",
        source.name,
        metadata={"boox": metadata},
        effects=effects,
        source_range=_span(start, clip["duration"], fps),
        media_references={"DEFAULT_MEDIA": reference},
        active_media_reference_key="DEFAULT_MEDIA",
    )


def _dissolve(effect, clip, next_clip, fps):
    """Only place a standard dissolve on a continuous cut, never over a gap."""
    if (
        effect["kind"] != "transition"
        or next_clip is None
        or effect["name"].casefold() not in {"叠化", "dissolve", "cross dissolve", "smpte_dissolve"}
    ):
        return None
    cut = clip["start"] + clip["duration"]
    length = effect.get("params", {}).get("duration", 0.5)
    if abs(next_clip["start"] - cut) > 1e-9 or not 0 < length <= min(
        clip["duration"], next_clip["duration"]
    ):
        return None
    return {
        "OTIO_SCHEMA": "Transition.1",
        "transition_type": "SMPTE_Dissolve",
        "name": effect["name"],
        "metadata": {"boox": effect},
        "in_offset": _time(length / 2, fps),
        "out_offset": _time(length / 2, fps),
    }


def _plan(project):
    fps = project["fps"]
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("帧率必须为正数")
    files, captions, tracks = {}, {}, []
    warnings = {"标准 OTIOZ 工程包，尚未验证剪映专用扩展与本机导入效果。"}
    for number, src in enumerate(project["tracks"], 1):
        kind = src["kind"]
        if kind not in ("video", "audio", "text"):
            raise ValueError(f"未知轨道类型 {kind}")
        info = {"id": src["id"], "kind": kind}
        track = _item(
            "Track.1",
            src["name"],
            children=[],
            metadata={"boox": info},
            kind="Audio" if kind == "audio" else "Video",
        )
        tracks.append(track)
        cursor, srt = 0, []
        for index, clip in enumerate(src["clips"]):
            start, duration = clip["start"], clip["duration"]
            if not (
                math.isfinite(start)
                and start >= 0
                and math.isfinite(duration)
                and duration > 0
                and start >= cursor - 1e-9
            ):
                raise ValueError(f"片段时间无效或同轨重叠 {clip['id']}")
            if kind == "text":
                _add_caption(track, clip, fps, srt)
            else:
                if start > cursor + 1e-9:
                    track["children"].append(
                        _item("Gap.1", "", source_range=_span(0, start - cursor, fps))
                    )
                track["children"].append(_media_clip(clip, fps, files, warnings))
            next_clip = None
            if kind == "video" and index + 1 < len(src["clips"]):
                next_clip = src["clips"][index + 1]
            for effect in clip.get("effects", []):
                transition = _dissolve(effect, clip, next_clip, fps)
                if transition:
                    track["children"].append(transition)
                    next_clip = None
                    warnings.add("叠化使用 OTIO 标准转场，请确认剪切点两侧的素材余量和导入效果。")
                else:
                    warnings.add(f"效果 {effect['kind']} / {effect['name']} 仅保存为 BOOX 元数据。")
            cursor = start + duration
        if srt:
            # An empty gap holds the caption track's duration without obscuring video.
            track["children"].append(_item("Gap.1", "", source_range=_span(0, cursor, fps)))
            info["srt"] = f"subtitles/track_{number:03d}.srt"
            captions[info["srt"]] = "".join(srt).encode("utf-8-sig")
            warnings.add(
                "文字以定时标记和包内 subtitles/ 下的 SRT 保存，"
                "需另行导入字幕。样式与位置仅保留在 BOOX 元数据中。"
            )
    metadata = {key: project[key] for key in ("id", "width", "height", "fps", "revision")}
    timeline = {
        "OTIO_SCHEMA": "Timeline.1",
        "name": project["name"],
        "global_start_time": _time(0, fps),
        "metadata": {"boox": metadata},
        "tracks": _item("Stack.1", "tracks", children=tracks),
    }
    data = json.dumps(timeline, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    return data, files, captions, sorted(warnings)


def export_otioz(project: dict, dest: Path) -> dict:
    """Write a new self-contained OTIOZ; never replace an existing file."""
    dest = Path(dest)
    if dest.suffix.lower() != ".otioz":
        raise ValueError("工程包文件名必须以 .otioz 结尾")
    data, files, captions, warnings = _plan(project)
    # Acquire exclusively before cleanup. A file we did not create must survive.
    stream = dest.open("xb")
    try:
        with stream, ZipFile(stream, "w", compression=ZIP_STORED) as archive:
            archive.writestr("version.txt", "1.0.0", compress_type=ZIP_DEFLATED)
            archive.writestr("content.otio", data, compress_type=ZIP_DEFLATED)
            for source, name in files.items():
                archive.write(source, name)
            for name, srt in captions.items():
                archive.writestr(name, srt)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return {
        "path": str(dest),
        "warnings": warnings,
        "media_count": len(files),
        "subtitles": list(captions),
    }
