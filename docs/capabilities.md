# 项目能力

build123d-mcp 提供完整的 3D CAD 建模工具链，涵盖从代码执行到导出的全流程。
以下按功能分组列出所有能力。

**工具面数量**：导入即注册 51 个；未配置 `--library` 时 `search_library`/`load_part` 自动隐藏，
即默认 **49** 个；`--specialist-tools` +6（共 55）；`--experimental` +2（共 57）；
配置 `--library` 后上限 **59** 个。下文各表已按此分组覆盖全部 59 个工具。

还可用 `--tools a,b,c` 只保留白名单内的工具，或 `--disable-tool-groups drawing` 整组摘除绘图工具
（环境变量同名：`BUILD123D_TOOLS`、`BUILD123D_DISABLE_TOOL_GROUPS`），用于削减每请求的 schema 开销。

[按图生成和复测异形孔](drawing-features.md)：解析线弧与相切圆角、逐孔刀体、截面尺寸检查、禁切区量规、局部齿带轮廓抽测和离线扫描叠图。

## 能力概览

```
代码执行 ──► 几何建模 ──► 渲染预览 ──► 测量验证 ──► 特征检查 ──► 导出文件
     │            │           │           │           │
     │            │           │           │           └─ find_holes/bosses/countersinks/teeth
     │            │           │           └─ validate / measure / check_model / design_audit
     │            │           └─ render_view (PNG/SVG/DXF)
     │            └─ build123d: Box/Cylinder/Cone/Sphere/Torus/Sketch/extrude/fillet/chamfer
     └─ execute / execute_file / session_state / reset / script
```

旁路能力：读图取证（`prepare_drawing` / `crop_drawing` / `section_loops` / `overlay_section_loops`）、
比对（`compare` / `diff_step` / `inspect_interference`）、诊断修复（`last_error` / `repair_hints` /
`repair_advice` / `locate_gate_defects`）、带门存档（`bank_candidate` / `export_drawing`）、
引导与运维（`workflow_hints` / `list_helpers` / `install_skill` / `list_sessions` / `destroy_session`）。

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
| `session_state` | 返回会话完整 JSON 快照（几何、对象、快照、变量）；已取代旧的 `list_objects` |
| `save_snapshot` | 保存当前几何状态的命名检查点（只存几何，不存 Python 变量） |
| `restore_snapshot` | 从快照恢复几何状态，并重新绑定命名对象（别名指向旧形状的不会重写） |
| `reset` | 清空会话至初始状态（含全部快照） |
| `destroy_session` | 关闭**本客户端**的 CAD 会话：丢弃命名空间/对象/快照并释放 worker 子进程；下次调用自动重开。仅 HTTP + 会话句柄时有意义，整体弃用模型时用，清几何请优先 `reset` |
| `list_sessions` | 运维诊断：本进程持有多少会话、上限、各自空闲多久（句柄是密文，永不返回）；stdio 下恒为 1 |
| `script` | 导出会话中所有 execute() 代码为一个脚本（`save_to` 可落盘） |
| `health_check` | 验证渲染和导出依赖是否端到端可用（PNG/VTK、SVG/HLR、STEP、STL） |
| `version` | 返回服务器和依赖版本（含 bd_warehouse、augura），用于确认客户端连的是哪个构建 |

### 元信息与技能安装

