"""Test the six drawing preprocessing capabilities on a real image.

Usage:
    .venv\Scripts\python.exe tests\test_six_capabilities_real.py
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

# Allow the tools to read/write outside the server cwd (desktop + output dir)
_EXTRA_ROOTS = os.pathsep.join([
    r"C:\Users\liuke\Desktop\3d\test",
    r"C:\Users\liuke\Desktop\3d\test\drawing_test_output",
])
os.environ.setdefault("BUILD123D_ALLOWED_ROOTS", _EXTRA_ROOTS)

from build123d_mcp.tools.image_enhancer import enhance_drawing
from build123d_mcp.tools.image_compressor import compress_drawing
from build123d_mcp.tools.prepare_drawing import prepare_drawing
from build123d_mcp.tools.quality_checker import check_drawing_quality
from build123d_mcp.tools.text_recognizer import recognize_regions

INPUT_SRC = Path(r"C:\Users\liuke\Desktop\3d\test\微信图片_20261208153032_26_523.png")
BASE = Path(r"C:\Users\liuke\Desktop\3d\test\drawing_test_output")

# cv2.imread on Windows can't handle non-ASCII paths — copy to an ASCII name
INPUT = BASE / "input.png"
shutil.copy2(INPUT_SRC, INPUT)

# Sub-folder for each capability
F_QUALITY = BASE / "01_quality"
F_ENHANCE = BASE / "02_enhance"
F_DESKEW = BASE / "03_deskew"
F_COMPRESS = BASE / "04_compress"
F_REGIONS = BASE / "05_regions"
F_OCR = BASE / "06_ocr"

for f in (F_QUALITY, F_ENHANCE, F_DESKEW, F_COMPRESS, F_REGIONS, F_OCR):
    f.mkdir(parents=True, exist_ok=True)

results: dict[str, dict] = {}

# ── 1. 质量检测（基线评估） ──────────────────────────────────────
print("=" * 60)
print("[1/6] 质量检测 check_drawing_quality")
print("=" * 60)
qr = json.loads(check_drawing_quality(str(INPUT), min_dpi=300))
print(json.dumps(qr, indent=2, ensure_ascii=False))
results["quality"] = qr

# ── 2. 增强（flatten + auto 去噪 + clahe + sharpen） ─────────────
print("\n" + "=" * 60)
print("[2/6] 增强 enhance_drawing (flatten,denoise,clahe,sharpen, denoise_mode=auto)")
print("=" * 60)
er = json.loads(enhance_drawing(
    image_path=str(INPUT),
    output_path=str(F_ENHANCE / "enhanced.png"),
    operations="flatten,denoise,clahe,sharpen",
    denoise_mode="auto",
    deskew=False,
))
print(json.dumps(er, indent=2, ensure_ascii=False))
results["enhance"] = er

# ── 3. 纠偏（投影剖面 deskew） ───────────────────────────────────
print("\n" + "=" * 60)
print("[3/6] 纠偏 enhance_drawing (deskew=True, operations='flatten,denoise')")
print("=" * 60)
dr = json.loads(enhance_drawing(
    image_path=str(INPUT),
    output_path=str(F_DESKEW / "deskewed.png"),
    operations="flatten,denoise",
    denoise_mode="auto",
    deskew=True,
))
print(json.dumps(dr, indent=2, ensure_ascii=False))
results["deskew"] = dr

# ── 4. 压缩（lossless PNG） ──────────────────────────────────────
print("\n" + "=" * 60)
print("[4/6] 压缩 compress_drawing (lossless)")
print("=" * 60)
cr = json.loads(compress_drawing(
    input_path=str(INPUT),
    output_path=str(F_COMPRESS / "compressed.png"),
    mode="lossless",
))
print(json.dumps(cr, indent=2, ensure_ascii=False))
results["compress"] = cr

# ── 5. 分区（prepare_drawing） ───────────────────────────────────
print("\n" + "=" * 60)
print("[5/6] 分区 prepare_drawing")
print("=" * 60)
pr = json.loads(prepare_drawing(
    image_path=str(INPUT),
    output_dir=str(F_REGIONS),
    max_regions=12,
    padding=24,
))
print(json.dumps(pr, indent=2, ensure_ascii=False)[:3000])
results["regions"] = pr

# ── 6. 识字（RapidOCR，按分区识别） ─────────────────────────────
print("\n" + "=" * 60)
print("[6/6] 识字 recognize_drawing_text (RapidOCR, per detected region)")
print("=" * 60)
try:
    orr = recognize_regions(
        str(INPUT),
        pr.get("regions"),
        min_confidence=0.5,
        output_dir=str(F_OCR),
    )
    print(f"engine={orr['engine']} boxes={orr['count']} low={orr['low_confidence_count']} "
          f"elapsed={orr['elapsed_s']}s overview={orr['overview']}")
    for region in orr["regions"]:
        print(f"-- region {region['region_id']} {region['role']} {region['bbox_px']}")
        for i, b in enumerate(region["text_boxes"], 1):
            print(f"  {i}\t{b['confidence']:.2f}\t{b['text']}")
        for b in region["low_confidence"]:
            print(f"  ?\t{b['confidence']:.2f}\t{b['text']}")
    results["ocr"] = orr
except Exception as exc:
    print(f"OCR failed: {exc}")
    results["ocr"] = {"error": str(exc)}

# ── Summary ─────────────────────────────────────────────────────
print("\n" + "=" * 60)
print("SUMMARY")
print("=" * 60)
summary_path = BASE / "summary.json"
summary_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"Summary written to: {summary_path}")

# List all output files
print("\nOutput files:")
for p in sorted(BASE.rglob("*")):
    if p.is_file():
        rel = p.relative_to(BASE)
        size_kb = p.stat().st_size / 1024
        print(f"  {rel}  ({size_kb:.1f} KB)")
