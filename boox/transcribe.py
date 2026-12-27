"""Offline transcription through the Windows desktop dictation engine."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import media

_HELP = (
    "本地听写需要 Windows PowerShell 和 System.Speech 桌面语音识别器。"
    "请在 Windows 设置的“时间和语言 → 语言和区域 → 语言选项”中添加相应语言的"
    "语音识别组件，并确认它已列入桌面 InstalledRecognizers。"
)

# A single asynchronous session preserves timestamps across sentence boundaries.
# Separate synchronous Recognize() calls on SAPI reset AudioPosition to zero.
# Paths/language are process variables, never interpolated into executable text.
_DICTATION = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$engines = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
$engine = $engines | Where-Object { $_.Culture.Name -eq $env:BOOX_SPEECH_LANG } | Select-Object -First 1
if ($null -eq $engine) {
    $available = @($engines | ForEach-Object { $_.Culture.Name })
    [Console]::WriteLine((@{available=$available} | ConvertTo-Json -Compress))
    exit 0
}
$rec = [System.Speech.Recognition.SpeechRecognitionEngine]::new($engine)
try {
    $rec.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $rec.SetInputToWaveFile($env:BOOX_SPEECH_WAV)
    $null = Register-ObjectEvent $rec SpeechRecognized -SourceIdentifier phrase
    $null = Register-ObjectEvent $rec RecognizeCompleted -SourceIdentifier done
    $rec.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
    while ($true) {
        $item = Wait-Event
        if ($item.SourceIdentifier -eq 'done') {
            if ($item.SourceEventArgs.Error) { throw $item.SourceEventArgs.Error }
            break
        }
        if ($item.SourceIdentifier -eq 'phrase') {
            $hit = $item.SourceEventArgs.Result
            $row = @{text=$hit.Text; start=$hit.Audio.AudioPosition.TotalSeconds;
                     duration=$hit.Audio.Duration.TotalSeconds}
            [Console]::WriteLine(($row | ConvertTo-Json -Compress))
        }
        Remove-Event -EventIdentifier $item.EventIdentifier
    }
} finally {
    $rec.Dispose()
}
"""


def _powershell() -> Path:
    executable = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    if os.name != "nt" or not executable.is_file():
        raise RuntimeError(_HELP)
    return executable


def _recognize(executable, wav, language, duration):
    env = dict(os.environ, BOOX_SPEECH_WAV=str(wav), BOOX_SPEECH_LANG=language)
    result = subprocess.run(
        [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _DICTATION],
        env=env,
        check=False,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=max(120, (duration or 600) * 2 + 60),
    )
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()[-600:]
        raise RuntimeError(f"本地语音识别失败。{_HELP} {detail}")
    rows = [json.loads(line) for line in result.stdout.decode("utf-8-sig").splitlines() if line.strip()]
    if rows and "available" in rows[0]:
        available = ", ".join(rows[0]["available"]) or "无"
        raise RuntimeError(f"未安装 {language} 识别器，当前可用语言为 {available}。{_HELP}")
    return rows


def transcribe(path: str, language: str = "zh-CN") -> dict:
    """Transcribe the first audio stream into editable BOOX text clips, in seconds."""
    if not isinstance(language, str) or not re.fullmatch(
        r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*", language
    ):
        raise ValueError("请使用 zh-CN 等语言代码")
    if language.lower() in {"zh", "zh-hans"}:
        language = "zh-CN"
    info = media.probe(media.local(path))
    if not info["has_audio"]:
        raise ValueError("音视频素材中没有音轨")
    executable = _powershell()
    duration = info["duration"] or info["audio_duration"]
    with TemporaryDirectory(prefix="boox-speech-") as folder:
        wav = Path(folder) / "speech.wav"
        media.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                info["path"],
                "-map",
                "0:a:0",
                "-af",
                "aresample=16000:async=1:first_pts=0",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                "-n",
                str(wav),
            ],
            timeout=600,
        )
        rows = _recognize(executable, wav, language, duration)
    clips = []
    cursor = 0.0
    for row in rows:
        start = max(cursor, round(row["start"], 6))
        end = round(row["start"] + row["duration"], 6)
        if duration is not None:
            end = min(end, duration)
        text = row["text"].strip()
        if text and end > start:
            clips.append({"start": start, "duration": round(end - start, 6), "text": text})
            cursor = end
    return {
        "path": info["path"],
        "duration": duration,
        "language": language,
        "engine": "Windows System.Speech",
        "count": len(clips),
        "segments": clips,
        "warnings": [] if clips else ["未识别到清晰语音，请确认语言和录音内容。"],
    }
