# 项目能力

build123d-mcp 提供完整的 3D CAD 建模工具链，涵盖从代码执行到导出的全流程。
以下按功能分组列出所有能力。

[按图生成和复测异形孔](drawing-features.md)：解析线弧与相切圆角、逐孔刀体、截面尺寸检查、禁切区量规、局部齿带轮廓抽测和离线扫描叠图。

## 能力概览

```
代码执行 ──► 几何建模 ──► 渲染预览 ──► 测量验证 ──► 特征检查 ──► 导出文件
     │            │           │           │           │
     │            │           │           │           └─ find_holes/bosses/countersinks
     │            │           │           └─ validate / measure / design_audit
     │            │           └─ render_view (PNG/SVG/DXF)
     │            └─ build123d: Box/Cylinder/Cone/Sphere/Torus/Sketch/extrude/fillet/chamfer
     └─ execute / execute_file / session_state / reset
```

## 1. 代码执行与会话

`advanced_solid(kind, **parameters)`：在独立子进程生成变导程轴、斜齿轮、内齿圈、齿条、扭转叶片或曲面壳。蜂窝、立方点阵与 Gyroid 另走离线 STL 路线。见[配方、实测和资源预算](advanced-shapes.md)。

开发者基准：[特殊形状样件、统一坐标契约与 STEP 回归](reference-parts.md)覆盖六件固定样件。它们用于验证生成结果，不是新增的 MCP 工具或通用零件生成器。

### execute(code)

[参数化特征配方](feature-generators.md)：键槽、环槽、阶梯孔、多边形腔、三角筋、恒导程凸棱/开槽轴、同轴方圆过渡管，均在 `execute()` 中直接调用。

在持久 CAD 会话中运行 build123d Python 代码。这是核心工具——所有建模都通过它完成。

```python
from build123d import *
result = Box(60, 40, 6) - Cylinder(2.5, 20)
```

- 变量和形状跨调用持久保持（增量构建）
- 支持 `show(shape, name)` 注册命名对象（装配体必需）
- 分析原语可在代码内调用：`measure(part)`、`find_holes(part)`、`find_teeth(part)`、`clearance(a, b)`
- 面选择器：`select_faces(part, kind="cylinder", radius=4)`、`find_faces(part, geom="cylinder", diameter=8)`、`find_edges(part, geom="circle", radius=4.25)`
- 面编辑：`translate_faces()`、`offset_faces()`、`split_face_chord()`
- 几何 helper：`spur_gear()`（标准渐开线直齿轮，无需自行推导齿廓）、
  `safe_fuse()`/`safe_cut()`（抗重合规避布尔，失败时给出修复建议）、
  `clean_shape()`（修复布尔结果：ShapeFix + 同域合并）
- 错误自动分类并附带修复建议

### execute_file(path)

执行一个完整的 build123d `.py` 文件，原子性地提升结果。适用于较大的模型修订——
编辑 `model.py`，然后 `execute_file()` 运行，失败时保留先前有效模型。

### 会话管理

| 工具 | 说明 |
|------|------|
| `session_state` | 返回会话完整 JSON 快照（几何、对象、快照、变量） |
| `save_snapshot` | 保存当前几何状态的命名检查点 |
| `restore_snapshot` | 从快照恢复几何状态 |
| `reset` | 清空会话至初始状态 |
| `script` | 导出会话中所有 execute() 代码为一个脚本 |
| `health_check` | 验证渲染和导出依赖是否端到端可用 |
| `version` | 返回服务器和依赖版本 |

## 2. 3D 建模能力

通过 `execute()` 运行 build123d 代码，支持以下建模操作：

### 基本体

| 操作 | 说明 |
|------|------|
| `Box(w, d, h)` | 长方体 |
| `Cylinder(r, h)` | 圆柱体 |
| `Cone(r1, r2, h)` | 圆锥/圆台 |
| `Sphere(r)` | 球体 |
| `Torus(r_major, r_minor)` | 环面 |
| `SlotOverall()` | 槽形（需在 Sketch 中） |

### 布尔运算

