"""BOOX v1 timeline. Edits are validated together before an immutable revision is saved."""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from .media import probe, sec

PROPS = {
    "position_x",
    "position_y",
    "rotation",
    "scale_x",
    "scale_y",
    "uniform_scale",
    "alpha",
    "saturation",
    "contrast",
    "brightness",
    "volume",
}
EFFECTS = {
    "video": {"transition", "animation", "filter", "mask", "background", "video_effect"},
    "text": {"animation"},
    "audio": {"audio_effect"},
}
STYLE = {
    "size",
    "color",
    "font",
    "bold",
    "italic",
    "underline",
    "align",
    "stroke_color",
    "stroke_width",
    "background_color",
    "background_alpha",
    "letter_spacing",
    "line_spacing",
}
TRANSFORM = {"x", "y", "scale_x", "scale_y", "rotation", "alpha", "flip_horizontal", "flip_vertical"}
FIELDS = {
    "video": {"transform", "path", "source_start", "speed", "volume", "image"},
    "audio": {"path", "source_start", "speed", "volume", "fade_in", "fade_out"},
    "text": {"text", "transform", "style"},
}


def home():
    return (
        Path(os.environ.get("BOOX_HOME") or Path(__file__).resolve().parents[1] / "data")
        .expanduser()
        .resolve()
    )


def ident(prefix):
    return prefix + "_" + uuid.uuid4().hex[:16]


def label(v, maximum=96):
    if not isinstance(v, str) or not v.strip() or len(v) > maximum or "\0" in v:
        raise ValueError(f"Expected nonempty text up to {maximum} characters")
    return v.strip()


def number(v, lo, hi):
    if (
        isinstance(v, bool)
        or not isinstance(v, (int, float))
        or not math.isfinite(v)
        or not lo <= v <= hi
    ):
        raise ValueError(f"Expected a number in [{lo}, {hi}], got {v!r}")
    return v


def allowed(obj, keys):
    if not isinstance(obj, dict):
        raise TypeError("Expected an object")
    if diff := obj.keys() - set(keys):
        raise ValueError("Unexpected fields: " + ", ".join(sorted(diff)))


def fid(obj, seen, prefix):
    if "id" not in obj:
        obj["id"] = ident(prefix)
    key = obj["id"]
    if not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,80}", key) or key in seen:
        raise ValueError(f"Invalid or duplicate ID: {key}")
    seen.add(key)


def mapping(key, params):
    allowed(params, STYLE if key == "style" else TRANSFORM)
    for k, v in params.items():
        if k.endswith("color"):
            if not isinstance(v, str) or not re.fullmatch("#[0-9a-fA-F]{6}", v):
                raise ValueError(f"{k} needs #RRGGBB")
        elif k == "align":
            if v not in ("left", "center", "right"):
                raise ValueError("Bad text alignment")
        elif k == "font":
            label(v)
        elif k.startswith("flip_") or k in {"bold", "italic", "underline"}:
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be boolean")
        elif k in {"alpha", "background_alpha"}:
            number(v, 0, 1)
        elif k == "stroke_width":
            number(v, 0, 100)
        elif k == "size":
            number(v, 0.1, 300)
        elif k in {"scale_x", "scale_y"}:
            number(v, 0.001, 32)
        else:
            number(v, -10000, 10000)


