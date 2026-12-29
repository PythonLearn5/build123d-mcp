# 项目能力

build123d-mcp 提供完整的 3D CAD 建模工具链，涵盖从代码执行到导出的全流程。
以下按功能分组列出所有能力。

**工具面数量**：导入即注册 51 个；未配置 `--library` 时 `search_library`/`load_part` 自动隐藏，
即默认 **49** 个；`--specialist-tools` +6（共 55）；`--experimental` +2（共 57）；
配置 `--library` 后上限 **59** 个。下文各表已按此分组覆盖全部 59 个工具。

还可用 `--tools a,b,c` 只保留白名单内的工具，或 `--disable-tool-groups drawing` 整组摘除绘图工具
（环境变量同名：`BUILD123D_TOOLS`、`BUILD123D_DISABLE_TOOL_GROUPS`），用于削减每请求的 schema 开销。

## 能力概览

```
代码执行 ──► 几何建模 ──► 渲染预览 ──► 测量验证 ──► 特征检查 ──► 导出文件
     │            │           │           │           │
     │            │           │           │           └─ find_holes/bosses/countersinks/teeth
     │            │           │           └─ validate / measure / check_model / design_audit
     │            │           └─ render_view (PNG/SVG/DXF) + Live Viewer
     │            └─ build123d: Box/Cylinder/Cone/Sphere/Torus/Sketch/extrude/fillet/chamfer
     │               + 有界子进程几何作业（advanced_solid / 多孔网格）
     └─ execute / execute_file / session_state / reset / script

支撑层：持久 CAD 会话（stdio 单会话 / HTTP 句柄路由 + worker 子进程隔离）
        三层沙箱（AST / 受限 builtins / 超时）+ 路径与体积门
        工具面门控（零件库 / 专家级 / 实验性 / 工具组可摘除）
```

旁路能力：读图取证（`prepare_drawing` / `crop_drawing` / `section_loops` / `overlay_section_loops`）、
比对（`compare` / `diff_step` / `inspect_interference`）、诊断修复（`last_error` / `repair_hints` /
`repair_advice` / `locate_gate_defects`）、带门存档（`bank_candidate` / `export_drawing`）、
规格校核（`verify_spec` / `suggest_spec` / `inspect_part`）、
引导与运维（`workflow_hints` / `list_helpers` / `install_skill` / `list_sessions` / `destroy_session`）。

## 1. 代码执行与会话

### execute(code)

在持久 CAD 会话中运行 build123d Python 代码。这是核心工具——所有建模都通过它完成。

`execute()` 中可直接调用参数化特征配方：键槽、环槽、阶梯孔、多边形腔、三角筋、恒导程凸棱/开槽轴、同轴方圆过渡管。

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

### execute_file(path, result_name="", snapshot="")

执行一个完整的 build123d `.py` 文件，在**干净的命名空间**里运行并原子性地提升结果。适用于较大的模型修订——
编辑 `model.py`，然后 `execute_file()` 运行，失败时保留先前有效模型。

- 源码必须是 UTF-8、位于允许的读取根之下（见“安全沙箱”），且不超过 `BUILD123D_MAX_SCRIPT_BYTES`（默认 2 MiB）；只接受 `.py`
- 语法/运行时错误、超时、没有产出形状、或没有产出 `result_name` 指定的对象时，**回滚到先前的活动模型**
- `result_name`：要求并注册某个特定的 `Shape` / `BuildPart` 变量；否则给 `result` 赋值或调用 `show()`
- `snapshot`：提升成功后把几何检查点保存到该名字
- 返回源文件的 SHA-256 溯源信息加捕获的输出，因此“磁盘上的代码”与“会话里的形状”可对应

### 有界几何作业（`execute()` 内的 `advanced_solid` / 多孔网格）

`advanced_solid(kind, **parameters)` 把重几何放到**有界子进程**里生成，主会话不受影响；每个 `kind`
的参数都有上下限（例如斜齿轮齿数 18..32、内齿圈齿数 36..64、扭转叶片 −75..75）。可用的 `kind`：

| 路线 | kind | 产物 |
|------|------|------|
| B-rep 实体 | `variable_screw`（变导程轴）、`helical_gear`（斜齿轮）、`internal_gear`（内齿圈）、`gear_rack`（齿条）、`twisted_blade`（扭转叶片） | 先过有效性门 + 单实体校验，再经 STEP/BREP 往返重新校验后才发布 |
| 网格 STL | `honeycomb`（蜂窝）、`lattice`（立方点阵）、`gyroid`（三周期极小曲面） | 由 `porous_mesh.write_porous(path, kind, cells=2, period=8, resolution=24, fraction=0.23)` 按 Z 层采样隐式场后一次提取等值面；产出即校验开口/非流形边与连通域数 |

同一套作业也被离线 CLI 复用（`advanced_job`），临时目录仅在成功后发布。

### 会话管理

| 工具 | 说明 |
|------|------|
| `session_state()` | 返回会话完整 JSON 快照（几何、对象、快照、变量）；已取代旧的 `list_objects` |
| `save_snapshot(name)` | 保存当前几何状态的命名检查点（只存几何，不存 Python 变量） |
| `restore_snapshot(name)` | 从快照恢复几何状态，并重新绑定命名对象（别名指向旧形状的不会重写） |
| `reset()` | 清空会话至初始状态（含全部快照） |
| `destroy_session()` | 关闭**本客户端**的 CAD 会话：丢弃命名空间/对象/快照并释放 worker 子进程；下次调用自动重开。仅 HTTP + 会话句柄时有意义，整体弃用模型时用，清几何请优先 `reset` |
| `list_sessions()` | 运维诊断：本进程持有多少会话、上限、各自空闲多久（句柄是密文，永不返回）；stdio 下恒为 1 |
| `script(save_to="")` | 导出会话中所有 execute() 代码为一个脚本（`save_to` 可落盘） |
| `health_check()` | 验证渲染和导出依赖是否端到端可用（PNG/VTK、SVG/HLR、STEP、STL） |
| `version()` | 返回服务器和依赖版本（含 bd_warehouse、augura），用于确认客户端连的是哪个构建 |

### 元信息与技能安装