| 操作 | 说明 |
|------|------|
| `+` / `fuse()` | 合并 |
| `-` / `cut()` | 减去 |
| `&` / `intersect()` | 交集 |
| `Mode.SUBTRACT` | 在 BuildPart 中减去 |
| `safe_fuse(a, *others)` | 抗重合面合并：模糊容差 + 校验，掉体时抛错并给出修复建议 |
| `safe_cut(a, *tools)` | 抗重合面减去：同上（`cut()` 本身不暴露容差） |

### 草图与拉伸

| 操作 | 说明 |
|------|------|
| `BuildSketch()` | 2D 草图 |
| `BuildLine()` + `Polyline()` | 线段构建 |
| `make_face()` | 闭合线段成面 |
| `extrude(amount)` | 拉伸为 3D 实体 |
| `Plane.XY/XZ/YZ` | 指定草图平面 |

### 编辑操作

| 操作 | 说明 |
|------|------|
| `fillet(edges, radius)` | 圆角 |
| `chamfer(edges, length)` | 倒角 |
| `Locations()` | 定位（批量放置特征） |
| `Pos()` / `Rot()` | 位置和旋转 |
| `Align.CENTER/MIN/MAX` | 对齐方式 |

### 面级编辑（MCP 工具）

| 工具 | 说明 |
|------|------|
| `select_faces(shape, faces=...)` | 按描述符选择面（精确匹配） |
| `select_faces(shape, kind=, radius=, ...)` | 按关键词选择面 |
| `translate_faces(shape, faces, vector)` | 平移面（刚性移动 + 邻面修剪） |
| `offset_faces(shape, faces, distance)` | 沿法线偏移面 |
| `split_face_chord(shape, face, p0, p1)` | 沿弦分割面 |

### 标准件库（bd_warehouse）

通过 `execute()` 内导入使用：

- 螺纹（Thread）
- 紧固件（Bolt、Nut、Screw）
- 齿轮（Gear）
- 轴承（Bearing）

## 3. 渲染与可视化

### render_view

渲染 3D 模型并返回图片，用于视觉验证。

| 参数 | 选项 | 说明 |
|------|------|------|
| `direction` | top/front/side/iso/bottom/rear/left/right | 视角方向 |
| `quality` | preview/standard/high | 渲染质量（高=更细网格化） |
| `format` | png/svg/dxf/both | 输出格式 |
| `clip_plane` | x/y/z | 剖切平面（暴露内部几何） |
| `clip_at` | 浮点数 | 绝对坐标剖切位置 |
| `azimuth`/`elevation` | 度数 | 相机旋转 |
| `label_objects` | bool | 标注每个命名对象 |
| `highlights` | list | 高亮特定面/边/顶点 |
| `colors` | dict | 自定义对象颜色 |
| `save_to` | 路径 | 同时写入磁盘 |

**2D 自动检测**：当对象是 Sketch 或无实体的 Compound（工程图）时，
`format="png"` 自动切换到 ezdxf + matplotlib 栅格化。

**3D 着色优先级**（与导出一致）：`objects="name:color"` 显式颜色 > `set_material`
的材质色 > 调色板。多材质装配逐 body 上色，因此预览看到的分色和 3MF/GLB 文件里的分色相同。
（`colors=` 只作用于 2D 工程图的图层配色。）

### Live Viewer

通过 `--viewer-socket PATH` 启用，实时流式传输网格到外部 3D 查看器：

- 每次几何变更后自动更新
- glTF-binary (glb) 格式，可被 three.js / pyvista / Blender 读取
- 查看器中途连接也能获得完整场景
- POSIX only（AF_UNIX 套接字）

## 4. 测量与分析

### measure

一次调用返回完整几何摘要：

| 指标 | 说明 |
|------|------|
| volume | 体积（mm³） |
| surface_area | 表面积（mm²） |
| topology | 面/边/顶点数量、实体数、通孔数（genus）、内腔数 |
| bounding_box | 包围盒（尺寸 + 中心） |
| center_of_mass | 质心 |
| inertia_tensor | 6 分量惯性张量 |
| face_inventory | 面类型清单（Plane/Cylinder/Cone/Sphere/Torus/BSpline + 面积） |
| mass_g | 质量（指定 density/material 后） |

支持的材料预设：steel、stainless、aluminum/6061、brass、copper、titanium、
abs、pla、petg、nylon。

### validate

导出前有效性门——检查实体是否满足严格 CAD 要求：

- BRepCheck 有效
- 水密（watertight）
| 流形（manifold）
- 非零体积

