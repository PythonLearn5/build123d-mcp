"""OCR text channel for raster engineering drawings (RapidOCR / PP-OCR).

Returns raw strings — dimension labels, title-block fields, notes — each with a
confidence and a pixel box in *full-page* coordinates. No semantic parsing:
deciding what a number means is the caller's job. Low-confidence hits are
reported separately, never "corrected".

Why regions: the detector downsizes any input side longer than 2000 px, so on a
whole sheet the small labels vanish. Feed the crops from prepare_drawing (or
pass ``region_bbox``); boxes are offset back to page coordinates.

Unicode paths: PIL decodes the bytes, so Windows Chinese file names are fine.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from build123d_mcp.tools._paths import check_input_size, safe_input_path, safe_output_path
from build123d_mcp.tools._raster_io import write_image

_ENGINE = None
_ENGINE_LOCK = threading.Lock()
# Ask the engine for everything above this floor, then split by min_confidence,
# so uncertain hits stay visible to the caller instead of being dropped silently.
_FLOOR = 0.3


def _engine():
    global _ENGINE
    if _ENGINE is None:
        with _ENGINE_LOCK:
            if _ENGINE is None:
                from rapidocr import RapidOCR

                _ENGINE = RapidOCR(params={"Global.log_level": "error"})
    return _ENGINE


def engine_info() -> dict:
    from importlib.metadata import version

    return {"name": "rapidocr", "version": version("rapidocr")}


def _load_bgr(path: str):
    import numpy as np
    from PIL import Image

    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"))
    # RapidOCR reads 3-channel arrays as BGR (OpenCV convention).
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _parse_bbox(bbox, width: int, height: int) -> list[int]:
    if len(bbox) != 4:
        raise ValueError("region_bbox must be [x0, y0, x1, y1]")
    x0, y0, x1, y1 = (int(v) for v in bbox)
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError(
            f"region_bbox {bbox} is outside image bounds [0, 0, {width}, {height}]"
        )
    return [x0, y0, x1, y1]


def _recognize(bgr, offset: tuple[int, int], min_confidence: float):
    """OCR one BGR image; boxes are offset by (dx, dy) to page coordinates."""
    import numpy as np

    dx, dy = offset
    result = _engine()(bgr, text_score=_FLOOR)
    boxes, low = [], []
    if result.txts is None:
        return boxes, low
    height, width = bgr.shape[:2]
    for poly, text, score in zip(result.boxes, result.txts, result.scores):
        poly = np.asarray(poly)
        entry = {
            "text": text,
            "confidence": round(float(score), 4),
            "bbox_px": [
                int(max(0, dx + poly[:, 0].min())),
                int(max(0, dy + poly[:, 1].min())),
                int(min(dx + width, dx + poly[:, 0].max())),
                int(min(dy + height, dy + poly[:, 1].max())),
            ],
        }
        (boxes if score >= min_confidence else low).append(entry)
    return boxes, low


def _draw_overview(page, groups, out_path: str) -> None:
    """Paint recognised boxes on the page; numbers match ``text_boxes`` order."""
    import cv2

    canvas = page.copy()
    for boxes, color in groups:
        for index, box in enumerate(boxes, 1):
            x0, y0, x1, y1 = box["bbox_px"]
            cv2.rectangle(canvas, (x0, y0), (x1, y1), color, 2)
            cv2.putText(canvas, str(index), (x0, max(14, y0 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    write_image(out_path, canvas)


def recognize_regions(
    image_path: str,
    regions: list[dict] | None,
    min_confidence: float = 0.5,
    output_dir: str = "",
) -> dict:
    """OCR one image either per pre-detected region or as a whole page.

    ``regions`` is the ``regions`` list from prepare_drawing (``id``, ``role``,
    ``bbox_px``); ``None``/empty OCRs the full image. Boxes are always in page
    pixels. When ``output_dir`` is given, an annotated overview PNG is written.
    """
    path = safe_input_path(image_path)
    page = _load_bgr(path)
    height, width = page.shape[:2]

    started = time.perf_counter()
    targets = regions or [{"id": None, "role": "full_page", "bbox_px": [0, 0, width, height]}]
    results = []
    for region in targets:
        x0, y0, x1, y1 = _parse_bbox(region["bbox_px"], width, height)
        boxes, low = _recognize(page[y0:y1, x0:x1], (x0, y0), min_confidence)
        results.append({
            "region_id": region.get("id"),
            "role": region.get("role"),
            "bbox_px": [x0, y0, x1, y1],
            "count": len(boxes),
            "text": "\n".join(b["text"] for b in boxes),
            "text_boxes": boxes,
            "low_confidence": low,
        })

    overview = None
    if output_dir:
        overview = str(Path(safe_output_path(output_dir)) / "ocr_overview.png")
        _draw_overview(
            page,
            [([b for b in r["text_boxes"]], (0, 0, 255)) for r in results]
            + [([b for b in r["low_confidence"]], (0, 165, 255)) for r in results],
            overview,
        )

    all_boxes = [b for r in results for b in r["text_boxes"]]
    return {
        "source_image": path,
        "image_size_px": [width, height],
        "engine": engine_info(),
        "min_confidence": min_confidence,
        "elapsed_s": round(time.perf_counter() - started, 3),
        "count": len(all_boxes),
        "low_confidence_count": sum(len(r["low_confidence"]) for r in results),
        "regions": results,
        "overview": overview,
    }


def recognize_drawing_text(
    image_path: str,
    region_bbox: list[int] | None = None,
    min_confidence: float = 0.5,
    output_dir: str = "",
) -> str:
    """Recognise printed text in a raster drawing or in one region of it.

    Parameters
    ----------
    image_path : str
        PNG/JPEG/TIFF drawing under an allowed read root.
    region_bbox : list[int] | None
        Optional [x0, y0, x1, y1] crop in source pixels (e.g. a prepare_drawing
        region). Small text survives far better in crops than on a whole sheet.
    min_confidence : float
        Keep boxes at or above this confidence (0..1, default 0.5). Hits below
        it but above 0.3 are returned under ``low_confidence``.
    output_dir : str
        Optional directory for an annotated overview PNG (``ocr_overview.png``)
        with boxes numbered to match ``text_boxes``.

    Returns
    -------
    str
        JSON with ``text`` (all boxes joined by newlines), ``text_boxes`` (text,
        confidence, page-pixel bbox), ``low_confidence`` hits and engine info.
    """
    path = safe_input_path(image_path)
    check_input_size(path, "raster")
    if not os.path.isfile(path):
        return json.dumps({"error": f"Raster drawing not found: {image_path}"})
    if not 0.0 <= min_confidence <= 1.0:
        raise ValueError("min_confidence must be between 0 and 1")

    result = recognize_regions(
        path,
        [{"id": 1, "role": "crop", "bbox_px": region_bbox}] if region_bbox else None,
        min_confidence=min_confidence,
        output_dir=output_dir,
    )
    entry = result.pop("regions")[0]
    result.update({
        "region_bbox_px": entry["bbox_px"],
        "text": entry["text"],
        "text_boxes": entry["text_boxes"],
        "low_confidence": entry["low_confidence"],
    })
    return json.dumps(result, indent=2)
