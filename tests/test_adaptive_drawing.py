import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from build123d_mcp.tools.prepare_drawing import _parent_ids
from build123d_mcp.tools.preprocess_drawing import preprocess_drawing
from build123d_mcp.tools.quality_checker import check_drawing_quality


def test_adaptive_reading_and_analysis(tmp_path):
    src = tmp_path / "彩色图.png"
    image = Image.new("RGB", (450, 350), "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse((65, 60, 280, 250), outline="red", width=4)
    image.save(src)
    m = json.loads(preprocess_drawing(str(src), output_dir=str(tmp_path / "对照"),
                                      profile="adaptive"))
    assert Path(m["final_images"][0]["path"]).read_bytes() == src.read_bytes()
    with Image.open(m["enhancement_reports"][0]["path"]) as analysis:
        assert analysis.mode == "L"
    q = m["quality"]["source"][0]
    assert q["metrics"]["effective_dpi"] is None
    assert "low_dpi" not in q["issues"]
    assert m["transforms"] == []
    assert m["ocr"]["engine"]["name"] == "rapidocr"  # OCR runs on the colour source
    regions = m["files"]["regions"][0]["regions"]
    assert regions
    for region in regions:
        with Image.open(region["crop"]) as crop:
            assert crop.tobytes() == image.crop(region["bbox_px"]).tobytes()


def test_parent_is_smallest_strict_container():
    assert _parent_ids([[2, 2, 8, 8], [0, 0, 20, 20], [1, 1, 9, 9],
                        [8, 8, 21, 21]]) == [3, None, 2, None]


def test_reported_resolution_and_fragments(tmp_path):
    src = tmp_path / "点阵.png"
    image = Image.new("L", (300, 300), 255)
    draw = ImageDraw.Draw(image)
    for x in range(10, 200, 10):
        draw.point((x, 40), fill=0)
    image.save(src, dpi=(150, 150))
    q = json.loads(check_drawing_quality(str(src), evidence_based=True))
    assert q["metrics"]["dpi_estimate"]["source"] == "metadata"
    assert q["metrics"]["effective_dpi"] == pytest.approx(150, abs=0.1)
    assert {"small_components_unclassified", "low_dpi"} <= set(q["issues"])
    assert "broken_lines" not in q["issues"]
