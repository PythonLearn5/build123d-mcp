# 图纸预处理：能力实现与处理流程

对机械图纸（PDF / 扫描图）做读图前预处理，由 `preprocess_drawing` 串成一条流水线。本文按代码梳理各能力的实现逻辑与参数。

## 工具对照

| 能力 | MCP 工具 | 实现文件 | 标注 |
|---|---|---|---|
| 高清化 | `render_pdf` | `tools/pdf_renderer.py` | idempotent |
| 去噪 / 纠偏 / 增强 | `enhance_drawing` | `tools/image_enhancer.py` | idempotent |
| 质量门 | `check_drawing_quality` | `tools/quality_checker.py` | read-only |
| 压缩 | `compress_drawing` | `tools/image_compressor.py` | idempotent |
| 分区 | `prepare_drawing` | `tools/prepare_drawing.py` | read-only |
| 识字 | `recognize_drawing_text` | `tools/text_recognizer.py` | read-only |
| 一键流水线 | `preprocess_drawing` | `tools/preprocess_drawing.py` | idempotent |

共用约束（`tools/_paths.py`）：

- 输入输出路径必须位于允许根目录下：当前工作目录、临时目录，以及环境变量 `BUILD123D_ALLOWED_ROOTS`（os.pathsep 分隔）追加的目录；否则抛 `ValueError`。
- 输入大小上限：栅格图 50 MB（`BUILD123D_MAX_RASTER_BYTES`），PDF 200 MB（`BUILD123D_MAX_CAD_BYTES`）；PDF 渲染位图宽度上限 10000 px（`BUILD123D_MAX_RASTER_WIDTH`）。
- 原图永不覆盖：所有工具写到新路径，`compress_drawing` 显式拒绝输出到原文件。
- 图像经 `_raster_io` / PIL 解码，支持 Windows 中文路径。

## 流水线 preprocess_drawing

```
preprocess_drawing(input_path, dpi=400, enhance=True, deskew=True,
                   output_dir="preprocessed", regions=True, quality_check=True,
                   profile="legacy", ocr=True)
```

输入支持 `.pdf` 与 `.png/.jpg/.jpeg/.tif/.tiff/.bmp`；`profile` 取 `legacy`（默认）或 `adaptive`。

```
Step 0  原文件复制到 original/
Step 1  PDF ──render_pdf(dpi)──▶ rendered/page_NNN.png；图片直接复制到 rendered/
Step 2  逐页 enhance_drawing(operations="flatten,denoise,clahe,sharpen", denoise_mode="auto", deskew)
            ──▶ enhanced/<stem>_enhanced.png（失败则回退为未增强图）
Step 3  check_drawing_quality：legacy 查增强图；adaptive 查源图（evidence_based=True，传入渲染 DPI）
Step 4  prepare_drawing ──▶ regions/<stem>/overview.png + region_NN.png
Step 5  逐分区 OCR（无分区则整页，min_confidence=0.5）
            ──▶ ocr/<stem>/ocr_overview.png + ocr_text.txt
写出 manifest.json、quality_report.json
```

`legacy` 与 `adaptive` 的区别：

| | legacy | adaptive |
|---|---|---|
| 下游阅读图 `final_images` | 增强图 | 源彩色渲染图 |
| 质量门对象 | 增强图 | 源图；DPI 只取渲染 DPI 或文件元数据，否则 `null` |
| `manifest.transforms` | 收集纠偏矩阵 | 不收集（阅读图未旋转） |
| `enhancement_reports[]` | 记录 | 记录，仅作分析参考 |

输出目录：

```
<output_dir>/
  original/         原文件
  rendered/         PDF 渲染页或输入图片副本
  enhanced/         增强图 <stem>_enhanced.png
  regions/<stem>/   分区裁剪与总览
  ocr/<stem>/       ocr_overview.png
  ocr_text.txt      按页/分区分组的识别文本（序号、置信度、文本；低置信度行以 ? 开头）
  manifest.json     步骤、文件、变换矩阵、质量结论、识别文本
  quality_report.json
```

`manifest.json` 关键字段：