| 工具 | 说明 |
|------|------|
| `workflow_hints` | 返回“该用哪个工具、怎么串起来”的用法指引；会话开始或方向不明时调用 |
| `list_helpers` | 列出注入 `execute()` 命名空间的 helper 及签名（分析原语、几何生成/布尔合规、面选择与编辑、绘图）。只读、进程内计算，worker 挂了也能回答；这些都不是 build123d 成员，`from build123d import <name>` 必定失败 |
| `install_skill` | 唯一的安装入口：把 b123d 工作流技能复制到当前项目，并按 `target` 写出对应配置：`claude`（默认，`.claude/skills/…/SKILL.md`）、`dot-agents`（`.agents/skills/…/SKILL.md`，Codex CLI / Antigravity / OpenCode / Cursor / GitHub Copilot / Cline 等）、`openhands`（同一路径 `.agents/skills/…`，但产出 OpenHands 需要的形状）。旧的 `agents-md`、`cursor`、`windsurf` **target** 已废弃，改用 `dot-agents`。`skill` 可选 modeling（默认）/feature-spec/edit/repair/repair-loop/positioning/project-layout/dfm-printing/dfm-cnc/dfm-sheet/dfm-molding/drawing，另有 `all`（装齐 tier 集合并写 `AGENTS.md`）与 `agents-md`（只写 `AGENTS.md`）；`force=True` 覆盖已有安装。默认只装 `always` tier，`with_specialist=True` 加入描述 `--specialist-tools` 的技能，`include_deprecated=True` 才装已 DEPRECATED 的 drawing（#465）。只有 `openhands` 会改写 SKILL.md：注入 `triggers:`（OpenHands 只在前言声明了 triggers 时才列出技能，且只在命中 trigger 时自动注入）并为正文未提及的 `references/`、`assets/` 追加指针块；三个 target 都会复制 `references/`、`assets/` 这些附属文件。由于 `openhands` 与 `dot-agents` 写同一批路径，若该处已有不带 `triggers:` 的 `dot-agents` 副本，返回值会提示需要 `force=True` 才能换成带 trigger 的版本。 |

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

### 面级编辑与几何描述符（MCP 工具）

| 工具 | 说明 |
|------|------|
| `select_faces(shape, faces=...)` | 按描述符选择面（精确匹配） |
| `select_faces(shape, kind=, radius=, ...)` | 按关键词选择面 |
| `translate_faces(shape, faces, vector)` | 平移面（刚性移动 + 邻面修剪） |
| `offset_faces(shape, faces, distance)` | 沿法线偏移面 |
| `split_face_chord(shape, face, p0, p1)` | 沿弦分割面 |
| `resolve` | **MCP 工具**：对命名对象求值一段选择器后缀（如 `.faces().filter_by(Axis.Z).last()`），返回几何描述符 `{label, ref, object, selector, type, geom_type, area/length, center}`。`center` 是真实中心（圆弧取圆心，而非落在实体上的参数中点）；平面带 `normal`，曲面带 `axis`+`radius`；列表型选择器附 `count`、聚合 `center` 和前 50 个 `entities`。给 `label` 则存入 `session.geometry_refs` 并出现在 `session_state()`，`ref` 形如 `@cad[object#label]` |

### 其余注入 helper（非 MCP 工具，`execute()` 内直接调用）

`list_helpers` 工具会给出完整签名；除上表已列外，还包括：

| 分类 | helper |
|------|--------|
| 几何生成 | `toothed_rim()`（在既有基体上开齿圈）、`helical_shaft()`（恒导程凸棱/开槽轴）、`transition_tube()`（同轴方圆过渡管）、`advanced_solid()`（变导程轴/斜齿轮/内齿圈/齿条/扭转叶片）、`keyway_tool()` / `ring_groove_tool()` / `stepped_hole_tool()` / `pocket_tool()` / `drawing_pocket()` / `drawing_holes()` / `gusset_rib()`、`wire_from_segments(segments, constraints)`（支持 `{'kind':'tangent','after':i}` 相切约束） |
| 图纸取证 | `inspect_window()` / `inspect_regions()` / `inspect_hole_table()` / `inspect_sector()`、`section_loops(shape, z, …)`、`measure_feature()`（局部槽宽/深、平行壁厚、螺旋导程/旋向/头数） |
| 对象与绘图 | `get_object("name")`（名称无法绑定为变量时的精确取用）、`named_face(shape, "top")`、`annotate()` / `register_centerline()` / `set_page()`、`set_material()`、`save_json(stem, data)` |

### 标准件库（bd_warehouse）

通过 `execute()` 内导入使用：

