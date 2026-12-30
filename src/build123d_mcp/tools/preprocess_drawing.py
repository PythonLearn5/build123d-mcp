"""Unified drawing preprocessing pipeline.

Orchestrates the full preprocessing chain: PDF rendering → image enhancement →
quality check → region detection → OCR text channel.  Outputs a structured
directory with the original file preserved, rendered/enhanced variants, a
quality report, per-region crops, recognised text and a manifest recording all
transforms for coordinate back-mapping.

Design principles (from image.md §5):
1. Original file is always preserved — never overwritten.
2. Dual output: high-res grayscale + enhanced recognition image.
3. Local high-res for small text regions (delegated to prepare_drawing).
4. Avoid over-enhancement — conservative default parameters.
5. Quality fallback: when quality is marginal, downstream tools should also
   reference the original.
6. Preserve coordinate mappings: all crop/rotation/scale transforms recorded.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from build123d_mcp.tools._paths import safe_input_path, safe_output_path

# Supported input extensions
_PDF_EXTS = {".pdf"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}


def _is_pdf(path: str) -> bool:
    return Path(path).suffix.lower() in _PDF_EXTS


def _is_image(path: str) -> bool:
    return Path(path).suffix.lower() in _IMAGE_EXTS


def preprocess_drawing(
    input_path: str,
    dpi: int = 400,
    enhance: bool = True,
    deskew: bool = True,
    output_dir: str = "preprocessed",
    regions: bool = True,
    quality_check: bool = True,
    profile: str = "legacy",
    ocr: bool = True,
) -> str:
    """Run the full drawing preprocessing pipeline in one call.

    Auto-detects input type (PDF or image), renders PDFs at the requested DPI,
    cleans specks, flattens paper, filters detected noise, checks skew, then
    enhances local contrast and sharpness. It checks quality, detects regions
    and recognises printed text per region.  Outputs a structured directory
    preserving the original file.

    Parameters
    ----------
    input_path : str
        Path to PDF or image file.
    dpi : int
        Render DPI for PDFs (150/300/400/600). Ignored for image inputs.
    enhance : bool
        Whether to run image enhancement (default True).
    deskew : bool
        Whether to detect and correct skew (default True).
    output_dir : str
        Output directory root.
    regions : bool
        Whether to run region detection (default True).
    quality_check : bool
        Whether to run quality assessment (default True).
    ocr : bool
        Whether to run the OCR text channel (default True). Runs on each detected
        region (or the whole page when regions=False); boxes are in page pixels.

    Returns
    -------
    str
        JSON manifest with all output paths, transforms, quality metrics and
        recognised text.
    """
    if profile not in {"legacy", "adaptive"}:
        raise ValueError("profile must be 'legacy' or 'adaptive'")
    adaptive = profile == "adaptive"
    src = safe_input_path(input_path)
    if not os.path.isfile(src):
        return json.dumps({"error": f"Input file not found: {input_path}"})

    if not (_is_pdf(src) or _is_image(src)):
        return json.dumps({
            "error": f"Unsupported file type: {Path(src).suffix}. "
                     f"Supported: {sorted(_PDF_EXTS | _IMAGE_EXTS)}"
        })

    out = Path(safe_output_path(output_dir))
    # Create subdirectories
    dirs = {d: out / d for d in ("original", "rendered", "enhanced", "regions", "ocr")}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "input": src,
        "output_dir": str(out),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "parameters": {
            "dpi": dpi, "enhance": enhance, "deskew": deskew,
            "regions": regions, "quality_check": quality_check, "profile": profile,
            "ocr": ocr,
        },
        "steps": [],
        "files": {},
        "transforms": [],
        "quality": {},
    }

    # --- Step 0: Preserve original ------------------------------------------
    original_copy = dirs["original"] / Path(src).name
    shutil.copy2(src, original_copy)
    manifest["files"]["original"] = str(original_copy)
    manifest["steps"].append({"step": "preserve_original", "status": "done"})

    # --- Step 1: Render PDF (if applicable) ----------------------------------
    # The set of images to process downstream
    work_images: list[dict] = []  # [{path, source, page?}]

    if _is_pdf(src):
        from build123d_mcp.tools.pdf_renderer import render_pdf

        render_result = json.loads(render_pdf(src, dpi=dpi, output_dir=str(dirs["rendered"])))
        if "error" in render_result:
            return json.dumps(render_result)
        manifest["steps"].append({
            "step": "render_pdf",
            "status": "done",
            "pdf_type": render_result.get("pdf_type"),
            "pages_rendered": render_result.get("rendered_pages"),
        })
        manifest["files"]["rendered"] = render_result.get("pages", [])
        manifest["pdf_type"] = render_result.get("pdf_type")

        for page_info in render_result.get("pages", []):
            work_images.append({
                "path": page_info["png"],
                "source": "pdf_render",
                "page": page_info["page"],
                "page_type": page_info["type"],
                "rendered_dpi": page_info["effective_dpi"],
            })
    else:
        # Direct image input — copy to rendered/ for uniform downstream handling
        img_copy = dirs["rendered"] / Path(src).name
        shutil.copy2(src, img_copy)
        work_images.append({"path": str(img_copy), "source": "image_input"})
        manifest["files"]["rendered"] = [{"png": str(img_copy)}]
        manifest["steps"].append({"step": "copy_image", "status": "done"})

    # --- Step 2: Enhance each image ------------------------------------------
    enhanced_images: list[dict] = []

    if enhance:
        from build123d_mcp.tools.image_enhancer import enhance_drawing

        for img in work_images:
            img_path = img["path"]
            stem = Path(img_path).stem
            out_path = dirs["enhanced"] / f"{stem}_enhanced.png"

            result = json.loads(enhance_drawing(
                image_path=img_path,
                output_path=str(out_path),
                operations="flatten,denoise,clahe,sharpen",
                denoise_mode="auto",
                deskew=deskew,
            ))

            if "error" in result:
                manifest["steps"].append({
                    "step": "enhance", "status": "error", "error": result["error"]
                })
                enhanced_images.append(img)  # fall back to unenhanced
            else:
                enhanced_images.append({
                    "path": result["output"],
                    "source": "enhanced",
                    "page": img.get("page"),
                    "transforms": result.get("transforms", []),
                })
                if not adaptive:
                    manifest["transforms"].extend(result.get("transforms", []))
                manifest.setdefault("enhancement_reports", []).append({
                    "path": result["output"], "page": img.get("page"),
                    "transforms": result.get("transforms", []),
                    "operations": result["operations_applied"],
                    "noise": result["noise_report"], "deskew": result["deskew_report"],
                })

        manifest["steps"].append({"step": "enhance", "status": "done",
                                   "images_enhanced": sum(i["source"] == "enhanced" for i in enhanced_images)})
    else:
        enhanced_images = work_images
        manifest["steps"].append({"step": "enhance", "status": "skipped"})

    manifest["files"]["enhanced"] = [{"path": e["path"]} for e in enhanced_images]

    # --- Step 3: Quality check ----------------------------------------------
    if quality_check:
        from build123d_mcp.tools.quality_checker import check_drawing_quality

        quality_reports = []
        for img in (work_images if adaptive else enhanced_images):
            q = json.loads(check_drawing_quality(
                img["path"], evidence_based=adaptive, rendered_dpi=img.get("rendered_dpi")))
            q["source_image"] = img["path"]
            quality_reports.append(q)

        manifest["quality"]["source" if adaptive else "enhanced"] = quality_reports

        # Overall verdict
        verdicts = [q.get("verdict", "unknown") for q in quality_reports]
        if any(v == "unknown" for v in verdicts):
            overall_quality = "unknown"
        elif any(v == "fail" for v in verdicts):
            overall_quality = "fail"
        elif any(v == "warn" for v in verdicts):
            overall_quality = "warn"
        else:
            overall_quality = "pass"

        manifest["quality"]["overall"] = overall_quality
        manifest["quality"]["fallback_recommended"] = overall_quality != "pass"
        manifest["steps"].append({"step": "quality_check", "status": "done",
                                   "verdict": overall_quality})

    # --- Reading images: adaptive keeps the source colour render -------------
    final_images = work_images if adaptive else enhanced_images
    if adaptive:
        manifest["reading_policy"] = "source_color; analysis and AI candidates are reference-only"

    # --- Step 4: Region detection --------------------------------------------
    all_regions: list[dict] = []
    if regions:
        from build123d_mcp.tools.prepare_drawing import prepare_drawing

        for img in final_images:
            stem = Path(img["path"]).stem
            region_dir = dirs["regions"] / stem
            r = json.loads(prepare_drawing(
                image_path=img["path"],
                output_dir=str(region_dir),
            ))
            if "error" not in r:
                all_regions.append({
                    "source_image": img["path"],
                    "overview": r.get("overview"),
                    "regions": r.get("regions", []),
                    "image_size_px": r.get("image_size_px"),
                })

        manifest["files"]["regions"] = all_regions
        manifest["steps"].append({"step": "regions", "status": "done",
                                   "images_processed": len(all_regions)})

    # --- Step 5: OCR text channel ---------------------------------------------
    # Per region (whole page when region detection is off or found nothing): the
    # OCR detector shrinks any side over 2000 px, so full sheets lose small
    # labels. Boxes are mapped back to the same page pixels as the region crops.
    if ocr:
        from build123d_mcp.tools.text_recognizer import recognize_regions

        by_image = {entry["source_image"]: entry for entry in all_regions}
        ocr_pages = []
        for img in final_images:
            page_regions = by_image.get(img["path"], {}).get("regions")
            result = recognize_regions(
                img["path"],
                page_regions,
                min_confidence=0.5,
                output_dir=str(dirs["ocr"] / Path(img["path"]).stem),
            )
            result["page"] = img.get("page")
            ocr_pages.append(result)

        manifest["ocr"] = {
            "method": "rapidocr per detected region; raw strings, no semantic parsing",
            "engine": ocr_pages[0]["engine"] if ocr_pages else None,
            "total_boxes": sum(p["count"] for p in ocr_pages),
            "pages": ocr_pages,
        }
        manifest["steps"].append({"step": "ocr", "status": "done",
                                   "images_processed": len(ocr_pages),
                                   "text_boxes": manifest["ocr"]["total_boxes"]})

        # Plain-text dump for quick human review, grouped by page and region.
        lines = []
        for page in ocr_pages:
            header = f"== {Path(page['source_image']).name}"
            if page.get("page") is not None:
                header += f" (page {page['page']})"
            lines.append(header)
            for region in page["regions"]:
                label = (f"region {region['region_id']}" if region["region_id"] is not None
                         else "whole page")
                lines.append(f"-- {label} {region['bbox_px']}")
                lines.extend(f"{i}\t{b['confidence']:.2f}\t{b['text']}"
                             for i, b in enumerate(region["text_boxes"], 1))
                lines.extend(f"?\t{b['confidence']:.2f}\t{b['text']}"
                             for b in region["low_confidence"])
            lines.append("")
        ocr_text_path = out / "ocr_text.txt"
        ocr_text_path.write_text("\n".join(lines), encoding="utf-8")
        manifest["ocr"]["text_file"] = str(ocr_text_path)

    # --- Finalize manifest ---------------------------------------------------
    manifest["pipeline_complete"] = True
    manifest["final_images"] = [{"path": f["path"]} for f in final_images]

    # Write manifest to disk
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Write quality report if quality check was run
    if quality_check:
        quality_path = out / "quality_report.json"
        quality_path.write_text(json.dumps(manifest.get("quality", {}), indent=2),
                                encoding="utf-8")

    return json.dumps(manifest, indent=2)