| 字段 | 含义 |
|---|---|
| `steps[]` | 每步 `step` / `status`（done / skipped / error） |
| `files` | `original`、`rendered`、`enhanced`、`regions` 路径 |
| `final_images[]` | 下游应读取的图像 |
| `transforms[]` | 纠偏矩阵（仅 legacy） |
| `enhancement_reports[]` | 每页 `operations`、`noise`、`deskew`、`transforms` |
| `quality` | 逐页报告（键为 `source` 或 `enhanced`）、`overall`、`fallback_recommended` |
| `ocr` | `engine`、`total_boxes`、`text_file`、`pages[]`（每页含 `regions[]`） |

## 一、高清化 render_pdf

```
render_pdf(pdf_path, dpi=400, pages="", output_dir="pdf_pages")
```

- `dpi`：72–1200 的整数，或预设名 `preview`=150、`ocr`=300、`drawing`=400、`detail`=600；越界抛 `ValueError`。
- `pages`：`''`/`'all'` 全部，`'1'`，`'1,3,5'`，`'2-4'`；去重排序，越界抛 `ValueError`。

流程：

1. 逐页分类：检查文本块、矢量绘图、嵌入图像三类元素。仅有图像 → `scanned`；图像之外还有文本或矢量 → `mixed`；只有文本或矢量 → `vector`。全部页 `scanned` 则 `pdf_type=scanned`，全部 `vector` 则 `vector`，否则 `mixed`。
2. `zoom = dpi / 72`；渲染前用 `check_raster_width` 校验输出宽度；`get_pixmap` 输出 RGB PNG `page_NNN.png`。
3. `vector` / `mixed` 页顺带抽取文本层（`text_extracted`、`text_length`），作为免 OCR 的文字来源。
4. 每页返回 `size_px`、`size_mm`（PDF 点转毫米）、`effective_dpi`。

## 二、去噪 / 纠偏 / 增强 enhance_drawing

```
enhance_drawing(image_path, output_path="", operations="denoise,clahe,sharpen",
                deskew=True, denoise_method="median", clip_limit=2.0,
                denoise_strength=5, sharpen_amount=0.5, output_dir="enhanced",
                denoise_mode=None)
```

- `operations`：逗号分隔，可取 `despeckle, flatten, denoise, clahe, sharpen, threshold`；未知项抛 `ValueError`。
- `denoise_mode`：`auto` / `median` / `gaussian` / `nlm` / `none`，优先于 `denoise_method`；`auto` 先测量再决定是否滤波。

读入灰度图后按固定顺序执行：

```
读入灰度图
  ├─ [auto 且含 denoise]       在原图上测颗粒噪声 σ（Immerkær：median(|L*I|) / (6×0.6745)）
  ├─ [auto 或 despeckle]       去斑点：Otsu 反色二值 → 8 连通域 → 面积 ≤ 3 px 的墨点置白，
  │                            记录 specks、specks_per_mp
  ├─ [auto / deskew / flatten] 估线宽：距离变换 P99.5 × 2 − 1
  ├─ [flatten]                 背景归一化
  ├─ [auto]                    σ ≥ 5 → bilateralFilter(d=5, sigmaColor=25, sigmaSpace=5)
  │                            斑点密度 > 1000/MP 且线宽 ≥ 3 px → medianBlur(k = min(7, 2·线宽 − 3))
  ├─ [deskew]                  纠偏检测 → 置信度门 → 通过才旋转
  └─ 按 operations 字符串顺序执行：denoise（手动档）、clahe、sharpen、threshold
```

| 操作 | 实现 |
|---|---|
| `flatten` | `k = clip(8 × 线宽, 15, 61)` 取奇数；形态学闭运算 + 高斯模糊（σ = k/3）估计纸面亮度，下限 128；`gray / paper × 255`。闭运算只作用于背景估计，不触碰墨迹 |
| `denoise`（手动档） | `median`：`medianBlur(k = max(3, strength \| 1))`；`gaussian`：同核高斯；`nlm`：`fastNlMeansDenoising(h=strength, 7, 21)` |
| `clahe` | `createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))` |
| `sharpen` | USM：`gray × (1 + amount) − GaussianBlur(σ=1.0) × amount` |
| `threshold` | 自适应高斯阈值，`blockSize=15, C=10` |

### 纠偏

检测在背景归一化后的副本上进行（已执行 `flatten` 则直接用结果图），只有 `deskew_report.reason == "corrected"` 才旋转输出图。