| 工具 | 说明 |
|------|------|
| `workflow_hints()` | 返回“该用哪个工具、怎么串起来”的用法指引；会话开始或方向不明时调用。内容为 12 节工作流纪律（其中 11.5 节区分工程图与展示性示意图两种受众）：先定向、用数值而非目测确认、以拓扑计数验证布尔、量被测对象本身而不是替身、命名并审计形状、实验与提案前先 checkpoint（配合 `save_snapshot`/`restore_snapshot` 做“what if”循环）、内腔用截面、标准件先查零件库、bd_warehouse 紧固件/螺纹/齿轮/轴承、复杂或重型构建、导入外部文件、以及第 12 节“装配体优先用 Joints 而不是 `.move()`”。超时后几何仍留在会话内，可从快照回滚或改小步重放 |
| `list_helpers()` | 列出注入 `execute()` 命名空间的 helper 及签名（分析原语、几何生成/布尔合规、面选择与编辑、绘图）。只读、进程内计算，worker 挂了也能回答；这些都不是 build123d 成员，`from build123d import <name>` 必定失败 |
| `install_skill(target="claude", skill="modeling", force=False, with_specialist=False, include_deprecated=False)` | 唯一的安装入口：把 b123d 工作流技能复制到当前项目，并按 `target` 写出对应配置：`claude`（默认，`.claude/skills/…/SKILL.md`）、`dot-agents`（`.agents/skills/…/SKILL.md`，Codex CLI / Antigravity / OpenCode / Cursor / GitHub Copilot / Cline 等）、`openhands`（同一路径 `.agents/skills/…`，但产出 OpenHands 需要的形状）。旧的 `agents-md`、`cursor`、`windsurf` **target** 已废弃，改用 `dot-agents`。`skill` 可选 modeling（默认）/edit/repair/repair-loop/positioning/project-layout/dfm-printing/dfm-cnc/dfm-sheet/dfm-molding/drawing，另有 `all`（装齐 tier 集合）；原先写在工作区根的常驻 `AGENTS.md` 与后来的 `rules`（`b123d-rules`）技能均已删除，硬规则改由 agent 的系统提示词承载，`agents-md` 这一 `skill` 取值随之移除。`force=True` 覆盖已有安装。默认只装 `always` tier，`with_specialist=True` 加入描述 `--specialist-tools` 的技能，`include_deprecated=True` 才装已 DEPRECATED 的 drawing（#465）。只有 `openhands` 会改写 SKILL.md：注入 `triggers:`（OpenHands 只在前言声明了 triggers 时才列出技能，且只在命中 trigger 时自动注入）并为正文未提及的 `references/`、`assets/` 追加指针块；三个 target 都会复制 `references/`、`assets/` 这些附属文件。由于 `openhands` 与 `dot-agents` 写同一批路径，若该处已有不带 `triggers:` 的 `dot-agents` 副本，返回值会提示需要 `force=True` 才能换成带 trigger 的版本。 |

### 技能 tier 与目录映射

`install_skill` 的 `skill` 取值到落盘目录、以及它属于哪个 tier（决定默认是否安装）：

| `skill` | 落盘目录 | tier | 触发词（仅 `openhands` 会写进 `triggers:`） |
|---------|----------|------|--------------------------------------------|
| `modeling`（默认） | `b123d-modeling` | always | 建模、三维、齿轮、装配体、CAD、轴承、标准件、extrude、revolve、STEP、assembly |
| `edit` | `b123d-edit` | always | 改模型、修改、调整尺寸、加特征、编辑、resize、add a hole、edit model |
| `repair` | `b123d-repair` | always | 修复、无效、破面、布尔失败、自检失败、invalid solid、repair、self-intersect、non-manifold |
| `repair-loop` | `b123d-repair-loop` | specialist | repair loop、迭代修复、反复校验、check_model |
| `positioning` | `b123d-positioning` | specialist | 定位、配合、对齐、positioning、mate parts、clearance、interference |
| `project-layout` | `b123d-project-layout` | specialist | 布局、多台、项目、layout、envelope、part registry |
| `dfm-printing` | `b123d-dfm-printing` | specialist | 3D打印、增材、printing、overhang、supports |
| `dfm-cnc` | `b123d-dfm-cnc` | specialist | CNC、机加工、可加工性、dfm milling |
| `dfm-sheet` | `b123d-dfm-sheet` | specialist | 钣金、折弯、sheet metal、bend radius、unfold |
| `dfm-molding` | `b123d-dfm-molding` | specialist | 注塑、拔模、molding、draft angle |
| `drawing` | `b123d-drawing` | deprecated | 工程图、出图、标注、三视图、GD&T、公差、drawing、dimension、title block |

- `skill="all"` 一次装齐 tier 集合：`always` + （`with_specialist=True` 时）`specialist` + （`include_deprecated=True` 时）`deprecated`；被跳过的条目会在返回值里列出需要补的 flag
- specialist 层的技能描述的是只有 `--specialist-tools` 才存在的工具，因此安装时会附注“请带 `--specialist-tools` 启动服务器”
- `drawing` 即使单独安装也仍会写入，但其状态行前置 DEPRECATED 说明（#465）
- 该安装器同时也是 CLI 子命令：`build123d-mcp install-skill [--target …] [--skill …|all] [--force] [--with-specialist] [--include-deprecated]`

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
| `resolve(object_name, selector, label="")` | **MCP 工具**：对命名对象求值一段选择器后缀（如 `.faces().filter_by(Axis.Z).last()`），返回几何描述符 `{label, ref, object, selector, type, geom_type, area/length, center}`。`center` 是真实中心（圆弧取圆心，而非落在实体上的参数中点）；平面带 `normal`，曲面带 `axis`+`radius`；列表型选择器附 `count`、聚合 `center` 和前 50 个 `entities`。给 `label` 则存入 `session.geometry_refs` 并出现在 `session_state()`，`ref` 形如 `@cad[object#label]` |

### 其余注入 helper（非 MCP 工具，`execute()` 内直接调用）

`list_helpers` 工具会给出完整签名；除上表已列外，还包括：

| 分类 | helper |
|------|--------|
| 几何生成 | `toothed_rim()`（在既有基体上开齿圈）、`helical_shaft()`（恒导程凸棱/开槽轴）、`transition_tube()`（同轴方圆过渡管）、`advanced_solid()`（有界子进程几何作业，见第 1 节“有界几何作业”：B-rep 5 种 + 网格 STL 3 种）、`keyway_tool()` / `ring_groove_tool()` / `stepped_hole_tool()` / `pocket_tool()` / `drawing_pocket()` / `drawing_holes()` / `gusset_rib()`、`wire_from_segments(segments, constraints)`（支持 `{'kind':'tangent','after':i}` 相切约束） |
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

### render_view(...)

渲染 3D 模型并返回图片，用于视觉验证。返回 MCP 内容列表（图片内联，给了 `save_to` 时另有文本）。

| 参数 | 默认 | 说明 |
|------|------|------|
| `direction` | `iso` | top/front/side/iso/bottom/rear/left/right 视角预设 |
| `objects` | `""` | 逗号分隔的注册名；`"name:color"` 令牌可同时指定颜色 |
| `quality` | `standard` | preview / standard / high（高 = 更细网格化）。standard 或 high 的 PNG 超时后会**自动降级为 coarse preview 重试一次** |
| `format` | `png` | png / svg / dxf / both |
| `mode` | `auto` | auto / 2d / 3d — 强制走哪条管线，几何既非纯平面也非纯实体时用 |
| `projection` | `perspective` | perspective / orthographic。需要**真实比例**的 top/front/side 视图请用 orthographic（仅作用于 3D PNG 路径；SVG/DXF 本来就是平行投影） |
| `clip_plane` | `""` | x/y/z 剖切平面（暴露内部几何） |
| `clip_at` | `None` | 绝对坐标剖切位置 |
| `azimuth`/`elevation` | `0.0` | 在预设之后叠加的相机旋转（度数） |
| `label_objects` | `False` | 标注每个命名对象（PNG） |
| `highlights` | `None` | 高亮特定面/边/顶点（PNG） |
| `colors` | `None` | 对象/图层配色（2D 工程图图层用） |
| `save_to` | `""` | 同时写入磁盘 |

