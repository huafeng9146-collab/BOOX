"""Public tools shared by the MCP server and the local command line."""

from __future__ import annotations

import copy
import itertools
import json
import os
import re
import shutil
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

from . import __version__, media
from .engine import (
    EFFECTS,
    PROPS,
    STYLE,
    TRANSFORM,
    clip_of,
    db,
    home,
    ident,
    load,
    save,
    summary,
    track_of,
    validate,
)
from .media import sec

TOOLS = {}


def tool(fn):
    TOOLS[fn.__name__] = fn
    return fn


def draft_root():
    if s := os.environ.get("BOOX_DRAFT_ROOT"):
        return Path(s).expanduser().resolve()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        data = Path(os.environ["LOCALAPPDATA"]) / "JianyingPro" / "User Data"
        cfg = data / "Config" / "globalSetting"
        if cfg.is_file():
            for ln in cfg.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                if ln.startswith("currentCustomDraftPath="):
                    val = ln.partition("=")[-1].replace("\\\\", "\\").strip()
                    if val and Path(val).is_absolute() and Path(val).is_dir():
                        return Path(val).resolve()
        default = data / "Projects" / "com.lveditor.draft"
        if default.is_dir():
            return default.resolve()
    return None


@tool
def rules() -> dict[str, Any]:
    """BOOX 功能和输入约定。先读这里。只编辑 BOOX 版本，使用本地素材绝对路径。"""
    return {
        "version": __version__,
        "home": str(home()),
        "draft_root": str(draft_root() or ""),
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "workflow": [
            "parse_media_info → create_draft(tracks) 或分步 create_track、add_*",
            "get_project → validate_draft → export_draft，另可 export_video、export_otioz、export_srt",
            "仅用户要求在剪映查看时用 install_draft，始终创建独立新草稿。",
        ],
        "time": "秒。start 是时间线起点，source_start 是原片起点，duration 是时间线上持续秒数，取源时长为 duration × speed。关键帧 time 相对片段起点。",
        "persistence": "每次编辑生成不可变版本。修改前可用 expected_revision 防止覆盖其他修改。restore_revision 另存恢复。只读素材，源文件需保留。",
        "batch_example": [
            {
                "kind": "video",
                "name": "主轨",
                "clips": [{"path": "F:/Media/A.mp4", "source_start": 3, "start": 0, "duration": 5}],
            },
            {
                "kind": "text",
                "name": "字幕",
                "clips": [
                    {
                        "start": 1,
                        "duration": 2,
                        "text": "标题",
                        "style": {"size": 7, "color": "#FFFFFF"},
                    }
                ],
            },
        ],
        "transform": sorted(TRANSFORM),
        "style": sorted(STYLE),
        "keyframes": sorted(PROPS),
        "effects": {k: sorted(v) for k, v in EFFECTS.items()},
        "constraints": "不读取外部剪映工程，不调用剪映 Agent，不下载素材。草稿、交换包与本地预览对原生效果的支持不同，逐项检查 warnings。",
    }


@tool
def parse_media_info(path: str) -> dict[str, Any]:
    """ffprobe 探测本地绝对路径的媒体信息，保留真实时长。"""
    return media.probe(path)


@tool
def analyze_silence(
    path: str, threshold_db: float = -38, min_silence: float = 0.45, padding: float = 0.08
) -> dict[str, Any]:
    """分析静音区与建议保留区间（秒），不改变素材。"""
    return media.silence(path, threshold_db, min_silence, padding)


@tool
def create_draft(
    name: str, width: int = 1920, height: int = 1080, fps: int = 30, tracks: list[dict] | None = None
) -> dict[str, Any]:
    """创建本地 BOOX 工程，可一次提交全部轨道。tracks 每项为 {kind,name,clips:[{start,duration,path 或 text}]}。具体结构见 rules。"""
    p = {
        "id": ident("p"),
        "name": name,
        "width": width,
        "height": height,
        "fps": fps,
        "revision": 0,
        "tracks": copy.deepcopy(tracks or []),
    }
    result = save(p, "create")
    result["track_ids"] = {t["name"]: t["id"] for t in p["tracks"]}
    return result