1. 缩放到最长边 ≤ 1000 px，Otsu 反色二值。
2. 行、列投影方差给出方向提示：行 > 2 × 列 → `upright`；列 > 2 × 行 → `sideways`；否则 `uncertain`。横放只写入报告，不转 90°。
3. 在 −5°…+5° 内每 0.25° 旋转，取行投影方差最大处，抛物线插值细化。
4. HoughLinesP 独立估计近水平线角度中位数（只取 |角| ≤ 15° 的线段）。

置信度门（按顺序判定）：

| reason | 条件 | 处理 |
|---|---|---|
| `low_prominence` | 峰值方差 / 各角度方差中位数 < 2 | 不旋转 |
| `boundary_peak` | 峰值落在 ±5° 搜索边界 | 不旋转 |
| `hough_disagreement` | Hough 有估计且与投影峰值相差 > 1° | 不旋转 |
| `aligned` | 峰值绝对值 ≤ 0.1° | 不旋转 |
| `corrected` | 其余 | 旋转 |

旋转：绕中心 `INTER_CUBIC`，画布扩大到外接矩形并补偿平移，`BORDER_REPLICATE`，不裁切。写入 `transforms[] = {kind: "deskew", angle_deg, matrix_2x3}`。

返回字段：`operations_applied`、`noise_report`（`specks`、`specks_per_mp`、`sigma_median`、`stroke_width_px`）、`deskew_report`（`projection_deg`、`prominence`、`hough_deg`、`orientation`、`reason`）、`transforms`、`skew_corrected_deg`、`coordinate_mapping`。

## 三、质量门 check_drawing_quality

```
check_drawing_quality(image_path, min_dpi=300, *, evidence_based=False, rendered_dpi=None)
```

| 指标 | 计算 | 阈值 → issue |
|---|---|---|
| 清晰度 | Laplacian 方差 | < 50 → `low_sharpness`；< 100 → `marginal_sharpness` |
| 有效 DPI | 默认按宽高比匹配 A4–A0 / Letter / Legal（含转置）估算；`evidence_based=True` 时取 `rendered_dpi`，否则取文件元数据 DPI，都没有则为 `null`（不估算） | 非 `null` 且 < `min_dpi` → `low_dpi` |
| 对比度 | `(max − min) / 255` | < 0.5 → `low_contrast` |
| 线条连续性 | Otsu 反色 → 8 连通域；面积 < max(5 px, 图幅 0.01%) 的连通域占比 `tiny_ratio` | > 0.5 → `broken_lines`（evidence 模式下为 `small_components_unclassified`） |

结论：无 issue → `pass`；含 `low_sharpness` 或 `low_dpi` → `fail`；其余 → `warn`。`fallback_recommended = verdict != pass`，此时下游应同时参考原图。

## 四、压缩 compress_drawing

```
compress_drawing(input_path, output_path="", mode="lossless", output_dir="compressed", target_size_kb=0)
```

`mode` 取 `lossless`（默认）或 `target`；`target_size_kb > 0` 时，无损结果超标后转入有损。输出默认 `<output_dir>/<stem>_compressed.<pdf|png>`，与原文件同路径时拒绝写入。

无损（默认，以及 target 模式的第一步）：

| 输入 | 处理 | 校验 |
|---|---|---|
| PDF | PyMuPDF `save(garbage=4, deflate=True, clean=True)`，不重新栅格化 | 页数一致且逐页文本一致 → `lossless_verified` |
| PNG / TIFF / BMP | PIL 以 `optimize=True` 重编码为 PNG（CMYK 先转 RGB） | 解码后 `np.array_equal` 逐像素一致 |
| JPG | 解码一次后编码为 PNG | 同上，不再经过 JPEG |

有损（仅栅格图，PDF 不走此分支）：无损体积 > 目标时依次尝试 WebP（`method=4`）质量 90 → 85 → 80 → 75 → 70 → 60，取第一个 ≤ 目标的文件；全部超标再按同样质量序列尝试 JPEG；仍不达标则返回体积最小的 WebP 并注明。输出 `<stem>_q<q>.webp|.jpg`，`lossy=True`。

返回：`mode`、`lossy`、`size_in_bytes` / `size_out_bytes` / `size_in_kb` / `size_out_kb`、`ratio`、`saved_bytes`；无损时附 `lossless_verified`，有损时附 `format`、`quality`。

## 五、分区 prepare_drawing

```
prepare_drawing(image_path, output_dir="drawing_regions", max_regions=12, padding=24)
```

