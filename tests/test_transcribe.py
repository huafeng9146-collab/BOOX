"""No downloads. Use installed Windows voices for an optional round-trip test."""

import os
import shutil
import subprocess
import wave

import pytest

from boox import transcribe as speech

requires_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg tools required"
)


def _empty(path):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(bytes(32000))
    return str(path)


@requires_ffmpeg
@pytest.mark.skipif(os.name != "nt", reason="Windows System.Speech required")
def test_local_mandarin_roundtrip(tmp_path):
    # Keep synthesized speech inside the temporary test directory.
    path = tmp_path / "示例's text.wav"
    script = """
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Speech
    $r = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
    $s = [System.Speech.Synthesis.SpeechSynthesizer]::new()
    $v = $s.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'zh-CN'
    } | Select-Object -First 1
    if (!$v -or !($r | Where-Object {$_.Culture.Name -eq 'zh-CN'})) { exit 3 }
    $s.SelectVoice($v.VoiceInfo.Name)
    $s.SetOutputToWaveFile($env:BOOX_TEST_FILE)
    $s.Speak('大家好，欢迎使用本地语音识别。今天我们一起学习视频剪辑。')
    $s.Dispose()
    """
    result = subprocess.run(
        [str(speech._powershell()), "-NoProfile", "-NonInteractive", "-Command", script],
        env=dict(os.environ, BOOX_TEST_FILE=str(path)),
        check=False,
        capture_output=True,
        timeout=45,
    )
    if result.returncode == 3:
        pytest.skip("No installed zh-CN speech synthesizer/recognizer pair")
    assert result.returncode == 0, result.stderr
    data = speech.transcribe(str(path))
    assert data["engine"] == "Windows System.Speech"
    items = data["segments"]
    assert len(items) >= 2
    assert any("语音" in item["text"] or "视频" in item["text"] for item in items)
    assert all(item["duration"] > 0 for item in items)
    assert items[1]["start"] >= items[0]["start"] + items[0]["duration"] - 1e-6
    assert items[-1]["start"] + items[-1]["duration"] <= data["duration"] + 1e-6
    with pytest.raises(RuntimeError, match="zz-ZZ"):
        speech.transcribe(str(path), "zz-ZZ")


@requires_ffmpeg
def test_offline_decode_and_timing(tmp_path, monkeypatch):
    path = _empty(tmp_path / "silent.wav")
    monkeypatch.setattr(speech, "_powershell", lambda: "test")
    wavs = []

    def recognize(engine, wav, language, duration):
        assert engine == "test" and language == "zh-CN"
        assert duration == 1
        wavs.append(wav)
        with wave.open(str(wav), "rb") as f:
            assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (16000, 1, 2)
        return [
            {"start": 0.1, "duration": 0.4, "text": " 第一段 "},
            {"start": 0.4, "duration": 0.8, "text": "第二段"},
        ]

    monkeypatch.setattr(speech, "_recognize", recognize)
    result = speech.transcribe(path, "zh")
    assert result["segments"] == [
        {"start": 0.1, "duration": 0.4, "text": "第一段"},
        {"start": 0.5, "duration": 0.5, "text": "第二段"},
    ]
    assert not wavs[0].exists()
    monkeypatch.setattr(speech, "_recognize", lambda *_: [])
    result = speech.transcribe(path)
    assert result["count"] == 0 and result["warnings"]


def test_reject_url_and_invalid_language():
    with pytest.raises(ValueError):
        speech.transcribe("https://invalid.example/voice.wav")
    with pytest.raises(ValueError, match="语言代码"):
        speech.transcribe("ignored", "zh-CN;")


@requires_ffmpeg
def test_video_without_audio(tmp_path):
    path = tmp_path / "silent-video.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "color=black:size=64x36:rate=10:duration=0.2",
            "-an",
            "-c:v",
            "libx264",
            str(path),
        ],
        check=True,
        timeout=20,
    )
    with pytest.raises(ValueError, match="没有音轨"):
        speech.transcribe(str(path))


def test_absent_desktop_runtime(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    with pytest.raises(RuntimeError, match="System.Speech"):
        speech._powershell()
