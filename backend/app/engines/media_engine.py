"""Real FFmpeg audio & video processing engine (system ffmpeg or bundled imageio-ffmpeg)."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from app.core.config import _find_ffmpeg
from app.core.exceptions import OfficeHubError, ValidationError
from app.engines.common import ProgressCb

AUDIO_FORMATS = {
    "mp3": ("libmp3lame", "audio/mpeg"),
    "wav": ("pcm_s16le", "audio/wav"),
    "aac": ("aac", "audio/aac"),
    "ogg": ("libvorbis", "audio/ogg"),
    "flac": ("flac", "audio/flac"),
}


def _run_ffmpeg(args: list[str], progress: ProgressCb, start_pct: int = 30) -> None:
    exe = _find_ffmpeg()
    if not exe:
        raise OfficeHubError("FFmpeg binary is not available on this host.", code="FFMPEG_UNAVAILABLE", status_code=500)
    progress(start_pct, "Running FFmpeg media pipeline")
    proc = subprocess.run([exe, "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True, timeout=240)
    if proc.returncode != 0:
        err = (proc.stderr or "FFmpeg processing failed").strip()[:300]
        raise ValidationError(f"Media processing failed: {err}")


def extract_audio(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    fmt = str(params.get("format", "mp3")).lower()
    codec, mime = AUDIO_FORMATS.get(fmt, AUDIO_FORMATS["mp3"])
    bitrate = str(params.get("bitrate", "192k"))

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}.{fmt}"
        args = ["-i", str(inputs[0]), "-vn", "-c:a", codec]
        if fmt != "wav" and fmt != "flac":
            args += ["-b:a", bitrate]
        args.append(str(out_path))
        _run_ffmpeg(args, progress)
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": f"{inputs[0].stem}.{fmt}", "mime_type": mime}],
        "metadata": {"format": fmt, "bitrate": bitrate},
        "engine_used": "ffmpeg",
    }


def convert_audio(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    fmt = str(params.get("format", "mp3")).lower()
    if fmt not in AUDIO_FORMATS:
        raise ValidationError(f"Unsupported audio target format '{fmt}'.")
    codec, mime = AUDIO_FORMATS[fmt]
    bitrate = str(params.get("bitrate", "192k"))

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}.{fmt}"
        args = ["-i", str(inputs[0]), "-c:a", codec]
        if fmt not in ("wav", "flac"):
            args += ["-b:a", bitrate]
        args.append(str(out_path))
        _run_ffmpeg(args, progress)
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": f"{inputs[0].stem}.{fmt}", "mime_type": mime}],
        "metadata": {"format": fmt},
        "engine_used": "ffmpeg",
    }


def compress_media(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    ext = inputs[0].suffix.lower()
    is_audio = ext in {".mp3", ".wav", ".aac", ".ogg", ".flac", ".m4a"}
    with tempfile.TemporaryDirectory() as tmpdir:
        if is_audio:
            bitrate = str(params.get("audio_bitrate", "96k"))
            out_path = Path(tmpdir) / f"{inputs[0].stem}_compressed.mp3"
            _run_ffmpeg(["-i", str(inputs[0]), "-c:a", "libmp3lame", "-b:a", bitrate, str(out_path)], progress)
            mime, fname = "audio/mpeg", out_path.name
        else:
            crf = str(max(18, min(36, int(params.get("crf", 28)))))
            out_path = Path(tmpdir) / f"{inputs[0].stem}_compressed.mp4"
            _run_ffmpeg(
                ["-i", str(inputs[0]), "-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out_path)],
                progress,
            )
            mime, fname = "video/mp4", out_path.name
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": fname, "mime_type": mime}],
        "metadata": {"compressed": True},
        "engine_used": "ffmpeg",
    }


def trim_media(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    start = str(params.get("start_time", "0")).strip() or "0"
    end = str(params.get("end_time", "5")).strip() or "5"
    ext = inputs[0].suffix.lower()
    out_ext = ext if ext in {".mp3", ".wav", ".ogg", ".flac", ".mp4", ".webm", ".mkv", ".mov"} else ".mp4"
    mime = "audio/mpeg" if out_ext == ".mp3" else ("audio/wav" if out_ext == ".wav" else "video/mp4")

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}_trimmed{out_ext}"
        _run_ffmpeg(["-ss", start, "-to", end, "-i", str(inputs[0]), str(out_path)], progress)
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": mime}],
        "metadata": {"start_time": start, "end_time": end},
        "engine_used": "ffmpeg",
    }


def video_gif_convert(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    ext = inputs[0].suffix.lower()
    fps = max(5, min(30, int(params.get("fps", 12))))
    width = max(160, min(960, int(params.get("width", 480))))

    with tempfile.TemporaryDirectory() as tmpdir:
        if ext == ".gif":
            out_path = Path(tmpdir) / f"{inputs[0].stem}.mp4"
            _run_ffmpeg(
                [
                    "-i",
                    str(inputs[0]),
                    "-movflags",
                    "+faststart",
                    "-pix_fmt",
                    "yuv420p",
                    "-vf",
                    "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                    str(out_path),
                ],
                progress,
            )
            mime = "video/mp4"
        else:
            out_path = Path(tmpdir) / f"{inputs[0].stem}.gif"
            vf = f"fps={fps},scale={width}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
            _run_ffmpeg(["-i", str(inputs[0]), "-vf", vf, str(out_path)], progress)
            mime = "image/gif"
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": mime}],
        "metadata": {"fps": fps},
        "engine_used": "ffmpeg",
    }


def video_thumbnail(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    ts = str(params.get("timestamp", "00:00:01")).strip() or "00:00:01"
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}_thumb.png"
        _run_ffmpeg(["-ss", ts, "-i", str(inputs[0]), "-vframes", "1", str(out_path)], progress)
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": "image/png"}],
        "metadata": {"timestamp": ts},
        "engine_used": "ffmpeg",
    }


def remove_audio(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}_muted.mp4"
        _run_ffmpeg(["-i", str(inputs[0]), "-c:v", "copy", "-an", str(out_path)], progress)
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": "video/mp4"}],
        "metadata": {"audio_removed": True},
        "engine_used": "ffmpeg",
    }


def adjust_resolution(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    preset = str(params.get("resolution", "720p"))
    presets = {"1080p": (1920, 1080), "720p": (1280, 720), "480p": (854, 480), "360p": (640, 360)}
    if preset in presets:
        w, h = presets[preset]
    else:
        w = max(160, int(params.get("width", 1280)))
        h = max(120, int(params.get("height", 720)))
    # Ensure even dimensions required by H.264
    w = w - (w % 2)
    h = h - (h % 2)

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}_{w}x{h}.mp4"
        _run_ffmpeg(
            ["-i", str(inputs[0]), "-vf", f"scale={w}:{h}", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", str(out_path)],
            progress,
        )
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": "video/mp4"}],
        "metadata": {"width": w, "height": h},
        "engine_used": "ffmpeg",
    }