@tool
def list_projects(limit: int = 30, offset: int = 0) -> dict[str, Any]:
    """列出本地 BOOX 工程。不会遍历剪映草稿。"""
    if not 1 <= limit <= 200 or offset < 0:
        raise ValueError("Use limit 1–200 and offset >= 0")
    with closing(db()) as con:
        rows = con.execute(
            """SELECT data FROM versions v WHERE rev=(SELECT max(rev) FROM versions w WHERE w.id=v.id)
                            ORDER BY v.rowid DESC LIMIT ? OFFSET ?""",
            (limit + 1, offset),
        ).fetchall()
    return {
        "projects": [summary(json.loads(r[0])) for r in rows[:limit]],
        "has_more": len(rows) > limit,
    }


@tool
def get_project(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """查询 BOOX 时间线和所有轨道、片段 ID。可读取指定历史版本。"""
    return load(project_id, revision)


@tool
def revision_history(project_id: str, limit: int = 40) -> dict[str, Any]:
    """返回最近修改记录，时间为 UTC。"""
    with closing(db()) as con:
        rows = con.execute(
            "SELECT rev,description,created FROM versions WHERE id=? ORDER BY rev DESC LIMIT ?",
            (project_id, max(1, min(limit, 250))),
        ).fetchall()
    return {"revisions": [{"revision": r, "action": d, "utc": c} for r, d, c in rows]}


@tool
def restore_revision(
    project_id: str, revision: int, expected_revision: int | None = None
) -> dict[str, Any]:
    """从指定版本恢复，新建版本，保留全部历史。"""
    p = load(project_id, revision)
    p["revision"] = load(project_id)["revision"]
    return save(p, f"restore {revision}", expected_revision)


@tool
def create_track(
    project_id: str,
    kind: Literal["video", "audio", "text"],
    name: str,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """添加命名轨道并返回 track_id。后加的视频轨叠在上方，文字位于最上层。"""
    p = load(project_id)
    t = {"kind": kind, "name": name, "clips": []}
    p["tracks"].append(t)
    return {**save(p, f"track {name}", expected_revision), "track_id": t["id"]}


def _add_many(pid, track_id, clips, expected, kind=None):
    p = load(pid)
    t = track_of(p, track_id)
    if kind and t["kind"] != kind:
        raise ValueError(f"Expected {kind} track")
    added = copy.deepcopy(clips)
    if not added:
        raise ValueError("No clips to add")
    t["clips"].extend(added)
    out = save(p, f"add {len(added)} → {t['name']}", expected)
    out["clip_ids"] = [c["id"] for c in added]
    if len(added) == 1:
        out["clip_id"] = added[0]["id"]
    return out


@tool
def add_segments(
    project_id: str, track_id: str, clips: list[dict], expected_revision: int | None = None
) -> dict[str, Any]:
    """向同轨批量添加片段，每项含 start、duration 和 path 或 text，可含 transform、style、effects、keyframes。失败不写入。"""
    return _add_many(project_id, track_id, clips, expected_revision)


@tool
def add_video_segment(
    project_id: str,
    track_id: str,
    path: str,
    start: float,
    duration: float | None = None,
    source_start: float = 0,
    speed: float = 1,
    volume: float = 1,
    transform: dict | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """添加视频或静态图片。duration 为输出秒数，图片默认 3 秒。transform 可含 x,y,scale_x,scale_y,alpha,rotation。"""
    c = {
        "path": path,
        "start": start,
        "source_start": source_start,
        "speed": speed,
        "volume": volume,
        "transform": transform or {},
    }
    if duration is not None:
        c["duration"] = duration
    return _add_many(project_id, track_id, [c], expected_revision, "video")


@tool
def add_audio_segment(
    project_id: str,
    track_id: str,
    path: str,
    start: float,
    duration: float | None = None,
    source_start: float = 0,
    speed: float = 1,
    volume: float = 1,
    fade_in: float = 0,
    fade_out: float = 0,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """添加独立音频轨片段。参数单位为秒，音量 1 为原始音量。视频需先 extract_audio。"""
    c = {
        "path": path,
        "start": start,
        "duration": duration,
        "source_start": source_start,
        "speed": speed,
        "volume": volume,
        "fade_in": fade_in,
        "fade_out": fade_out,
    }
    return _add_many(project_id, track_id, [c], expected_revision, "audio")


@tool
def add_text_segment(
    project_id: str,
    track_id: str,
    text: str,
    start: float,
    duration: float,
    style: dict | None = None,
    transform: dict | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """添加可编辑文字。style 可含 size,color(#RRGGBB),bold,align,stroke_width 等。位置按半个画布归一化，y 向上为正。"""
    return _add_many(
        project_id,
        track_id,
        [
            {
                "text": text,
                "start": start,
                "duration": duration,
                "style": style or {},
                "transform": transform or {},
            }
        ],
        expected_revision,
        "text",
    )


@tool
def import_srt(
    project_id: str,
    track_id: str,
    path: str,
    offset: float = 0,
    style: dict | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """解析 UTF-8、带 BOM 的 UTF-16 或 GB18030 SRT 字幕，每条作为单独可编辑的文字片段。"""
    clips = media.read_srt(path, offset)
    for c in clips:
        c["style"] = style or {}
    return _add_many(project_id, track_id, clips, expected_revision, "text")


@tool
def rough_cut(
    project_id: str,
    track_id: str,
    path: str,
    start: float = 0,
    threshold_db: float = -38,
    min_silence: float = 0.45,
    padding: float = 0.08,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """按静音区自动粗剪视频或音频，连续排入指定轨。保留原素材，无语义识别。"""
    info = media.silence(path, threshold_db, min_silence, padding)
    p = load(project_id)
    kind = track_of(p, track_id)["kind"]
    if kind not in ("video", "audio"):
        raise ValueError("Use a video or audio track")
    cursor = sec(start)
    clips = []
    length = media.probe(path).get(kind + "_duration") or info["duration"]
    for cut in info["kept"]:
        d = min(cut["duration"], length - cut["source_start"])
        if d < 1 / p["fps"]:
            continue
        clips.append(
            {"path": path, "start": cursor, "source_start": cut["source_start"], "duration": d}
        )
        cursor = sec(cursor + d)
    if not clips:
        raise ValueError("No audible portion survived. Adjust threshold_db.")
    return {
        **_add_many(project_id, track_id, clips, expected_revision, kind),
        "kept_seconds": round(cursor - start, 6),
    }


@tool
def edit_timeline(
    project_id: str, operations: list[dict], expected_revision: int | None = None
) -> dict[str, Any]:
    """原子批量操作。每项含 op 和 clip_id。update 用 patch 替换字段，remove 移除，move 用 track_id 和 start，split 用 at（时间线绝对秒）。仅影响 BOOX 新版本。"""
    p = load(project_id)
    created = []
    if not operations:
        raise ValueError("Empty edit")
    for a in operations:
        t, c = clip_of(p, a["clip_id"])
        op = a["op"]
        if op == "update":
            if not a.get("patch") or "id" in a["patch"]:
                raise ValueError("Use a nonempty patch without id")
            c.update(copy.deepcopy(a["patch"]))
        elif op == "remove":
            t["clips"].remove(c)
        elif op == "move":
            target = track_of(p, a.get("track_id", t["id"]))
            if target["kind"] != t["kind"]:
                raise ValueError("Track types differ")
            t["clips"].remove(c)
            target["clips"].append(c)
            c["start"] = sec(a.get("start", c["start"]))
        elif op == "split":
            if c.get("keyframes") or c.get("effects") or c.get("fade_in") or c.get("fade_out"):
                raise ValueError("Split plain clips before adding fades, keyframes or effects")
            right = copy.deepcopy(c)
            right["id"] = ident("c")
            right["start"] = sec(a["at"])
            delta = right["start"] - c["start"]
            if not 0 < delta < c["duration"]:
                raise ValueError("Split must be inside clip")
            if "path" in c and not c.get("image"):
                right["source_start"] = sec(c["source_start"] + delta * c["speed"])
            right["duration"] = sec(c["duration"] - delta)
            c["duration"] = sec(delta)
            t["clips"].append(right)
            created.append(right["id"])
        else:
            raise ValueError(f"Unknown op {op}")
    return {**save(p, f"edit × {len(operations)}", expected_revision), "new_clip_ids": created}


@tool
def replace_material(
    project_id: str, source_path: str, new_path: str, expected_revision: int | None = None
) -> dict[str, Any]:
    """批量替换本工程引用的素材。检查所有片段区间，不改源文件。"""
    p = load(project_id)
    n = 0
    for t in p["tracks"]:
        for c in t["clips"]:
            if "path" in c and Path(c["path"]) == Path(source_path):
                c["path"] = new_path
                n += 1
    if not n:
        raise ValueError("No matching clip")
    return {**save(p, "replace material", expected_revision), "replaced": n}


@tool
def set_keyframes(
    project_id: str,
    clip_id: str,
    frames: list[dict],
    replace: bool = False,
    expected_revision: int | None = None,
    easing: Literal["linear", "ease_in", "ease_out", "ease_in_out"] = "linear",
) -> dict[str, Any]:
    """批量视频或音频关键帧。每项含 property、time（片段内秒数）、value。相同属性同一时刻更新。replace=true 整组替换。缓动按项目帧率采样，每段最多 60 步。"""
    p = load(project_id)
    _, c = clip_of(p, clip_id)
    curves = {
        "ease_in": lambda t: t * t,
        "ease_out": lambda t: t * (2 - t),
        "ease_in_out": lambda t: t * t * (3 - 2 * t),
    }
    if easing != "linear":
        if easing not in curves:
            raise ValueError("Unknown curve")
        groups = {}
        for k in frames:
            groups.setdefault(k["property"], {})[sec(k["time"])] = k["value"]
        frames = list(frames)
        for prop, values in groups.items():
            times = sorted(values)
            for a, b in itertools.pairwise(times):
                count = min(60, round((b - a) * p["fps"]))
                for i in range(1, count):
                    amount = curves[easing](i / count)
                    frames.append(
                        {
                            "property": prop,
                            "time": sec(a + (b - a) * i / count),
                            "value": round(values[a] + (values[b] - values[a]) * amount, 8),
                        }
                    )
    by_key = {
        (k["property"], sec(k["time"])): k
        for k in ([] if replace else c.get("keyframes", [])) + copy.deepcopy(frames)
    }
    c["keyframes"] = list(by_key.values())
    return save(p, "keyframes", expected_revision)


@tool
def add_audio_fade(
    project_id: str, clip_id: str, fade_in: float, fade_out: float, expected_revision: int | None = None
) -> dict[str, Any]:
    """设置音频片段的淡入淡出秒数。"""
    return edit_timeline(
        project_id,
        [{"op": "update", "clip_id": clip_id, "patch": {"fade_in": fade_in, "fade_out": fade_out}}],
        expected_revision,
    )


@tool
def find_effects_by_type(
    category: str = "all", keyword: str = "", limit: int = 30, vip: bool | None = None
) -> dict[str, Any]:
    """查询草稿库资源，按类别、名称、会员标记筛选。结果不能保证本机已下载或账号具备权益。"""
    from .native import list_resources

    return list_resources(category, keyword, limit, vip)


@tool
def add_effect(
    project_id: str,
    clip_id: str,
    kind: Literal[
        "animation", "transition", "mask", "filter", "background", "video_effect", "audio_effect"
    ],
    name: str,
    params: dict | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """添加资源效果。animation 用 phase 与 duration，transition 用 duration，filter 用 intensity，mask 用 size/feather，background 用 color/blur，画面与音频特效用 values。"""
    p = load(project_id)
    _t, c = clip_of(p, clip_id)
    c.setdefault("effects", []).append({"kind": kind, "name": name, "params": params or {}})
    return save(p, "effect " + kind, expected_revision)


@tool
def validate_draft(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """导出前检查时间线、轨道冲突、关键帧及素材区间，不能替代剪映客户端实测。"""
    p = validate(load(project_id, revision), True)
    return {
        **summary(p),
        "valid": True,
        "media_files": len({c["path"] for t in p["tracks"] for c in t["clips"] if "path" in c}),
    }


def _fresh(p, suffix="", folder=None):
    root = folder or home() / "exports"
    root.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9_\-\u4e00-\u9fff]+", "-", p["name"]).strip("-")[:36] or "Project"
    dest = root / (f"BOOX-{slug}-v{p['revision']}-{ident('x')[2:10]}" + suffix)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(str(dest))
    return dest


def _publish(project_id, revision, install):
    from .native import export_native

    p = validate(load(project_id, revision), True)
    root = draft_root() if install else None
    if install and (not root or not root.is_dir()):
        raise ValueError("Set BOOX_DRAFT_ROOT to an existing Jianying local draft folder.")
    dest = _fresh(p, folder=root)
    out = export_native(p, dest)
    # Reading output is a separate check from the SDK's return value.
    doc = json.loads((dest / "draft_content.json").read_text(encoding="utf-8"))
    expected = sum(len(t["clips"]) for t in p["tracks"])
    actual = sum(len(t.get("segments", [])) for t in doc["tracks"])
    if doc["fps"] != p["fps"] or actual != expected:
        raise RuntimeError(
            f"Draft file validation failed at {dest}: {actual}/{expected} clips, {doc['fps']} fps"
        )
    return {
        **out,
        "revision": p["revision"],
        "in_draft_root": install,
        "structure_checked": True,
        "client_checked": False,
    }


@tool
def export_draft(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """生成新的本地可编辑剪映草稿文件夹并检查结构。保存在 BOOX 导出目录，引用原素材。"""
    return _publish(project_id, revision, False)


@tool
def install_draft(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """将独立新草稿写入剪映本地草稿目录，供剪映精修。不会覆盖现有草稿或改全局索引，需保留原素材。"""
    return _publish(project_id, revision, True)


@tool
def export_otioz(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """打包标准 OTIOZ 和媒体文件。字幕附 SRT 和标记，剪映专有扩展未保证，检查 warnings。"""
    from .otio import export_otioz as pack

    p = validate(load(project_id, revision), True)
    return pack(p, _fresh(p, ".otioz"))


@tool
def export_video(project_id: str, revision: int | None = None, review: bool = True) -> dict[str, Any]:
    """本地渲染 MP4 预览，默认附带可交互时间线 HTML。原生特效可能近似或跳过，检查 warnings。"""
    from .render import render_mp4

    p = validate(load(project_id, revision), True)
    dest = _fresh(p, ".mp4")
    result = render_mp4(p, dest)
    if review:
        from .review import export_review

        info = export_review(p, dest.with_suffix(".html"), dest)
        result["review"] = info["path"]
    return result


@tool
def export_srt(
    project_id: str, track_id: str | None = None, revision: int | None = None
) -> dict[str, Any]:
    """导出单条或所有文字轨为 UTF-8 SRT 文件。"""
    p = load(project_id, revision)
    clips = [
        c
        for t in p["tracks"]
        if t["kind"] == "text" and track_id in (None, t["id"])
        for c in t["clips"]
    ]
    if not clips:
        raise ValueError("No text clips matched")
    dest = _fresh(p, ".srt")
    with dest.open("x", encoding="utf-8") as fp:
        fp.write(media.srt_text(clips))
    return {"path": str(dest), "captions": len(clips)}


@tool
def extract_audio(path: str) -> dict[str, Any]:
    """分离视频的第一条音轨为本地 WAV。可用 add_audio_segment 独立混音。"""
    info = media.probe(path)
    if not info["has_audio"]:
        raise ValueError("No audio stream")
    dest = _fresh({"name": "Audio", "revision": 1}, ".wav")
    media.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-n",
            "-nostdin",
            "-protocol_whitelist",
            "file,pipe",
            "-i",
            info["path"],
            "-map",
            "0:a:0",
            "-c:a",
            "pcm_s16le",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(dest),
        ],
        600,
    )
    return media.probe(str(dest))


@tool
def detect_beats(path: str, min_interval: float = 0.28, sensitivity: float = 1.5) -> dict[str, Any]:
    """本地分析音频瞬态，返回候选卡点秒数。"""
    from .analysis import detect_beats as analyze

    return analyze(path, min_interval, sensitivity)


@tool
def detect_scenes(path: str, threshold: float = 0.32, min_interval: float = 0.5) -> dict[str, Any]:
    """本地检测视频场景变化，返回候选切点秒数。"""
    from .analysis import detect_scenes as analyze

    return analyze(path, threshold, min_interval)


@tool
def export_timeline(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """导出 BOOX 项目 JSON 清单，引用本机路径，不嵌入素材。"""
    p = load(project_id, revision)
    dest = _fresh(p, ".json")
    with dest.open("x", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
    return {"path": str(dest), "revision": p["revision"]}


@tool
def import_timeline(path: str, name: str | None = None) -> dict[str, Any]:
    """导入 BOOX 时间线 JSON，校验媒体后创建全新项目。不能读剪映私有工程文件。"""
    src = media.local(path, {".json"})
    if src.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("Timeline too large")
    data = json.loads(src.read_text(encoding="utf-8-sig"))
    return create_draft(
        name or data["name"], data["width"], data["height"], data["fps"], data["tracks"]
    )


@tool
def transcribe_audio(path: str, language: str = "zh-CN") -> dict[str, Any]:
    """使用 Windows 本机语音识别转写普通话，输出带时间的 segments。可校对后直接交给 add_segments 的文字轨。"""
    from .transcribe import transcribe

    return transcribe(path, language)


@tool
def auto_captions(
    project_id: str,
    track_id: str,
    path: str,
    offset: float = 0,
    language: str = "zh-CN",
    style: dict | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """把一个本地媒体文件离线转写为独立字幕。offset 是相对原文件的时间线偏移。剪过的媒体请先导出预览再识别。"""
    p = load(project_id)
    if track_of(p, track_id)["kind"] != "text":
        raise ValueError("Select a text track")
    result = transcribe_audio(path, language)
    clips = []
    for segment in result["segments"]:
        if segment["duration"] < 1 / p["fps"]:
            continue
        clips.append({**segment, "start": sec(segment["start"] + offset), "style": style or {}})
    if not clips:
        raise ValueError("No usable speech segments. No changes saved.")
    out = _add_many(
        project_id,
        track_id,
        clips,
        p["revision"] if expected_revision is None else expected_revision,
        "text",
    )
    return {
        **out,
        "language": language,
        "count": len(clips),
        "warnings": ["请人工校对识别文字和时间。"],
    }


@tool
def export_review(project_id: str, revision: int | None = None) -> dict[str, Any]:
    """只生成可交互时间线 HTML，不渲染视频。可在页面中载入本地预览。"""
    from .review import export_review as review

    p = validate(load(project_id, revision), True)
    return review(p, _fresh(p, ".html"))


@tool
def montage(
    project_id: str,
    track_id: str,
    paths: list[str],
    cuts: list[float],
    start: float = 0,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """按切点批量组接本地视频和图片。cuts 为递增秒数，含开始 0 和最后结束时间，须比 paths 多 1 项。每个镜头从素材开头截取。"""
    if not paths or len(cuts) != len(paths) + 1 or cuts[0] != 0:
        raise ValueError("Use one more cut than source files, starting at zero")
    clips = [
        {"path": path, "start": sec(start + cuts[i]), "duration": sec(cuts[i + 1] - cuts[i])}
        for i, path in enumerate(paths)
    ]
    return _add_many(project_id, track_id, clips, expected_revision, "video")