**2D 自动检测**：当对象是 Sketch 或无实体的 Compound（工程图）时，
`format="png"` 自动切换到 ezdxf + matplotlib 栅格化。

**3D 着色优先级**（与导出一致）：`objects="name:color"` 显式颜色 > `set_material`
的材质色 > 调色板。多材质装配逐 body 上色，因此预览看到的分色和 3MF/GLB 文件里的分色相同。
（`colors=` 只作用于 2D 工程图的图层配色。）

### Live Viewer

通过 `--viewer-socket PATH`（或 `BUILD123D_VIEWER_SOCKET`）启用，实时流式传输网格到外部 3D 查看器：

- 每次几何变更后自动更新
- glTF-binary (glb) 格式，可被 three.js / pyvista / Blender 读取
- 查看器中途连接也能获得完整场景
- POSIX only（AF_UNIX 套接字）；在 Windows 上给出该参数会直接报错退出
- 客户端上行有 `--viewer-max-client-bytes` 上限（默认 256 MiB）

## 4. 测量与分析

### measure(object_name="", density=0.0, material="")

一次调用返回完整几何摘要：

| 指标 | 说明 |
|------|------|
| volume | 体积（mm³） |
| surface_area | 表面积（mm²） |
| topology | 面/边/顶点数量；实体另给 `solids`、`through_openings`（= genus，干净贯穿的孔/槽/窗口数，**含内腔贡献的 genus**）、`voids`（封闭内腔数）——实体无效或开口时后两者为 null |
| bounding_box | 包围盒（逐轴尺寸 + 中心） |
| center_of_mass | 体积质心 |
| inertia_tensor | 6 分量（Ixx/Iyy/Izz/Ixy/Ixz/Iyz）；给了 density/material 后按真实质量换算为 g·mm² |
| face_inventory | 面类型清单（Plane/Cylinder/Cone/Sphere/Torus/BSpline + 面积 + 类型专有参数，如圆柱直径与轴）；相同面折叠计数，非解析碎面折成一行汇总 |
| mass_g | 质量（指定 density/material 后） |

支持的材料预设：steel、stainless、aluminum/6061、brass、copper、titanium、
abs、pla、petg、nylon（`density` 单位为 g/cm³，二者取一）。

**优先用数值而非渲染来验证几何**：拓扑计数是确认布尔是否成功的最快方式（失败的 cut 会让
面/边/顶点数保持不变）；`through_openings` 是确认盲孔仍然盲的最快方式，把它和图纸/规格里声明的
THRU 特征数对比，再用 `find_holes()` 看具体是哪些孔贯穿。

### validate(object_name="")

导出前有效性门——检查实体是否满足严格 CAD 要求：

- BRepCheck 有效
- 水密（watertight）
- 流形（manifold）
- 非零体积

返回 PASS/FAIL + JSON（passes_gate、n_solids、is_manifold、brep_valid、reasons）。
`export()` 与 `bank_candidate()` 都会跑这道门；它只回答“实体是否有效”，不回答“建的是不是要求的”（后者见 `verify_spec`）。

### 其他分析工具

| 工具 | 说明 |
|------|------|
| `compare(a, b="", kind="shape", axis="Z", mode="flush", format="text")` | 统一比对入口（STEP 版本比较请改用 `diff_step`）。`kind='fit'`：两个命名对象的空间关系——间隙、apart/touching/containing/interpenetrating、包含关系与重叠体积（`b` 必填）；`kind='align'`：沿 `axis`（X/Y/Z）比对两对象（`b` 必填），`mode` = flush（包围盒极值差）/center（质心差）/clearance（最近面间隙）；`kind='snapshot'`：快照 `a` 与当前会话状态、或与第二个快照 `b` 的差异，`format` 可选 text/json |
| `inspect_part(object_name="", section_axis="Z", section_slices=7, expected="")` | 一次给出“生成检查点”清单：包围盒、实体/拓扑计数、按轴向-直径-深度-底形分组的孔、按轴向-直径-高度分组的凸台、已识别模式及成员数、沿 `section_axis` 的 `section_slices` 层截面面积曲线。`expected`（来自图纸/规格的 JSON）支持 `bbox [x,y,z]`、`solid_count`、`holes/bosses/patterns` 分组列表、`section_varying`、`tolerance`；pattern 分组可检 `type`/`diameter`/`pitch`/`direction`/`center`/`member_count`/`member_diameter`。**双语义**：未给期望 = INVENTORY + 启发式警告（浅切、几乎恒定的截面）；给了期望 = 精确清单 + 显式 PASS/FAIL 与 mismatch 列表，多余或含糊匹配即 FAIL，未支持的键直接拒绝，无内置夹具期望 |
| `locate_gate_defects(object_name="")` | 定位有效性失败的**具体位置**（3D 坐标 + 修复提示）：`validate()`/`export()` 只说“哪里不合格”，这里给出逐条缺陷。缺陷类型：`brep_invalid_face`（面索引 + 中心 + BRepCheck 状态，如不可定向的 BSpline）、`open_edge` / `nonmanifold_edge`（B-rep 边中点 + `faces_incident`）、`mesh_nonmanifold_edge`（边中点）、`mesh_nonmanifold_vertex`（角对角接触点）、`mesh_untriangulated_face`（基础容差下无法网格化的面）、`mesh_refined_untriangulated_face`（仅在更细容差下失败）、`mesh_vertex_deflection_defect`（网格化边端点偏离自身 BREP 顶点超过网格挠度——修补/愈合后的面边界拓扑闭合但几何不在顶点上，BRepCheck 和开口边计数都可能看起来干净，严格的网格自检仍会拒绝）。每条缺陷附通用修复提示 + `diagnostic_class` / `repair_family` / `next_step`；顶层 `diagnosis` 块统计各类缺陷数并推荐下一条验证路径。空列表表示通过结构性检查。因为要做网格检查，故在进程外有界执行，超大零件返回清晰的预算错误而非挂住 |
| `cross_sections(object_name="", axis="Z", num_slices=10)` | 沿轴均匀切片，计算横截面积（检测壁厚/空腔）；返回 `{position, area}` 列表 |
| `mesh_section(object_name="", axis="Z", position=0.0, tolerance=0.1, weld=0.001)` | 网格单一截面回路：返回该高度上所有闭合回路（`points/center/size/min/max/enclosed`，大回路在前）与 `enclosed_passages`（奇数嵌套层数 = 该高度穿过材料的通道数），开口凹槽读作 0；对导入的 STL 外壳与实体均有效 |
| `mesh_holes(object_name="", min_diameter=2.0, max_diameter=12.0, slices=48, min_depth=1.0, tolerance=0.1, weld=0.001)` | 在**网格**（无拓扑的 STL）上三轴切片找紧固孔，返回 `{count, holes:[{axis, diameter, location, span, depth, through}]}`；是 `find_holes()` 的网格对应物。`min/max_diameter` 默认覆盖 M2–M8 通孔、沉孔与嵌件孔，`min_depth` 过滤倒角环与网格碎片；只报截面所见，不判定沉孔/牙型 |
| `analyze_printability(object_name="", support_angle=45.0, nozzle=0.4, min_perimeters=2, build_volume="", bed_tol=0.001, min_feature=0.5)` | 3D 打印可行性分析（通过 augura，BREP 精确）：悬垂（浅于 `support_angle` 度即需支撑）、流形/水密、倾覆风险、brim/raft、最小竖向特征（`min_feature` mm → 最大层高）、薄壁（小于 `min_perimeters × nozzle` 即标记）；`build_volume` 形如 `'256 256 256'`（mm）时按声明成型体积检查床面适配，`bed_tol` 是识别贴床面的 Z 容差（底面略离 Z=0 时调大）；返回纯文本摘要 + 逐条 JSON（kind/severity/message/面积或位置） |
| `dfm_check(...)` | 四种工艺（printing/cnc/sheet/molding）的制造可行性规则检查，统一结果契约。完整参数见第 10 节；该工具本身受 `--specialist-tools` 门控，但 `execute()` 内已注入同名 helper，可在代码里直接调用 |
| `design_audit(epsilon=0.1, max_params=8)` | 设计鲁棒性审计——把会话程序当作**设计**而非形状：解析顶层数值参数（最多 `max_params` 个），逐个 ±`epsilon`（默认 ±10%）在有界子进程里重建并跑有效性门，活会话不受影响 |

