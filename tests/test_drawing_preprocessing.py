"""Tests for the drawing-preprocessing tools (image.md's six core goals).

Goals covered
-------------
* 高清化 render_pdf (high-DPI rasterisation)
* 去噪     enhance_drawing denoise
* 纠偏     enhance_drawing deskew
* 增强     enhance_drawing clahe / sharpen / threshold
* 压缩     compress_drawing (lossless only)
* 分区     prepare_drawing regions + the preprocess_drawing pipeline
* 识字     recognize_drawing_text / pipeline OCR step (test_text_recognizer.py)

Synthetic images are generated with Pillow/numpy so the suite needs no
binary fixtures.  Behavioural thresholds below were calibrated against
OpenCV 5.1 and PyMuPDF; conservative margins are used so the assertions
express the contract (measurable improvement) rather than exact values.
"""

import io
import json
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from build123d_mcp.tools.image_compressor import compress_drawing
from build123d_mcp.tools.image_enhancer import enhance_drawing
from build123d_mcp.tools.pdf_renderer import render_pdf
from build123d_mcp.tools.preprocess_drawing import preprocess_drawing
from build123d_mcp.tools.prepare_drawing import prepare_drawing
from build123d_mcp.tools.quality_checker import check_drawing_quality

# A4 portrait at 150 dpi — lets check_drawing_quality estimate 150 dpi.
A4_AT_150DPI = (1240, 1754)


