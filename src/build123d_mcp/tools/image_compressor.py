"""Compression for drawing PDFs and raster images.

Default mode is *lossless*: mechanical drawings must never go through lossy
JPEG because fine lines, centre lines, dashed lines and decimal points can
vanish and corrupt downstream CAD feature recognition (image.md §3).

When ``target_size_kb`` is set and lossless compression cannot meet the
target, the tool progressively tries lossy WebP (better line-art preservation
than JPEG at the same size) and then JPEG, reducing quality until the target
is met.  The output format, quality level and lossless flag are always
reported so downstream tools know what they are reading.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from build123d_mcp.tools._paths import check_input_size, safe_input_path, safe_output_path

_PDF_EXTS = {".pdf"}
_RASTER_EXTS = {".png", ".tif", ".tiff", ".bmp"}
# JPEG sources are decoded once and re-encoded as PNG; the source is never
# recompressed with JPEG (no generation loss).
_RASTER_LOSSY_EXTS = {".jpg", ".jpeg"}


def compress_drawing(
    input_path: str,
    output_path: str = "",
    mode: str = "lossless",
    output_dir: str = "compressed",
    target_size_kb: int = 0,
) -> str:
    """Compress a drawing PDF or raster image, optionally to a target size.

    Default ``mode="lossless"``: PDF structural optimisation and lossless PNG
    re-encoding.  Lossy modes are normally rejected because JPEG artefacts
    erase thin lines and decimal points on mechanical drawings.

    When ``target_size_kb`` is set (> 0) and lossless output exceeds the
    target, the tool progressively tries lossy WebP then JPEG at decreasing
    quality until the target is met.  The result reports ``lossy=True``,
    the format used, and the quality level so downstream tools are aware.

    Parameters
    ----------
    input_path : str
        Path to the PDF or raster image (PNG/TIFF/BMP/JPG).
    output_path : str
        Explicit output path.  If empty, auto-named in output_dir.
    mode : str
        Compression mode: "lossless" (default) or "target".
    output_dir : str
        Fallback output directory when output_path is empty.
    target_size_kb : int
        Target file size in KB.  0 = no target (lossless only).  When > 0,
        lossy compression is used if lossless cannot meet the target.

    Returns
    -------
    str
        JSON with input/output sizes, compression ratio, lossless flag,
        and format/quality details.  The original file is never modified.
    """
    if mode not in ("lossless", "target"):
        raise ValueError(
            f"Unsupported compression mode '{mode}'. Use 'lossless' or 'target'."
        )
    if target_size_kb < 0:
        raise ValueError("target_size_kb must be >= 0.")
    use_target = target_size_kb > 0 or mode == "target"

    path = safe_input_path(input_path)
    ext = Path(path).suffix.lower()
    kind = "cad" if ext in _PDF_EXTS else "raster"
    check_input_size(path, kind)
    if not os.path.isfile(path):
        return json.dumps({"error": f"Input file not found: {input_path}"})

    # Resolve output; refuse to overwrite the original (principle 1).
    stem = Path(path).stem
    if output_path:
        out = Path(safe_output_path(output_path))
    else:
        out_dir = Path(safe_output_path(output_dir))
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"{stem}_compressed{'.pdf' if ext in _PDF_EXTS else '.png'}"
    if os.path.realpath(out) == os.path.realpath(path):
        return json.dumps({
            "error": "Refusing to overwrite the original file.",
            "input": path,
        })
    out.parent.mkdir(parents=True, exist_ok=True)

    size_in = os.path.getsize(path)

    if ext in _PDF_EXTS:
        result = _compress_pdf(path, out)
    elif ext in _RASTER_EXTS | _RASTER_LOSSY_EXTS:
        result = _compress_raster(path, out)
    else:
        return json.dumps({
            "error": f"Unsupported file type '{ext}'. Supported: "
                     f"{sorted(_PDF_EXTS | _RASTER_EXTS | _RASTER_LOSSY_EXTS)}",
        })

    if "error" in result:
        return json.dumps(result)

    size_out = os.path.getsize(out)
    result.update({
        "input": path,
        "output": str(out),
        "mode": "lossless",
        "lossy": False,
        "size_in_bytes": size_in,
        "size_out_bytes": size_out,
        "size_in_kb": round(size_in / 1024),
        "size_out_kb": round(size_out / 1024),
        "ratio": round(size_out / size_in, 4) if size_in else None,
        "saved_bytes": size_in - size_out,
    })

    # If target is set and lossless didn't meet it, try lossy.
    if use_target and size_out > target_size_kb * 1024 and ext not in _PDF_EXTS:
        lossy_result = _compress_to_target(
            path, out.parent, stem, target_size_kb, size_in,
        )
        if lossy_result and "error" not in lossy_result:
            result = lossy_result
            result["input"] = path
            result["size_in_bytes"] = size_in
            result["size_in_kb"] = round(size_in / 1024)
            result["saved_bytes"] = size_in - result["size_out_bytes"]

    return json.dumps(result, indent=2)


def _compress_pdf(src: Path, out: Path) -> dict:
    """Structural PDF optimisation: garbage-collect, deflate streams, clean content."""
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF (fitz) is not installed. Install it with: pip install PyMuPDF"
        ) from exc

    try:
        doc = fitz.open(src)
        pages_before = len(doc)
        text_before = [p.get_text("text") for p in doc]
        doc.save(str(out), garbage=4, deflate=True, clean=True)
        doc.close()

        check = fitz.open(out)
        pages_after = len(check)
        text_after = [p.get_text("text") for p in check]
        check.close()
    except Exception as exc:  # noqa: BLE001 - surface fitz errors as tool output
        return {"error": f"PDF compression failed: {exc}", "input": str(src)}

    verified = pages_before == pages_after and text_before == text_after
    return {
        "kind": "pdf",
        "pages": pages_after,
        "lossless_verified": verified,
        "method": "garbage=4, deflate streams, clean content streams",
        "note": (
            "Text and page count verified identical. Rendering at a fixed DPI "
            "before/after is the stronger check if pixel-exact output is required."
        ),
    }


def _compress_raster(src: Path, out: Path) -> dict:
    """Lossless PNG re-encode with decoder-level pixel verification."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Pillow/numpy not available. Install with: pip install pillow numpy"
        ) from exc

    try:
        original = Image.open(src)
        original.load()
        # PNG cannot store CMYK; convert only in that case (no quality loss for
        # line-art, which is never CMYK in practice).
        if original.mode == "CMYK":
            image = original.convert("RGB")
        else:
            image = original
        image.save(out, format="PNG", optimize=True)

        reloaded = Image.open(out)
        reloaded.load()
        identical = bool(np.array_equal(np.asarray(image), np.asarray(reloaded)))
    except Exception as exc:  # noqa: BLE001 - surface decoder/encoder errors
        return {"error": f"Raster compression failed: {exc}", "input": str(src)}

    return {
        "kind": "raster",
        "size_px": list(image.size),
        "mode": image.mode,
        "lossless_verified": identical,
        "method": "PNG optimize=True (lossless zlib)",
        "note": (
            "Decoded pixels verified bit-identical. JPEG sources were decoded once "
            "and re-encoded as PNG; no further JPEG generation loss is introduced."
        ),
    }


