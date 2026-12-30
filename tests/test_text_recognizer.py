"""Tests for the OCR text channel (recognize_drawing_text / recognize_regions).

Synthetic sheets are drawn with cv2.putText (Hershey fonts) — large, clean
glyphs that RapidOCR reads with high confidence, so the assertions can pin
exact strings. The Unicode-path case covers the Windows ``cv2.imread`` gap:
PIL opens the file, so Chinese names never reach OpenCV.
"""

import json
from pathlib import Path

import pytest


def _sheet(path, size=(600, 1000)):
    """White sheet with three dimension-style labels in separate areas."""
    import cv2
    import numpy as np

    img = np.full((*size, 3), 255, np.uint8)
    cv2.putText(img, "R12.5", (60, 150), cv2.FONT_HERSHEY_SIMPLEX, 3.0, (0, 0, 0), 6)
    cv2.putText(img, "120 +-0.1", (60, 350), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (0, 0, 0), 5)
    cv2.putText(img, "M8x20", (600, 520), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 4)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    ok, data = cv2.imencode(".png", img)
    assert ok
    data.tofile(str(path))
    return path


LABELS = ["R12.5", "120 +-0.1", "M8x20"]


def test_whole_page_returns_raw_strings_with_page_boxes(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_drawing_text

    src = _sheet(tmp_path / "sheet.png")
    result = json.loads(recognize_drawing_text(str(src)))

    assert result["count"] == len(LABELS)
    assert [b["text"] for b in result["text_boxes"]] == LABELS
    assert result["text"].split("\n") == LABELS
    assert result["engine"]["name"] == "rapidocr"
    assert result["image_size_px"] == [1000, 600]
    assert result["low_confidence"] == []
    assert result["overview"] is None  # no output_dir → nothing written
    assert list(tmp_path.iterdir()) == [src]

    # Boxes are in page pixels and sit inside the image.
    for box in result["text_boxes"]:
        x0, y0, x1, y1 = box["bbox_px"]
        assert 0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 600
        assert box["confidence"] >= 0.5


def test_region_crop_maps_boxes_back_to_page_coordinates(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_drawing_text

    src = _sheet(tmp_path / "sheet.png")
    crop = [40, 40, 700, 400]  # covers the two left-hand labels only
    result = json.loads(recognize_drawing_text(str(src), region_bbox=crop))

    assert result["region_bbox_px"] == crop
    assert [b["text"] for b in result["text_boxes"]] == LABELS[:2]
    for box in result["text_boxes"]:
        x0, y0, x1, y1 = box["bbox_px"]
        assert crop[0] <= x0 and x1 <= crop[2]
        assert crop[1] <= y0 and y1 <= crop[3]


def test_unicode_path_and_overview_are_written(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_drawing_text

    src = _sheet(tmp_path / "中文 图纸.png")
    out = tmp_path / "out"
    result = json.loads(recognize_drawing_text(str(src), output_dir=str(out)))

    assert [b["text"] for b in result["text_boxes"]] == LABELS
    overview = Path(result["overview"])
    assert overview == out / "ocr_overview.png"
    assert overview.is_file()


def test_recognize_regions_runs_each_region_and_aggregates(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_regions

    src = _sheet(tmp_path / "sheet.png")
    regions = [
        {"id": 1, "role": "primary", "bbox_px": [40, 40, 700, 400]},
        {"id": 2, "role": "primary", "bbox_px": [580, 400, 1000, 600]},
    ]
    result = recognize_regions(str(src), regions)

    assert result["count"] == len(LABELS)
    assert [(r["region_id"], r["text"].split("\n")) for r in result["regions"]] == [
        (1, LABELS[:2]),
        (2, LABELS[2:]),
    ]
    assert result["low_confidence_count"] == 0
    assert result["elapsed_s"] > 0


def test_empty_region_list_falls_back_to_whole_page(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_regions

    src = _sheet(tmp_path / "sheet.png")
    result = recognize_regions(str(src), [])

    assert [r["role"] for r in result["regions"]] == ["full_page"]
    assert result["count"] == len(LABELS)


def test_min_confidence_moves_uncertain_hits_to_low_list(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_drawing_text

    src = _sheet(tmp_path / "sheet.png")
    result = json.loads(recognize_drawing_text(str(src), min_confidence=1.0))

    assert result["text_boxes"] == []
    assert len(result["low_confidence"]) == len(LABELS)
    assert result["count"] == 0


@pytest.mark.parametrize("bbox", [[0, 0, 10], [0, 0, 10, 10, 10], [500, 0, 100, 600], [0, 0, 2000, 600]])
def test_invalid_region_bbox_is_rejected(tmp_path, bbox):
    from build123d_mcp.tools.text_recognizer import recognize_drawing_text

    src = _sheet(tmp_path / "sheet.png")
    with pytest.raises(ValueError):
        recognize_drawing_text(str(src), region_bbox=bbox)


def test_arguments_are_validated(tmp_path):
    from build123d_mcp.tools.text_recognizer import recognize_drawing_text

    src = _sheet(tmp_path / "sheet.png")
    with pytest.raises(ValueError, match="min_confidence"):
        recognize_drawing_text(str(src), min_confidence=1.5)
    missing = json.loads(recognize_drawing_text(str(tmp_path / "nope.png")))
    assert "error" in missing