返回 PASS/FAIL + JSON（passes_gate、n_solids、is_manifold、brep_valid、reasons）。

### 其他分析工具

| 工具 | 说明 |
|------|------|
| `locate_gate_defects` | 定位有效性失败的具体位置（3D 坐标 + 修复提示） |
| `cross_sections` | 沿轴均匀切片，计算横截面积（检测壁厚/空腔） |
| `mesh_section` | 网格截面 |
| `analyze_printability` | 3D 打印可行性分析（通过 augura） |
| `align_check` | 两个形状的对齐检查（flush/centerline 模式） |
| `clearance` | 两个形状间的空间关系（距离、包含、重叠） |
| `interference` | 干涉检查（相交体积和区域） |
| `design_audit` | 设计鲁棒性审计——参数微调 ±epsilon 后测试有效性 |

## 5. 特征识别

| 工具 | 说明 |
|------|------|
| `inspect_features` | 检查零件的特征族（holes/bosses/fillets/countersinks），返回计数和尺寸 |
| `find_holes` | 识别孔（位置、直径、深度、是否通孔） |
| `find_hole_patterns` | 识别孔模式（螺栓圆/线性阵列） |
| `find_bosses` | 识别凸台 |
| `find_bored_bosses` | 识别带孔凸台 |
| `find_countersinks` | 识别沉孔（主径、钻径、角度） |
| `find_teeth` | 识别直齿轮的齿数、齿顶/分度/齿根半径与无齿扇区 |
| `diff_step` | 比较两个 STEP/对象，返回特征变化（适配/孤立/新增），并附带匹配两侧的设计账本修订行（`revisions[]`） |
| `edit_feature` | 用内容绑定 ID 改通孔直径，或以 `deepen_by` 加深 +Z 平底矩形贯通槽/台阶；提交前检查差异 |