> 注意区分：`align_check(a, b, mode, axis)`、`clearance(a, b)`、`measure(shape)`、
> `find_holes(shape)` 等是注入 `execute()` 的 **helper**（返回真正的 Python 对象，可在代码里组合），
> 不是 MCP 工具；对外的等价入口分别是 `compare(kind='align')`、`compare(kind='fit')`、
> `measure`、`find_holes`。需要扫描**全部**命名对象配对的精确干涉/间隙，用专家级
> `inspect_interference`（第 10 节），它比 `validate` 的两两重叠和 `compare(kind='fit')` 的单对更完整。

## 5. 特征识别

| 工具 | 说明 |
|------|------|
| `inspect_features(target="", families="", feature_ids="", max_features=50)` | 检查零件的特征族（holes/bosses/fillets/countersinks），返回计数和尺寸；`target` 取命名对象名（默认当前形状），可按 `families`/`feature_ids` 收窄 |
| `find_holes(object_name="")` | 识别钻孔，同轴内圆柱**归并为一条记录**：钻 + 沉孔 + 凸面台阶叠层、键槽分割的孔、被交叉孔打断的孔都只计一次。返回 `{count, holes:[{axis（钻入方向单位向量）, location（开口点）, diameter, depth（孔顶到深端，**不含钻尖锥**）, bottom: through\|flat\|drill_point\|unknown, cbore:{diameter,depth}\|null, spotface:{diameter,depth}\|null}]}`。沉头（countersink）只读作开口而非台阶；螺纹与非圆柱特征不识别 |
| `find_hole_patterns(object_name="")` | 识别孔模式：**≥3 个同规格孔**等距分布圆上 → `bolt_circle`（center、diameter/BCD），共线且等距 → `linear_array`（pitch、direction）。返回 `{count, patterns:[{type, holes:[HoleFeature…], center/diameter \| pitch/direction}]}`；每个孔至多属于一个模式，`make_drawing` 已自动标注这些 |
| `find_bosses(object_name="")` | 识别外部圆柱凸台，**包含车削件的外圆**——只要局部凸台就按直径对零件包络做过滤。返回 `{count, bosses:[{axis（底→自由端）, location（自由端点）, diameter, height}]}` |
| `find_bored_bosses(object_name="")` | 找带孔凸台候选并给出目标选择/编辑证据：孔口位置、进入零件的轴、朝外的轴、孔径与深度、孔口处的平面盖面、盖面是否被split成多块、以及构造建议。**加长任何带孔凸台之前**（无论外形）都先用它；只读诊断，不是所请求目标的证明 |
| `find_countersinks(object_name="")` | 识别沉头锥孔（`find_holes` 只会把它报成普通开口）：从钻出孔向外扩到更大开口的内锥，且与钻同轴；排除钻尖锥与外部棱边倒角。返回 `{count, countersinks:[{location（开口中心）, axis（进入零件方向）, major_diameter（表面处沉头直径）, drill_diameter, included_angle（度，如 82/90/100/120）, depth}]}` |
| `find_teeth(object_name="", axis="Z")` | 识别直齿轮齿数与齿顶/分度/齿根半径，无需目测渲染。齿数从**齿顶圆半径处的顶点**统计，因此无齿扇区表现为宽于一齿距的缺口。返回 `{teeth（总数）, present_teeth, tip_radius, root_radius, pitch_radius, module, toothless:{start_deg,end_deg,center_deg,span_deg,missing_teeth}\|null}`。假定齿圈是绕 `axis` 的最外层特征；光滑回转体返回错误而非齿数 |
| `diff_step(old, new, render=False)` | 比较两个 STEP/对象，返回特征变化（适配/孤立/新增），并附带匹配两侧的设计账本修订行（`revisions[]`） |
| `edit_feature(feature_id, diameter=None, object_name="", result_name="", protected_refs="[]", deepen_by=None)` | 用内容绑定 ID 改通孔直径，或以 `deepen_by` 加深 +Z 平底矩形贯通槽/台阶；提交前检查差异，`protected_refs` 声明不可被移动的引用 |

`execute()` 内的 `measure_feature(shape, kind, point, frame, declared, tol_mm=0.01)` 可实测局部槽宽/深、平行壁厚及恒导程轴的导程、旋向和头数；声明与结果分别记录。有源模型可用 `execute_file` 改参重建。

## 6. 导入导出

### export(filename, format="step", object_name="", material="")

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

### bank_candidate(filename, object_name="", snapshot_name="")

原子性地把“已过门”的 STEP 提升为安全输出/检查点：先写私有同名兄弟文件，再对**写盘后重新导入**的
STEP 跑权威门；只有完全 PASS 才替换 `filename`，FAIL 或网格门未检查时候选被删除、既有输出保留。
给了 `snapshot_name` 则仅在提升成功后保存几何快照。返回 JSON（banked、保留/快照状态、导出报告、
下一步建议的识别或修复调用）。需要“导出即存档”时用它，而不是连着调 `export()` 和 `save_snapshot()`
（用于打分下限的存档和最终候选）。

### import_cad_file(path, name="")

导入 STEP（`.step`/`.stp`）、STL（`.stl`）或 3MF（`.3mf`）文件为会话中的命名对象：

