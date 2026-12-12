"""Real FFmpeg audio & video processing engine (system ffmpeg or bundled imageio-ffmpeg)."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from app.core.config import _find_ffmpeg
from app.core.exceptions import OfficeHubError, ValidationError
from app.engines.common import ProgressCb
from app.utils.file_security import EXTENSION_MIME_MAP

AUDIO_FORMATS = {
    "mp3": ("libmp3lame", "audio/mpeg"),
    "wav": ("pcm_s16le", "audio/wav"),
    "aac": ("aac", "audio/aac"),
    "ogg": ("libvorbis", "audio/ogg"),
    "flac": ("flac", "audio/flac"),
}

_BITRATE_RE = re.compile(r"^\d{2,4}[kKmM]$")
_TIMESTAMP_RE = re.compile(r"^(?:\d+(?:\.\d+)?|\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)$")


def _validate_bitrate(raw: object, default: str = "192k") -> str:
    val = str(raw or default).strip()
    if not _BITRATE_RE.match(val):
        raise ValidationError(f"Invalid bitrate '{val}'. Expected format like '128k' or '192k'.")
    return val


def _validate_timestamp(raw: object, default: str) -> str:
    val = str(raw if raw is not None else default).strip() or default
    if not _TIMESTAMP_RE.match(val):
        raise ValidationError(f"Invalid timestamp '{val}'. Expected seconds or HH:MM:SS.")
    return val


def _run_ffmpeg(args: list[str], progress: ProgressCb, start_pct: int = 30) -> None:
    exe = _find_ffmpeg()
    if not exe:
        raise OfficeHubError("FFmpeg binary is not available on this host.", code="FFMPEG_UNAVAILABLE", status_code=500)
    progress(start_pct, "Running FFmpeg media pipeline")
    cmd = [exe, "-y", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file,pipe", *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired as exc:
        raise OfficeHubError(
            "Media processing exceeded the 240s execution timeout.",
            code="PROCESSING_TIMEOUT",
            status_code=504,
        ) from exc
    if proc.returncode != 0:
        err = (proc.stderr or "FFmpeg processing failed").strip()[:300]
        raise ValidationError(f"Media processing failed: {err}")


def extract_audio(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    fmt = str(params.get("format", "mp3")).lower().strip()
    if fmt not in AUDIO_FORMATS:
        raise ValidationError(f"Unsupported audio extraction format '{fmt}'.")
    codec, mime = AUDIO_FORMATS[fmt]
    bitrate = _validate_bitrate(params.get("bitrate", "192k"))

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}.{fmt}"
        args = ["-i", str(inputs[0]), "-vn", "-c:a", codec]
        if fmt not in ("wav", "flac"):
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
    fmt = str(params.get("format", "mp3")).lower().strip()
    if fmt not in AUDIO_FORMATS:
        raise ValidationError(f"Unsupported audio target format '{fmt}'.")
    codec, mime = AUDIO_FORMATS[fmt]
    bitrate = _validate_bitrate(params.get("bitrate", "192k"))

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
            bitrate = _validate_bitrate(params.get("audio_bitrate", "96k"), "96k")
            out_path = Path(tmpdir) / f"{inputs[0].stem}_compressed.mp3"
            _run_ffmpeg(["-i", str(inputs[0]), "-c:a", "libmp3lame", "-b:a", bitrate, str(out_path)], progress)
            mime, fname = "audio/mpeg", out_path.name
        else:
            try:
                crf_val = int(params.get("crf", 28))
            except (ValueError, TypeError) as exc:
                raise ValidationError("CRF quality value must be an integer.") from exc
            crf = str(max(18, min(36, crf_val)))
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
    start = _validate_timestamp(params.get("start_time"), "0")
    end = _validate_timestamp(params.get("end_time"), "5")
    ext = inputs[0].suffix.lower()
    out_ext = ext if ext in {".mp3", ".wav", ".ogg", ".flac", ".mp4", ".webm", ".mkv", ".mov"} else ".mp4"
    mime = EXTENSION_MIME_MAP.get(out_ext, "video/mp4")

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
    try:
        fps = max(5, min(30, int(params.get("fps", 12))))
        width = max(160, min(960, int(params.get("width", 480))))
    except (ValueError, TypeError) as exc:
        raise ValidationError("GIF fps and width must be valid integers.") from exc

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
            _run_ffmpeg(["-t", "60", "-i", str(inputs[0]), "-vf", vf, str(out_path)], progress)
            mime = "image/gif"
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": mime}],
        "metadata": {"fps": fps},
        "engine_used": "ffmpeg",
    }


def video_thumbnail(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    ts = _validate_timestamp(params.get("timestamp"), "00:00:01")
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
    in_ext = inputs[0].suffix.lower()
    out_ext = in_ext if in_ext in {".mp4", ".mov", ".mkv", ".webm", ".avi"} else ".mp4"
    mime = EXTENSION_MIME_MAP.get(out_ext, "video/mp4")
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / f"{inputs[0].stem}_muted{out_ext}"
        _run_ffmpeg(["-i", str(inputs[0]), "-c:v", "copy", "-an", str(out_path)], progress)
        data = out_path.read_bytes()

    return {
        "outputs": [{"data": data, "filename": out_path.name, "mime_type": mime}],
        "metadata": {"audio_removed": True},
        "engine_used": "ffmpeg",
    }


def adjust_resolution(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    preset = str(params.get("resolution", "720p"))
    presets = {"1080p": (1920, 1080), "720p": (1280, 720), "480p": (854, 480), "360p": (640, 360)}
    if preset in presets:
        w, h = presets[preset]
    else:
        try:
            w = max(160, min(3840, int(params.get("width", 1280))))
            h = max(120, min(2160, int(params.get("height", 720))))
        except (ValueError, TypeError) as exc:
            raise ValidationError("Video width and height must be valid integers.") from exc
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
