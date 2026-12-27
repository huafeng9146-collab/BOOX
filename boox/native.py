"""BOOX timeline -> a new, editable Jianying project (pyJianYingDraft 0.3.1).

No client/AI calls. Source media are referenced by their absolute local paths.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

# Names are stable BOOX categories. The values are public SDK enums.
_ENUMS = {
    "transition": "TransitionType",
    "filter": "FilterType",
    "mask": "MaskType",
    "video_in": "IntroType",
    "video_out": "OutroType",
    "video_group": "GroupAnimationType",
    "text_in": "TextIntro",
    "text_out": "TextOutro",
    "text_loop": "TextLoopAnim",
    "video_scene": "VideoSceneEffectType",
    "video_character": "VideoCharacterEffectType",
    "audio_scene": "AudioSceneEffectType",
    "tone": "ToneEffectType",
    "speech_to_song": "SpeechToSongType",
    "font": "FontType",
}
_GROUPS = {
    "video_effect": ("video_scene", "video_character"),
    "audio_effect": ("audio_scene", "tone", "speech_to_song"),
    "animation": ("video_in", "video_out", "video_group", "text_in", "text_out", "text_loop"),
    "all": (*_ENUMS, "background"),
}
_ALIASES = {v.casefold(): k for k, v in _ENUMS.items()}
_ALIASES.update(
    filter_type="filter",
    mask_type="mask",
    scene="video_scene",
    character="video_character",
    audio_tone="tone",
)


def _sdk():
    try:
        import pyJianYingDraft as jy
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"剪映草稿模块需要 pyJianYingDraft 0.3.1 及其依赖：{exc}") from exc
    return jy


def _categories(category):
    if not isinstance(category, str):
        raise TypeError("资源分类必须是字符串")
    key = category.strip().casefold() or "all"
    key = _ALIASES.get(key, key)
    if key in _GROUPS:
        return _GROUPS[key]
    if key in _GROUPS["all"]:
        return (key,)
    raise ValueError(f"未知资源分类 {category}。可选 {', '.join((*_GROUPS, *_GROUPS['all']))}")


@cache
def _entries(category):
    """(display name, VIP flag, member) from the offline SDK catalog."""
    if category == "background":
        return (("blur", False, "blur"), ("color", False, "color"))
    members = getattr(_sdk(), _ENUMS[category])
    return tuple(
        (
            getattr(m.value, "name", None) or getattr(m.value, "title", None) or m.name,
            getattr(m.value, "is_vip", False),
            m,
        )
        for m in members
    )


def list_resources(category: str, keyword: str = "", limit: int = 30, vip: bool | None = None) -> dict:
    """Return names accepted by the native exporter. VIP status is catalog metadata."""
    if not isinstance(limit, int) or limit < 1:
        raise ValueError("limit 必须是正整数")
    query = keyword.casefold().strip()
    matches = []
    for cat in _categories(category):
        for name, paid, item in _entries(cat):
            if vip is not None and paid != vip:
                continue
            if query not in name.casefold() and query not in getattr(item, "name", name).casefold():
                continue
            record = {"category": cat, "name": name, "vip": paid}
            if hasattr(item, "value") and getattr(item.value, "params", None):
                record["parameters"] = [p.name for p in item.value.params]
            matches.append(record)
    if query:
        matches.sort(key=lambda entry: entry["name"].casefold() != query)
    return {
        "category": category,
        "categories": list(_GROUPS["all"]),
        "total": len(matches),
        "items": matches[:limit],
    }


def _resolve(category, name, warnings):
    needle = name.strip().casefold()
    for cat in _categories(category):
        for label, vip, item in _entries(cat):
            if needle in (label.casefold(), getattr(item, "name", label).casefold()):
                if vip:
                    warnings.append(f"{cat}「{label}」在本地目录中标为 VIP，请核对剪映权益")
                return item
    raise ValueError(f"本地资源目录没有 {category}「{name}」")


def _us(seconds):
    return round(seconds * 1_000_000)


def _rgb(color):
    return tuple(b / 255 for b in bytes.fromhex(color.removeprefix("#")))


def _transform(jy, clip, text=False):
    t = clip.get("transform", {})
    return jy.ClipSettings(
        transform_x=t.get("x", 0),
        transform_y=t.get("y", -0.72 if text else 0),
        scale_x=t.get("scale_x", 1),
        scale_y=t.get("scale_y", 1),
        rotation=t.get("rotation", 0),
        alpha=t.get("alpha", 1),
        flip_horizontal=t.get("flip_horizontal", False),
        flip_vertical=t.get("flip_vertical", False),
    )


def _text(jy, clip, timerange, warnings):
    s = clip.get("style", {})
    font = None
    if s.get("font"):
        try:
            font = _resolve("font", s["font"], warnings)
        except ValueError as exc:
            warnings.append(f"{clip['id']}：{exc}，改用系统字体")
    style = jy.TextStyle(
        size=s.get("size", 6),
        color=_rgb(s.get("color", "#FFFFFF")),
        bold=s.get("bold", False),
        italic=s.get("italic", False),
        underline=s.get("underline", False),
        align={"left": 0, "center": 1, "right": 2}[s.get("align", "center")],
        letter_spacing=s.get("letter_spacing", 0),
        line_spacing=s.get("line_spacing", 0),
    )
    border = background = None
    if s.get("stroke_width", 0):
        border = jy.TextBorder(width=s["stroke_width"], color=_rgb(s.get("stroke_color", "#000000")))
    if s.get("background_color"):
        background = jy.TextBackground(color=s["background_color"], alpha=s.get("background_alpha", 1))
    return jy.TextSegment(
        clip["text"],
        timerange,
        style=style,
        font=font,
        clip_settings=_transform(jy, clip, True),
        border=border,
        background=background,
    )


def _animation(segment, kind, name, phase, duration, warnings):
    cat = f"{kind}_{phase}"
    if cat not in _GROUPS["animation"]:
        raise ValueError(f"{kind} 不支持 {phase} 动画")
    resource = _resolve(cat, name, warnings)
    existing = segment.animations_instance
    intro = existing and existing.get_animation_trange("in")
    outro = existing and existing.get_animation_trange("out")
    start = intro.end if intro else 0
    available = (outro.start if outro else segment.duration) - start
    if available <= 0:
        raise ValueError("入场和出场已占满当前片段")
    if duration is None:
        duration = available if phase in ("group", "loop") else min(available, resource.value.duration)
    if duration > available:
        raise ValueError("动画超出片段剩余时长")
    segment.add_animation(resource, duration)
    if phase == "loop":
        # In 0.3.1 text loops start at the intro's *start*. Keep them after its end.
        loop = segment.animations_instance.animations[-1]
        loop.start, loop.duration = start, duration


def _effect(segment, kind, effect, warnings, bottom, next_duration):
    typ, name = effect["kind"], effect["name"]
    p = effect.get("params", {})
    duration = _us(p["duration"]) if p.get("duration") is not None else None
    if typ == "animation" and kind in ("text", "video"):
        _animation(segment, kind, name, p.get("phase", "in"), duration, warnings)
    elif typ == "transition" and kind == "video":
        if not next_duration:
            raise ValueError("转场需要紧接的下一段视频")
        resource = _resolve(typ, name, warnings)
        maximum = min(next_duration, segment.duration)
        if duration is None:
            duration = min(maximum, resource.value.default_duration)
        if duration > maximum:
            raise ValueError("转场超出相邻片段时长")
        segment.add_transition(resource, duration=duration)
    elif typ == "filter" and kind == "video":
        segment.add_filter(_resolve(typ, name, warnings), p.get("intensity", 100))
    elif typ == "mask" and kind == "video":
        segment.add_mask(_resolve(typ, name, warnings), **p)
    elif typ == "background" and kind == "video":
        if not bottom:
            raise ValueError("背景填充仅在底层视频轨道有效")
        segment.add_background_filling(_resolve(typ, name, warnings), **p)
    elif kind in ("video", "audio") and typ == f"{kind}_effect":
        cat = p.get("category") or typ
        if cat == "scene":
            cat = f"{kind}_scene"
        if not set(_categories(cat)).issubset(_GROUPS[typ]):
            raise ValueError(f"{cat} 不属于 {typ}")
        segment.add_effect(_resolve(cat, name, warnings), p.get("values"))
    else:
        raise ValueError(f"{kind} 不支持 {typ}")


def _segment(jy, clip, kind, materials, warnings, bottom, next_duration):
    start = _us(clip["start"])
    # Round boundaries, not durations, so adjacent fractional frames never overlap.
    duration = _us(clip["start"] + clip["duration"]) - start
    if duration <= 0:
        raise ValueError("片段短于 1 微秒")
    target = jy.Timerange(start, duration)
    if kind == "text":
        seg = _text(jy, clip, target, warnings)
    else:
        path = clip["path"]
        key = kind, path
        if key not in materials:
            if not Path(path).is_file():
                raise ValueError(f"素材不存在：{path}")
            materials[key] = (jy.AudioMaterial if kind == "audio" else jy.VideoMaterial)(path)
        material = materials[key]
        offset = _us(clip.get("source_start", 0))
        length = round(duration * clip.get("speed", 1))
        # MediaInfo can report container lengths rounded to whole milliseconds.
        excess = offset + length - material.duration
        if 0 < excess <= 1000 and length > excess:
            length -= excess
            warnings.append(f"{clip['id']}：素材末尾按媒体时长缩短 {excess} 微秒，时间线时长不变")
        src = jy.Timerange(offset, length)
        args = {"volume": clip.get("volume", 1), "source_timerange": src}
        # The SDK infers speed from source/target. Passing speed too recomputes the
        # target length and can introduce a one-microsecond overlap.
        if kind == "audio":
            seg = jy.AudioSegment(material, target, **args)
        else:
            seg = jy.VideoSegment(material, target, clip_settings=_transform(jy, clip), **args)
        if clip.get("fade_in") or clip.get("fade_out"):
            seg.add_fade(_us(clip.get("fade_in", 0)), _us(clip.get("fade_out", 0)))
    if kind in ("text", "video") and seg.clip_settings.scale_x != seg.clip_settings.scale_y:
        seg.uniform_scale = False
    for frame in clip.get("keyframes", []):
        prop = frame["property"]
        try:
            time, value = _us(frame["time"]), frame["value"]
            if kind == "audio" and prop == "volume":
                seg.add_keyframe(time, value)
            elif kind == "video":
                seg.add_keyframe(jy.KeyframeProperty[prop], time, value)
            else:
                raise ValueError(f"{kind} 不支持该关键帧")
        except (ValueError, KeyError, TypeError) as exc:
            warnings.append(f"{clip['id']}：跳过 {prop} 关键帧（{frame['time']} 秒），{exc}")
    # Text loop duration depends on both entrance and exit animations.
    effects = sorted(clip.get("effects", []), key=lambda e: e.get("params", {}).get("phase") == "loop")
    for effect in effects:
        try:
            _effect(seg, kind, effect, warnings, bottom, next_duration)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            warnings.append(f"{clip['id']}：跳过 {effect.get('kind')}「{effect.get('name')}」，{exc}")
    return seg


def export_native(project: dict, dest: Path) -> dict:
    """Build a fresh project in isolation. Never update an existing destination."""
    dest = Path(dest).absolute()
    if not dest.parent.is_dir() or dest.exists() or dest.is_symlink():
        raise ValueError(f"请指定已有父目录下的全新草稿目录：{dest}")
    jy = _sdk()
    warnings = []
    materials = {}
    uid = str(uuid4()).upper()
    tracks = sorted(project["tracks"], key=lambda t: t["kind"] == "text")
    bottom = next((t for t in tracks if t["kind"] == "video"), None)
    with TemporaryDirectory(prefix=".boox-", dir=dest.parent) as tmp:
        stage = Path(tmp) / dest.name
        script = jy.DraftFolder(tmp).create_draft(
            dest.name, project["width"], project["height"], fps=project["fps"], maintrack_adsorb=False
        )
        script.content.update(id=uid, name=dest.name)
        for track in tracks:
            kind = track["kind"]
            try:
                ref = script.append_track(jy.TrackSpec(jy.TrackType[kind], track["name"]))
            except (NameError, KeyError, ValueError) as exc:
                raise ValueError(f"无法建立轨道 {track['name']}：{exc}") from exc
            clips = track["clips"]
            for index, clip in enumerate(clips):
                nxt = clips[index + 1] if index + 1 < len(clips) else None
                next_duration = 0
                if nxt and _us(nxt["start"]) == _us(clip["start"] + clip["duration"]):
                    next_duration = _us(nxt["duration"])
                try:
                    seg = _segment(jy, clip, kind, materials, warnings, track is bottom, next_duration)
                    script.add_segment(seg, ref)
                except Exception as exc:
                    raise ValueError(f"轨道 {track['name']} 片段 {clip['id']} 无法导出：{exc}") from exc
        script.save()
        # The SDK template ships with a fixed metadata ID. Each export must be distinct.
        meta_path = stage / "draft_meta_info.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta.update(draft_id=uid, draft_name=dest.name, tm_duration=script.duration)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        if dest.exists() or dest.is_symlink():
            raise ValueError(f"禁止覆盖已有草稿：{dest}")
        stage.rename(dest)
    return {
        "path": str(dest),
        "warnings": warnings,
        "track_count": len(tracks),
        "clip_count": sum(len(t["clips"]) for t in tracks),
        "duration": script.duration / 1_000_000,
    }