- 螺纹（Thread）
- 紧固件（Bolt、Nut、Washer、Screw）
- 齿轮（Gear）
- 轴承（Bearing）——如 `SingleRowDeepGrooveBallBearing`，尺寸串形如 `M8-22-7`（即 608，8×22×7）

完整目录（类名、构造签名、可用尺寸串）见 `build123d://bd_warehouse` 资源。

### 两条零件库通道的优先级

| 通道 | 来源 | 何时用 |
|------|------|--------|
| `search_library` / `load_part` | 用户以 `--library PATH` 挂入的自有零件库 | **标准件或重复件先查这里**；命中项承载项目自身约定，优先于对应的 bd_warehouse 类 |
| bd_warehouse | 随服务器安装的第三方包，在 `execute()` 内 `import` | 自有库未命中时的通用标准件来源 |

两者都未命中才从图元手搓。若用户明确要的是可独立交付的脚本/STEP，则写纯 build123d 代码，不要依赖服务器环境里的 bd_warehouse。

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
- 流形（manifold）
- 非零体积

返回 PASS/FAIL + JSON（passes_gate、n_solids、is_manifold、brep_valid、reasons）。

### 其他分析工具

| 工具 | 说明 |
|------|------|
| `compare` | 统一比对入口（STEP 版本比较请改用 `diff_step`）。`kind='fit'`：两个命名对象的空间关系——间隙、apart/touching/containing/interpenetrating、包含关系与重叠体积（`b` 必填）；`kind='align'`：沿 `axis`（X/Y/Z）比对两对象，`mode` = flush（包围盒极值差）/center（质心差）/clearance（最近面间隙）；`kind='snapshot'`：快照 `a` 与当前会话状态、或与第二个快照 `b` 的差异，`format` 可选 text/json |
| `inspect_part` | 一次给出“生成检查点”清单：包围盒、实体/拓扑计数、按轴向-直径-深度-底形分组的孔、按轴向-直径-高度分组的凸台、已识别模式及成员数、截面面积曲线。`expected`（来自图纸/规格的 JSON）支持 `bbox`、`solid_count`、`holes/bosses/patterns` 分组列表、`section_varying`、`tolerance`；给了期望就是精确清单——多余或含糊匹配即 FAIL，未支持的键直接拒绝，无内置夹具期望 |
| `locate_gate_defects` | 定位有效性失败的具体位置（3D 坐标 + 修复提示）：`validate()`/`export()` 只说“哪里不合格”，这里给出逐条缺陷（invalid 面索引+中心+BRepCheck 状态、open/non-manifold 边等） |
| `cross_sections` | 沿轴均匀切片，计算横截面积（检测壁厚/空腔）；返回 `{position, area}` 列表，`axis` 默认 Z、`num_slices` 默认 10 |
| `mesh_section` | 网格单一截面回路：返回该高度上所有闭合回路（`points/center/size/min/max/enclosed`，大回路在前）与 `enclosed_passages`（奇数嵌套层数 = 该高度穿过材料的通道数），开口凹槽读作 0；对导入的 STL 外壳与实体均有效 |
| `mesh_holes` | 在**网格**（无拓扑的 STL）上三轴切片找紧固孔，返回 `{count, holes:[{axis, diameter, location, span, depth, through}]}`；是 `find_holes()` 的网格对应物。`min/max_diameter` 默认覆盖 M2–M8 通孔、沉孔与嵌件孔，`min_depth` 过滤倒角环与网格碎片；只报截面所见，不判定沉孔/牙型 |
| `analyze_printability` | 3D 打印可行性分析（通过 augura，BREP 精确）：悬垂、流形/水密、倾覆风险、brim/raft、最小竖向特征（→ 最大层高）、薄壁，可选按声明成型体积检查床面适配；返回摘要 + 逐条 JSON |
| `dfm_check` | 四种工艺（printing/cnc/sheet/molding）的制造可行性规则检查，统一结果契约（默认面之外，见第 10 节；`execute()` 内已注入可直接调用） |
| `design_audit` | 设计鲁棒性审计——把会话程序当作**设计**而非形状：解析顶层数值参数，逐个 ±epsilon（默认 ±10%）在有界子进程里重建并跑有效性门，活会话不受影响 |