`max_regions` 1–30，`padding` 0–500 px，越界抛 `ValueError`。只做版面分组，不解释线条语义。

```
RGB 转灰 ──► 墨迹掩膜 gray < 235 ──► 3×3 闭运算连接断点
  │
  ├─ 清除四周 2.5% 页边
  ├─ 去除长直线：横向 1×max(80, w/12)、纵向 max(80, h/12)×1 开运算，5×5 膨胀后扣除
  ├─ 膨胀分组：dy、dx = clip(边长 × 0.4%, 5, 25)
  ├─ 连通域标记 ──► 过滤：宽 ≥ max(50, w/35)，高 ≥ max(40, h/35)，
  │                 面积 ≥ 图幅 0.2%，框内墨迹像素 ≥ 100
  ├─ 邻近框合并：横向间隙 max(12, 3.5% w)、纵向 max(12, 2% h)，合并到稳定
  ├─ 按面积取前 max_regions，再按 (y, x) 排序
  └─ 加 padding 裁剪 ──► region_NN.png；总览图画框 ──► overview.png
```

父子关系：用未加 padding 的检测框判断；某框被更大的框完全包含时，`parent_id` 为面积最小的包含者，`role=detail`；否则 `parent_id=null`，`role=primary`。总览图主区红框、子区蓝框，标签为 `N` 或 `P:N`。

每个分区返回：

| 字段 | 含义 |
|---|---|
| `id` / `parent_id` / `role` | 编号、所属主区、`primary` / `detail` |
| `bbox_px` / `size_px` | 加 padding 并裁到图内的包围盒与尺寸（输入图像素坐标） |
| `crop` | 裁剪图路径 |
| `ink_fraction` | 框内墨迹占比 |
| `layout_hint` | 左上角位于 x > 45% 宽且 y > 68% 高（右下区域）→ `likely_sheet_metadata`；否则 `likely_drawing_content` |

## 六、识字 recognize_drawing_text

```
recognize_drawing_text(image_path, region_bbox=None, min_confidence=0.5, output_dir="")
```

引擎为 RapidOCR（PP-OCR 检测 + 识别 ONNX 模型，onnxruntime 推理），模型随包分发、离线运行；进程内单例，线程锁保护。

- `region_bbox=[x0, y0, x1, y1]`：只识别该裁片，要求 `0 ≤ x0 < x1 ≤ 宽`、`0 ≤ y0 < y1 ≤ 高`，否则抛 `ValueError`；不传则整页识别。
- `min_confidence`（0–1）：引擎以 0.3 为下限返回全部候选，≥ 该值进入 `text_boxes`，其余进入 `low_confidence`。
- 只输出原文：每框 `{text, confidence, bbox_px}`；`bbox_px` 为识别四边形的外接矩形加回裁片偏移后的整页坐标。不解析、不修正。
- `output_dir` 非空时写 `ocr_overview.png`：红框为 `text_boxes`（编号与其顺序一致），橙框为低置信度；为空时不写任何文件。
- 按分区识别的原因：PP-OCR 检测器会把任一边超过 2000 px 的输入缩小，整页大图上的小字会丢失。流水线对每个分区各识别一次，未检出分区时整页识别。

返回：`text`（`text_boxes` 按顺序换行拼接）、`text_boxes[]`、`low_confidence[]`、`region_bbox_px`、`count`、`low_confidence_count`、`engine`、`elapsed_s`、`overview`。

## 坐标回映射

- **纠偏**：`transforms[].matrix_2x3` 是原图 → 增强图的前向映射（`cv2.warpAffine` 约定）。增强图坐标还原到原图：`src = M⁻¹ @ [x, y, 1]ᵀ`。
- **分区**：`bbox_px` 位于 `prepare_drawing` 输入图的像素坐标系（流水线中为 `final_images`）。
- **OCR**：`bbox_px` 已加回分区偏移，与分区 `bbox_px` 同一坐标系。
- `adaptive` 模式下阅读图未经纠偏，分区与 OCR 坐标即源图坐标。

## 边界

- 纠偏只在 ±5° 内工作，更大倾角报 `boundary_peak`；横放只提示不旋转。
- 分区框是墨迹分组，不是视图语义，也不代表零件几何；图上标注的尺寸始终是权威来源。
- OCR 只读印刷体；`φ`、粗糙度、公差框格等符号常被误读，极小字号需用裁片识别。结果是候选原文，不是尺寸真值。