def validate_clip(c, kind, fps, seen):
    allowed(c, FIELDS[kind] | {"id", "start", "duration", "keyframes", "effects"})
    fid(c, seen, "c")
    c["start"] = sec(c.get("start", 0))
    if kind == "text":
        label(c.get("text"), 20000)
    else:
        data = probe(c["path"])
        c["path"] = data["path"]
        if not data["has_" + kind]:
            raise ValueError(f"{data['path']} has no {kind} stream")
        if kind == "audio" and data["has_video"]:
            raise ValueError("Use extract_audio first for video files")
        if kind == "video":
            c["image"] = data["image"]
        c["volume"] = number(c.get("volume", 1), 0, 20)
        c["speed"] = number(c.get("speed", 1), 0.05, 32)
        c["source_start"] = sec(c.get("source_start", 0))
        if data["image"]:
            if c["source_start"] or c["speed"] != 1:
                raise ValueError("Image clips cannot seek or change speed")
            c.setdefault("duration", 3)
        else:
            length = data[kind + "_duration"] or data["duration"]
            if length is None:
                raise ValueError("Unknown media duration")
            if c.get("duration") is None:
                c["duration"] = (length - c["source_start"]) / c["speed"]
            end = c["source_start"] + sec(c["duration"]) * c["speed"]
            if end > length + 0.0001:
                raise ValueError(f"Source ends at {length}s but {c['id']} requests {end:g}s")
    if c.get("duration") is None:
        raise ValueError("duration is required")
    d = c["duration"] = sec(c["duration"])
    if d < 0.0005 or (kind != "audio" and d * fps < 0.9999):
        raise ValueError("Clip too short for this frame rate")
    if kind == "audio":
        for key in ("fade_in", "fade_out"):
            if key in c:
                c[key] = sec(c[key])
        if c.get("fade_in", 0) + c.get("fade_out", 0) > d + 0.000001:
            raise ValueError("Audio fades exceed duration")
    for key in ("style", "transform"):
        if key in c:
            mapping(key, c[key])
    keys = set()
    for frame in c.get("keyframes", []):
        allowed(frame, {"property", "time", "value"})
        prop = frame["property"]
        if prop not in (PROPS if kind == "video" else {"volume"} if kind == "audio" else set()):
            raise ValueError(f"Invalid {kind} keyframe {prop}")
        t = frame["time"] = sec(frame["time"])
        if t > d or (prop, t) in keys:
            raise ValueError(f"Duplicate or out-of-range keyframe {prop}@{t}")
        keys.add((prop, t))
        bounds = {
            "alpha": (0, 1),
            "volume": (0, 20),
            "brightness": (-1, 1),
            "contrast": (-1, 1),
            "saturation": (-1, 1),
        }
        number(frame["value"], *bounds.get(prop, (0.001, 32) if "scale" in prop else (-10000, 10000)))
    props = {s for s, _ in keys}
    if "uniform_scale" in props and {"scale_x", "scale_y"} & props:
        raise ValueError("Use uniform or per-axis scale, not both")
    if keys:
        c["keyframes"].sort(key=lambda f: (f["time"], f["property"]))
    unique = set()
    for effect in c.get("effects", []):
        allowed(effect, {"kind", "name", "params"})
        e = effect["kind"]
        if e not in EFFECTS[kind]:
            raise ValueError(f"Invalid {kind} effect {e}")
        label(effect["name"])
        params = effect.setdefault("params", {})
        fields = {
            "transition": "duration",
            "animation": "duration phase",
            "filter": "intensity",
            "mask": "center_x center_y size rotation feather invert rect_width round_corner",
            "background": "blur color",
            "video_effect": "category values",
            "audio_effect": "category values",
        }
        allowed(params, fields[e].split())
        if e in ("transition", "mask", "background") and e in unique:
            raise ValueError(f"Duplicate {e}")
        unique.add(e)
        if "duration" in params:
            params["duration"] = sec(params["duration"])
            number(params["duration"], 0.000001, d)
        if e == "animation" and params.get("phase", "in") not in (
            "in",
            "out",
            "loop" if kind == "text" else "group",
        ):
            raise ValueError("Invalid animation phase")
        if e == "background":
            if effect["name"] not in ("color", "blur"):
                raise ValueError("Background name must be color or blur")
            if "color" in params and not re.fullmatch(r"#[0-9a-fA-F]{8}", params["color"]):
                raise ValueError("Use #RRGGBBAA")
        for k in ("feather", "round_corner", "intensity", "blur"):
            if k in params:
                number(params[k], 0, 1 if k == "blur" else 100)
        for k in ("center_x", "center_y", "size", "rotation", "rect_width"):
            if k in params:
                number(params[k], 0 if k in ("size", "rect_width") else -100000, 100000)
        if "invert" in params and not isinstance(params["invert"], bool):
            raise ValueError("invert must be boolean")
        for x in params.get("values", []):
            if x is not None:
                number(x, 0, 100)