> 注意区分：`align_check(a, b, mode, axis)`、`clearance(a, b)`、`measure(shape)`、
> `find_holes(shape)` 等是注入 `execute()` 的 **helper**（返回真正的 Python 对象，可在代码里组合），
> 不是 MCP 工具；对外的等价入口分别是 `compare(kind='align')`、`compare(kind='fit')`、
> `measure`、`find_holes`。需要扫描**全部**命名对象配对的精确干涉/间隙，用专家级
> `inspect_interference`（第 10 节），它比 `validate` 的两两重叠和 `compare(kind='fit')` 的单对更完整。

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

### bank_candidate

原子性地把“已过门”的 STEP 提升为安全输出/检查点：先写私有同名兄弟文件，再对**写盘后重新导入**的
STEP 跑权威门；只有完全 PASS 才替换 `filename`，FAIL 或网格门未检查时候选被删除、既有输出保留。
给了 `snapshot_name` 则仅在提升成功后保存几何快照。返回 JSON（banked、保留/快照状态、导出报告、
下一步建议的识别或修复调用）。需要“导出即存档”时用它，而不是连着调 `export()` 和 `save_snapshot()`
（用于打分下限的存档和最终候选）。

### import_cad_file

导入 STEP/STL 文件为会话中的命名对象：

- 绑定安全 Python 标识符
- 支持 3MF 多对象导入
- 导入后可用 `inspect_features()` 检查特征

### 零件库（需 `--library PATH` 启动）

| 工具 | 说明 |
|------|------|
| `search_library` | 按关键词搜索零件库。匹配方式：对每个零件的 name + description + category + tags 做**忽略大小写的子串 AND** 判断（空白分词），因此中文关键词（如 `轴承`、`深沟球轴承`）在打了中文 tag 时可直接命中；`query` 传空返回全部。结果含完整参数规格（类型、默认值、说明） |
| `load_part` | 加载命名零件，支持参数覆盖（JSON），未指定的参数用默认值；载入后注册为命名对象并成为 current_shape |

未以 `--library` 启动时这两个工具不注册（注册表按 `has_library` 过滤），调用会返回提示启动方式的文本。标准件的路由优先级见第 2 节。

## 7. 工程绘图

| 工具 | 说明 |
|------|------|
| `prepare_drawing` | 把栅格化工程图切好待看：识别实质性区域，输出一张带标签总览 + 若干可读 PNG 裁片及其像素框与路径，供后续按区域定位。只做布局证据，**不**标注视图、不识别 CAD 特征、不解释线条或推算尺寸；一次调用代替反复手写 PIL/shell 裁图 |
| `crop_drawing` | 保存**模型自己选定**的单个栅格区域并放大到可读尺度：`bbox_px` 为原图精确 `[x0,y0,x1,y1]`，`scale` 0.25..12；返回 PNG 路径与“裁片像素→原图像素”的精确变换，因此从放大图上读出的坐标仍可用。纯机械裁切，无 OCR/特征识别/几何推断 |
| `inspect_drawing` | ⚠️ DEPRECATED（#465，移向 draftwright）结构化 bbox 与标注报告；会话模式（`annotate()`/`show()` 注册的对象）+ SVG 模式 |
| `lint_drawing` | ⚠️ DEPRECATED（#465）结构规范检查（比例、视图名称、标签与实测值偏差、Leader 指向等），返回 `{violations:[…]}` |
| `render_drawing` | ⚠️ DEPRECATED（#465）用 resvg-py 把**沙箱外写好的** SVG 光栅化为 PNG（`render_view` 只吃会话内的 build123d 形状），PNG 内联返回 |
| `save_drawing_annotations` | ⚠️ DEPRECATED（#465）在 SVG 旁写 `.dims.json` 边车：build123d 把 Text 渲染成填充字形路径而非 `<text>`，标签字符串完成后不可恢复，故需在标注完毕、导出前后调用 |
| `suggest_view_layout` | ⚠️ DEPRECATED（#465）按形状包围盒计算第三角投影多视图的安全 `VIEW_X/VIEW_Y`、`look_at` 与相机 up 向量 |
| `view_axes` | ⚠️ DEPRECATED（#465）解析给出 `project_to_viewport` 的世界→页面轴映射与符号（不做投影），用于渲染前就发现底视图/侧视图轴向互换 |