`execute()` 内的 `measure_feature` 可实测局部槽宽/深、平行壁厚及恒导程轴的导程、旋向和头数；声明与结果分别记录。有源模型可用 `execute_file` 改参重建。[实测、重建与 STEP 编辑示例](feature-generators.md#实测与重建)

## 6. 导入导出

### export

| 格式 | 说明 |
|------|------|
| STEP | CAD 交换格式（B-Rep，精确曲面），颜色走原生 CAF |
| STL | 网格格式（3D 打印），仅几何 |
| 3MF | 核心规范网格，面向切片软件；已知材质时写出 `<basematerials>` 颜色组 |
| GLB | 二进制 glTF 三角网格，供 three.js / Blender / pyvista 等查看器与 Web 管线 |
| OBJ | Wavefront OBJ 三角网格（带材质时附 `.mtl` 边车） |
| DXF | 2D CAD 图纸 |
| SVG | 矢量图（2D 预览） |

GLB/OBJ/3MF 复用与 STL 相同的 `tessellate()` 网格（顶点位置一致），均为零依赖实现
（GLB 复用查看器的 glTF 2.0 编码器，OBJ/3MF 为标准库文本写出），查看器自行推导平面法线。

材质（外观）：`material` 接受工程牌号（`45#钢`、`6061`、`304`、`brass`、`尼龙`）或 `#rrggbb`；
代码里 `set_material(shape, 'brass')` 打过的标签优先于该参数；`object_name="*"` 的装配逐 body 各带一种材质。
GLB 写 `pbrMetallicRoughness`（baseColor + metallic/roughness），OBJ 写 `.mtl` 的 Kd/Ns 加 Pr/Pm，
3MF 写 `displaycolor="#RRGGBBAA"`（仅颜色，无金属度/粗糙度），STL 无材质概念。
同一份材质表也喂给 `render_view` 与 Live Viewer，所以"预览色 = 导出色"；碳钢取中性灰 `#b4b4b4`，
避免查看器的冷光把偏蓝的灰推成淡紫。

支持逗号分隔多格式：`export("part.step", format="step,stl")`。
STEP 导出携带会话名作为标签。

### import_cad_file

导入 STEP/STL 文件为会话中的命名对象：

- 绑定安全 Python 标识符
- 支持 3MF 多对象导入
- 导入后可用 `inspect_features()` 检查特征

### 零件库（需 `--library PATH` 启动）

| 工具 | 说明 |
|------|------|
| `search_library` | 按关键词搜索零件库 |
| `load_part` | 加载命名零件，支持参数覆盖 |

## 7. 工程绘图

| 工具 | 说明 |
|------|------|
| `drafting_api` | 返回 2D 工程绘图 API 手册 |
| `inspect_drawing` | 检查 SVG 绘图的内容 |
| `lint_drawing` | 检查绘图规范（比例、视图名称） |
| `prepare_drawing` | 准备绘图 |
| `render_drawing` | 渲染绘图为图片 |
| `save_drawing_annotations` | 保存绘图标注 |
| `suggest_view_layout` | 建议视图布局 |
| `view_axes` | 坐标轴可视化 |

绘图工作流支持三条路径（从自动到手动）：
1. **make_drawing** — 一次调用生成四视图 SVG + DXF
2. **build_drawing** — 可编辑的 Drawing 对象
3. **手动** — 逐视图构建

## 8. 错误诊断

| 工具 | 说明 |
|------|------|
| `last_error` | 上次 execute() 失败的详情（异常类型、行号、5 行摘录） |
| `repair_hints` | 针对错误消息的修复建议 |

错误自动分类：

| 类别 | 说明 |
|------|------|
| boolean_fail | 布尔运算失败 |
| syntax_error | Python 语法错误 |
| selector_empty | 选择器返回空列表 |
| shapelist_attr | ShapeList 而非 Part 的属性错误 |
| fillet_fail | 圆角失败（半径过大/非流形） |
| timeout | 执行超时 |
| import_blocked | 导入被沙箱阻止 |
| call_blocked | 调用被沙箱阻止 |

## 9. 实验性工具（需 `--experimental`）

| 工具 | 说明 |
|------|------|
| `verify_spec` | 对照设计意图规格检查构建的实体（PASS/FAIL/UNVERIFIED） |
| `suggest_spec` | 从当前形状起草初始规格草稿 |

## 10. 专家级工具（需 `--specialist-tools`）

专家级/工艺特定诊断。按工具面收敛（#417）默认**不**暴露，需通过
`--specialist-tools` 或 `BUILD123D_SPECIALIST_TOOLS=1` 启用。其中 DFM 引擎在会话内仍可直接调用
（`execute()` 已注入 `dfm_check(shape, process, ...)`，无需 import——`import build123d_mcp.dfm`
会被沙箱阻止）；`check_model`/`inspect_interference` 仅通过门控后的 MCP 工具提供。

| 工具 | 说明 |
|------|------|
| `check_model` | 一次调用给出分级、可度量的形状体检结论；相比 `validate` 额外返回测量值、B-rep 诊断与特征计数，并可与声明的期望做容差比对 |
| `inspect_interference` | 跨会话命名对象精确测量装配干涉/间隙；相比 `validate`/`compare(kind='fit')` 扫描全部相关配对 |
| `dfm_check` | 针对四种工艺（printing/cnc/sheet/molding）的制造可行性（DFM）规则检查 |

## MCP 资源

只读资源，AI 助手可按需读取：

| URI | 内容 |
|-----|------|
| `build123d://quickref` | build123d API 快速参考 |
| `build123d://selectors` | 选择器手册 |
| `build123d://drafting` | 2D 工程绘图手册 |
| `build123d://session` | 实时会话状态 JSON |
| `build123d://bd_warehouse` | 标准件库目录 |

## MCP Prompt

| 名称 | 说明 |
|------|------|
| `start-cad-session` | 启动 CAD 设计会话（任务描述 + 工作流提醒） |

## 安全沙箱

所有 `execute()` 代码受三层保护：

| 层 | 检查内容 | 被阻止的示例 |
|----|---------|-------------|
| AST 检查 | 危险导入、危险属性访问 | `import os`、`obj.__class__` |
| 受限 builtins | 移除危险内建函数 | `open()`、`eval()`、`exec()` |
| 执行超时 | 默认 120 秒 | 死循环、无限递归 |

允许的导入：build123d、bd_warehouse、math、numpy、inspect、安全 stdlib 子集。
可通过 `--allow-imports scipy,pandas` 扩展，或 `--no-sandbox` 完全禁用。

## 完整工具参考

以上是能力概览。完整的工具 API 文档（含所有参数和返回值）见
[llms.md](llms.md)。