# --------------------------------------------------------------------------- #
# Synthetic fixtures
# --------------------------------------------------------------------------- #
def _drawing(size=(800, 600), background=255, ink=0):
    """Axis-aligned line drawing: frame, horizontal rules, two circles (no text).

    All strokes are 3 px wide — the line weight of a real drawing scanned at
    300+ dpi, and thin enough to be a realistic challenge for the denoiser
    while surviving its default 5x5 median kernel.
    """
    img = Image.new("L", size, background)
    d = ImageDraw.Draw(img)
    w, h = size
    d.rectangle((30, 30, w - 30, h - 30), outline=ink, width=3)
    for y in range(90, h - 60, 60):
        d.line((60, y, w // 2 - 40, y), fill=ink, width=3)
    d.ellipse((w // 2 + 60, 120, w // 2 + 320, 380), outline=ink, width=3)
    d.ellipse((w // 2 + 140, 200, w // 2 + 240, 300), outline=ink, width=3)
    return img


def _two_views(size=(1000, 700)):
    """Sheet with two spatially separated view clusters (region detection)."""
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    w, h = size
    d.ellipse((w * 0.08, h * 0.14, w * 0.35, h * 0.51), outline="black", width=5)
    d.ellipse((w * 0.60, h * 0.19, w * 0.88, h * 0.59), outline="black", width=5)
    return img


def _skewed_drawing(path, slope_deg, size=(1200, 800)):
    """Rotate an axis-aligned drawing so its rules slope by ``slope_deg``.

    The detector reports the angle of near-horizontal lines in image
    coordinates (y down): lines sloping *downwards* to the right are positive.
    cv2.getRotationMatrix2D uses the opposite sign convention, hence the negation.
    """
    import cv2

    arr = np.asarray(_drawing(size))
    h, w = arr.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -slope_deg, 1.0)
    rotated = cv2.warpAffine(arr, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    Image.fromarray(rotated).save(path)


def _salt_pepper(img, ratio=0.02, seed=0):
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).copy()
    noisy = rng.random(arr.shape) < ratio
    arr[noisy] = np.where(rng.random(int(noisy.sum())) < 0.5, 0, 255)
    return Image.fromarray(arr)


def _lapvar(path):
    """Laplacian variance — the same sharpness proxy quality_checker reports."""
    import cv2

    arr = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    return float(cv2.Laplacian(arr, cv2.CV_64F).var())


def _make_pdf(path, vector_pages=1, scanned_pages=1):
    import fitz

    doc = fitz.open()
    for _ in range(vector_pages):
        page = doc.new_page()  # A4 portrait: 595 x 842 pt
        page.draw_rect(fitz.Rect(72, 72, 300, 240), width=1.5)
        page.draw_line(fitz.Point(72, 300), fitz.Point(400, 300), width=1)
        page.insert_text(fitz.Point(72, 350), "SECTION A-A  SCALE 1:2", fontsize=12)
    if scanned_pages:
        scan = Image.new("RGB", (600, 850), "white")
        ImageDraw.Draw(scan).rectangle((40, 40, 560, 810), outline="black", width=4)
        buf = io.BytesIO()
        scan.save(buf, format="PNG")
        for _ in range(scanned_pages):
            page = doc.new_page()
            page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    doc.close()


# --------------------------------------------------------------------------- #
# 纠偏 deskew
# --------------------------------------------------------------------------- #
def test_deskew_detects_and_corrects_rotation(tmp_path):
    src, out = tmp_path / "skewed.png", tmp_path / "deskewed.png"
    _skewed_drawing(src, 3.0)
    result = json.loads(enhance_drawing(str(src), output_path=str(out), operations="denoise"))

    assert abs(result["skew_corrected_deg"] - 3.0) < 0.3
    assert result["operations_applied"][0].startswith("deskew(")
    assert len(result["transforms"]) == 1
    transform = result["transforms"][0]
    assert transform["kind"] == "deskew"
    assert abs(transform["angle_deg"] - 3.0) < 0.3

    # The canvas grows to hold the rotated page without clipping the frame.
    w_in, h_in = result["input_size_px"]
    w_out, h_out = result["output_size_px"]
    assert w_out > w_in and h_out > h_in
    assert Image.open(out).size == (w_out, h_out)

    # matrix_2x3 is the forward map source -> enhanced: the page centre must
    # land on the centre of the enlarged canvas.
    m = transform["matrix_2x3"]
    cx, cy = w_in / 2, h_in / 2
    mx = m[0][0] * cx + m[0][1] * cy + m[0][2]
    my = m[1][0] * cx + m[1][1] * cy + m[1][2]
    assert abs(mx - w_out / 2) < 1.0
    assert abs(my - h_out / 2) < 1.0
    assert "coordinate_mapping" in result

    # Second pass on the corrected page finds nothing left to rotate.
    again = json.loads(enhance_drawing(str(out), output_path=str(tmp_path / "again.png")))
    assert again["transforms"] == []
    assert abs(again["skew_corrected_deg"]) < 0.1


def test_deskew_reports_sign_of_line_slope(tmp_path):
    """Lines sloping *up* to the right are reported negative (image y is down)."""
    src, out = tmp_path / "skewed_up.png", tmp_path / "deskewed_up.png"
    _skewed_drawing(src, -2.5)
    result = json.loads(enhance_drawing(str(src), output_path=str(out), operations="denoise"))

    assert -2.5 - 0.5 < result["skew_corrected_deg"] < -2.5 + 0.5
    assert result["transforms"][0]["angle_deg"] < 0
    assert json.loads(enhance_drawing(str(out), output_path=str(tmp_path / "again.png")))["transforms"] == []


def test_deskew_leaves_aligned_page_untouched(tmp_path):
    src, out = tmp_path / "aligned.png", tmp_path / "enhanced.png"
    _drawing().save(src)
    result = json.loads(enhance_drawing(str(src), output_path=str(out)))

    assert abs(result["skew_corrected_deg"]) < 0.1
    assert result["transforms"] == []
    assert "coordinate_mapping" not in result
    assert result["input_size_px"] == result["output_size_px"]
    assert Image.open(out).size == Image.open(src).size


def test_deskew_can_be_disabled(tmp_path):
    src, out = tmp_path / "skewed.png", tmp_path / "enhanced.png"
    _skewed_drawing(src, 3.0)
    result = json.loads(enhance_drawing(str(src), output_path=str(out), deskew=False))

    assert result["skew_corrected_deg"] is None
    assert result["transforms"] == []
    assert result["input_size_px"] == result["output_size_px"]


# --------------------------------------------------------------------------- #
# 去噪 / 增强 denoise, clahe, sharpen, threshold
# --------------------------------------------------------------------------- #
def test_denoise_removes_salt_and_pepper_noise(tmp_path):
    clean = _drawing()
    noisy = _salt_pepper(clean, ratio=0.02)
    src, out = tmp_path / "noisy.png", tmp_path / "denoised.png"
    noisy.save(src)
    result = json.loads(enhance_drawing(str(src), output_path=str(out), operations="denoise", deskew=False))

    assert result["operations_applied"] == ["denoise(median)"]
    clean_arr = np.asarray(clean, dtype=np.int16)
    err_in = np.abs(np.asarray(noisy, dtype=np.int16) - clean_arr).mean()
    err_out = np.abs(np.asarray(Image.open(out), dtype=np.int16) - clean_arr).mean()
    # Median filtering is edge-preserving: the 3 px rules survive (calibrated:
    # 99 % of rule pixels kept) while salt-and-pepper noise drops by >4x.
    assert err_out < err_in / 4


def test_clahe_increases_local_contrast(tmp_path):
    # A faint, slightly soft scan (light ink on near-white, mild defocus) has a
    # narrow, continuous histogram — exactly what adaptive equalisation targets.
    # CLAHE is deliberately conservative on crisp two-tone art, so the blur is
    # what makes the effect measurable.
    src, out = tmp_path / "faint.png", tmp_path / "clahe.png"
    _drawing(background=230, ink=170).filter(ImageFilter.GaussianBlur(4)).save(src)
    result = json.loads(enhance_drawing(str(src), output_path=str(out), operations="clahe", deskew=False))

    assert result["operations_applied"] == ["clahe(clip=2.0)"]
    arr_in = np.asarray(Image.open(src), dtype=np.float64)
    arr_out = np.asarray(Image.open(out), dtype=np.float64)
    # Calibrated on OpenCV 5.1: std 4.6 -> 10.3 (x2.2), dynamic range 20 -> 48.
    assert arr_out.std() > arr_in.std() * 1.8
    assert (arr_out.max() - arr_out.min()) > (arr_in.max() - arr_in.min()) * 2

    # A higher clip limit equalises more aggressively.
    stronger = tmp_path / "clahe_strong.png"
    json.loads(enhance_drawing(str(src), output_path=str(stronger), operations="clahe", clip_limit=4.0, deskew=False))
    assert np.asarray(Image.open(stronger), dtype=np.float64).std() > arr_out.std()


def test_sharpen_increases_edge_acuity(tmp_path):
    src, out = tmp_path / "blurred.png", tmp_path / "sharpened.png"
    _drawing().filter(ImageFilter.GaussianBlur(1.5)).save(src)
    result = json.loads(enhance_drawing(str(src), output_path=str(out), operations="sharpen", deskew=False))

    assert result["operations_applied"] == ["sharpen(amount=0.5)"]
    assert _lapvar(out) > _lapvar(src) * 1.2

    # A stronger amount sharpens more.
    stronger = tmp_path / "sharpened_strong.png"
    json.loads(enhance_drawing(str(src), output_path=str(stronger), operations="sharpen", sharpen_amount=0.9, deskew=False))
    assert _lapvar(stronger) > _lapvar(out)


def test_threshold_binarises_to_pure_black_and_white(tmp_path):
    src, out = tmp_path / "grey.png", tmp_path / "bw.png"
    _drawing(background=235, ink=60).save(src)  # low-contrast greyscale scan
    result = json.loads(enhance_drawing(str(src), output_path=str(out), operations="threshold", deskew=False))

    assert result["operations_applied"] == ["threshold(adaptive)"]
    values = set(np.unique(np.asarray(Image.open(out))).tolist())
    assert values <= {0, 255}


def test_operations_apply_in_requested_order_and_reject_unknown(tmp_path):
    src = tmp_path / "drawing.png"
    _drawing((300, 200)).save(src)
    result = json.loads(enhance_drawing(str(src), output_path=str(tmp_path / "out.png"), operations="sharpen,denoise", deskew=False))

    assert result["operations_requested"] == "sharpen,denoise"
    assert result["operations_applied"] == ["sharpen(amount=0.5)", "denoise(median)"]

    with pytest.raises(ValueError, match="Unknown operations"):
        enhance_drawing(str(src), operations="denoise,inpaint")


def test_default_enhance_chain_writes_named_output(tmp_path):
    src = tmp_path / "part.png"
    _drawing((300, 200)).save(src)
    result = json.loads(enhance_drawing(str(src), output_dir=str(tmp_path / "enhanced")))

    assert Path(result["output"]).name == "part_enhanced.png"
    assert Path(result["output"]).is_file()
    assert result["operations_applied"] == [
        "denoise(median)", "clahe(clip=2.0)", "sharpen(amount=0.5)",
    ]


# --------------------------------------------------------------------------- #
# 扫描图纸的背景、去噪与纠偏
# --------------------------------------------------------------------------- #
def _enhance_array(tmp_path, arr, ops, deskew=False):
    src, out = tmp_path / "scan.png", tmp_path / "output.png"
    Image.fromarray(arr).save(src)
    result = json.loads(enhance_drawing(str(src), str(out), ops, deskew, denoise_mode="auto"))
    return result, np.array(Image.open(out))


def test_flatten_whitens_shaded_paper_without_moving_contours(tmp_path):
    clean = np.asarray(_drawing())
    paper = np.broadcast_to(np.linspace(140, 235, 800), clean.shape).copy()
    paper[205:265, 90:200] -= 20
    scan = np.where(clean == 0, 0, paper).astype(np.uint8)
    scan[400, 100:300] = 100
    result, out = _enhance_array(tmp_path, scan, "flatten")
    assert result["operations_applied"] == ["flatten"]
    assert np.percentile(out[clean != 0], 5) >= 250
    assert out[230, 150] >= 250
    assert np.all(out[400, 100:300] < 200)
    assert np.array_equal(out == 0, clean == 0)


def test_auto_despeckle_preserves_thin_lines_and_larger_dots(tmp_path):
    clean = np.full((300, 500), 255, np.uint8)
    clean[20::30, 10:480] = 0
    clean[25:28, 50:53] = 0
    noisy = np.asarray(_salt_pepper(Image.fromarray(clean), ratio=0.01))
    result, out = _enhance_array(tmp_path, noisy, "denoise,despeckle")
    assert result["noise_report"]["specks_per_mp"] > 1000
    assert result["operations_applied"] == ["despeckle"]
    assert np.mean(out[clean == 0] == 0) > 0.98
    assert np.count_nonzero(out != clean) < np.count_nonzero(noisy != clean) / 4


def test_auto_impulse_on_thicker_lines_uses_bounded_median(tmp_path):
    clean = np.asarray(_drawing())
    noisy = np.asarray(_salt_pepper(Image.fromarray(clean)))
    result, out = _enhance_array(tmp_path, noisy, "denoise")
    assert result["operations_applied"] == ["despeckle", "denoise(median,k=3)"]
    assert np.count_nonzero(out != clean) < np.count_nonzero(noisy != clean) / 4


@pytest.mark.parametrize("strength,filter_grain", [(0, False), (5, False), (10, True)])
def test_auto_grain_gate(tmp_path, strength, filter_grain):
    clean = np.asarray(_drawing())
    grain = np.random.default_rng(17).normal(0, strength, clean.shape)
    noisy = np.clip(clean + grain, 0, 255).astype(np.uint8)
    result, out = _enhance_array(tmp_path, noisy, "denoise")
    assert ("denoise(bilateral)" in result["operations_applied"]) == filter_grain
    if filter_grain:
        assert out[:25].std() < noisy[:25].std() / 2
    else:
        assert np.array_equal(noisy, out)


def test_subdegree_deskew_under_shadow_without_output_flatten(tmp_path):
    path = tmp_path / "sloped.png"
    _skewed_drawing(path, 0.3)
    gray = np.asarray(Image.open(path))
    shaded = (gray * np.linspace(0.47, 1, gray.shape[1])).astype(np.uint8)
    result, out = _enhance_array(tmp_path, shaded, "", deskew=True)
    assert abs(result["skew_corrected_deg"] - 0.3) < 0.08
    assert result["deskew_report"]["prominence"] >= 2
    assert out[:, :30].mean() < 150


def test_deskew_confidence_and_orientation_are_advisory(tmp_path):
    empty = np.full((200, 300), 255, np.uint8)
    result, out = _enhance_array(tmp_path, empty, "", deskew=True)
    assert result["deskew_report"]["reason"] == "low_prominence"
    assert np.array_equal(out, empty)
    sideways = np.rot90(np.asarray(_drawing()))
    result, out = _enhance_array(tmp_path, sideways, "", deskew=True)
    assert result["deskew_report"]["orientation"] == "sideways"
    assert np.array_equal(out, sideways)


def test_boundary_peak_rejects_rotation(tmp_path):
    path = tmp_path / "limit.png"
    _skewed_drawing(path, 5)
    gray = np.asarray(Image.open(path))
    result, out = _enhance_array(tmp_path, gray, "", deskew=True)
    assert result["deskew_report"]["reason"] == "boundary_peak"
    assert result["transforms"] == []
    assert np.array_equal(out, gray)


def test_hough_disagreement_vetoes_confident_projection(tmp_path, monkeypatch):
    path = tmp_path / "sloped.png"
    _skewed_drawing(path, 2)
    gray = np.asarray(Image.open(path))
    monkeypatch.setattr("build123d_mcp.tools.image_enhancer._detect_skew_angle",
                        lambda _: -1.0)
    result, out = _enhance_array(tmp_path, gray, "", deskew=True)
    assert result["deskew_report"]["reason"] == "hough_disagreement"
    assert result["transforms"] == []
    assert np.array_equal(out, gray)


# 高清化 render_pdf
def test_render_pdf_rasterises_vector_page_at_requested_dpi(tmp_path):
    pdf = tmp_path / "vector.pdf"
    _make_pdf(pdf, vector_pages=1, scanned_pages=0)
    result = json.loads(render_pdf(str(pdf), dpi=150, output_dir=str(tmp_path / "pages")))

    assert result["total_pages"] == 1
    assert result["rendered_pages"] == 1
    assert result["dpi_requested"] == 150
    assert result["pdf_type"] == "vector"
    page = result["pages"][0]
    assert page["page"] == 1
    assert page["type"] == "vector"
    assert Path(page["png"]).is_file()

    # A4 portrait reported in millimetres (595 x 842 pt), not PDF points.
    assert abs(page["size_mm"][0] - 210) < 1
    assert abs(page["size_mm"][1] - 297) < 1
    # Pixels = page points * dpi / 72
    assert abs(page["size_px"][0] - 595 * 150 / 72) <= 1
    assert abs(page["size_px"][1] - 842 * 150 / 72) <= 1
    assert abs(page["effective_dpi"] - 150) < 0.5
    assert Image.open(page["png"]).size == tuple(page["size_px"])

    # Vector pages get their text extracted for free (no OCR needed).
    assert page["text_extracted"] is True
    assert page["text_length"] > 0


def test_render_pdf_classifies_scanned_pages_and_honours_page_selection(tmp_path):
    pdf = tmp_path / "mixed.pdf"
    _make_pdf(pdf, vector_pages=1, scanned_pages=1)

    only_second = json.loads(render_pdf(str(pdf), dpi=100, pages="2", output_dir=str(tmp_path / "p2")))
    assert [p["page"] for p in only_second["pages"]] == [2]
    assert only_second["rendered_pages"] == 1
    assert only_second["pages"][0]["type"] == "scanned"
    assert only_second["pages"][0]["text_extracted"] is False

    everything = json.loads(render_pdf(str(pdf), dpi=100, output_dir=str(tmp_path / "all")))
    assert [p["page"] for p in everything["pages"]] == [1, 2]
    assert [p["type"] for p in everything["pages"]] == ["vector", "scanned"]
    assert everything["pdf_type"] == "mixed"


def test_render_pdf_validates_dpi_and_page_range(tmp_path):
    pdf = tmp_path / "one.pdf"
    _make_pdf(pdf, vector_pages=1, scanned_pages=0)
    out_dir = str(tmp_path / "pages")

    with pytest.raises(ValueError, match="out of range"):
        render_pdf(str(pdf), pages="2", output_dir=out_dir)
    with pytest.raises(ValueError, match="dpi must be between"):
        render_pdf(str(pdf), dpi=50, output_dir=out_dir)

    # Named presets resolve to their numeric DPI.
    preset = json.loads(render_pdf(str(pdf), dpi="preview", output_dir=out_dir))
    assert preset["dpi_requested"] == 150


def test_render_pdf_bounds_output_bitmap_width(tmp_path, monkeypatch):
    pdf = tmp_path / "one.pdf"
    _make_pdf(pdf, vector_pages=1, scanned_pages=0)
    monkeypatch.setenv("BUILD123D_MAX_RASTER_WIDTH", "100")

    with pytest.raises(ValueError, match="raster width"):
        render_pdf(str(pdf), dpi=150, output_dir=str(tmp_path / "pages"))


# --------------------------------------------------------------------------- #
# 压缩 compress_drawing
# --------------------------------------------------------------------------- #
def test_compress_raster_is_lossless_and_shrinks_uncompressed_png(tmp_path):
    src, out = tmp_path / "drawing.png", tmp_path / "drawing_compressed.png"
    _drawing((600, 400)).save(src, compress_level=0)  # deliberately uncompressed
    original = src.read_bytes()
    result = json.loads(compress_drawing(str(src), output_path=str(out)))

    assert result["mode"] == "lossless"
    assert result["lossless_verified"] is True
    assert result["size_out_bytes"] < result["size_in_bytes"]
    assert result["ratio"] == round(result["size_out_bytes"] / result["size_in_bytes"], 4)
    assert result["saved_bytes"] == result["size_in_bytes"] - result["size_out_bytes"]
    assert np.array_equal(np.asarray(Image.open(src)), np.asarray(Image.open(out)))
    assert src.read_bytes() == original  # original is never modified


def test_compress_pdf_preserves_pages_and_text(tmp_path):
    import fitz

    pdf, out = tmp_path / "drawing.pdf", tmp_path / "drawing_compressed.pdf"
    _make_pdf(pdf, vector_pages=2, scanned_pages=0)
    result = json.loads(compress_drawing(str(pdf), output_path=str(out)))

    assert result["kind"] == "pdf"
    assert result["pages"] == 2
    assert result["lossless_verified"] is True
    with fitz.open(out) as doc:
        assert len(doc) == 2
        assert "SECTION A-A" in doc[0].get_text()


def test_compress_rejects_lossy_modes_and_overwriting_original(tmp_path):
    src = tmp_path / "drawing.png"
    _drawing((200, 150)).save(src)
    original = src.read_bytes()

    with pytest.raises(ValueError, match="Use 'lossless' or 'target'"):
        compress_drawing(str(src), output_path=str(tmp_path / "lossy.jpg"), mode="lossy")

    result = json.loads(compress_drawing(str(src), output_path=str(src)))
    assert result["error"].startswith("Refusing to overwrite")
    assert src.read_bytes() == original

    unsupported = tmp_path / "notes.txt"
    unsupported.write_text("not a drawing", encoding="utf-8")
    result = json.loads(compress_drawing(str(unsupported), output_path=str(tmp_path / "x.png")))
    assert "error" in result


# --------------------------------------------------------------------------- #
# 分区 regions
# --------------------------------------------------------------------------- #
def test_region_detection_crops_separated_views_with_metadata(tmp_path):
    src = tmp_path / "views.png"
    _two_views().save(src)
    result = json.loads(prepare_drawing(str(src), str(tmp_path / "regions"), padding=10))

    assert result["image_size_px"] == [1000, 700]
    assert len(result["regions"]) == 2
    assert Path(result["overview"]).is_file()
    assert result["components_considered"] >= 2

    for region in result["regions"]:
        assert {"id", "bbox_px", "size_px", "crop", "ink_fraction", "layout_hint"} <= set(region)
        x0, y0, x1, y1 = region["bbox_px"]
        assert 0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 700
        assert list(Image.open(region["crop"]).size) == region["size_px"] == [x1 - x0, y1 - y0]
        assert 0 < region["ink_fraction"] < 1
        assert region["layout_hint"] in ("likely_drawing_content", "likely_sheet_metadata")
    assert len({r["id"] for r in result["regions"]}) == 2


# --------------------------------------------------------------------------- #
# 质检 quality gate
# --------------------------------------------------------------------------- #
def test_quality_passes_sharp_full_resolution_drawing(tmp_path):
    src = tmp_path / "sharp.png"
    _drawing(A4_AT_150DPI).save(src)
    result = json.loads(check_drawing_quality(str(src), min_dpi=100))

    assert result["verdict"] == "pass"
    assert result["issues"] == []
    assert result["fallback_recommended"] is False
    metrics = result["metrics"]
    assert metrics["min_dpi_threshold"] == 100
    assert metrics["effective_dpi"] == 150  # 1240x1754 px on A4
    assert metrics["contrast"]["dynamic_range"] >= 0.5
    assert metrics["line_continuity"]["tiny_ratio"] <= 0.5


def test_quality_flags_blur_low_contrast_and_broken_lines(tmp_path):
    blurred = tmp_path / "blurred.png"
    _drawing(A4_AT_150DPI).filter(ImageFilter.GaussianBlur(4)).save(blurred)
    result = json.loads(check_drawing_quality(str(blurred), min_dpi=100))
    assert result["verdict"] == "fail"
    assert "low_sharpness" in result["issues"]
    assert result["metrics"]["sharpness"] < 50

    faint = tmp_path / "faint.png"
    _drawing(A4_AT_150DPI, background=230, ink=200).save(faint)
    result = json.loads(check_drawing_quality(str(faint), min_dpi=100))
    assert "low_contrast" in result["issues"]
    assert result["metrics"]["contrast"]["dynamic_range"] < 0.5
    assert result["fallback_recommended"] is True

    dotted = tmp_path / "dotted.png"
    dots = Image.new("L", A4_AT_150DPI, 255)
    draw = ImageDraw.Draw(dots)
    for y in range(100, 1700, 50):
        for x in range(100, 1150, 20):
            draw.ellipse((x, y, x + 4, y + 4), fill=0)
    dots.save(dotted)
    result = json.loads(check_drawing_quality(str(dotted), min_dpi=100))
    assert "broken_lines" in result["issues"]
    assert result["metrics"]["line_continuity"]["tiny_ratio"] > 0.5


def test_quality_reports_low_dpi_against_threshold(tmp_path):
    src = tmp_path / "thumbnail.png"
    _drawing((300, 212)).save(src)
    result = json.loads(check_drawing_quality(str(src)))  # default min_dpi=300

    assert result["metrics"]["min_dpi_threshold"] == 300
    assert result["metrics"]["effective_dpi"] < 300
    assert "low_dpi" in result["issues"]
    assert result["verdict"] == "fail"
    assert result["fallback_recommended"] is True


# --------------------------------------------------------------------------- #
# 端到端 preprocess_drawing pipeline
# --------------------------------------------------------------------------- #
def test_pipeline_image_end_to_end(tmp_path):
    src = tmp_path / "sheet.png"
    _two_views().save(src)
    out_root = tmp_path / "preprocessed"
    result = json.loads(preprocess_drawing(str(src), output_dir=str(out_root), ocr=False))

    assert result["pipeline_complete"] is True
    assert result["parameters"]["ocr"] is False
    assert "ocr" not in result
    assert result["enhancement_reports"][0]["operations"][:2] == ["despeckle", "flatten"]
    for sub in ("original", "rendered", "enhanced", "regions"):
        assert (out_root / sub).is_dir(), sub

    # Original preserved byte-for-byte; enhanced copy in enhanced/.
    assert Path(result["files"]["original"]).read_bytes() == src.read_bytes()
    assert len(result["files"]["enhanced"]) == 1
    enhanced = Path(result["files"]["enhanced"][0]["path"])
    assert enhanced.is_file()
    assert (out_root / "enhanced" / "sheet_enhanced.png").is_file()
    assert Image.open(enhanced).size == (1000, 700)  # aligned input → no deskew resize
    assert result["transforms"] == []

    # Quality gate evaluated on the enhanced image.
    assert result["quality"]["overall"] in ("pass", "warn", "fail")
    assert result["quality"]["enhanced"][0]["verdict"] == result["quality"]["overall"]
    assert result["quality"]["fallback_recommended"] == (result["quality"]["overall"] != "pass")

    # Regions detected on the final image; overview drawn.
    assert len(result["files"]["regions"]) == 1
    assert Path(result["files"]["regions"][0]["overview"]).is_file()
    assert (out_root / "regions" / "sheet_enhanced").is_dir()

    # Manifest and quality report persisted to disk.
    manifest = json.loads((out_root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["pipeline_complete"] is True
    assert json.loads((out_root / "quality_report.json").read_text(encoding="utf-8"))["overall"] == result["quality"]["overall"]

    steps = {s["step"]: s["status"] for s in result["steps"]}
    assert steps == {
        "preserve_original": "done", "copy_image": "done", "enhance": "done",
        "quality_check": "done", "regions": "done",
    }
    assert [f["path"] for f in result["final_images"]] == [str(enhanced)]


def test_pipeline_pdf_input_renders_then_enhances_each_page(tmp_path):
    pdf = tmp_path / "drawing.pdf"
    _make_pdf(pdf, vector_pages=2, scanned_pages=0)
    out_root = tmp_path / "preprocessed"
    result = json.loads(preprocess_drawing(
        str(pdf), dpi=100, output_dir=str(out_root), regions=False, ocr=False,
    ))

    assert result["pipeline_complete"] is True
    assert result["pdf_type"] == "vector"
    render_step = next(s for s in result["steps"] if s["step"] == "render_pdf")
    assert render_step["status"] == "done" and render_step["pages_rendered"] == 2
    assert Path(result["files"]["original"]).name == "drawing.pdf"

    assert len(result["files"]["rendered"]) == 2
    assert [p["page"] for p in result["files"]["rendered"]] == [1, 2]
    for page in result["files"]["rendered"]:
        assert Path(page["png"]).is_file()

    assert len(result["files"]["enhanced"]) == 2
    for entry in result["files"]["enhanced"]:
        assert Path(entry["path"]).is_file()
        assert Path(entry["path"]).parent == out_root / "enhanced"
    assert len(result["quality"]["enhanced"]) == 2

    assert "regions" not in result["files"]
    assert "ocr" not in result


def test_pipeline_ocr_writes_per_region_text_and_plain_text_dump(tmp_path):
    src = tmp_path / "sheet.png"
    _two_views().save(src)
    out_root = tmp_path / "preprocessed"
    result = json.loads(preprocess_drawing(str(src), output_dir=str(out_root)))

    assert result["pipeline_complete"] is True
    ocr = result["ocr"]
    assert ocr["engine"]["name"] == "rapidocr"
    assert ocr["total_boxes"] == sum(p["count"] for p in ocr["pages"])
    assert len(ocr["pages"]) == 1
    page = ocr["pages"][0]
    # Regions were detected → OCR ran per region (not as one whole page).
    assert [r["role"] for r in page["regions"]] != ["full_page"]
    assert len(page["regions"]) == len(result["files"]["regions"][0]["regions"])
    assert page["image_size_px"] == result["files"]["regions"][0]["image_size_px"]
    assert Path(page["overview"]).is_file()
    assert (out_root / "ocr" / "sheet_enhanced" / "ocr_overview.png").is_file()

    # Plain-text dump lists every recognised box with its confidence.
    dump = Path(ocr["text_file"]).read_text(encoding="utf-8")
    assert dump.startswith("== sheet_enhanced.png")
    assert dump.count("\t") >= ocr["total_boxes"]
    assert next(s for s in result["steps"] if s["step"] == "ocr")["status"] == "done"

    manifest = json.loads((out_root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ocr"]["total_boxes"] == ocr["total_boxes"]


def test_pipeline_can_skip_enhance_and_quality(tmp_path):
    src = tmp_path / "sheet.png"
    _two_views().save(src)
    out_root = tmp_path / "preprocessed"
    result = json.loads(preprocess_drawing(
        str(src), output_dir=str(out_root), enhance=False, quality_check=False, ocr=False,
    ))

    assert result["pipeline_complete"] is True
    assert result["quality"] == {}
    assert not (out_root / "quality_report.json").exists()
    # Without enhancement the rendered copy is the final image
    # (rendered entries carry "png", final_images entries carry "path").
    assert [f["path"] for f in result["final_images"]] == [r["png"] for r in result["files"]["rendered"]]
    assert next(s for s in result["steps"] if s["step"] == "enhance")["status"] == "skipped"