> **绘图工具去留（#465）**：上表标 ⚠️ 的 6 个是绘图工具组（`--disable-tool-groups drawing` 可整组摘除），
> 现已标记 DEPRECATED、0.4.0 起默认关闭、0.5.0 移除；绘图生成由
> [draftwright](https://github.com/pzfreo/draftwright) 承担，且它在 `execute()` 内已可直接 import：
> `execute("from draftwright import make_drawing; d = make_drawing(part)")`。
> `prepare_drawing`/`crop_drawing` 属于**读图取证**，不在迁移范围内；展示性示意图（presentation）也不受影响。
> 2D 绘图 API 手册不是工具，而是资源 `build123d://drafting`（手写绘图手册）与
> `build123d://drafting-api`（从已安装库实时生成的签名参考）。

绘图工作流支持三条路径（从自动到手动）：
1. **make_drawing** — 一次调用生成四视图 SVG + DXF
2. **build_drawing** — 可编辑的 Drawing 对象
3. **手动** — 逐视图构建

## 8. 错误诊断

| 工具 | 说明 |
|------|------|
| `last_error` | 上次 `execute()` 失败的详情：异常类型、消息，运行时/语法错误附行号与失败行前后 5 行摘录；成功或从未失败返回 `{"error": null}`。报错后立刻调用比重读源码快 |
| `repair_hints` | 短小、针对错误类型的修法提示（Location 语法、缺 `.part`、CadQuery 习惯、被拦导入、退化布尔结果、圆角选边、B-rep 缺陷、网格非流形/开口边等）。传入 `execute()`/`last_error()`/`validate()`/`export()` 的完整错误串 |
| `repair_advice` | 结构化、经实战验证的**修复/编辑配方序列**：给出代码模式名、验收检查与停止条件，由 agent 在 `execute()` 里显式实现。比 `repair_hints` 的只言片语更成体系——把 `validate()`/`export()`/`last_error()` 全文放 `error_text`，目标改动放 `goal`，`locate_gate_defects()`/`diff_step(old='before', new='after')` 的补充证据放 `context`。只读，不改几何 |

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
| `verify_spec` | 对照**声明的设计意图规格**检查已建实体（PASS/FAIL/UNVERIFIED，按证据分级）——回答“建的是不是要求的”，而 `validate()` 只回答“实体是否有效”。`spec`（内联 JSON）或 `spec_path`（.json 路径）；支持 `envelope_mm` 等键 |
| `suggest_spec` | 从当前（或具名）形状起草初始规格草稿，供你改数而不是从零写：用 `verify_spec` 相同的原语反推包围盒（→ `envelope_mm`）、有效性门（→ `solid`）、体积、特征识别（→ hole/hole_pattern/boss）与顶层数值参数，返回 `{spec, note}` |

> 两者尚未生产就绪（#362）：实测数据表明规格命中率不稳定，因此默认不在工具面上，仅在
> `--experimental` / `BUILD123D_EXPERIMENTAL` 时注册。

## 10. 专家级工具（需 `--specialist-tools`）

专家级/工艺特定诊断。按工具面收敛（#417）默认**不**暴露，需通过
`--specialist-tools` 或 `BUILD123D_SPECIALIST_TOOLS=1` 启用（共 6 个）。其中 DFM 引擎在会话内仍可直接调用
（`execute()` 已注入 `dfm_check(shape, process, ...)`，无需 import——`import build123d_mcp.dfm`
会被沙箱阻止）；`check_model`/`inspect_interference`/`export_drawing`/`section_loops`/`overlay_section_loops`
仅通过门控后的 MCP 工具提供。

| 工具 | 说明 |
|------|------|
| `check_model` | 一次调用给出分级、可度量的形状体检结论；相比 `validate` 额外返回测量值（体积/面积/包围盒/拓扑）、精确 B-rep 诊断（拓扑错误、自相交、边界边）与已识别特征计数（孔、孔模式、凸台、沉孔），每项带标签，并可与 `expect` 声明的期望做容差比对 |
| `inspect_interference` | 跨会话命名对象精确测量装配干涉/间隙；相比 `validate`（单一形状内两两重叠）和 `compare(kind='fit')`（单对）扫描**全部**相关配对，给出精确相交体积与最近距离，逐对分类 interfering/touching/clear/not_checked——0.3 mm 气隙、精确面接触、穿壁都能区分 |
| `dfm_check` | 针对四种工艺（printing/cnc/sheet/molding）的制造可行性（DFM）规则检查，统一结果契约；`process` 必填，各工艺有专属选项（printing: technology/nozzle/layer_height…），省略即用默认。与 `analyze_printability`（augura，仅 FDM）互补 |
| `export_drawing` | 写 STEP/STL **之前**的图纸校核预检：单个命名实体 + 全部声明的图纸检查项（每行需唯一 `id`、图纸来源、`kind`）。`hole_count`（`diameter_mm`+`count`，按识别器分组，非直径公差判定）、`window`（`z/inside/at/metric/target/tol`，笛卡尔 XY mm）、`sector`（`z/teeth/phase/root/tip/tol_mm/expected_count`，可选 `expected_end_centers_deg`+`tol_deg`，按齿心而非齿槽边界）、`hole_table`（`z/tol_mm/holes[{target,xy,diameter}]`，须覆盖该 z 上**所有**圆孔）、`axial_span`（`xy/z_min/z_max/tol_mm`，单一材料区间，世界 +Z）、`not_built`（有意不做的特征）；`unresolved` 需列出所有未决关键项。任何非 PASS 都会阻止写盘；普通 `export()` 行为不变，且绝不推断调用方清单是否完整 |
| `section_loops` | 在世界 XY 平面 `z`（mm）上量取有序的内轮廓线/弧回路。必须用内部 XY 见证点或外包围框 `[xmin,ymin,xmax,ymax]` 唯一锁定一条回路，否则返回 unverified；要在**同一截面**上选多个窗口则传 `witnesses={name:[x,y],…}`。要做公差判定请改用 `execute()` 内的 `inspect_window(shape, z, inside, checks)` |
| `overlay_section_loops` | 把具名截面回路叠加到一张扫描图上输出 PNG：`features=[{name, segments, reference_px?}]`（`segments` 取自 `section_loops`，可选手挑边界像素）；三个共享 `{xy, pixel}` 控制点——前两个建立映射、第三个校验手性/比例；可给共享 `polar_origin_xy`（世界 XY mm）对局部窗口（<180°）做径向与角向比对。`require_reference_px=True` 用于定量场景，缺样本时在图像 IO 之前就返回 unverified。返回的是采样距离，**不是**公差判定 |

## MCP 资源

只读资源，AI 助手可按需读取（共 18 个）：

| URI | 内容 |
|-----|------|
| `build123d://quickref` | build123d API 快速参考（含注入 helper 的可运行示例） |
| `build123d://selectors` | 选择器手册：按任务索引的模式（取顶面、找圆边、按面积/长度/半径过滤、BuildPart 里的 `Select.LAST`、圆角检测、运算符简写） |
| `build123d://drafting` | 2D 工程绘图手册（⚠️ DEPRECATED #465，移向 draftwright；仍可在 `execute()` 内 import） |
| `build123d://drafting-api` | build123d-drafting-helpers 的 API 参考，从**已安装库**实时生成，签名与 `execute()` 实际导入的一致（⚠️ DEPRECATED #465） |
| `build123d://presentation` | 展示性示意图手册：分组配色、特征高亮、带色块的图例、参考轴、标题、`Draft` 缩放；非工程图，不受 #465 影响 |
| `build123d://session` | 实时会话状态 JSON（当前形状诊断、命名对象、快照、用户变量） |
| `build123d://bd_warehouse` | 标准件库目录（Bearings 轴承、Fasteners 紧固件、Gears 齿轮、Pipes 管路、Threads 螺纹等，中英对照标题），含尺寸串格式与孔操作；用于标准件前先查 `search_library` |
| `build123d://skill/feature-spec` | 先出编号特征清单再建模（绘图/规格输入的默认入口） |
| `build123d://skill/modeling` | 建模工作流技能 |
| `build123d://skill/edit` | 修改既有 build123d 代码并校核几何差异 |
| `build123d://skill/repair` | 修复未过有效性门的实体 |
| `build123d://skill/repair-loop` | 带回归闸门的闭环修复 |
| `build123d://skill/positioning` | 摆放/对齐/装配零件与数值配合校核 |
| `build123d://skill/project-layout` | 可复现的项目结构与 `execute_file()` 流程 |
| `build123d://skill/dfm-printing` | 增材制造工艺规则 + `dfm_check()` 目标 |
| `build123d://skill/dfm-cnc` | 减材（CNC）工艺规则 |
| `build123d://skill/dfm-sheet` | 钣金工艺规则 |
| `build123d://skill/dfm-molding` | 注塑/模压工艺规则 |
| `build123d://skill/drawing` | 绘图工作流技能（⚠️ DEPRECATED #465；draftwright 发布自己的技能） |

`install_skill` 可把上述技能落盘到项目里（见第 1 节）。

## MCP Prompt

| 名称 | 说明 |
|------|------|
| `start-cad-session` | 启动 CAD 设计会话（任务描述 + 工作流提醒） |

## 全部工具索引（59）

按字母序，便于核对是否遗漏；括号内为所在小节，⭐ = 需 `--specialist-tools`，
🧪 = 需 `--experimental`，📚 = 需 `--library`，⚠️ = DEPRECATED（#465）。

| | | | |
|---|---|---|---|
| `analyze_printability` (4) | `bank_candidate` (6) | `check_model` ⭐ (10) | `compare` (4) |
| `crop_drawing` (7) | `cross_sections` (4) | `design_audit` (4) | `destroy_session` (1) |
| `dfm_check` ⭐ (10) | `diff_step` (5) | `edit_feature` (5) | `execute` (1) |
| `execute_file` (1) | `export` (6) | `export_drawing` ⭐ (10) | `find_bored_bosses` (5) |
| `find_bosses` (5) | `find_countersinks` (5) | `find_hole_patterns` (5) | `find_holes` (5) |
| `find_teeth` (5) | `health_check` (1) | `import_cad_file` (6) | `inspect_drawing` ⚠️ (7) |
| `inspect_features` (5) | `inspect_interference` ⭐ (10) | `inspect_part` (4) | `install_skill` (1) |
| `last_error` (8) | `lint_drawing` ⚠️ (7) | `list_helpers` (1) | `list_sessions` (1) |
| `load_part` 📚 (6) | `locate_gate_defects` (4) | `measure` (4) | `mesh_holes` (4) |
| `mesh_section` (4) | `overlay_section_loops` ⭐ (10) | `prepare_drawing` (7) | `render_drawing` ⚠️ (7) |
| `render_view` (3) | `repair_advice` (8) | `repair_hints` (8) | `reset` (1) |
| `resolve` (2) | `restore_snapshot` (1) | `save_drawing_annotations` ⚠️ (7) | `save_snapshot` (1) |
| `script` (1) | `search_library` 📚 (6) | `section_loops` ⭐ (10) | `session_state` (1) |
| `suggest_spec` 🧪 (9) | `suggest_view_layout` ⚠️ (7) | `validate` (4) | `verify_spec` 🧪 (9) |
| `version` (1) | `view_axes` ⚠️ (7) | `workflow_hints` (1) | |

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
