"""Comprehensive image conversion, editing, AI background removal, optimization, and utility engines."""

from __future__ import annotations

import io
import math
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

import barcode
import cv2
import numpy as np
import pillow_heif
import pymupdf as fitz
import qrcode
from barcode.writer import ImageWriter
from PIL import ExifTags, Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
from reportlab.graphics import renderPDF
from svglib.svglib import svg2rlg

from app.core.exceptions import CorruptedFileError, ValidationError
from app.engines.common import ProgressCb, pil_to_bytes, run_ocr_on_image

pillow_heif.register_heif_opener()

MAX_PIXELS = 25_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

_REMBG_SESSION: Any = None
_REMBG_LOCK = threading.Lock()
_SVG_ENTITY_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", flags=re.IGNORECASE)
_SVG_EXT_HREF_RE = re.compile(
    r"""((?:xlink:)?href\s*=\s*["'])(?!#)[^"']*(["'])""",
    flags=re.IGNORECASE,
)

FORMAT_MIME = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
    "BMP": ("bmp", "image/bmp"),
    "TIFF": ("tiff", "image/tiff"),
    "ICO": ("ico", "image/x-icon"),
}

EXT_TO_PIL = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "bmp": "BMP",
    "tif": "TIFF",
    "tiff": "TIFF",
    "ico": "ICO",
}


def _open_image_any(path: Path, scale: float = 2.0) -> Image.Image:
    """Open raster, HEIC, or SVG image safely as PIL Image."""
    ext = path.suffix.lower()
    try:
        if ext == ".svg":
            svg_text = path.read_text(encoding="utf-8", errors="replace")
            if _SVG_ENTITY_RE.search(svg_text):
                raise ValidationError("SVG DOCTYPE and external entity declarations are not permitted.")
            safe_svg = _SVG_EXT_HREF_RE.sub(r"\1\2", svg_text)
            with tempfile.TemporaryDirectory() as tmpdir:
                safe_svg_path = Path(tmpdir) / "safe.svg"
                safe_svg_path.write_text(safe_svg, encoding="utf-8")
                drawing = svg2rlg(str(safe_svg_path))
            if drawing is None:
                raise CorruptedFileError("Could not parse SVG file.")
            pdf_bytes = renderPDF.drawToString(drawing)
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            try:
                rect = doc[0].rect
                if (rect.width * scale) * (rect.height * scale) > MAX_PIXELS:
                    raise ValidationError("Rendered SVG dimensions exceed maximum pixel limit.")
                pix = doc[0].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
                return Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
            finally:
                doc.close()
        with Image.open(path) as img:
            img.load()
            transposed = ImageOps.exif_transpose(img)
            return transposed.copy() if transposed is img else transposed
    except (CorruptedFileError, ValidationError):
        raise
    except Exception as exc:
        raise CorruptedFileError(f"Could not decode image '{path.name}'.") from exc


def _prepare_for_format(img: Image.Image, pil_fmt: str) -> Image.Image:
    if pil_fmt in ("JPEG", "BMP") and img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    if pil_fmt == "ICO":
        return img.convert("RGBA")
    return img


def _hex_to_rgb(hex_color: str, default: tuple[int, int, int] = (255, 255, 255)) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 6:
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            pass
    return default


