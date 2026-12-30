"""Drawing image quality assessment for mechanical drawing preprocessing.

Evaluates whether a raster image is suitable for downstream OCR / VLM / CAD
feature recognition.  Metrics: sharpness (Laplacian variance), effective DPI
estimate, contrast, line continuity (connected-component break rate), and a
combined pass/warn/fail verdict with actionable recommendations.
"""

from __future__ import annotations

import json
import os
import statistics

from build123d_mcp.tools._paths import check_input_size, safe_input_path
from build123d_mcp.tools._raster_io import read_gray


def _sharpness_score(gray) -> float:
    """Laplacian variance — higher means sharper edges."""
    import cv2

    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _contrast_score(gray) -> dict:
    """Global contrast statistics."""
    import numpy as np

    arr = np.asarray(gray, dtype=np.float64)
    return {
        "mean": round(float(arr.mean()), 2),
        "std": round(float(arr.std()), 2),
        "min": int(arr.min()),
        "max": int(arr.max()),
        "dynamic_range": round(float(arr.max() - arr.min()) / 255.0, 4),
    }


def _line_continuity(gray) -> dict:
    """Estimate line break rate via connected-component analysis.

    A high count of tiny ink components relative to total ink area suggests
    broken lines (excessive noise or over-thinning).
    """
    import cv2
    import numpy as np

    # Binary: ink = white
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)

    # Classify components by area
    areas = stats[1:, cv2.CC_STAT_AREA]  # skip background
    if len(areas) == 0:
        return {"total_components": 0, "tiny_ratio": 0.0, "status": "no_ink"}

    total_ink = int(areas.sum())
    # "Tiny" = less than 0.01% of image area — likely noise or broken fragments
    img_area = gray.shape[0] * gray.shape[1]
    tiny_threshold = max(5, img_area * 0.0001)
    tiny_count = int((areas < tiny_threshold).sum())
    tiny_area = int(areas[areas < tiny_threshold].sum())

    return {
        "total_components": int(num_labels - 1),
        "tiny_components": tiny_count,
        "tiny_ratio": round(tiny_count / max(1, len(areas)), 4),
        "tiny_area_fraction": round(tiny_area / max(1, total_ink), 4),
        "largest_component_area": int(areas.max()),
        "median_component_area": int(statistics.median(areas.tolist())),
    }


def _estimate_dpi(width_px: int, height_px: int) -> dict:
    """Estimate effective DPI assuming standard paper sizes (A-series).

    Without metadata about physical page size, we estimate by matching the
    aspect ratio to the closest standard paper size.
    """
    import math

    if width_px <= 0 or height_px <= 0:
        return {"estimated_dpi": 0, "assumed_paper": "unknown"}

    aspect = width_px / height_px

    # Standard paper sizes (width × height in mm, landscape)
    papers = {
        "A4": (297, 210),
        "A3": (420, 297),
        "A2": (594, 420),
        "A1": (841, 594),
        "A0": (1189, 841),
        "Letter": (279.4, 215.9),
        "Legal": (355.6, 215.9),
    }

    best_match = "A4"
    best_size = papers["A4"]
    best_diff = float("inf")
    for name, (pw_mm, ph_mm) in papers.items():
        # Sheets arrive in either orientation; try the paper and its transpose.
        for w_mm, h_mm in ((pw_mm, ph_mm), (ph_mm, pw_mm)):
            diff = abs(aspect - w_mm / h_mm)
            if diff < best_diff:
                best_diff = diff
                best_match = name
                best_size = (w_mm, h_mm)

    w_mm, h_mm = best_size
    # DPI = pixels / (mm / 25.4)
    dpi_w = width_px / (w_mm / 25.4)
    dpi_h = height_px / (h_mm / 25.4)
    est_dpi = round((dpi_w + dpi_h) / 2)

    return {
        "estimated_dpi": est_dpi,
        "assumed_paper": best_match,
        "assumed_paper_mm": [w_mm, h_mm],
        "aspect_ratio": round(aspect, 4),
    }