- `name` 默认取文件名 stem；结果既成为命名对象也成为 `current_shape`
- 安全的 Python 标识符会直接绑定进 `execute()`（如 `name="part"` 后代码里即有 `part`）；返回值给出 `execute_name` / `execute_example`
- **不会覆盖**关键字、内建函数、helper 和用户 import 名；任何注册不上的名字用注入的 `get_object(name)` 取
- 多对象 3MF：`name` 下登记聚合体，各成员再登记为 `name_1`、`name_2`…，结果含逐成员拓扑摘要
- STL 导入得到的是 **shell（volume=0）** 而非实体；3MF 在网格闭合时通常给出可编辑实体，但必须检查返回的 `solids` 与 `volume` 字段，不能假定每个网格都有效
- 替换与快照恢复会重新绑定命名对象；渲染指定名字（`objects="mypart"`）可避免同位几何干扰
- 导入后可用 `render_view()` 目视、`measure()` 查询、`inspect_features()` 检查特征，或 `diff_step(old='imported', new='model')` 与 `show()` 对象比对
- 读取受路径策略与体积上限保护：CAD 输入默认 200 MB（`BUILD123D_MAX_CAD_BYTES`），基于 ZIP 的输入还会限制成员数（默认 10000，`BUILD123D_MAX_ARCHIVE_ENTRIES`）与解压总字节

### 零件库（需 `--library PATH` 启动）

| 工具 | 说明 |
|------|------|
| `search_library(query="")` | 按关键词搜索零件库。匹配方式：对每个零件的 name + description + category + tags 做**忽略大小写的子串 AND** 判断（空白分词），因此中文关键词（如 `轴承`、`深沟球轴承`）在打了中文 tag 时可直接命中；`query` 传空返回全部。结果含完整参数规格（类型、默认值、说明） |
| `load_part(name, params="")` | 加载命名零件，支持参数覆盖（JSON），未指定的参数用默认值；载入后注册为命名对象并成为 current_shape |

未以 `--library` 启动时这两个工具不注册（注册表按 `has_library` 过滤），调用会返回提示启动方式的文本。标准件的路由优先级见第 2 节。

## 7. 工程绘图

| 工具 | 说明 |
|------|------|
| `prepare_drawing(image_path, output_dir="drawing_regions", max_regions=12, padding=24)` | 把栅格化工程图切好待看：识别实质性区域，输出一张带标签总览 + 若干可读 PNG 裁片及其像素框与路径，供后续按区域定位。只做布局证据，**不**标注视图、不识别 CAD 特征、不解释线条或推算尺寸；一次调用代替反复手写 PIL/shell 裁图 |
| `crop_drawing(image_path, bbox_px, output_path="drawing_crop.png", scale=2.0, autocontrast=True)` | 保存**模型自己选定**的单个栅格区域并放大到可读尺度：`bbox_px` 为原图精确 `[x0,y0,x1,y1]`，`scale` 0.25..12；返回 PNG 路径与“裁片像素→原图像素”的精确变换，因此从放大图上读出的坐标仍可用。纯机械裁切，无 OCR/特征识别/几何推断 |
| `inspect_drawing(objects="", svg_path="")` | ⚠️ DEPRECATED（#465，移向 draftwright）结构化 bbox 与标注报告；会话模式（`annotate()`/`show()` 注册的对象）+ SVG 模式 |
| `lint_drawing(svg_path="", drawing_scale=1.0, view_shape_names=None)` | ⚠️ DEPRECATED（#465）结构规范检查（比例、视图名称、标签与实测值偏差、Leader 指向等），返回 `{violations:[…]}` |
| `render_drawing(svg_path, width=1200, save_to="")` | ⚠️ DEPRECATED（#465）用 resvg-py 把**沙箱外写好的** SVG 光栅化为 PNG（`render_view` 只吃会话内的 build123d 形状），PNG 内联返回 |
| `save_drawing_annotations(svg_path)` | ⚠️ DEPRECATED（#465）在 SVG 旁写 `.dims.json` 边车：build123d 把 Text 渲染成填充字形路径而非 `<text>`，标签字符串完成后不可恢复，故需在标注完毕、导出前后调用 |
| `suggest_view_layout(object_name="", page_w=297, page_h=210, scale=1.0, views=None, title_block_w=150, title_block_h=30, margin=10, extents=None, centroid=None)` | ⚠️ DEPRECATED（#465）按形状包围盒计算第三角投影多视图的安全 `VIEW_X/VIEW_Y`、`look_at` 与相机 up 向量 |
| `view_axes(viewport_origin, viewport_up=None, look_at=None)` | ⚠️ DEPRECATED（#465）解析给出 `project_to_viewport` 的世界→页面轴映射与符号（不做投影），用于渲染前就发现底视图/侧视图轴向互换 |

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
| `last_error()` | 上次 `execute()` 失败的详情：异常类型、消息，运行时/语法错误附行号与失败行前后 5 行摘录；成功或从未失败返回 `{"error": null}`。报错后立刻调用比重读源码快 |
| `repair_hints(error_text)` | 短小、针对错误类型的修法提示（Location 语法、缺 `.part`、CadQuery 习惯、被拦导入、退化布尔结果、圆角选边、B-rep 缺陷、网格非流形/开口边等）。传入 `execute()`/`last_error()`/`validate()`/`export()` 的完整错误串 |
| `repair_advice(error_text="", goal="", context="")` | 结构化、经实战验证的**修复/编辑配方序列**：给出代码模式名、验收检查与停止条件，由 agent 在 `execute()` 里显式实现。比 `repair_hints` 的只言片语更成体系——把 `validate()`/`export()`/`last_error()` 全文放 `error_text`，目标改动放 `goal`，`locate_gate_defects()`/`diff_step(old='before', new='after')` 的补充证据放 `context`。只读，不改几何 |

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
| `verify_spec(spec="", spec_path="", object_name="")` | 对照**声明的设计意图规格**检查已建实体（PASS/FAIL/UNVERIFIED，按证据分级）——回答“建的是不是要求的”，而 `validate()` 只回答“实体是否有效”。`spec`（内联 JSON）或 `spec_path`（.json 路径）。支持的键：`envelope_mm {x/y/z:[lo,hi]}`；`solid {count, valid}`；`volume_mm3 {min,max}`；`features[]` —— `{kind:"hole_pattern", pattern:"bolt_circle"\|"linear_array", holes, bcd_mm\|pitch_mm, diameter_mm}`、`{kind:"hole", count, diameter_mm, depth_mm, through, counterbore:{diameter_mm,depth_mm}\|true\|false, spotface:{…}}`、`{kind:"boss", diameter_mm, height_mm}`、`{kind:"countersink", count, major_diameter_mm, drill_diameter_mm, included_angle_deg, depth_mm}`、`{kind:"material_at_point", point:[x,y,z], expect:"solid"\|"void"}`（判该点是否在实体内，用来区分识别器看不见的加/减特征）、`{kind:"wall_thickness_at", point, direction, expect_mm:[lo,hi]}`（沿过点直线量局部壁厚——薄壁盲区）；`parameters:[{name,min,max}]`（顶层数值赋值在区间内）；`min_wall_mm`（全局最小壁厚 ≥ 值，augura 实测）；`targets:[{name, verifiable:false}]` → UNVERIFIED。返回 `{conformance:[{requirement, status, tier:measured\|structural\|recognised\|unverified, actual/found/hint}], summary:{pass,fail,unverified,conforms}, note}`。判定规则：尺寸容差 `max(0.1mm, 1%)`、计数精确、无法识别的 `kind` 记 UNVERIFIED 而非误判 FAIL；`counterbore/spotface` 的 `true/false` 表示存在/缺失；`depth_mm` 对齐的是识别器实测深度，可能与图纸标注不同；`material_at_point` 与 `wall_thickness_at` 是 measured 层但**依赖零件自身坐标系**，只在同会话构建上可验证，零件被重新定位后不可移植。`conforms` = 无 FAIL；UNVERIFIED **不算通过**。不是认证，改完要重跑作为回归/验收门 |
| `suggest_spec(object_name="")` | 从当前（或具名）形状起草初始规格草稿，供你改数而不是从零写：用 `verify_spec` 相同的原语反推包围盒（→ `envelope_mm`）、有效性门（→ `solid`）、体积、特征识别（→ hole/hole_pattern/boss）与顶层数值参数，返回 `{spec, note}`。带宽是**可编辑的默认值**：envelope/volume 取 ±2%、parameters 取 ±10%。**不会捕获**绝对位置，也不覆盖识别器之外的装饰/其他特征（圆角、倒角、腔、筋），这些需手工补写。须逐项对照你的图纸复核 |