def convert_images(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    target = str(params.get("target_format", "png")).lower().strip(".")
    pil_fmt = EXT_TO_PIL.get(target)
    if not pil_fmt:
        raise ValidationError(f"Unsupported target image format '{target}'.")
    try:
        quality = max(10, min(100, int(params.get("quality", 90))))
        svg_scale = max(1.0, min(6.0, float(params.get("svg_scale", 2.0))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Invalid image conversion quality or SVG scale.") from exc
    ext, mime = FORMAT_MIME[pil_fmt]

    outputs: list[dict[str, Any]] = []
    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Converting {p.name} to {pil_fmt}")
        img = _open_image_any(p, scale=svg_scale)
        ready = _prepare_for_format(img, pil_fmt)
        if pil_fmt == "ICO":
            buf = io.BytesIO()
            ready.save(buf, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
            data = buf.getvalue()
        elif pil_fmt in ("JPEG", "WEBP"):
            data = pil_to_bytes(ready, pil_fmt, quality=quality)
        else:
            data = pil_to_bytes(ready, pil_fmt)
        outputs.append({"data": data, "filename": f"{p.stem}.{ext}", "mime_type": mime})

    return {"outputs": outputs, "metadata": {"converted_count": len(outputs), "target_format": pil_fmt}, "engine_used": "pillow+pillow-heif"}


def crop_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    img = _open_image_any(inputs[0])
    w, h = img.size
    try:
        x = max(0, int(params.get("x", 0)))
        y = max(0, int(params.get("y", 0)))
        cw = int(params.get("width", w - x))
        ch = int(params.get("height", h - y))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Crop coordinates and dimensions must be integers.") from exc
    if cw <= 0 or ch <= 0 or x >= w or y >= h:
        raise ValidationError("Invalid crop coordinates.")
    x2 = min(w, x + cw)
    y2 = min(h, y + ch)
    if x2 <= x or y2 <= y:
        raise ValidationError("Invalid crop coordinates.")
    progress(60, "Cropping image")
    cropped = img.crop((x, y, x2, y2))
    out_fmt = "PNG" if "A" in cropped.mode else "JPEG"
    ready = _prepare_for_format(cropped, out_fmt)
    ext, mime = FORMAT_MIME[out_fmt]
    return {
        "outputs": [{"data": pil_to_bytes(ready, out_fmt, quality=92), "filename": f"{inputs[0].stem}_cropped.{ext}", "mime_type": mime}],
        "metadata": {"width": ready.width, "height": ready.height},
        "engine_used": "pillow",
    }


def resize_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    percent = params.get("percent")
    keep_aspect = bool(params.get("keep_aspect", True))
    outputs: list[dict[str, Any]] = []

    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Resizing {p.name}")
        img = _open_image_any(p)
        orig_w, orig_h = img.size
        try:
            if percent is not None and str(percent).strip():
                scale = max(0.05, min(5.0, float(percent) / 100.0))
                nw, nh = max(1, int(orig_w * scale)), max(1, int(orig_h * scale))
            else:
                req_w = int(params.get("width", orig_w))
                req_h = int(params.get("height", orig_h))
                if req_w <= 0 or req_h <= 0:
                    raise ValidationError("Target width and height must be positive integers.")
                if keep_aspect:
                    ratio = min(req_w / orig_w, req_h / orig_h)
                    nw, nh = max(1, int(orig_w * ratio)), max(1, int(orig_h * ratio))
                else:
                    nw, nh = req_w, req_h
        except ValidationError:
            raise
        except (TypeError, ValueError) as exc:
            raise ValidationError("Resize dimensions must be numeric.") from exc

        if nw * nh > MAX_PIXELS:
            raise ValidationError("Target dimensions exceed maximum 25 MP resolution limit.")
        resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
        out_fmt = "PNG" if "A" in resized.mode else "JPEG"
        ready = _prepare_for_format(resized, out_fmt)
        ext, mime = FORMAT_MIME[out_fmt]
        outputs.append(
            {"data": pil_to_bytes(ready, out_fmt, quality=92), "filename": f"{p.stem}_{nw}x{nh}.{ext}", "mime_type": mime}
        )
    return {"outputs": outputs, "metadata": {"resized_count": len(outputs)}, "engine_used": "pillow"}


def rotate_flip_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        angle = float(params.get("angle", 0))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Rotation angle must be a valid number.") from exc
    flip_h = bool(params.get("flip_horizontal", False))
    flip_v = bool(params.get("flip_vertical", False))
    outputs: list[dict[str, Any]] = []

    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Transforming {p.name}")
        img = _open_image_any(p)
        if flip_h:
            img = ImageOps.mirror(img)
        if flip_v:
            img = ImageOps.flip(img)
        if angle % 360 != 0:
            img = img.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
        out_fmt = "PNG" if "A" in img.mode else "JPEG"
        ready = _prepare_for_format(img, out_fmt)
        ext, mime = FORMAT_MIME[out_fmt]
        outputs.append({"data": pil_to_bytes(ready, out_fmt, quality=92), "filename": f"{p.stem}_transformed.{ext}", "mime_type": mime})
    return {"outputs": outputs, "metadata": {"angle": angle, "flip_horizontal": flip_h, "flip_vertical": flip_v}, "engine_used": "pillow"}


def adjust_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        brightness = float(params.get("brightness", 1.0))
        contrast = float(params.get("contrast", 1.0))
        saturation = float(params.get("saturation", 1.0))
        blur = max(0.0, float(params.get("blur", 0.0)))
        sharpen = float(params.get("sharpen", 1.0))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Image adjustment sliders must be valid numbers.") from exc
    flt = str(params.get("filter", "none")).lower()

    progress(40, "Applying image adjustments and filters")
    img = _open_image_any(inputs[0])
    alpha = img.split()[-1] if img.mode == "RGBA" else None
    rgb = img.convert("RGB")

    if brightness != 1.0:
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
    if contrast != 1.0:
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
    if saturation != 1.0:
        rgb = ImageEnhance.Color(rgb).enhance(saturation)
    if sharpen != 1.0:
        rgb = ImageEnhance.Sharpness(rgb).enhance(sharpen)
    if blur > 0:
        rgb = rgb.filter(ImageFilter.GaussianBlur(radius=min(20.0, blur)))

    if flt == "grayscale":
        rgb = ImageOps.grayscale(rgb).convert("RGB")
    elif flt == "invert":
        rgb = ImageOps.invert(rgb)
    elif flt == "emboss":
        rgb = rgb.filter(ImageFilter.EMBOSS)
    elif flt == "sepia":
        arr = np.array(rgb, dtype=np.float32)
        sepia = np.array([[0.393, 0.769, 0.189], [0.349, 0.686, 0.168], [0.272, 0.534, 0.131]])
        res = np.clip(arr @ sepia.T, 0, 255).astype(np.uint8)
        rgb = Image.fromarray(res)
    elif flt == "warm":
        r, g, b = rgb.split()
        r = r.point(lambda x: min(255, int(x * 1.1)))
        b = b.point(lambda x: int(x * 0.9))
        rgb = Image.merge("RGB", (r, g, b))
    elif flt == "cool":
        r, g, b = rgb.split()
        r = r.point(lambda x: int(x * 0.9))
        b = b.point(lambda x: min(255, int(x * 1.12)))
        rgb = Image.merge("RGB", (r, g, b))

    if alpha is not None:
        final_img = rgb.convert("RGBA")
        final_img.putalpha(alpha)
        out_fmt = "PNG"
    else:
        final_img = rgb
        out_fmt = "JPEG"

    ext, mime = FORMAT_MIME[out_fmt]
    return {
        "outputs": [{"data": pil_to_bytes(final_img, out_fmt, quality=92), "filename": f"{inputs[0].stem}_edited.{ext}", "mime_type": mime}],
        "metadata": {"filter": flt},
        "engine_used": "pillow",
    }


def watermark_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    text = str(params.get("text", "OfficeHub")).strip() or "OfficeHub"
    try:
        opacity = max(10, min(255, int(float(params.get("opacity", 0.5)) * 255)))
        font_size = max(12, min(140, int(params.get("font_size", 36))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Invalid watermark opacity or font size.") from exc
    color = _hex_to_rgb(str(params.get("color", "#FFFFFF")))
    position = str(params.get("position", "bottom-right"))

    progress(45, "Rendering watermark text onto image")
    base = _open_image_any(inputs[0]).convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    try:
        font = ImageFont.load_default(size=font_size)
    except TypeError:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = max(16, int(min(base.width, base.height) * 0.03))

    if position == "center":
        pos = ((base.width - tw) // 2, (base.height - th) // 2)
    elif position == "top-left":
        pos = (pad, pad)
    elif position == "top-right":
        pos = (base.width - tw - pad, pad)
    elif position == "bottom-left":
        pos = (pad, base.height - th - pad)
    else:
        pos = (base.width - tw - pad, base.height - th - pad)

    draw.text(pos, text, fill=(*color, opacity), font=font)
    combined = Image.alpha_composite(base, overlay)
    return {
        "outputs": [{"data": pil_to_bytes(combined, "PNG"), "filename": f"{inputs[0].stem}_watermarked.png", "mime_type": "image/png"}],
        "metadata": {"text": text, "position": position},
        "engine_used": "pillow",
    }


def round_corners_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        radius = max(4, min(500, int(params.get("radius", 36))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Corner radius must be an integer.") from exc
    progress(50, "Applying rounded corner mask")
    img = _open_image_any(inputs[0]).convert("RGBA")
    mask = Image.new("L", img.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, img.width, img.height), radius=radius, fill=255)
    img.putalpha(mask)
    return {
        "outputs": [{"data": pil_to_bytes(img, "PNG"), "filename": f"{inputs[0].stem}_rounded.png", "mime_type": "image/png"}],
        "metadata": {"radius": radius},
        "engine_used": "pillow",
    }


def remove_background(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    global _REMBG_SESSION
    bg_color = str(params.get("replace_bg_color", "")).strip()
    progress(20, "Loading AI background segmentation model")
    from rembg import new_session, remove

    if _REMBG_SESSION is None:
        with _REMBG_LOCK:
            if _REMBG_SESSION is None:
                _REMBG_SESSION = new_session("u2net")

    img = _open_image_any(inputs[0]).convert("RGBA")
    progress(55, "Removing image background")
    cutout = remove(img, session=_REMBG_SESSION)

    if bg_color:
        rgb = _hex_to_rgb(bg_color)
        solid = Image.new("RGBA", cutout.size, (*rgb, 255))
        final_img = Image.alpha_composite(solid, cutout).convert("RGB")
        return {
            "outputs": [{"data": pil_to_bytes(final_img, "PNG"), "filename": f"{inputs[0].stem}_bg_replaced.png", "mime_type": "image/png"}],
            "metadata": {"background_replaced": bg_color},
            "engine_used": "rembg-u2net",
        }

    return {
        "outputs": [{"data": pil_to_bytes(cutout, "PNG"), "filename": f"{inputs[0].stem}_nobg.png", "mime_type": "image/png"}],
        "metadata": {"transparent": True},
        "engine_used": "rembg-u2net",
    }


def compress_images(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        quality = max(10, min(95, int(params.get("quality", 75))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Compression quality must be an integer.") from exc
    target_fmt = str(params.get("target_format", "keep")).lower()
    target_kb = params.get("target_size_kb")
    target_bytes: int | None = None
    if target_kb is not None and str(target_kb).strip() != "":
        try:
            target_bytes = int(target_kb) * 1024
        except (TypeError, ValueError) as exc:
            raise ValidationError("Target size KB must be an integer.") from exc
        if target_bytes <= 0:
            raise ValidationError("Target size KB must be greater than zero.")

    outputs: list[dict[str, Any]] = []
    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Compressing {p.name}")
        img = _open_image_any(p)
        if target_fmt == "webp":
            pil_fmt = "WEBP"
        elif target_fmt == "png":
            pil_fmt = "PNG"
        elif target_fmt == "jpeg" or target_fmt == "jpg":
            pil_fmt = "JPEG"
        else:
            pil_fmt = "PNG" if "A" in img.mode else "JPEG"

        ready = _prepare_for_format(img, pil_fmt)
        if target_bytes and pil_fmt in ("JPEG", "WEBP"):
            lo, hi = 15, 95
            best_data = pil_to_bytes(ready, pil_fmt, quality=lo, optimize=True)
            while lo <= hi:
                mid = (lo + hi) // 2
                cand = pil_to_bytes(ready, pil_fmt, quality=mid, optimize=True)
                if len(cand) <= target_bytes:
                    best_data = cand
                    lo = mid + 1
                else:
                    hi = mid - 1
            # Scale down progressively if min quality still exceeds target_bytes
            cur = ready
            while len(best_data) > target_bytes and min(cur.size) > 120:
                cur = cur.resize((int(cur.width * 0.85), int(cur.height * 0.85)), Image.Resampling.LANCZOS)
                best_data = pil_to_bytes(cur, pil_fmt, quality=65, optimize=True)
            data = best_data
        elif pil_fmt == "PNG":
            quant = ready.quantize(colors=256) if ("A" not in ready.mode and ready.mode not in ("P", "1")) else ready
            data = pil_to_bytes(quant, "PNG", optimize=True)
        else:
            data = pil_to_bytes(ready, pil_fmt, quality=quality, optimize=True)

        ext, mime = FORMAT_MIME[pil_fmt]
        outputs.append({"data": data, "filename": f"{p.stem}_compressed.{ext}", "mime_type": mime})

    return {"outputs": outputs, "metadata": {"quality": quality, "target_size_kb": target_kb}, "engine_used": "pillow"}


def inspect_and_strip_exif(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    strip = bool(params.get("strip_exif", True))
    outputs: list[dict[str, Any]] = []
    all_exif: list[dict[str, Any]] = []

    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Inspecting EXIF on {p.name}")
        try:
            with Image.open(p) as raw_img:
                raw_img.load()
                exif_dict: dict[str, str] = {}
                try:
                    raw_exif = raw_img.getexif()
                    for tag_id, val in raw_exif.items():
                        tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                        exif_dict[str(tag_name)] = str(val)[:200]
                except Exception:
                    pass
                all_exif.append({"filename": p.name, "width": raw_img.width, "height": raw_img.height, "mode": raw_img.mode, "exif": exif_dict})

                if strip:
                    transposed = ImageOps.exif_transpose(raw_img)
                    clean = transposed.copy() if transposed is raw_img else transposed
                    clean_copy = Image.frombytes(clean.mode, clean.size, clean.tobytes())
                    if clean.mode == "P" and clean.getpalette():
                        clean_copy.putpalette(clean.getpalette())
                    out_fmt = "PNG" if "A" in clean_copy.mode else "JPEG"
                    ready = _prepare_for_format(clean_copy, out_fmt)
                    ext, mime = FORMAT_MIME[out_fmt]
                    outputs.append(
                        {
                            "data": pil_to_bytes(ready, out_fmt, quality=94),
                            "filename": f"{p.stem}_no_exif.{ext}",
                            "mime_type": mime,
                        }
                    )
        except Exception as exc:
            raise CorruptedFileError(f"Could not decode image '{p.name}'.") from exc

    return {"outputs": outputs, "metadata": {"files": all_exif, "stripped": strip}, "engine_used": "pillow"}


def passport_photo(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    preset = str(params.get("preset", "us_2x2"))
    make_sheet = bool(params.get("printable_sheet", True))
    presets = {
        "us_2x2": (600, 600),       # 2x2 inches @ 300 DPI
        "eu_35x45": (413, 531),     # 35x45 mm @ 300 DPI
        "visa_50x50": (591, 591),   # 50x50 mm @ 300 DPI
    }
    tw, th = presets.get(preset, (600, 600))
    progress(40, f"Formatting passport photo ({preset})")
    img = _open_image_any(inputs[0]).convert("RGB")
    cropped = ImageOps.fit(img, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))

    outputs = [
        {"data": pil_to_bytes(cropped, "JPEG", quality=95), "filename": f"passport_{preset}.jpg", "mime_type": "image/jpeg"}
    ]

    if make_sheet:
        # 4x6 inch printable sheet @ 300 DPI (1800 x 1200)
        sheet = Image.new("RGB", (1800, 1200), (255, 255, 255))
        cols = max(1, 1800 // (tw + 30))
        rows = max(1, 1200 // (th + 30))
        for r in range(rows):
            for c in range(cols):
                x = 40 + c * (tw + 24)
                y = 40 + r * (th + 24)
                if x + tw <= 1800 and y + th <= 1200:
                    sheet.paste(cropped, (x, y))
        outputs.append(
            {"data": pil_to_bytes(sheet, "JPEG", quality=95), "filename": f"passport_{preset}_4x6_sheet.jpg", "mime_type": "image/jpeg"}
        )

    return {"outputs": outputs, "metadata": {"preset": preset, "dimensions": f"{tw}x{th}"}, "engine_used": "pillow"}


def generate_qr(_inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    data = str(params.get("data", "")).strip()
    if not data:
        raise ValidationError("Provide text or a URL to encode as a QR code.")
    if len(data) > 2953:
        raise ValidationError("QR code content cannot exceed 2953 characters.")
    fc = _hex_to_rgb(str(params.get("fill_color", "#000000")))
    bc = _hex_to_rgb(str(params.get("back_color", "#FFFFFF")))
    fill_color = f"#{fc[0]:02X}{fc[1]:02X}{fc[2]:02X}"
    back_color = f"#{bc[0]:02X}{bc[1]:02X}{bc[2]:02X}"
    try:
        box_size = max(4, min(24, int(params.get("box_size", 10))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Box size must be an integer.") from exc

    progress(50, "Generating QR code matrix")
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box_size, border=4)
    qr.add_data(data)
    try:
        qr.make(fit=True)
    except Exception as exc:
        raise ValidationError("Content is too large to encode in a QR code.") from exc
    img = qr.make_image(fill_color=fill_color, back_color=back_color).convert("RGB")
    return {
        "outputs": [{"data": pil_to_bytes(img, "PNG"), "filename": "qrcode.png", "mime_type": "image/png"}],
        "metadata": {"encoded_length": len(data)},
        "engine_used": "qrcode",
    }


def scan_qr(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(40, "Scanning image for QR codes")
    pil_img = _open_image_any(inputs[0]).convert("RGB")
    arr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    detector = cv2.QRCodeDetector()
    ok, decoded_info, _points, _ = detector.detectAndDecodeMulti(arr)
    results = [s for s in (decoded_info or []) if s] if ok else []

    if not results:
        single, _single_pts, _ = detector.detectAndDecode(arr)
        if single:
            results = [single]

    if not results:
        raise ValidationError("No QR code could be detected in this image.")

    return {
        "outputs": [{"data": "\n".join(results).encode("utf-8"), "filename": "qr_decoded.txt", "mime_type": "text/plain"}],
        "metadata": {"decoded": results, "count": len(results)},
        "engine_used": "opencv",
    }


def generate_barcode(_inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    code_type = str(params.get("barcode_type", "code128")).lower()
    value = str(params.get("value", "")).strip()
    if not value:
        raise ValidationError("Enter a barcode value.")

    progress(50, f"Generating {code_type} barcode")
    try:
        cls = barcode.get_barcode_class(code_type)
        bc = cls(value, writer=ImageWriter())
        buf = io.BytesIO()
        bc.write(buf)
    except Exception as exc:
        raise ValidationError(f"Invalid value for {code_type}: {exc}") from exc

    return {
        "outputs": [{"data": buf.getvalue(), "filename": f"barcode_{code_type}.png", "mime_type": "image/png"}],
        "metadata": {"barcode_type": code_type, "value": value},
        "engine_used": "python-barcode",
    }


def ocr_image(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    lang = str(params.get("lang", "eng"))
    progress(35, "Running optical character recognition")
    img = _open_image_any(inputs[0])
    text, boxes, engine = run_ocr_on_image(img, lang=lang)
    return {
        "outputs": [{"data": text.encode("utf-8"), "filename": f"{inputs[0].stem}_ocr.txt", "mime_type": "text/plain"}],
        "metadata": {"text": text, "word_boxes": len(boxes)},
        "engine_used": engine,
    }


def extract_color_palette(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        num_colors = max(3, min(12, int(params.get("count", 6))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Color count must be an integer.") from exc
    progress(45, "Extracting dominant color swatches")
    img = _open_image_any(inputs[0]).convert("RGB")
    thumb = img.copy()
    thumb.thumbnail((200, 200))
    quantized = thumb.quantize(colors=num_colors, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors() or [], reverse=True)
    total_px = sum(c for c, _ in counts) or 1

    swatches: list[dict[str, Any]] = []
    for cnt, color_idx in counts[:num_colors]:
        base_idx = color_idx * 3
        if base_idx + 3 > len(palette):
            continue
        r, g, b = palette[base_idx : base_idx + 3]
        swatches.append(
            {
                "hex": f"#{r:02X}{g:02X}{b:02X}",
                "rgb": [r, g, b],
                "percent": round((cnt / total_px) * 100, 1),
            }
        )

    card = Image.new("RGB", (max(600, len(swatches) * 120), 180), (255, 255, 255))
    draw = ImageDraw.Draw(card)
    w_each = card.width // max(1, len(swatches))
    for i, sw in enumerate(swatches):
        draw.rectangle((i * w_each, 0, (i + 1) * w_each, 130), fill=tuple(sw["rgb"]))
        draw.text((i * w_each + 10, 145), sw["hex"], fill=(15, 23, 42))

    return {
        "outputs": [{"data": pil_to_bytes(card, "PNG"), "filename": f"{inputs[0].stem}_palette.png", "mime_type": "image/png"}],
        "metadata": {"swatches": swatches},
        "engine_used": "pillow",
    }


def create_collage(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValidationError("Upload at least 2 images to create a collage.")
    if len(inputs) > 36:
        raise ValidationError("Collage supports at most 36 images at once.")
    try:
        cols = max(1, min(6, int(params.get("columns", math.ceil(math.sqrt(len(inputs)))))))
        gap = max(0, min(60, int(params.get("gap", 16))))
        cell_size = max(150, min(800, int(params.get("cell_size", 400))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Collage grid dimensions must be integers.") from exc
    bg_rgb = _hex_to_rgb(str(params.get("bg_color", "#FFFFFF")))

    rows = math.ceil(len(inputs) / cols)
    canvas_w = cols * cell_size + (cols + 1) * gap
    canvas_h = rows * cell_size + (rows + 1) * gap
    collage = Image.new("RGB", (canvas_w, canvas_h), bg_rgb)

    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / len(inputs)) * 80), f"Placing image {idx + 1}")
        img = _open_image_any(p).convert("RGB")
        fitted = ImageOps.fit(img, (cell_size, cell_size), method=Image.Resampling.LANCZOS)
        r, c = divmod(idx, cols)
        x = gap + c * (cell_size + gap)
        y = gap + r * (cell_size + gap)
        collage.paste(fitted, (x, y))

    return {
        "outputs": [{"data": pil_to_bytes(collage, "PNG"), "filename": "collage.png", "mime_type": "image/png"}],
        "metadata": {"columns": cols, "rows": rows, "image_count": len(inputs)},
        "engine_used": "pillow",
    }


def remove_signature_background(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        threshold_bias = max(4, min(60, int(params.get("sensitivity", 15))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Sensitivity must be an integer.") from exc
    progress(45, "Extracting transparent handwritten signature")
    img = _open_image_any(inputs[0]).convert("RGB")
    bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    mask = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, threshold_bias
    )
    rgba = cv2.cvtColor(bgr, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = mask
    out_pil = Image.fromarray(cv2.cvtColor(rgba, cv2.COLOR_BGRA2RGBA))
    return {
        "outputs": [{"data": pil_to_bytes(out_pil, "PNG"), "filename": f"{inputs[0].stem}_signature.png", "mime_type": "image/png"}],
        "metadata": {"transparent": True},
        "engine_used": "opencv",
    }


def enhance_image_resolution(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        scale = max(2, min(4, int(params.get("scale", 2))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Scale factor must be an integer between 2 and 4.") from exc
    denoise = bool(params.get("denoise", True))

    progress(35, f"Upscaling {scale}x and sharpening details")
    img = _open_image_any(inputs[0]).convert("RGB")
    if (img.width * scale) * (img.height * scale) > 16_000_000:
        raise ValidationError("Upscaled dimensions would exceed maximum 16 MP limit; lower the scale factor or resize first.")
    bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    if denoise:
        bgr = cv2.fastNlMeansDenoisingColored(bgr, None, 5, 5, 7, 21)

    up = cv2.resize(bgr, (bgr.shape[1] * scale, bgr.shape[0] * scale), interpolation=cv2.INTER_LANCZOS4)
    lab = cv2.cvtColor(up, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    l_ch = clahe.apply(l_ch)
    merged = cv2.cvtColor(cv2.merge((l_ch, a_ch, b_ch)), cv2.COLOR_LAB2BGR)

    gauss = cv2.GaussianBlur(merged, (0, 0), 1.4)
    sharpened = cv2.addWeighted(merged, 1.35, gauss, -0.35, 0)
    out_pil = Image.fromarray(cv2.cvtColor(sharpened, cv2.COLOR_BGR2RGB))

    return {
        "outputs": [{"data": pil_to_bytes(out_pil, "PNG"), "filename": f"{inputs[0].stem}_{scale}x_enhanced.png", "mime_type": "image/png"}],
        "metadata": {"scale": scale, "new_width": out_pil.width, "new_height": out_pil.height},
        "engine_used": "opencv-lanczos-clahe",
    }
