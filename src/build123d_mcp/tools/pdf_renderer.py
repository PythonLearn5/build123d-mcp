"""High-resolution PDF rendering and type detection for engineering drawings.

Uses PyMuPDF (fitz) to render PDF pages at controllable DPI, and classifies
each page as vector, scanned, or mixed so downstream tools can pick the right
strategy.  Vector PDFs also yield extracted text for OCR-free dimension reading.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from build123d_mcp.tools._paths import (
    check_input_size,
    check_raster_width,
    safe_input_path,
    safe_output_path,
)

# Cap DPI to prevent excessive memory usage (A4 @ 1200 DPI ≈ 1.4 GP, ~5.6 GB RGBA).
_MAX_DPI = 1200
_DPI_PRESETS = {"preview": 150, "ocr": 300, "drawing": 400, "detail": 600}


def _classify_page(page) -> str:
    """Classify a fitz Page as 'vector', 'scanned', or 'mixed'.

    A page with text objects or vector drawings but no full-page image is
    'vector'; a page whose only content is a single large image is 'scanned';
    anything in between is 'mixed'.
    """
    # get_text('rawdict') returns structured content; 'blocks' is lighter.
    blocks = page.get_text("dict", flags=0)["blocks"]
    has_text = any(b["type"] == 0 for b in blocks)  # type 0 = text
    has_drawing = bool(page.get_drawings())
    image_list = page.get_images(full=True)

    # A single large image covering most of the page → scanned
    if image_list and not has_text and not has_drawing:
        return "scanned"
    if image_list and (has_text or has_drawing):
        return "mixed"
    if has_text or has_drawing:
        return "vector"
    return "scanned"  # images only but multiple — treat as scanned


def _parse_pages(pages: str, total: int) -> list[int]:
    """Parse a page spec string into 0-based page indices.

    '' or 'all' → all pages; '1' → [0]; '1,3,5' → [0,2,4]; '2-4' → [1,2,3].
    """
    if not pages or pages.lower() == "all":
        return list(range(total))
    result: list[int] = []
    for part in pages.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            result.extend(range(int(lo) - 1, int(hi)))
        else:
            result.append(int(part) - 1)
    # Validate
    for idx in result:
        if not 0 <= idx < total:
            raise ValueError(f"Page index {idx + 1} out of range (1..{total})")
    return sorted(set(result))


def render_pdf(
    pdf_path: str,
    dpi: int = 400,
    pages: str = "",
    output_dir: str = "pdf_pages",
) -> str:
    """Render PDF pages to high-resolution PNG and classify each page.

    Parameters
    ----------
    pdf_path : str
        Path to the PDF file.
    dpi : int
        Render resolution. Presets: 150 (preview), 300 (OCR), 400 (drawing),
        600 (detail). Max 1200. Default 400.
    pages : str
        Page selection: '' = all, '1' = first, '1,3,5' = specific, '2-4' = range.
    output_dir : str
        Directory for output PNG files.

    Returns
    -------
    str
        JSON with per-page PNG paths, page types, sizes, and render metadata.
    """
    path = safe_input_path(pdf_path)
    check_input_size(path, "cad")  # use the generous cad limit for PDFs
    if not os.path.isfile(path):
        return json.dumps({"error": f"PDF file not found: {pdf_path}"})

    # Accept preset names or numeric DPI.  dict.get's default is evaluated
    # eagerly, so int(dpi) must only run when the name is not a preset.
    if isinstance(dpi, str):
        key = dpi.lower()
        dpi = _DPI_PRESETS[key] if key in _DPI_PRESETS else int(dpi)
    if not 72 <= dpi <= _MAX_DPI:
        raise ValueError(f"dpi must be between 72 and {_MAX_DPI}, got {dpi}")

    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF (fitz) is not installed. Install it with: pip install PyMuPDF"
        ) from exc

    out = Path(safe_output_path(output_dir))
    out.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(path)
    total_pages = len(doc)
    if total_pages == 0:
        doc.close()
        return json.dumps({"error": "PDF has no pages"})

    page_indices = _parse_pages(pages, total_pages)

    zoom = dpi / 72.0  # PDF default is 72 DPI
    matrix = fitz.Matrix(zoom, zoom)
    results = []
    pdf_types = set()

    for idx in page_indices:
        page = doc[idx]
        page_type = _classify_page(page)
        pdf_types.add(page_type)

        # Bound the output bitmap before allocation: pixmap width is
        # page_width_pt * zoom, which the model controls via `dpi`.
        check_raster_width(round(page.rect.width * zoom))

        pix = page.get_pixmap(matrix=matrix, colorspace=fitz.csRGB, alpha=False)
        png_name = f"page_{idx + 1:03d}.png"
        png_path = out / png_name
        pix.save(str(png_path))

        # Extract text from vector / mixed pages (free OCR for dimensions)
        text = ""
        if page_type in ("vector", "mixed"):
            text = page.get_text("text").strip()

        results.append(
            {
                "page": idx + 1,
                "type": page_type,
                "png": str(png_path),
                "size_px": [pix.width, pix.height],
                # page.rect is in PDF points (1/72 in); convert to millimetres.
                "size_mm": [
                    round(page.rect.width * 25.4 / 72, 1),
                    round(page.rect.height * 25.4 / 72, 1),
                ],
                "effective_dpi": round(
                    pix.width / page.rect.width * 72.0, 1
                ) if page.rect.width > 0 else dpi,
                "text_extracted": bool(text),
                "text_length": len(text),
            }
        )
        page = None  # release early

    doc.close()

    # Overall PDF classification: if any page is vector → vector; all scanned → scanned
    if pdf_types == {"scanned"}:
        overall_type = "scanned"
    elif pdf_types == {"vector"}:
        overall_type = "vector"
    else:
        overall_type = "mixed"

    return json.dumps(
        {
            "pdf": path,
            "total_pages": total_pages,
            "rendered_pages": len(results),
            "dpi_requested": dpi,
            "pdf_type": overall_type,
            "pages": results,
            "output_dir": str(out),
            "warning": (
                "High DPI increases sampling resolution but cannot recover "
                "information absent from the source. If the original is blurred, "
                "consider enhance_drawing(), or read small labels via "
                "recognize_drawing_text() on a region crop."
            ),
        },
        indent=2,
    )
