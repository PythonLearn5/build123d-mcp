"""OpenCV-based image enhancement for mechanical engineering drawings.

Implements conservative enhancement tuned for line-art / technical drawings:
Background normalization uses morphological closing only to estimate paper
brightness. Projection profiles estimate fine skew on normalized paper;
Hough lines provide an independent check when present.

Every geometric transform (deskew) records its matrix so downstream OCR
coordinates can be mapped back to the source image.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from build123d_mcp.tools._paths import check_input_size, safe_input_path, safe_output_path
from build123d_mcp.tools._raster_io import read_gray, write_image

# Valid operation tokens
_OPS = {"denoise", "flatten", "despeckle", "clahe", "sharpen", "threshold", "deskew"}
_SPECKS_PER_MP = 1000

def _parse_operations(operations: str) -> list[str]:
    """Parse comma-separated operation string into validated list."""
    ops = [o.strip().lower() for o in operations.split(",") if o.strip()]
    invalid = [o for o in ops if o not in _OPS]
    if invalid:
        raise ValueError(
            f"Unknown operations: {invalid}. Valid: {sorted(_OPS)}"
        )
    return ops


def _denoise(gray, method: str = "median", strength: int = 5):
    """Apply denoising.  Median preserves edges better than Gaussian for line art."""
    import cv2

    if method == "median":
        k = max(3, strength | 1)  # ensure odd
        return cv2.medianBlur(gray, k)
    if method == "gaussian":
        k = max(3, strength | 1)
        return cv2.GaussianBlur(gray, (k, k), 0)
    if method == "nlm":  # non-local means — strongest, slowest
        return cv2.fastNlMeansDenoising(gray, None, h=strength, templateWindowSize=7,
                                        searchWindowSize=21)
    raise ValueError(f"Unknown denoise method: {method}")


def _stroke_width(gray):
    import cv2
    import numpy as np

    ink = (gray < 128).astype(np.uint8)
    if not ink.any() or ink.all():
        return 0.0
    dt = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    return float(2 * np.percentile(dt[ink != 0], 99.5) - 1)


def _flatten(gray, width):
    import cv2
    import numpy as np

    k = max(15, min(61, round(8 * width) | 1))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    paper = cv2.GaussianBlur(paper, (0, 0), k / 3)
    return cv2.divide(gray, np.maximum(paper, 128), scale=255)


def _noise_sigma(gray):
    import cv2
    import numpy as np

    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.int16)
    response = cv2.filter2D(gray, cv2.CV_16S, kernel)
    return float(np.median(np.abs(response))) / (6 * 0.6745)


def _despeckle(gray):
    import cv2

    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    small = stats[:, cv2.CC_STAT_AREA] <= 3
    small[0] = False
    count = int(small.sum())
    if count:
        gray = gray.copy()
        gray[small[labels]] = 255
    return gray, count


def _clahe(gray, clip_limit: float = 2.0):
    """Apply CLAHE (Contrast Limited Adaptive Histogram Equalization)."""
    import cv2

    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    return clahe.apply(gray)


def _sharpen(gray, amount: float = 0.5):
    """Unsharp mask: blend original with a Gaussian-blurred subtraction."""
    import cv2

    blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=1.0)
    sharpened = cv2.addWeighted(gray, 1 + amount, blurred, -amount, 0)
    return sharpened


def _adaptive_threshold(gray):
    """Adaptive (local) thresholding — better than global for uneven illumination."""
    import cv2

    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY, blockSize=15, C=10,
    )


def _detect_skew_angle(gray, angle_limit: float = 15.0) -> float | None:
    """Detect document skew angle in degrees via Hough line transform.

    Returns None when there is no independent line estimate.
    """
    import cv2
    import numpy as np

    # Binary inverse so lines (dark) become white for Hough
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Detect lines — minLineLength tuned to page width fraction
    h, w = gray.shape[:2]
    min_len = max(50, w // 4)
    lines = cv2.HoughLinesP(
        binary, rho=1, theta=np.pi / 180, threshold=100,
        minLineLength=min_len, maxLineGap=20,
    )
    if lines is None:
        return None

    angles = []
    # OpenCV 4 returns shape (N, 1, 4); OpenCV 5 returns (N, 4) — handle both.
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        # Normalize to [-90, 90]
        if angle > 90:
            angle -= 180
        elif angle < -90:
            angle += 180
        # Keep only near-horizontal lines (skew candidates)
        if abs(angle) <= angle_limit:
            angles.append(angle)

    if not angles:
        return None

    # Median is robust to outliers (vertical lines, annotations)
    import statistics
    return statistics.median(angles)


def _projection_skew(gray):
    import cv2
    import numpy as np

    h, w = gray.shape
    scale = min(1.0, 1000 / max(h, w))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    _, ink = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    rows, cols = ink.sum(axis=1).var(), ink.sum(axis=0).var()
    orientation = ("upright" if rows > 2 * cols else
                   "sideways" if cols > 2 * rows else "uncertain")
    angles = np.arange(-5, 5.25, 0.25)
    scores = []
    for angle in angles:
        matrix = cv2.getRotationMatrix2D((size[0] / 2, size[1] / 2), angle, 1)
        rotated = cv2.warpAffine(ink, matrix, size, flags=cv2.INTER_NEAREST)
        scores.append(rotated.sum(axis=1).var())
    i = int(np.argmax(scores))
    peak = float(angles[i])
    prominence = float(scores[i] / max(float(np.median(scores)), 1e-9))
    boundary = i in (0, len(scores) - 1)
    if not boundary:
        a, b, c = scores[i - 1:i + 2]
        curvature = a - 2 * b + c
        if curvature:
            peak += 0.25 * float(np.clip((a - c) / (2 * curvature), -1, 1))
    hough = _detect_skew_angle(small)
    if prominence < 2:
        reason = "low_prominence"
    elif boundary:
        reason = "boundary_peak"
    elif hough is not None and abs(hough - peak) > 1:
        reason = "hough_disagreement"
    elif abs(peak) <= 0.1:
        reason = "aligned"
    else:
        reason = "corrected"
    return {"projection_deg": round(peak, 4), "prominence": round(prominence, 4),
            "hough_deg": hough, "orientation": orientation, "reason": reason}


def _deskew(gray, angle: float):
    """Rotate by the measured image-coordinate slope. Return (rotated, matrix)."""
    import cv2

    h, w = gray.shape[:2]
    center = (w / 2.0, h / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    # Compute new bounding box to avoid clipping
    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])
    new_w = int(h * sin + w * cos)
    new_h = int(h * cos + w * sin)
    matrix[0, 2] += (new_w - w) / 2.0
    matrix[1, 2] += (new_h - h) / 2.0
    rotated = cv2.warpAffine(gray, matrix, (new_w, new_h),
                             flags=cv2.INTER_CUBIC,
                             borderMode=cv2.BORDER_REPLICATE)
    # 2×3 affine matrix as nested list for JSON serialization
    return rotated, matrix.tolist()


def enhance_drawing(
    image_path: str,
    output_path: str = "",
    operations: str = "denoise,clahe,sharpen",
    deskew: bool = True,
    denoise_method: str = "median",
    clip_limit: float = 2.0,
    denoise_strength: int = 5,
    sharpen_amount: float = 0.5,
    output_dir: str = "enhanced",
    denoise_mode: str | None = None,
) -> str:
    """Enhance a raster engineering drawing using OpenCV.

    Cleanup stages (despeckle, flatten, auto filtering) precede deskew.
    Remaining operations run left-to-right. Deskew records its forward matrix.

    Parameters
    ----------
    image_path : str
        Source image (PNG/JPG/TIFF).
    output_path : str
        Explicit output path.  If empty, auto-named in output_dir.
    operations : str
        Comma-separated: despeckle, flatten, denoise, clahe, sharpen, threshold.
    deskew : bool
        Whether to detect and correct page skew (default True).
    denoise_method : str
        'median' (default, edge-preserving), 'gaussian', or 'nlm' (strongest).
    clip_limit : float
        CLAHE clip limit (default 2.0 — conservative).
    denoise_strength : int
        Kernel size for median/gaussian, or h parameter for NLM.
    sharpen_amount : float
        Unsharp mask blend factor (default 0.5).
    output_dir : str
        Fallback output directory when output_path is empty.
    denoise_mode : str, optional
        auto, median, gaussian, nlm, or none. Overrides denoise_method.

    Returns
    -------
    str
        JSON with enhanced image path, applied operations, and transform matrix.
    """
    path = safe_input_path(image_path)
    check_input_size(path, "raster")
    if not os.path.isfile(path):
        return json.dumps({"error": f"Image not found: {image_path}"})

    ops = _parse_operations(operations)
    mode = denoise_method if denoise_mode is None else denoise_mode
    if mode not in {"auto", "median", "gaussian", "nlm", "none"}:
        raise ValueError(f"Unknown denoise mode: {mode}")

    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            "OpenCV is not installed. Install it with: pip install opencv-python-headless"
        ) from exc

    # Load as grayscale — mechanical drawings are line art
    image = read_gray(path)
    if image is None:
        return json.dumps({"error": f"Could not read image: {image_path}"})

    h_in, w_in = image.shape[:2]
    transforms = []
    applied_ops = []

    auto = mode == "auto" and "denoise" in ops
    sigma = _noise_sigma(image) if auto else None
    noise_report = None
    if auto or "despeckle" in ops:
        image, count = _despeckle(image)
        density = count * 1e6 / image.size
        noise_report = {"specks": count, "specks_per_mp": round(density, 2),
                        "sigma_median": round(sigma, 3) if auto else None}
        applied_ops.append("despeckle")
    width = _stroke_width(image) if auto or deskew or "flatten" in ops else None
    if "flatten" in ops:
        image = _flatten(image, width)
        applied_ops.append("flatten")
    if auto:
        noise_report["stroke_width_px"] = round(width, 2)
        if sigma >= 5:
            image = cv2.bilateralFilter(image, 5, 25, 5)
            applied_ops.append("denoise(bilateral)")
        if density > _SPECKS_PER_MP and width >= 3:
            k = min(7, 2 * int(width) - 3)
            image = cv2.medianBlur(image, k)
            applied_ops.append(f"denoise(median,k={k})")

    deskew_report = None
    skew_angle = 0.0
    if deskew:
        detection = image if "flatten" in ops else _flatten(image, width)
        deskew_report = _projection_skew(detection)
        if deskew_report["reason"] == "corrected":
            skew_angle = deskew_report["projection_deg"]
            image, matrix = _deskew(image, skew_angle)
            transforms.append({
                "kind": "deskew",
                "angle_deg": round(skew_angle, 4),
                "matrix_2x3": matrix,
            })
            applied_ops.append(f"deskew({skew_angle:.2f}°)")

    # Apply operations in order
    for op in ops:
        if op == "denoise" and mode not in {"auto", "none"}:
            image = _denoise(image, mode, denoise_strength)
            applied_ops.append(f"denoise({mode})")
        elif op == "clahe":
            image = _clahe(image, clip_limit)
            applied_ops.append(f"clahe(clip={clip_limit})")
        elif op == "sharpen":
            image = _sharpen(image, sharpen_amount)
            applied_ops.append(f"sharpen(amount={sharpen_amount})")
        elif op == "threshold":
            image = _adaptive_threshold(image)
            applied_ops.append("threshold(adaptive)")

    h_out, w_out = image.shape[:2]

    # Determine output path
    if output_path:
        out = Path(safe_output_path(output_path))
    else:
        out = Path(safe_output_path(output_dir))
        out.mkdir(parents=True, exist_ok=True)
        stem = Path(path).stem
        out = out / f"{stem}_enhanced.png"

    out.parent.mkdir(parents=True, exist_ok=True)
    write_image(out, image)

    result = {
        "input": path,
        "output": str(out),
        "input_size_px": [w_in, h_in],
        "output_size_px": [w_out, h_out],
        "operations_requested": operations,
        "operations_applied": applied_ops,
        "transforms": transforms,
        "noise_report": noise_report,
        "deskew_report": deskew_report,
        "skew_corrected_deg": round(skew_angle, 4) if deskew else None,
        "note": (
            "Morphological closing estimates the paper background only. "
            "Orientation is advisory; no quarter-turn is applied."
        ),
    }

    # Include coordinate mapping hint when deskew was applied.  matrix_2x3 is the
    # forward map source -> enhanced (cv2.warpAffine convention:
    # dst(x, y) = src(M^-1 @ [x, y, 1])), so back-mapping needs the inverse.
    if transforms:
        result["coordinate_mapping"] = (
            "Use transforms[].matrix_2x3 as the forward map source -> enhanced "
            "(dst(x, y) = src(M^-1 @ [x, y, 1])). To map enhanced-image coordinates "
            "back to source, invert it: src = M^-1 @ [x, y, 1]^T."
        )

    return json.dumps(result, indent=2)