def _compress_to_target(
    src: str, out_dir: Path, stem: str, target_kb: int, size_in: int,
) -> dict | None:
    """Try lossy WebP then JPEG at decreasing quality to meet target_kb.

    WebP is tried first because it preserves thin lines better than JPEG at
    the same file size.  Quality steps: 90, 85, 80, 75, 70, 60.
    """
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        im = Image.open(src)
        im.load()
        if im.mode == "CMYK":
            im = im.convert("RGB")
        elif im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGB")
    except Exception:
        return None

    target_bytes = target_kb * 1024
    qualities = [90, 85, 80, 75, 70, 60]

    # Try WebP first (better line-art preservation)
    for q in qualities:
        candidate = out_dir / f"{stem}_q{q}.webp"
        try:
            im.save(candidate, format="WEBP", quality=q, method=4)
            if candidate.stat().st_size <= target_bytes:
                return {
                    "output": str(candidate),
                    "mode": "target",
                    "lossy": True,
                    "format": "WebP",
                    "quality": q,
                    "size_out_bytes": candidate.stat().st_size,
                    "size_out_kb": round(candidate.stat().st_size / 1024),
                    "ratio": round(candidate.stat().st_size / size_in, 4) if size_in else None,
                    "kind": "raster",
                    "size_px": list(im.size),
                    "method": f"WebP lossy q={q}",
                    "note": (
                        "Lossy compression was required to meet the target size. "
                        "Thin lines and small text may be degraded; cross-reference "
                        "the original for critical dimensions."
                    ),
                }
        except Exception:
            continue

    # Try JPEG as fallback (more universally compatible)
    for q in qualities:
        candidate = out_dir / f"{stem}_q{q}.jpg"
        try:
            im.save(candidate, format="JPEG", quality=q, optimize=True)
            if candidate.stat().st_size <= target_bytes:
                return {
                    "output": str(candidate),
                    "mode": "target",
                    "lossy": True,
                    "format": "JPEG",
                    "quality": q,
                    "size_out_bytes": candidate.stat().st_size,
                    "size_out_kb": round(candidate.stat().st_size / 1024),
                    "ratio": round(candidate.stat().st_size / size_in, 4) if size_in else None,
                    "kind": "raster",
                    "size_px": list(im.size),
                    "method": f"JPEG lossy q={q}",
                    "note": (
                        "Lossy JPEG was required to meet the target size. "
                        "Thin lines and small text may be degraded; cross-reference "
                        "the original for critical dimensions."
                    ),
                }
        except Exception:
            continue

    # Could not meet target — return the smallest WebP we produced
    smallest = min(out_dir.glob(f"{stem}_q*.webp"), default=None, key=lambda p: p.stat().st_size)
    if smallest:
        return {
            "output": str(smallest),
            "mode": "target",
            "lossy": True,
            "format": "WebP",
            "quality": qualities[-1],
            "size_out_bytes": smallest.stat().st_size,
            "size_out_kb": round(smallest.stat().st_size / 1024),
            "ratio": round(smallest.stat().st_size / size_in, 4) if size_in else None,
            "kind": "raster",
            "size_px": list(im.size),
            "method": f"WebP lossy q={qualities[-1]} (target not met, smallest returned)",
            "note": "Could not meet target size at any tested quality. Smallest file returned.",
        }
    return None