> 两者尚未生产就绪（#362）：实测数据表明规格命中率不稳定，因此默认不在工具面上，仅在
> `--experimental` / `BUILD123D_EXPERIMENTAL` 时注册；两者都是只读注解（`_READ_ONLY`）。

## 10. 专家级工具（需 `--specialist-tools`）

专家级/工艺特定诊断。按工具面收敛（#417）默认**不**暴露，需通过
`--specialist-tools` 或 `BUILD123D_SPECIALIST_TOOLS=1` 启用（共 6 个）。其中 DFM 引擎在会话内仍可直接调用
（`execute()` 已注入 `dfm_check(shape, process, ...)`，无需 import——`import build123d_mcp.dfm`
会被沙箱阻止）；`check_model`/`inspect_interference`/`export_drawing`/`section_loops`/`overlay_section_loops`
仅通过门控后的 MCP 工具提供。

| 工具 | 说明 |
|------|------|
| `check_model(object_name="", expect="")` | 一次调用给出分级、可度量的形状体检结论，是统一的检查入口；相比 `validate` 额外返回测量值（体积/面积/包围盒/拓扑）、精确 B-rep 诊断（拓扑错误、自相交、边界边）与已识别特征计数（孔、孔模式、凸台、沉孔）。**每一项都带证据层级** `structural` / `measured` / `recognised`，且结论一律读自几何——绝不从“建模代码跑通了”推断。返回一行摘要 + JSON：`{status: ok\|failed\|not_checked, conformance:[{requirement, status:PASS\|FAIL\|UNVERIFIED, tier, actual, expected?, hint?}], summary:{pass, fail, unverified, conforms}, measurements, features, diagnostics, note}`。`expect` 为可选内联 JSON，如 `'{"envelope_mm": {"x": [39, 41]}, "volume_mm3": [9000, 11000], "solid_count": 1}'`；`envelope_mm`/`volume_mm3` 区间用 `max(0.1mm, 1%)` 容差，计数精确，未识别的键记 UNVERIFIED。**UNVERIFIED 不是通过**（检查超范围或不确定） |
| `inspect_interference(object_name="", against="", fit="", min_volume=0.001)` | 跨会话命名对象精确测量装配干涉/间隙；相比 `validate`（单一形状内两两重叠）和 `compare(kind='fit')`（单对）扫描**全部**相关配对，给出精确相交体积与最近距离，逐对分类 interfering/touching/clear/not_checked——0.3 mm 气隙、精确面接触、穿壁都能用数值区分。`object_name` 只扫该对象对其余全部（默认注册对象间全配对）；`against` 收窄为 `object_name`（或当前形状）对指定单个；`fit` 是**有意接触白名单**，逗号分隔 `'a:b,c:d'`（与顺序无关）——这些配对仍会上报但绝不计为失败；`min_volume` 是判定“真干涉 vs 共面容差噪声”的重叠体积阈值（mm³，默认 0.001）。返回一行摘要 + JSON：`{status, findings:[{code:"interference.overlap", severity:"error", message, refs:{a,b}, value, limit, unit, source}], pairs:[{a, b, overlap_volume, distance, status, allowed}], summary, note}` |
| `dfm_check(object_name="", process="printing", technology="fdm", material="", build_volume="", nozzle=0.0, layer_height=0.0, tools="", axes=3, turning=False, stock="", thickness=0.0, sheet_size="", pull="")` | 四种工艺的制造可行性规则检查，统一结果契约。printing：`technology`（fdm/sla/sls）、`nozzle`、`layer_height`、`build_volume`、`material`；cnc：`tools`、`axes`（3/5）、`turning`、`stock`；sheet：`thickness`、`sheet_size`；molding：`pull`（脱模方向）。省略即用默认；与 `analyze_printability`（augura，仅 FDM）互补 |
| `export_drawing(filename, object_name, requirements, format="step,stl")` | 写 STEP/STL **之前**的图纸校核预检：单个命名实体 + 全部声明的图纸检查项（每行需唯一 `id`、图纸来源、`kind`）。`hole_count`（`diameter_mm`+`count`，按识别器分组，非直径公差判定）、`window`（`z/inside/at/metric/target/tol`，笛卡尔 XY mm）、`sector`（`z/teeth/phase/root/tip/tol_mm/expected_count`，可选 `expected_end_centers_deg`+`tol_deg`，按齿心而非齿槽边界）、`hole_table`（`z/tol_mm/holes[{target,xy,diameter}]`，须覆盖该 z 上**所有**圆孔）、`axial_span`（`xy/z_min/z_max/tol_mm`，单一材料区间，世界 +Z）、`not_built`（有意不做的特征）；`unresolved` 需列出所有未决关键项。任何非 PASS 都会阻止写盘；普通 `export()` 行为不变，且绝不推断调用方清单是否完整 |
| `section_loops(z, object_name="", inside=None, region=None, witnesses=None)` | 在世界 XY 平面 `z`（mm）上量取有序的内轮廓线/弧回路。必须用内部 XY 见证点 `inside` 或外包围框 `region=[xmin,ymin,xmax,ymax]` 唯一锁定一条回路，否则返回 unverified；要在**同一截面**上选多个窗口则传 `witnesses={name:[x,y],…}`。要做公差判定请改用 `execute()` 内的 `inspect_window(shape, z, inside, checks)` |
| `overlay_section_loops(image_path, features, controls, output_path, check_px=3, polar_origin_xy=None, require_reference_px=False)` | 把具名截面回路叠加到一张扫描图上输出 PNG：`features=[{name, segments, reference_px?}]`（`segments` 取自 `section_loops`，可选手挑边界像素）；`controls` 为三个共享 `{xy, pixel}` 控制点——前两个建立映射、第三个校验手性/比例；`polar_origin_xy`（世界 XY mm）用于对局部窗口（<180°）做径向与角向比对；`require_reference_px=True` 用于定量场景，缺样本时在图像 IO 之前就返回 unverified。返回的是采样距离，**不是**公差判定 |