def check_drawing_quality(
    image_path: str,
    min_dpi: int = 300,
    *,
    evidence_based: bool = False,
    rendered_dpi: float | None = None,
) -> str:
    """Assess whether a raster drawing meets quality thresholds for recognition.

    Metrics:
    - sharpness: Laplacian variance (higher = sharper). Below ~100 suggests blur.
    - effective_dpi: estimated from pixel dimensions vs standard paper sizes.
    - contrast: mean, std, dynamic range.
    - line_continuity: connected-component break rate (tiny component ratio).

    Verdict: 'pass' (all metrics OK), 'warn' (marginal — enhancement recommended),
    or 'fail' (insufficient — re-scan at higher resolution needed).

    Parameters
    ----------
    image_path : str
        Path to the raster image (PNG/JPG/TIFF).
    min_dpi : int
        Minimum acceptable effective DPI (default 300).

    Returns
    -------
    str
        JSON quality report with metrics, verdict, and recommendations.
    """
    path = safe_input_path(image_path)
    check_input_size(path, "raster")
    if not os.path.isfile(path):
        return json.dumps({"error": f"Image not found: {image_path}"})

    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            "OpenCV is not installed. Install it with: pip install opencv-python-headless"
        ) from exc

    gray = read_gray(path)
    if gray is None:
        return json.dumps({"error": f"Could not read image: {image_path}"})

    h, w = gray.shape[:2]

    sharpness = _sharpness_score(gray)
    contrast = _contrast_score(gray)
    continuity = _line_continuity(gray)
    dpi_info = _estimate_dpi(w, h)
    est_dpi = dpi_info["estimated_dpi"]
    if evidence_based:
        import math
        from PIL import Image

        with Image.open(path) as source:
            axes = source.info.get("dpi", ())
        valid = (isinstance(axes, (list, tuple)) and len(axes) == 2
                 and all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in axes))
        est_dpi = rendered_dpi if rendered_dpi is not None else min(axes) if valid else None
        dpi_info = {"source": "render" if rendered_dpi is not None else "metadata" if valid else "unknown",
                    "estimated_dpi": est_dpi}

    # --- Verdict logic -------------------------------------------------------
    issues = []
    recommendations = []

    # Sharpness: <50 is very blurry, <100 is marginal
    if sharpness < 50:
        issues.append("low_sharpness")
        recommendations.append("Image is very blurry. Consider re-scanning at higher quality.")
    elif sharpness < 100:
        issues.append("marginal_sharpness")
        recommendations.append("Image sharpness is marginal. enhance_drawing() with sharpen may help.")

    # DPI
    if est_dpi is not None and est_dpi < min_dpi:
        issues.append("low_dpi")
        recommendations.append(
            f"Estimated DPI ({est_dpi}) is below {min_dpi}. "
            "Use render_pdf() with higher dpi or re-scan; for small labels, "
            "recognize_drawing_text() on a region crop reads better than a whole page."
        )

    # Contrast: dynamic range < 0.5 means poor contrast
    if contrast["dynamic_range"] < 0.5:
        issues.append("low_contrast")
        recommendations.append("Low contrast. enhance_drawing() with clahe operation recommended.")

    # Line continuity: tiny_ratio > 0.5 suggests broken lines / excessive noise
    if continuity.get("tiny_ratio", 0) > 0.5:
        issues.append("small_components_unclassified" if evidence_based else "broken_lines")
        recommendations.append(
            "Inspect small marks against the source; they may be text or punctuation."
            if evidence_based else "High ratio of tiny ink fragments suggests broken lines or noise. "
            "enhance_drawing() with denoise may help."
        )

    # Determine verdict
    if not issues:
        verdict = "pass"
    elif any(i in ("low_sharpness", "low_dpi") for i in issues):
        verdict = "fail"
    else:
        verdict = "warn"

    return json.dumps(
        {
            "image": path,
            "size_px": [w, h],
            "verdict": verdict,
            "issues": issues,
            "recommendations": recommendations,
            "metrics": {
                "sharpness": round(sharpness, 2),
                "effective_dpi": est_dpi,
                "min_dpi_threshold": min_dpi,
                "dpi_estimate": dpi_info,
                "contrast": contrast,
                "line_continuity": continuity,
            },
            "fallback_recommended": verdict != "pass",
            "note": (
                "If verdict is warn or fail, downstream VLM/OCR should also reference "
                "the original unenhanced image to avoid amplifying artifacts."
            ),
        },
        indent=2,
    )
