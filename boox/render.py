"""Offline BOOX timeline renderer. Only FFmpeg handles encoded audio/video.

Clip-local clocks drive transforms and gain. Frames and audio blocks are streamed
so memory usage depends on simultaneous layers rather than timeline length.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

try:
    import numpy as np
    from PIL import (
        Image,
        ImageChops,
        ImageColor,
        ImageDraw,
        ImageEnhance,
        ImageFilter,
        ImageFont,
        ImageOps,
    )
except ImportError:
    np = None  # Let non-rendering MCP clients load without the MP4 dependencies.


_RATE = 48000
_FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-xerror"]
_LOCAL = ["-protocol_whitelist", "file,pipe", "-threads", "2"]
_WIN_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@contextmanager
def _stream(args, *, writing=False):
    """Send errors to a separate file so subprocess pipes cannot deadlock."""
    with TemporaryFile() as errors:
        proc = subprocess.Popen(
            [*_FFMPEG, *args],
            stderr=errors,
            creationflags=_WIN_FLAGS,
            stdin=subprocess.PIPE if writing else subprocess.DEVNULL,
            stdout=subprocess.DEVNULL if writing else subprocess.PIPE,
        )
        pipe = proc.stdin if writing else proc.stdout
        try:
            try:
                yield pipe
                pipe.close()
            except BrokenPipeError:
                if not writing:
                    raise
            if proc.wait():
                errors.seek(max(0, errors.tell() - 1800))
                raise RuntimeError("FFmpeg 渲染失败 " + errors.read().decode("utf-8", "replace"))
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            if not pipe.closed:
                pipe.close()


def _probe(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        check=False,
        capture_output=True,
        creationflags=_WIN_FLAGS,
        timeout=45,
    )
    if result.returncode:
        raise ValueError(f"无法读取媒体文件 {path} " + result.stderr.decode("utf-8", "replace")[-500:])
    return json.loads(result.stdout)


def _publish(src, dest):
    # Exclusive creation is enforced at publication, including racing renders.
    try:
        os.link(src, dest)
    except FileExistsError:
        raise
    except OSError:  # Some network drives and FAT volumes cannot hard-link.
        with src.open("rb") as reader:
            writer = dest.open("xb")
            try:
                with writer:
                    shutil.copyfileobj(reader, writer)
            except BaseException:
                dest.unlink(missing_ok=True)
                raise


def _curve(clip, key, t, default):
    """Piecewise linear animation with constant extension beyond the endpoints."""
    points = sorted((k["time"], k["value"]) for k in clip.get("keyframes", []) if k["property"] == key)
    if not points:
        return default
    times, values = zip(*points)
    return np.interp(t, times, values)


def _source(clip, offset=0):
    speed = clip.get("speed", 1)
    seek = clip.get("source_start", 0) + speed * offset
    duration = (clip["duration"] - offset) * speed
    return [*_LOCAL, "-ss", f"{seek:.9f}", "-t", f"{duration:.9f}", "-i", clip["path"]]


def _tempo(speed):
    # atempo above 2 can skip samples. Chain smaller ratios to retain dialogue.
    filters = []
    while speed > 2:
        filters.append("atempo=2")
        speed /= 2
    while speed < 0.5:
        filters.append("atempo=0.5")
        speed *= 2
    if speed != 1:
        filters.append(f"atempo={speed:.10f}")
    return ",".join(filters) or "anull"


def _mix(clips, dest, duration, warnings):
    """Mix float blocks into a sparse temporary stereo file, preserving gaps."""
    frames = math.ceil(_RATE * duration)
    with dest.open("x+b") as pcm:
        pcm.truncate(frames * 8)
        for clip in clips:
            start = round(_RATE * clip["start"])
            stop = min(frames, round(_RATE * (clip["start"] + clip["duration"])))
            cmd = [
                *_source(clip),
                "-map",
                "0:a:0",
                "-af",
                _tempo(clip.get("speed", 1)),
                "-ar",
                str(_RATE),
                "-ac",
                "2",
                "-f",
                "f32le",
                "pipe:1",
            ]
            pos = start
            with _stream(cmd) as pipe:
                while buf := pipe.read(_RATE * 8):
                    count = min(len(buf) // 8, stop - pos)
                    if count <= 0:
                        continue
                    t = np.arange(pos - start, pos - start + count) / _RATE
                    gain = _curve(clip, "volume", t, clip.get("volume", 1))
                    if fade := clip.get("fade_in"):
                        gain = gain * np.minimum(t / fade, 1)
                    if fade := clip.get("fade_out"):
                        gain = gain * np.clip((clip["duration"] - t) / fade, 0, 1)
                    signal = np.frombuffer(buf, "<f4", count * 2).reshape(-1, 2)
                    pcm.seek(pos * 8)
                    mixed = np.frombuffer(pcm.read(count * 8), "<f4").reshape(-1, 2).copy()
                    mixed += signal * np.asarray(gain).reshape(-1, 1)
                    pcm.seek(pos * 8)
                    pcm.write(mixed.tobytes())
                    pos += count
            if start == pos and stop > start:
                raise ValueError(f"选定区间没有可解码音频 {clip['path']}")
            if stop - pos > _RATE * 0.1:
                warnings.add(f"音轨长度小于片段时长，结尾补静音 {Path(clip['path']).name}")
        pcm.seek(0)
        # Apply a single gain to the whole mix only on overload. This avoids
        # clipped samples without changing dialogue-to-background ratios.
        peak = 1.0
        while buf := pcm.read(_RATE * 8):
            peak = max(peak, float(np.abs(np.frombuffer(buf, "<f4")).max()))
        if peak > 1:
            warnings.add(f"混音峰值超限，整体增益调整为 {1 / peak:.3f}")
        return 1 / peak


def _font(style, size, warnings):
    bold = bool(style.get("bold"))
    candidates = {
        "微软雅黑": "msyhbd.ttc" if bold else "msyh.ttc",
        "宋体": "simsun.ttc",
        "黑体": "simhei.ttf",
        "等线": "Dengb.ttf" if bold else "Deng.ttf",
        "Arial": "arialbd.ttf" if bold else "arial.ttf",
        "思源黑体": "Noto Sans SC Bold (TrueType).otf" if bold else "Noto Sans SC (TrueType).otf",
    }
    name = style.get("font") or "微软雅黑"
    name = {
        "Microsoft YaHei": "微软雅黑",
        "SimSun": "宋体",
        "SimHei": "黑体",
        "Noto Sans SC": "思源黑体",
    }.get(name, name)
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    if name not in candidates:
        warnings.add(f"本地渲染使用默认字体替代 {name}")
    choices = [
        folder / candidates.get(name, candidates["微软雅黑"]),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        folder / candidates["微软雅黑"],
    ]
    for choice in choices:
        if choice.is_file():
            return ImageFont.truetype(str(choice), size)
    warnings.add("未找到中文字体，部分字符可能缺失")
    return ImageFont.load_default(size=size)


def _caption(clip, canvas, warnings):
    """Rasterize a literal string without passing user text to filter syntax."""
    style = clip.get("style", {})
    px = max(8, round(min(canvas) * style.get("size", 6) / 100))
    font = _font(style, px, warnings)
    stroke = round(px * style.get("stroke_width", 0) / 500)
    spacing = round(px * style.get("letter_spacing", 0) / 100)
    leading = round(px * style.get("line_spacing", 0) / 100)
    line_height = sum(font.getmetrics())
    pad = max(2, px // 6 + stroke)
    lines = []
    lengths = []
    for paragraph in clip["text"].split("\n"):
        current = []
        x = 0
        for character in paragraph:
            advance = font.getlength(character)
            if current and x + advance > canvas[0] * 0.94 - 2 * pad:
                lines.append(current)
                lengths.append(x - spacing)
                x, current = 0, []
            current.append((character, x))
            x += max(1, advance + spacing)
        lines.append(current)
        lengths.append(max(0, x - spacing))
    step = max(1, line_height + leading)
    width = math.ceil(max(lengths)) + 2 * pad
    height = (len(lines) - 1) * step + line_height + 2 * pad
    if width * height > max(4 * canvas[0] * canvas[1], 2_000_000):
        raise ValueError("字幕过长，请拆分为多段")
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    if background := style.get("background_color"):
        color = ImageColor.getrgb(background)[:3] + (round(255 * style.get("background_alpha", 1)),)
        draw.rounded_rectangle((0, 0, width - 1, height - 1), pad, fill=color)
    alignment = {"left": 0, "right": 1}.get(style.get("align"), 0.5)
    fill = style.get("color", "#ffffff")
    for i, line in enumerate(lines):
        x = pad + alignment * (width - 2 * pad - lengths[i])
        y = pad + i * step
        for character, dx in line:
            draw.text(
                (x + dx, y),
                character,
                font=font,
                fill=fill,
                stroke_width=stroke,
                stroke_fill=style.get("stroke_color", "#000000"),
            )
        if style.get("underline"):
            draw.line(
                (x, y + font.getmetrics()[0] + 1, x + lengths[i], y + font.getmetrics()[0] + 1),
                fill,
                width=max(1, px // 18),
            )
    if style.get("italic"):
        image = image.transform(
            (width + round(height * 0.2), height),
            Image.Transform.AFFINE,
            (1, 0.2, -height * 0.2, 0, 1, 0),
            resample=Image.Resampling.BICUBIC,
        )
    return image


def _images(clip, canvas, fps, first, count, metadata, warnings):
    """Yield exactly count frames. Only open decoders for active segments."""
    if "text" in clip:
        still = _caption(clip, canvas, warnings)
        ratio = 1.0
    elif clip.get("image"):
        with Image.open(clip["path"]) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
            ratio = min(canvas[0] / image.width, canvas[1] / image.height)
            still = image.resize(
                tuple(max(1, round(n * ratio)) for n in image.size), Image.Resampling.LANCZOS
            )
    else:
        stream = next(s for s in metadata[clip["path"]] if s["codec_type"] == "video")
        w, h = stream["width"], stream["height"]
        if any(int(side.get("rotation", 0)) % 180 for side in stream.get("side_data_list", [])):
            w, h = h, w
        ratio = min(canvas[0] / w, canvas[1] / h)
        w, h = max(1, round(w * ratio)), max(1, round(h * ratio))
        source_fps = fps / clip.get("speed", 1)
        filters = f"fps={source_fps:.10f}:start_time=0:round=up,scale={w}:{h}:flags=bicubic"
        cmd = [
            *_source(clip, max(0, first / fps - clip["start"])),
            "-map",
            f"0:{stream['index']}",
            "-vf",
            filters,
            "-frames:v",
            str(count),
            "-pix_fmt",
            "rgba",
            "-threads",
            "2",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
        last = None
        with _stream(cmd) as pipe:
            for _ in range(count):
                buf = pipe.read(w * h * 4)
                if buf:
                    last = Image.frombytes("RGBA", (w, h), buf)
                elif last is None:
                    raise ValueError(f"选定区间没有可解码画面 {clip['path']}")
                else:
                    warnings.add(f"视频尾部不足，复用最后一帧 {Path(clip['path']).name}")
                yield last, ratio
        return
    for _ in range(count):
        yield still, ratio


def _mask(image, effect, warnings, ratio):
    params = effect.get("params", {})
    w, h = image.size
    # Native masks specify offsets in source pixels, unlike clip transforms.
    x = w / 2 + ratio * params.get("center_x", 0)
    y = h / 2 - ratio * params.get("center_y", 0)
    diameter = h * params.get("size", 0.5)
    name = effect["name"].lower()
    mask = Image.new("L", (w, h))
    draw = ImageDraw.Draw(mask)
    if "圆" in name or name in ("circle", "ellipse"):
        r = diameter / 2
        draw.ellipse((x - r, y - r, x + r, y + r), 255)
    elif "矩形" in name or name in ("rectangle", "rect"):
        a = w * params.get("rect_width", params.get("size", 0.5)) / 2
        b = diameter / 2
        draw.rounded_rectangle(
            (x - a, y - b, x + a, y + b), min(a, b) * params.get("round_corner", 0) / 100, 255
        )
    elif name in {"线性", "linear", "镜面", "mirror"}:
        angle = math.radians(params.get("rotation", 0))
        extent = w + h + abs(x) + abs(y)
        top, bottom = (-extent, 0) if name in {"线性", "linear"} else (-diameter / 2, diameter / 2)
        draw.polygon(
            [
                (
                    x + u * math.cos(angle) - v * math.sin(angle),
                    y + u * math.sin(angle) + v * math.cos(angle),
                )
                for u, v in [(-extent, top), (extent, top), (extent, bottom), (-extent, bottom)]
            ],
            255,
        )
    elif name in {"星形", "star"}:
        points = []
        for i in range(10):
            a = i * math.pi / 5
            r = diameter * (0.22 if i % 2 else 0.55)
            points.append((x + r * math.sin(a), y - r * math.cos(a) + 0.05 * diameter))
        draw.polygon(points, 255)
    elif name in {"爱心", "heart"}:
        points = []
        for i in range(128):
            a = i * math.tau / 128
            z = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
            points.append((x + diameter * 0.55 * math.sin(a) ** 3, y - diameter * (z + 2.5) / 29))
        draw.polygon(points, 255)
    else:
        warnings.add(f"MP4 已跳过不支持的蒙版 {effect['name']}")
        return image
    if (angle := params.get("rotation")) and name not in {"线性", "linear", "镜面", "mirror"}:
        mask = mask.rotate(-angle, center=(x, y), resample=Image.Resampling.BILINEAR)
    if blur := params.get("feather"):
        mask = mask.filter(ImageFilter.GaussianBlur(min(w, h) * blur / 500))
    if params.get("invert"):
        mask = ImageOps.invert(mask)
    output = image.copy()
    output.putalpha(ImageChops.multiply(mask, image.getchannel("A")))
    warnings.add(f"MP4 使用本地蒙版近似 {effect['name']}")
    return output


def _opacity(image, value):
    if value >= 1:
        return image
    out = image.copy()
    out.putalpha(image.getchannel("A").point(lambda v: v * max(0, value)))
    return out


def _transform(image, canvas, center, sx, sy, angle):
    """Inverse mapping keeps even extreme zooms bounded by the canvas."""
    cx, cy = center
    w, h = image.size
    if not angle and sx == sy == 1:
        return image, (round(cx - w / 2), round(cy - h / 2))
    if not sx or not sy:
        return None
    cosine, sine = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    dx = (abs(w * sx * cosine) + abs(h * sy * sine)) / 2
    dy = (abs(w * sx * sine) + abs(h * sy * cosine)) / 2
    x, y = max(0, math.floor(cx - dx)), max(0, math.floor(cy - dy))
    width = min(canvas[0], math.ceil(cx + dx)) - x
    height = min(canvas[1], math.ceil(cy + dy)) - y
    if width <= 0 or height <= 0:
        return None
    a, b, d, e = cosine / sx, sine / sx, -sine / sy, cosine / sy
    inverse = (a, b, w / 2 + a * (x - cx) + b * (y - cy), d, e, h / 2 + d * (x - cx) + e * (y - cy))
    return image.transform(
        (width, height), Image.Transform.AFFINE, inverse, resample=Image.Resampling.BILINEAR
    ), (x, y)


def _layers(clip, src, canvas, t, warnings, ratio):
    tr = clip.get("transform", {})
    x = _curve(clip, "position_x", t, tr.get("x", 0))
    y = _curve(clip, "position_y", t, tr.get("y", -0.72 if "text" in clip else 0))
    alpha = _curve(clip, "alpha", t, tr.get("alpha", 1))
    angle = _curve(clip, "rotation", t, tr.get("rotation", 0))
    scale = _curve(clip, "uniform_scale", t, None)
    sx = scale if scale is not None else _curve(clip, "scale_x", t, tr.get("scale_x", 1))
    sy = scale if scale is not None else _curve(clip, "scale_y", t, tr.get("scale_y", 1))
    if tr.get("flip_horizontal"):
        sx = -sx
    if tr.get("flip_vertical"):
        sy = -sy
    layers = []
    for prop, op in (
        ("brightness", ImageEnhance.Brightness),
        ("saturation", ImageEnhance.Color),
        ("contrast", ImageEnhance.Contrast),
    ):
        if value := _curve(clip, prop, t, 0):
            src = op(src).enhance(max(0, 1 + value))
    for effect in clip.get("effects", []):
        kind, name = effect["kind"], effect["name"]
        params = effect.get("params", {})
        if kind == "background":
            if name == "blur":
                thumb = tuple(max(1, k // 5) for k in canvas)
                backdrop = ImageOps.fit(src, thumb).filter(
                    ImageFilter.GaussianBlur(params.get("blur", 0.0625) * min(thumb) / 10)
                )
                backdrop = backdrop.resize(canvas, Image.Resampling.BILINEAR)
            else:
                backdrop = Image.new("RGBA", canvas, params.get("color", "#00000000"))
            layers.append((backdrop, (0, 0)))
        elif kind == "animation":
            duration = max(0.001, params.get("duration", 0.5))
            phase = params.get("phase", "in")
            if phase == "loop":
                weight = 0.5 - 0.5 * math.cos(math.tau * t / duration)
            else:
                elapsed = {"out": clip["duration"] - t, "group": min(t, clip["duration"] - t)}.get(
                    phase, t
                )
                weight = max(0, min(1, elapsed / duration))
            if "缩" in name or "放大" in name or "zoom" in name.lower():
                sx *= 0.75 + weight / 4
                sy *= 0.75 + weight / 4
            alpha *= weight
            warnings.add(f"MP4 使用基础动画近似 {name}")
        elif kind == "mask":
            src = _mask(src, effect, warnings, ratio)
        elif kind == "filter" and ("黑白" in name or name.lower() in {"grayscale", "mono"}):
            src = ImageEnhance.Color(src).enhance(1 - params.get("intensity", 100) / 100)
            warnings.add(f"MP4 使用灰度滤镜近似 {name}")
        elif kind != "transition":
            warnings.add(f"MP4 已跳过剪映原生效果 {name}")
    if alpha > 0:
        center = (canvas[0] * (1 + x) / 2, canvas[1] * (1 - y) / 2)
        if layer := _transform(src, canvas, center, sx, sy, angle):
            image, offset = layer
            layers.append((_opacity(image, alpha), offset))
    return layers


def _frame(seconds, fps):
    # Half-open ranges share their boundary even after decimal arithmetic.
    return math.ceil(seconds * fps - 1e-7)


def _track(track, canvas, fps, total, metadata, warnings):
    """Yield one list of positioned layers per output frame for this track."""
    cursor = 0
    previous, transition = [], None
    for clip in track["clips"]:
        first = _frame(clip["start"], fps)
        last = _frame(clip["start"] + clip["duration"], fps)
        if first < cursor:
            raise ValueError(f"同轨片段重叠 {clip['id']}")
        if first > cursor:
            previous, transition = [], None
            for _ in range(cursor, first):
                yield []
        cursor = last
        if first == last:
            warnings.add(f"片段没有覆盖输出采样帧 {clip['id']}")
            continue
        cached = None
        static = (
            (clip.get("image") or "text" in clip)
            and not clip.get("keyframes")
            and not any(e["kind"] == "animation" for e in clip.get("effects", []))
        )
        frames = _images(clip, canvas, fps, first, last - first, metadata, warnings)
        with closing(frames):
            for i, (image, ratio) in enumerate(frames, start=first):
                t = max(0, i / fps - clip["start"])
                if cached is None or not static:
                    cached = _layers(clip, image, canvas, t, warnings, ratio)
                # Dissolve a held outgoing frame without shortening the timeline.
                if previous and transition and t < transition:
                    fade = 1 - t / transition
                    yield cached + [(_opacity(im, fade), xy) for im, xy in previous]
                else:
                    previous = []
                    yield cached
        transition = None
        previous = []
        for effect in clip.get("effects", []):
            if effect["kind"] == "transition":
                transition = effect.get("params", {}).get("duration", 0.5)
                previous = cached
                warnings.add(f"MP4 在连续片段间用末帧叠化近似转场 {effect['name']}")
    for _ in range(cursor, total):
        yield []


def _encode(tracks, canvas, fps, total, metadata, warnings, pcm, gain, output):
    w, h = canvas
    cmd = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0"]
    if pcm.is_file():
        cmd += [
            "-f",
            "f32le",
            "-ar",
            str(_RATE),
            "-ac",
            "2",
            "-i",
            str(pcm),
            "-af",
            f"volume={gain:.10f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
        ]
    cmd += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "17",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-n",
        str(output),
    ]
    with ExitStack() as stack:
        readers = [
            stack.enter_context(closing(_track(t, canvas, fps, total, metadata, warnings)))
            for t in tracks
        ]
        stream = stack.enter_context(_stream(cmd, writing=True))
        for _ in range(total):
            frame = Image.new("RGB", canvas)
            for reader in readers:
                for layer, xy in next(reader):
                    frame.paste(layer, xy, layer.getchannel("A"))
            stream.write(frame.tobytes())
        for reader in readers:
            # Finish generator cleanup and check the final decoder's exit status.
            if next(reader, None) is not None:
                raise RuntimeError("轨道帧数超过工程时长")


def render_mp4(project: dict, dest: Path) -> dict:
    """Render a fresh H.264 MP4 without altering source media or an existing file."""
    dest = Path(dest).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"输出文件已存在 {dest}")
    if dest.suffix.lower() != ".mp4" or not dest.parent.is_dir():
        raise ValueError("请指定已存在目录下的新 .mp4 文件")
    if np is None:
        raise RuntimeError("渲染 MP4 需要安装 numpy 和 Pillow")
    if not all(shutil.which(binary) for binary in ("ffmpeg", "ffprobe")):
        raise RuntimeError("请将 ffmpeg 和 ffprobe 加入 PATH")
    canvas = (project["width"], project["height"])
    fps = project["fps"]
    if any(n < 2 or n % 2 for n in canvas) or fps <= 0:
        raise ValueError("MP4 画布宽高须为正偶数，帧率须为正数")
    tracks = project["tracks"]
    visual = [t for kind in ("video", "text") for t in tracks if t["kind"] == kind]
    metadata, warnings, sound = {}, set(), []
    end = 0
    for track in tracks:
        for clip in track["clips"]:
            end = max(end, clip["start"] + clip["duration"])
            if (
                not all(
                    math.isfinite(v) for v in (clip["start"], clip["duration"], clip.get("speed", 1))
                )
                or clip["start"] < 0
                or clip["duration"] <= 0
                or clip.get("speed", 1) <= 0
            ):
                raise ValueError(f"无效的片段时间或速度 {clip['id']}")
            if track["kind"] == "text":
                continue
            path = clip["path"]
            if not Path(path).is_absolute() or not Path(path).is_file():
                raise ValueError(f"需要本地媒体文件的绝对路径 {path}")
            if clip.get("image"):
                continue
            if path not in metadata:
                metadata[path] = [
                    s
                    for s in _probe(path)["streams"]
                    if not s.get("disposition", {}).get("attached_pic")
                ]
            kinds = {s["codec_type"] for s in metadata[path]}
            if track["kind"] not in kinds:
                raise ValueError(f"素材缺少所需的 {track['kind']} 流 {path}")
            if "audio" in kinds and (
                clip.get("volume", 1)
                or any(k["property"] == "volume" for k in clip.get("keyframes", []))
            ):
                sound.append(clip)
            for effect in clip.get("effects", []):
                if effect["kind"] == "audio_effect":
                    warnings.add(f"MP4 已跳过剪映原生效果 {effect['name']}")
    total = _frame(end, fps)
    if total <= 0:
        raise ValueError("空工程无法渲染")
    with TemporaryDirectory(dir=dest.parent, prefix=".boox-render-") as folder:
        pcm, output = Path(folder) / "mix.f32", Path(folder) / "render.mp4"
        gain = _mix(sound, pcm, total / fps, warnings) if sound else 1
        _encode(visual, canvas, fps, total, metadata, warnings, pcm, gain, output)
        streams = _probe(output)["streams"]
        video = next((s for s in streams if s["codec_type"] == "video"), {})
        if int(video.get("nb_frames", -1)) != total or (
            sound and not any(s["codec_type"] == "audio" for s in streams)
        ):
            raise RuntimeError("MP4 校验失败，帧数或音轨不正确")
        _publish(output, dest)
    return {
        "path": str(dest),
        "warnings": sorted(warnings),
        "duration": total / fps,
        "frames": total,
        "fps": fps,
        "width": canvas[0],
        "height": canvas[1],
        "has_audio": bool(sound),
    }