> 注册细节：`check_model` / `inspect_interference` / `dfm_check` / `section_loops` 为只读注解，
> `overlay_section_loops` / `export_drawing` 为幂等写盘注解。门控是**增量注册**——若同名工具已存在则跳过，
> 因此 `--specialist-tools` 与 `--tools` 白名单同时作用时不会重复注册。

## MCP 资源

只读资源，AI 助手可按需读取（共 18 个）。资源**不受工具面门控影响**——即使工具被 `--tools` 裁剪，
这些 URI 始终可读，是不占 schema 开销的引导通道：

| URI | 内容 |
|-----|------|
| `build123d://quickref` | build123d API 快速参考（含注入 helper 的可运行示例） |
| `build123d://selectors` | 选择器手册：按任务索引的模式（取顶面、找圆边、按面积/长度/半径过滤、BuildPart 里的 `Select.LAST`、圆角检测、运算符简写） |
| `build123d://drafting` | 2D 工程绘图手册（⚠️ DEPRECATED #465，移向 draftwright；仍可在 `execute()` 内 import） |
| `build123d://drafting-api` | build123d-drafting-helpers 的 API 参考，从**已安装库**实时生成，签名与 `execute()` 实际导入的一致（⚠️ DEPRECATED #465） |
| `build123d://presentation` | 展示性示意图手册：分组配色、特征高亮、带色块的图例、参考轴、标题、`Draft` 缩放；非工程图，不受 #465 影响 |
| `build123d://session` | 实时会话状态 JSON（当前形状诊断、命名对象、快照、用户变量） |
| `build123d://bd_warehouse` | 标准件库目录（Bearings 轴承、Fasteners 紧固件、Gears 齿轮、Pipes 管路、Threads 螺纹等，中英对照标题），含尺寸串格式与孔操作；用于标准件前先查 `search_library` |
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

只有一个 Prompt（同样不受工具面门控影响）：

| 名称 | 参数 | 说明 |
|------|------|------|
| `start-cad-session` | `description`（必填） | 用任务描述 + 工作流提醒为新 CAD 会话预热 |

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

## 运行形态与会话架构

- **stdio（默认）**：一个进程一个 CAD 会话，适合单 agent 本地使用。
- **HTTP（`--transport http`）**：`stateless_http=True`，每个请求可携带 `Mcp-Cad-Session` 句柄头。**只有
  `--max-sessions > 1` 时**才装配 `SessionRegistry`，按句柄路由到各自的会话与 worker；上限用尽会因无可用
  内存而失败，需按并发数调高。**默认 `--max-sessions 1` 时是单个共享会话**——不带该头的请求也落到这同一个
  会话，因此多客户端会共用同一份 build123d 命名空间，仅适合单人部署（启动时会各打一条提示/警告）。
  **服务器不认证句柄**：多进程部署需自备鉴权网关 + 会话感知的负载均衡。`destroy_session` /
  `list_sessions` 正是为这一形态（#428）而存在：前者丢弃**本客户端**的会话与 worker，后者给出运维视图
  （持有数、上限、各自空闲时长；句柄是密文，永不返回）。
- **worker 子进程隔离**：默认每个会话跑在独立子进程里，超时靠杀进程兜底，崩溃不带走服务器；`--in-process` 可改回同进程执行（超时用 SIGALRM），`--memory-limit-mb` / `--cpu-limit-s` 为 POSIX only 的额外资源上限。
- 会话空闲超过 `--session-idle-timeout`（默认 3600 秒）会被回收。

### 工具注解（客户端授权依据）

每个工具都带 MCP `ToolAnnotations`，客户端可据此自动放行只读调用、对破坏性调用要求确认。
下表按**导入即注册的 51 个**统计（其中 `search_library`/`load_part` 只在配了 `--library` 时出现）：

| 注解 | 数量 | 覆盖 |
|------|------|------|
| `_READ_ONLY`（`read_only_hint`） | 37 | 全部测量/分析/识别/诊断类，加 `workflow_hints`、`list_helpers`、`version`、`health_check`、`list_sessions`、`search_library` 等 |
| `_MUTATING`（非只读、非破坏） | 7 | `execute`、`execute_file`、`edit_feature`、`import_cad_file`、`load_part`、`install_skill`、`save_drawing_annotations` |
| `_IDEMPOTENT`（幂等写盘/存档） | 5 | `export`、`bank_candidate`、`save_snapshot`、`restore_snapshot`、`resolve` |
| `_DESTRUCTIVE`（破坏性） | 2 | `reset`、`destroy_session` |

`_DESTRUCTIVE` 同时标为幂等（重复清空是安全的）；`_MUTATING` 显式标 `destructive_hint=False`，
因此 `execute()` 不会被要求“危险操作”确认。门控时增量注册的工具沿用同一批注解常量。

## CLI 参数与环境变量

`build123d-mcp` 本身启动服务器；唯一的子命令是 `build123d-mcp install-skill`（见第 1 节）。
除 `--version` 外，每个 flag 都有同名环境变量（下表 ENV 列），flag 优先。

| flag | ENV | 默认 | 说明 |
|------|-----|------|------|
| `--version` | | | 打印版本后退出 |
| `--library PATH` | `BUILD123D_PART_LIBRARY` | 无 | 挂入自有零件库；未设置时 `search_library`/`load_part` 不注册 |
| `--transport` | `BUILD123D_TRANSPORT` | `stdio` | `stdio` 或 `http` |
| `--host` | `BUILD123D_HOST` | `127.0.0.1` | HTTP 绑定地址 |
| `--port` | `BUILD123D_PORT` | `8000` | HTTP 端口 |
| `--allow-all` / `--disable-dns-rebinding-protection` | `BUILD123D_ALLOW_ALL` | 关 | 关掉 DNS-rebinding 防护、放行所有 Host/Origin；与下面两个允许列表**互斥**（要么清空它们，要么用 `--no-allow-all`） |
| `--allowed-hosts` | `BUILD123D_ALLOWED_HOSTS` | 含本机回环 | 逗号分隔的合法 Host 头 |
| `--allowed-origins` | `BUILD123D_ALLOWED_ORIGINS` | 无 | 逗号分隔的合法 Origin（仅对浏览器客户端有意义，需带 `://`） |
| `--max-sessions` | `BUILD123D_MAX_SESSIONS` | `1` | 按 `Mcp-Cad-Session` 头隔离的会话上限；**>1 才会装配 SessionRegistry**，为 1 时所有客户端共用一个会话 |
| `--session-idle-timeout` | `BUILD123D_SESSION_IDLE_TIMEOUT` | `3600` | 会话空闲回收秒数；`0` 表示永不回收（仅在装配了 SessionRegistry 时有意义） |
| `--in-process` | `BUILD123D_IN_PROCESS` | 关 | 同进程执行，不起 worker（worker 起不来时的兜底）；此时下面两个资源上限被忽略并告警 |
| `--exec-timeout SECONDS` | `BUILD123D_EXEC_TIMEOUT` | `120` | 单次 `execute()` 超时 |
| `--no-sandbox` | `BUILD123D_NO_SANDBOX` | 关 | 完全禁用沙箱，**隐含 `--allow-all-imports`** |
| `--allow-all-imports` | `BUILD123D_ALLOW_ALL_IMPORTS` | 关 | 放行任意 import（仍保留 AST 的其他检查） |
| `--allow-imports a,b` | `BUILD123D_ALLOW_IMPORTS` | 无 | 在导入白名单上追加模块 |
| `--disable-tool-groups drawing` | `BUILD123D_DISABLE_TOOL_GROUPS` | 无 | 整组摘除工具（目前仅 `drawing` 组，6 个） |
| `--tools a,b,c` | `BUILD123D_TOOLS` | 无 | 只保留白名单内的工具 |
| `--experimental` | `BUILD123D_EXPERIMENTAL` | 关 | 注册 `verify_spec` / `suggest_spec` |
| `--specialist-tools` | `BUILD123D_SPECIALIST_TOOLS` | 关 | 注册第 10 节的 6 个专家级工具 |
| `--viewer-socket PATH` | `BUILD123D_VIEWER_SOCKET` | 无 | Live Viewer 的 AF_UNIX 套接字（POSIX only，Windows 上报错退出） |
| `--viewer-max-client-bytes N` | `BUILD123D_VIEWER_MAX_CLIENT_BYTES` | 256 MiB | 查看器客户端上行字节上限 |
| `--memory-limit-mb N` | `BUILD123D_MEMORY_LIMIT_MB` | 无 | worker 内存上限（POSIX only） |
| `--cpu-limit-s N` | `BUILD123D_CPU_LIMIT_S` | 无 | worker CPU 时间上限（POSIX only） |