def validate(project, exporting=False):
    label(project["name"])
    for field, lo, hi in [("width", 2, 8192), ("height", 2, 8192), ("fps", 1, 120)]:
        x = project[field]
        if type(x) != int or not lo <= x <= hi or (field != "fps" and x % 2):
            raise ValueError(f"Invalid {field} (use even canvas dimensions and integer fps)")
    names = set()
    seen = set()
    total = 0
    for track in project["tracks"]:
        allowed(track, {"id", "kind", "name", "clips"})
        fid(track, seen, "t")
        kind = track["kind"]
        if kind not in FIELDS:
            raise ValueError("Track kind must be video, audio or text")
        name = track["name"] = label(track["name"])
        if name in names:
            raise ValueError("Duplicate track name: " + name)
        names.add(name)
        clips = track.setdefault("clips", [])
        if not isinstance(clips, list):
            raise TypeError("clips must be an array")
        for c in clips:
            validate_clip(c, kind, project["fps"], seen)
        clips.sort(key=lambda x: x["start"])
        total += len(clips)
        for i, c in enumerate(clips):
            end = c["start"] + c["duration"]
            nxt = clips[i + 1] if i + 1 < len(clips) else None
            if nxt and end > nxt["start"] + 0.0000005:
                raise ValueError(
                    f"Overlap on {name}: {c['id']} / {nxt['id']}. Use another track for overlays."
                )
            if exporting:
                for e in c.get("effects", []):
                    if e["kind"] == "transition" and (
                        not nxt
                        or abs(end - nxt["start"]) > 0.000001
                        or e["params"].get("duration", 0) > nxt["duration"]
                    ):
                        raise ValueError(
                            f"Transition on {c['id']} requires an adjacent clip of sufficient length"
                        )
    if exporting and not total:
        raise ValueError("No clips to export")
    return project


def summary(p):
    clips = [c for t in p["tracks"] for c in t["clips"]]
    return {
        "project_id": p["id"],
        "revision": p["revision"],
        "name": p["name"],
        "tracks": len(p["tracks"]),
        "clips": len(clips),
        "duration": round(max((c["start"] + c["duration"] for c in clips), default=0), 6),
    }


def db():
    home().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(home() / "boox.sqlite", timeout=20)
    con.execute("""CREATE TABLE IF NOT EXISTS versions (
            id TEXT, rev INTEGER, description TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, data TEXT,
            PRIMARY KEY(id, rev))""")
    return con


def load(pid, revision=None):
    with closing(db()) as con:
        if revision is None:
            row = con.execute(
                "SELECT data FROM versions WHERE id=? ORDER BY rev DESC LIMIT 1", (pid,)
            ).fetchone()
        else:
            row = con.execute(
                "SELECT data FROM versions WHERE id=? AND rev=?", (pid, revision)
            ).fetchone()
    if not row:
        raise ValueError("Unknown BOOX project/revision. Use list_projects or revision_history.")
    return json.loads(row[0])


def save(p, description, expected=None):
    if expected is not None and p["revision"] != expected:
        raise ValueError("Stale revision. Refresh get_project first.")
    validate(p)
    p["revision"] += 1
    with closing(db()) as con, con:
        try:
            con.execute(
                "INSERT INTO versions(id,rev,description,data) VALUES (?,?,?,?)",
                (
                    p["id"],
                    p["revision"],
                    description,
                    json.dumps(p, ensure_ascii=False, allow_nan=False),
                ),
            )
        except sqlite3.IntegrityError as err:
            raise ValueError("Concurrent edit. Refresh get_project and retry.") from err
    return summary(p)


def track_of(p, key):
    for t in p["tracks"]:
        if t["id"] == key:
            return t
    raise ValueError(f"Unknown track {key}")


def clip_of(p, key):
    for t in p["tracks"]:
        for c in t["clips"]:
            if c["id"] == key:
                return t, c
    raise ValueError(f"Unknown clip {key}")
