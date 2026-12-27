"""BOOX sample. Two original parametric motion studies and non-musical test clicks."""

import json
import math
import os
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from boox import api
from boox.engine import home, ident

W, H, F = 1280, 720, 30


@lru_cache(None)
def font(face, size):
    return ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / face), size)


def encode(path, n):
    base = (11, 17, 26) if not n else (20, 14, 26)
    accent = (136, 255, 206) if not n else (255, 169, 113)
    secondary = (53, 124, 249) if not n else (225, 58, 113)
    # A wire sculpture rotating about its vertical axis, projected with perspective.
    t = np.linspace(0, np.pi * 2, 110)
    circle = np.stack((np.cos(t), np.sin(t)), axis=0)
    p = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-n",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(F),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        stdin=subprocess.PIPE,
    )
    try:
        for i in range(4 * F):
            f = i / (4 * F)
            im = Image.new("RGB", (W * 2, H * 2), base)
            a = ImageDraw.Draw(im)

            def txt(x, y, s, face, size, color, draw=a):
                draw.text((x * 2, y * 2), s, font=font(face, size * 2), fill=color, anchor="lt")

            for x in range(65, W - 45, 32):
                for y in range(76, H - 55, 32):
                    a.ellipse((x * 2, y * 2, x * 2 + 2, y * 2 + 2), fill=(36, 43, 51))
            angle = f * 2.8 + n
            ell = []
            for j in range(85):
                z = j / 84
                phi = angle + z * math.pi * (1.75 if not n else 2.65)
                r = 120 + 45 * math.sin(z * math.pi)
                m = np.array(
                    [[math.cos(phi) * 0.65, -math.sin(phi)], [math.sin(phi) * 0.65, math.cos(phi)]]
                )
                v = m @ (circle * r)
                u = z * 2 * math.pi + 0.52 * angle
                x = 916 + 146 * math.cos(u)
                y = 344 + 115 * math.sin(u) if not n else 344 + 93 * math.sin(2 * u)
                depth = math.cos(u + angle)
                v *= 0.84 + 0.16 * depth
                v[0] += x
                v[1] += y
                hue = 0.5 + 0.5 * math.sin(u + 0.63 * angle)
                col = tuple(
                    round((a * hue + b * (1 - hue)) * (0.72 + 0.28 * depth))
                    for a, b in zip(accent, secondary)
                )
                ell.append((depth, [tuple(pt) for pt in np.rint(v.T * 2).astype(int)], col))
            for depth, pts, color in sorted(ell, key=lambda v: v[0]):
                a.line(pts, fill=color, width=3 if depth < 0 else 4, joint="curve")
            mono = "consola.ttf"
            a.rectangle((132, 128, 151, 147), fill=accent)
            txt(91, 62, "BOOX    /    MOTION STUDIES", mono, 16, (204, 211, 220))
            txt(1111, 62, f"{n + 1:02}   /   02", mono, 16, (204, 211, 220))
            txt(63, 219, "BOOX" if n == 0 else "FORM", "arialbd.ttf", 154, (247, 249, 244))
            txt(74, 397, "01    ORBIT" if not n else "02    WAVE", mono, 27, accent)
            a.line((150, 928, 864, 928), fill=(65, 71, 82), width=2)
            a.line((150, 928, 150 + int(714 * f), 928), fill=accent, width=4)
            txt(74, 494, f"FRAME  {n * 120 + i:03}      /      240", mono, 15, (166, 171, 181))
            p.stdin.write(im.resize((W, H), Image.Resampling.LANCZOS).tobytes())
    finally:
        p.stdin.close()
    if p.wait():
        raise RuntimeError("Couldn't generate test footage")


def main():
    dest = home() / "media" / ident("study")
    dest.mkdir(parents=True)
    for i in range(2):
        encode(dest / f"study_{i + 1}.mp4", i)
    # Short filtered noise transients exercise fades, trimming and mixing.
    rng = np.random.default_rng(812)
    samples = np.zeros(8 * 48000)
    for pos, length in [(0.18, 0.18), (3.72, 0.49), (4.3, 0.1), (7.75, 0.14)]:
        total = int(48000 * length)
        sound = np.convolve(rng.normal(size=total), np.ones(12) / 12, mode="same") * np.hanning(total)
        samples[round(pos * 48000) : round(pos * 48000) + total] = sound * 0.33
    wav = dest / "switch.wav"
    with wave.open(str(wav), "wb") as f:
        f.setparams((1, 2, 48000, 0, "NONE", ""))
        f.writeframes((samples * 32767).astype("<i2").tobytes())
    p = api.create_draft(
        "Demo",
        W,
        H,
        F,
        [
            {
                "name": "主画面",
                "kind": "video",
                "clips": [
                    {
                        "id": "orbit",
                        "path": str(dest / "study_1.mp4"),
                        "start": 0,
                        "duration": 4,
                        "keyframes": [
                            {"property": "uniform_scale", "time": 0, "value": 1},
                            {"property": "uniform_scale", "time": 3.95, "value": 1.035},
                        ],
                    },
                    {
                        "id": "wave",
                        "path": str(dest / "study_2.mp4"),
                        "start": 4,
                        "duration": 4,
                        "keyframes": [
                            {"property": "uniform_scale", "time": 0, "value": 1.035},
                            {"property": "uniform_scale", "time": 3.95, "value": 1},
                        ],
                    },
                ],
            },
            {
                "name": "声音",
                "kind": "audio",
                "clips": [
                    {
                        "id": "sound",
                        "path": str(wav),
                        "start": 0,
                        "duration": 8,
                        "volume": 0.8,
                        "fade_in": 0.08,
                        "fade_out": 0.15,
                    }
                ],
            },
            {
                "name": "中文字幕",
                "kind": "text",
                "clips": [
                    {
                        "id": "title1",
                        "text": "轨道交叠，勾勒出环形。",
                        "start": 0.2,
                        "duration": 3.5,
                        "style": {"size": 4, "color": "#F1F5FF"},
                    },
                    {
                        "id": "title2",
                        "text": "改变频率，圆环化作波纹。",
                        "start": 4.2,
                        "duration": 3.5,
                        "style": {"size": 4, "color": "#F1F5FF"},
                    },
                ],
            },
        ],
    )
    pid = p["project_id"]
    manifest = {
        "project": p,
        "validate": api.validate_draft(pid),
        "preview": api.export_video(pid),
        "draft": api.export_draft(pid),
        "package": api.export_otioz(pid),
        "srt": api.export_srt(pid),
        "timeline": api.export_timeline(pid),
    }
    report = dest / "report.json"
    report.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report, report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