只在环境变量侧存在、没有对应 flag 的开关：

| ENV | 默认 | 说明 |
|-----|------|------|
| `BUILD123D_ALLOWED_ROOTS` | cwd + 临时目录 + `/tmp` | `os.pathsep` 分隔的额外读写根，用于服务器与项目工作区不同目录的部署 |
| `BUILD123D_MAX_SCRIPT_BYTES` | 2 MiB | `execute_file()` 允许的源文件字节上限 |
| `BUILD123D_MAX_CAD_BYTES` | 200 MB | 导入的 CAD 文件上限 |
| `BUILD123D_MAX_SVG_BYTES` | 20 MB | SVG 输入上限 |
| `BUILD123D_MAX_RASTER_BYTES` | 50 MB | 栅格图输入上限（读图取证用） |
| `BUILD123D_MAX_RASTER_WIDTH` | 10000 px | 栅格图宽度上限 |
| `BUILD123D_MAX_ARCHIVE_ENTRIES` | 10000 | ZIP 类 CAD 文件的成员数上限 |

启动顺序是固定的：`configure(session)` → `register_experimental_tools()` →
`register_specialist_tools()` → `apply_tool_visibility(disabled_groups, has_library, enabled_tools)` →
`start_viewer()` → HTTP 下 `configure_transport_security()` / `configure_registry()` 再 `uvicorn.run(http_app())`，
stdio 下 `mcp.run()`。因此工具面先加法后裁剪，`--tools` 白名单能盖过 `--specialist-tools` 带来的增量。

## 安全沙箱

`execute()` / `execute_file()` 的代码受三层防护（`security.py`）。这是**纵深防御而非完整沙箱**：
AST 检查挡住了最常见的子类遍历逃逸路径，但 ctypes、C 扩展与 build123d 内部并未进一步限制——
目标是抬高现实提示注入的成本。

| 层 | 检查内容 | 被阻止的示例 |
|----|---------|-------------|
| AST 检查 | 白名单外的导入、危险裸名调用、dunder 属性访问 | `import os`、`open(...)`、`obj.__subclasses__`、`obj.__globals__` |
| 受限 builtins | 从命名空间移除危险内建，并把 `__import__` 换成白名单过滤器 | `eval`、`exec`、`compile`、`open`、`breakpoint`、`input`、`getattr`、`vars` |
| 执行超时 | 默认 120 秒（`--exec-timeout`）；worker 模式杀子进程，`--in-process` 模式用 SIGALRM | 死循环、无限递归 |

细节：

- **允许的导入**：`build123d`、`bd_warehouse`、`build123d_drafting`、`draftwright`；数值/工具类 `math`、`numpy`、`decimal`、`fractions`、`statistics`、`numbers`、`random`、`collections`、`itertools`、`functools`、`copy`、`operator`、`struct`、`typing`、`abc`、`dataclasses`、`enum`、`re`、`string`、`textwrap`、`pprint`、`json`、`base64`、`hashlib`、`io`、`warnings`、`contextlib`、`inspect`。若某包的**完整 import 闭包**都落在白名单内（纯 Python 包），其子模块也放行
- **OCCT 绑定**：`OCP`（build123d ≤ 0.14）与 `nanocct`（0.15+）只允许纯几何子模块（`gp`、`TopAbs`/`TopExp`/`TopoDS`/`TopTools`、`BRep`、`BRepCheck`、`BRepBuilderAPI`、`BRepFilletAPI`、`BRepAlgoAPI` 等）；`STEPControl`、`IGESControl`、`OSD`、`Storage`、`PCDM`、`TDocStd`、`Interface`、`IFSelect`、`XCAFDoc`、`Resource` 这些暴露文件 I/O 的全部拦截
- **dunder 白名单**：`__name__`、`__doc__`、`__class__` 允许读取（`__class__` 是安全的，因为 `__subclasses__` 与 `__init__.__globals__` 仍被拦截）；其余 dunder 一律报错并列出允许项
- `getattr` / `vars` 被拦是因为它们能用字符串参数绕过 dunder 检查；`dir()` 与 `hasattr` 放行（前者只枚举当前作用域的名字，后者只返回 bool，无法取出对象链，#265）
- `inspect` 的 `getmembers()` 会以字符串键返回 dunder，等于绕过 AST 的 dunder 拦截——这是为“无需文档也能发现 API”而**明确接受的已知限制**
- **文件路径策略**（`tools/_paths.py`，读写同规则）：允许根 = 服务器 `cwd`、`tempfile.gettempdir()`、存在时的 `/tmp`、以及 `BUILD123D_ALLOWED_ROOTS` 追加项；校验在 `os.path.realpath()` 之后进行，因此符号链接逃逸与 `..` 遍历在同一步被拒。写工具（`export`、`render_view`、`script`、`render_drawing`、`save_drawing_annotations`）与读工具（`import_cad_file`、`render_drawing`、`inspect_drawing`、`lint_drawing`）分别走 `safe_output_path` / `safe_input_path`
- 模型提供的输入文件在**解析之前**就按体积上限拒绝（见上表 `BUILD123D_MAX_*`），避免把 worker 跑到超时而连带丢会话状态
- 放宽开关：`--allow-imports scipy,pandas` 追加白名单；`--allow-all-imports` 放行任意导入；`--no-sandbox` 完全禁用

## 完整工具参考

以上是能力概览。完整的工具 API 文档（含所有参数和返回值）见
[llms.md](llms.md)。
