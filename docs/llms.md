# build123d-mcp — LLM 参考

图纸异形孔用 `drawing_pocket`（单环解析线弧）、`drawing_holes`（逐孔）；实测用 `inspect_window`、`inspect_hole_table`、`inspect_regions`、`inspect_sector`。[可运行配方、STEP 复测与扫描叠图](drawing-features.md)。未确认的边界和终止面不能按均布或包围盒补齐。

高难度实体使用已注入的 `advanced_solid("helical_gear", teeth=20)` 等配方。蜂窝、点阵、Gyroid 是离线 STL，不是会话实体。见[参数、支持范围和作业预算](advanced-shapes.md)。

`execute()` 已注入 `keyway_tool`、`ring_groove_tool`、`stepped_hole_tool`、`pocket_tool`、`gusset_rib`、`helical_shaft` 和 `transition_tube`。见[参数、适用范围与可运行配方](feature-generators.md)；无需 import。

开发者参考：[特殊形状的参数契约、六件样件与 STEP 回归基准](reference-parts.md)。这些脚本在仓库环境运行，不是 `execute()` 注入函数。

build123d-mcp 是一个封装 [build123d](https://github.com/gumyr/build123d) Python CAD 库的 MCP 服务器。它为你提供一组工具，以增量方式构建 3D 几何、渲染视图、测量尺寸、导出文件、对状态做快照、检查会话状态并验证依赖。

## 沙箱 —— 你的 `execute()` 代码能做什么、不能做什么

本服务器对每次 `execute()` 调用强制实施 Python 级沙箱。在你的代码运行之前会经过三层：

1. **导入白名单** —— 只有 `build123d`、`bd_warehouse`、`math`、`numpy`、`inspect`、安全的 stdlib 子集（collections、itertools、functools、copy、typing、dataclasses、enum、re、json、base64、hashlib、……）以及经过筛选的几何 OCP 子模块可被导入。文件系统（`os`、`pathlib`、`shutil`）、网络（`socket`、`urllib`、`requests`）和 shell 访问（`subprocess`）均被阻断。任何被阻断导入的错误消息中都会列出完整白名单。
2. **受限内置函数** —— 移除 `open`、`eval`、`exec`、`compile`、`breakpoint`、`input` 以及内省辅助函数 `getattr`/`vars`（它们接收字符串参数会绕过 dunder 属性拦截）。`hasattr` 和 `dir()` 是**允许**的：`hasattr` 只返回布尔值，无法提取 `__class__`/`__subclasses__`，而 `dir()` 只列出已在作用域中的名称。（在可信环境中以 `--no-sandbox` 运行可解除上述所有限制。）
3. **执行超时** —— 挂钟时限（默认 120 秒）。

如果某脚本确实需要额外包（例如用 `scipy.optimize` 为参数化零件定尺寸），服务器运维者可通过 `--allow-imports scipy,pandas` 扩展白名单 —— LLM 无法控制这一点，但被阻断导入的错误消息会指出所尝试的模块名，便于用户决定是否添加。

对你的代码的实际影响：

- 绝不 `import os`、`import pathlib`、`import subprocess`、`import socket`、`import urllib`、`import requests` —— 全部被阻断。
- 绝不调用 `eval()`、`exec()`、`open()` —— 在内置函数层面被阻断。
- 绝不写 `obj.__class__.__bases__[0]` 或类似的 dunder 属性访问 —— 会被 AST 阻断。
- 使用 `inspect.signature(ClassName)` 和 `inspect.getdoc()` 做 API 发现；两者都被允许。
- 文件 I/O 通过 MCP 工具（`export`、`import_cad_file`、`render_view(save_to=)`）进行 —— 绝不直接进行。

如果你看到 "Import of 'X' is not allowed" 或 "Call to 'Y' is not allowed"，说明用户代码触发了一层沙箱；不要试图绕过它，改用 MCP 工具或改变思路。

---

## 核心概念：持久会话

所有工具调用共享同一个 Python 命名空间。你用 `execute` 创建的变量和形状会在后续调用中持续存在。利用这一点逐步构建几何，并在每一步之后检查你的工作。

**分析能力可在代码中组合。** `measure`、`clearance`、`cross_sections`、`find_holes`、`find_bosses`、`find_countersinks`、`find_hole_patterns`、`find_teeth` 和 `align_check` 都可以在 `execute` *内部*调用，并返回真正的 Python 对象（dict / 识别器记录），因此你可以对结果做计算 —— `measure(part)["volume"]`、`[h for h in find_holes(part) if h.location[0] < 5]`、`clearance(a, b)["clearance"]` —— 而不必从一个 JSON 工具结果里读出数字、再重新敲进下一次调用。它们接受一个形状（默认：`current_shape`）；同名的独立 MCP 工具仍保留，用于一次性查询。面/边选择辅助函数 `find_faces(part, geom="cylinder", diameter=8)` 和 `find_edges(part, geom="circle", radius=4.25)` 按几何类型和尺寸过滤。

`import_cad_file`、`show`、`annotate`、`register_centerline`、`load_part`、`edit_feature` 和 `execute_file` 的结果提升会在这个同一命名空间中绑定已注册对象。安全的 Python 标识符会在响应中取得 `execute_name`。关键字、内置名、会话辅助名、无关用户变量，以及用户导入所保留的名称（包括别名和星号导入）不会被覆盖；响应会报告冲突，并展示可在无导入情况下使用的 `get_object("name")`。非规范的 Unicode 标识符写法也使用该访问器，因为 Python 会规范化标识符引用。它返回精确的已注册对象，并在名称未知时列出可用名称。替换会重新绑定该变量。仅把编辑后的形状赋给变量并不会注册它：当变量与注册表不一致时 execute 会发出警告。使用 `show(edited, "part")` 替换注册表条目。一次注册可以采用变量已持有的同一对象；它绝不会替换无关的用户值。

### 多对象会话

在 `execute` 内使用 `show(shape, name)` 注册命名对象。调用 `show()` 也会设置 `current_shape`，因此后续 `measure()`/`export()`/`render_view()` 调用立即可用，无需显式赋 `result`。所有接受 `object_name` 的工具都会操作命名对象，而不是隐式的 `current_shape`。这对装配体至关重要 —— 你需要检查、测量或导出单个零件。

```python
frame = Box(60, 40, 8)
show(frame, "frame")

axle = Cylinder(5, 50)
show(axle, "axle")
```

---

## 工具

### `version`
返回服务器、关键依赖以及在 `execute()` 内可导入的配套包的已安装版本（`bd_warehouse` 提供螺纹/紧固件/齿轮/轴承，`augura` 提供可打印性分析）。

**无输入。**

**返回：** 每个包一行 `name: version`

---

### `execute`
在持久会话中运行 build123d Python 代码。

**输入：** `code`（字符串）—— 合法的 Python 源码

**返回：** 捕获的 stdout/stderr，或若静默则为 `"OK"`，或出现异常时的错误消息。

服务器会自动检测当前形状。优先把最终形状赋给 `result`，或对命名对象使用 `show(shape, name)`：

```python
result = Box(10, 20, 30)
```
```python
with BuildPart() as bp:
    Box(10, 20, 30)
    Cylinder(radius=3, height=30, mode=Mode.SUBTRACT)
result = bp.part
```

**出错时：** 之前的 `current_shape` 会被保留；命名空间不会被清空。失败的代码无法悄悄推进会话状态。

---

### `session_state`
返回整个会话的结构化 JSON 快照。

**无输入。**

**返回：** JSON，包含：
- `current_shape` —— 几何指标（体积、面数、边数、顶点数、包围盒）或 `null`
- `objects` —— 所有通过 `show()` 注册的形状的 name → 指标字典
- `snapshots` —— 已保存快照名称列表
- `variables` —— 非形状 Python 命名空间变量的摘要（标量和集合的类型 + 值/长度）

用于在会话开始时、恢复之后，或在多步构建后确认当前激活的几何与变量。取代了已移除的 `list_objects` 工具。

---

### `health_check`
端到端验证渲染和导出依赖是否正常工作。

**无输入。**

**返回：** JSON，含每项能力的 `ok`/`error` 状态：
- `render_png` —— VTK 光栅渲染
- `render_svg` —— build123d HLR 线投影
- `export_step` —— STEP 文件导出
- `export_stl` —— STL 网格导出
- `ok` —— 仅当所有能力都通过时才为 `true`

如果怀疑缺少依赖（无头显示、缺少 VTK wheel 等），在会话开始时运行。

---

### `render_view`
渲染一个或多个形状，并返回渲染图像的路径。

**输入：**
- `direction`（字符串，默认 `"iso"`）—— `top`、`front`、`side`、`iso`
- `objects`（字符串，默认 `""`）—— 以逗号分隔的来自 `show()` 的名称，用于渲染；空 = 所有已注册对象，若无注册对象则为 `current_shape`。可选择在名称后加 `:color` 覆盖自动分配的颜色，例如 `"frame:blue,axle:red"`
- `quality`（字符串，默认 `"standard"`）—— `standard` 或 `high`；high 使用更精细的网格化以消除曲面上的瑕疵
- `clip_plane`（字符串，默认 `""`）—— `x`、`y` 或 `z`；在各自的包围盒中点处裁剪网格以显露内部几何（内孔、壁厚）
- `clip_at`（浮点，可选）—— 裁剪平面的绝对世界坐标，替代中点
- `azimuth` / `elevation`（浮点，默认 `0.0`）—— 在方向预设之后应用相机旋转（度）
- `format`（字符串，默认 `"png"`）—— `png`、`svg`、`dxf` 或 `both`（= png + svg）。DXF 返回投影后的多段线，作为可解析的 2D CAD 几何。**自动检测 2D 输入**：当命名对象是没有实体的 Sketch 或 Compound（通过 `build123d.drafting` 构建的带尺寸图纸）时，`format="png"` 会通过 ezdxf+matplotlib 将其光栅化，使 LLM 能像审查 3D 零件一样审查该图纸。`label_objects` 对 2D 同样有效 —— 在每个命名对象的质心处添加 MTEXT 标签。
- `save_to`（字符串，默认 `""`）—— 可选路径，同时把文件写入磁盘
- `label_objects`（布尔，默认 `False`）—— 在 PNG 中于每个来自 `show()` 的命名对象质心处标注。适用于装配体，LLM 需要按名称确认哪个形状是哪个。
- `highlights`（dict 列表，默认 `None`）—— 在 PNG 中标注特定的面、边或顶点。每项为 `{"object": "name", "type": "face"|"edge"|"vertex", "index": int, "label": "text"}`，其中 `index` 与 `shape.faces()` / `.edges()` / `.vertices()` 中的位置对应。被引用的对象必须已通过 `show()` 注册并包含在渲染集合中；未注册对象会报错并说明需要注册什么。用于在实施操作前确认"边 5 就是我想倒角的那条"。标签仅限 PNG —— SVG 输出会发出一条 `label_warnings` 通知。

**返回：** `[SEND: /tmp/build123d_xxx.png]` 文本标记；文件会直接送达客户端。

每个命名对象以不同的颜色渲染。每次重大改动后调用它，以可视方式验证几何。

**3D 着色优先级** —— 与网格导出器同一套顺序，因此"预览色 = 导出色"：`objects="name:color"` 显式颜色 > `set_material()` 的材质色 > 自动调色板。用不同材质标注过的 `Compound` 会逐 body 拆开，每块按自己的颜色预览（标签随之变成 `name#0`、`name#1`……）。没有材质的形状与引入材质之前渲染结果完全相同。`colors=` 参数只作用于 2D 工程图的图层配色，3D PNG/SVG 不消费它。

---

### `measure`
在单次调用中返回形状的完整几何摘要。

**输入：**
- `object_name`（字符串，默认 `""`）—— 来自 `show()` 的命名对象；空 = `current_shape`
- `density`（浮点，默认 `0`）—— 材料密度，单位 g/cm³；会添加 `density_g_cm3` + `mass_g`，并把 `inertia` 缩放为真实质量惯量（g·mm²）
- `material`（字符串，默认 `""`）—— 密度预设：`steel`、`stainless`、`aluminum`/`6061`、`brass`、`copper`、`titanium`、`abs`、`pla`、`petg`、`nylon`；与 `density` 互斥

**返回：** JSON，含：
- `volume`（mm³）、`area`（mm²）；给定密度时另有 `density_g_cm3` 和 `mass_g`
- `topology` —— `faces`、`edges`、`vertices`；确认布尔运算成功的最快方式（失败的切除不会改变这些计数）
- `bounding_box` —— 各轴 min/max、尺寸和 `center`
- `center_of_mass` —— 体积质心
- `inertia` —— 6 分量张量：`Ixx/Iyy/Izz/Ixy/Ixz/Iyz`；`inertia_units` 声明是 `g·mm²`（给了密度）还是 `mm⁵`（体积惯量）
- `face_inventory` —— 归类为 `Plane/Cylinder/Cone/Sphere/Torus/BSpline` 的面，附面积和类型专有参数（例如圆柱直径和轴）。完全相同的面会合并为一条带 `count` 的记录（4 个相同的钻孔 → 一条 Cylinder 记录，`count: 4`），非解析的薄片（sliver）面（螺纹过渡）会归并为一个 `slivers_folded` 汇总条目

验证几何时优先用 `measure()` 而非 `render_view()` —— 数字不会含糊。

---

### `validate`
在导出前运行快速的合法性筛查。它检查与 CAD 评分器和下游工具所拒收相同的失败类别 —— 一个良构（BRepCheck）、水密、流形、非零体积的实体 —— 但为循环内反复使用做了调优。

**输入：** `object_name`（字符串，默认 `""`）—— 来自 `show()` 的命名对象；空 = `current_shape`

**返回：** 一行 `PASS`/`FAIL` 加 JSON：`passes_gate`、`n_solids`、`volume`、`watertight_manifold`、`open_edges`、`nonmanifold_edges`、`mesh_nonmanifold_edges`、`brep_valid`、`reasons`（致命失败原因）以及 `warnings`（非致命提示 —— 例如多个不相连的实体，它们能通过门禁，但会拉低单零件任务的拓扑得分）。水密/流形性由边→面映射判断（而非 build123d 的 `is_manifold`，它对导入实体会误报为否），再加上一个有界的网格化网格检查，以捕捉自接触/重合面 —— 这些是有效 B-rep，但 CAD 评分器仍会拒收。

`FAIL` 意味着 STEP/STL 导出会被严格的 CAD 与网格消费者直接拒收 —— 典型情况是把遗留的 2D 草图或开放壳体当作当前形状、未融合的 compound，或退化的布尔结果。在你打算提交或交付任何零件之前，紧挨着 `export()` 之前运行它。对于反复失败的导入或受损实体，请阅读 `build123d://skill/repair` 资源 —— 一个按缺陷类别索引的修复阶梯（ShapeFix → 布尔重算 → 去特征 → 薄片面手术），每一步都有导出门禁验证。

`validate()` 运行与导出完全相同的网格检查 —— 小零件在进程内，大零件在进程外（隔离，因此不会拖住会话）。即使在进程外也大到无法缝合的形状会被标记 `mesh_check: "skipped"` 并给出"mesh not verified"警告 —— 它**不会**被悄悄放过，因此请把该警告当作做测试导出的提示。`export()` 会重新检查已写入并重新导入的 STEP，是最终权威；对于重合面、近切接合或巨大的导入 B-rep，请预期偶发的 `validate()` PASS → `export()` 警告，因此在最终定稿前先导出到一次性路径做测试。

---

### `design_audit`
把会话程序作为**设计而非仅一个形状**来审计：呈现其命名数值参数（Θ）并测试每个参数对编辑的鲁棒性。`validate` 证明你构建了一个有效的*形状*（被执行的几何 `g`），而本工具探查你是否构建了一个可编辑的*设计*（产生它的参数化 `z`）—— 即 Arko-T §6 的区分。

**输入：**
- `epsilon`（浮点，默认 `0.1`）—— 每个参数的相对微调量，`0 < epsilon < 1`（0.1 = ±10%）
- `max_params`（整数，默认 `8`）—— 被审计参数数量的上限

**工作原理：** 解析组装后的程序（见 `script`）中的顶层数值赋值（`plate_thickness = 5.0`），然后对每个参数以该值 ±epsilon 微调后重建整个程序，并对每个结果运行 `validate` 门禁。重建+门禁循环**在进程外运行，由操作预算硬性限制**（重建或门禁的网格化可能触发 SIGALRM 无法中断的原生 OCC 调用），并增量持久化结果，因此即便被杀死仍能抢救出部分报告；实时会话从不会被改动。在阻止子进程的主机上会降级为进程内运行。

**返回：** JSON，含 `parameters`（名称/值/类型）、`baseline`（未扰动重建的门禁裁决）、`inline_literal_count`、`audit`（每个参数：`perturbations`，含失败时的 `delta_pct`、`new_value`、`cause`、`volume_delta_pct`；外加每参数一个 **`verdict`** 和单行 **`reason`**）、`summary`（各裁决计数 + 截断情况）以及一个 `note`。每个参数都会分类 —— **并非**每个失败的重建都是"脆弱"：

- **`brittle`** —— 确定脆弱：小的改动导致有效性门禁失败或实体无法成形。*优先验证。*
- **`coupling`** —— 仅当该参数改变时，某个依赖特征（fillet/chamfer/shell/offset）失败了。**含糊** —— 要么是参数耦合（固定特征不再适配），要么若该参数驱动该特征则是该特征尺寸确实脆弱；用协同编辑来消歧。
- **`not_a_design_parameter`** —— 扰动它会破坏几何选择（"found 0"）：很可能是实测得到的选择器/锚点常量 —— **但**也可能是真实退化。
- **`inconclusive`** —— 无法判定：某次扰动重建超时（提高 `--exec-timeout`）、有效性门禁报错，或该参数在顶层被重新赋值。
- **`robust`** —— 在 ±ε 下存活。

`summary` 报告各裁决计数，外加 **`needs_review` = brittle + coupling + not_a_design_parameter** —— 因为 coupling / not_a_design_parameter 是含糊的，**请读 `needs_review`，而非只看 `brittle`**；`brittle == 0` 并不意味着"一切正常"。每个参数都带一行 `reason`。

如果未发现命名参数，说明程序使用了内联魔数，note 会建议把它们提升到一个参数块中。受挂钟预算和 `max_params` 限制 —— 宁可返回部分报告，也不冒 worker 超时的风险。

---

### `suggest_spec`
> **实验性 —— 默认关闭。** 除非服务器以 `--experimental` / `BUILD123D_EXPERIMENTAL=1` 启动，否则不注册；默认部署不暴露此工具（#362）。

从当前（或命名）形状起草一份初始 `verify_spec` 规格，让你编辑检测到的值，而不必从零手写。

**输入：** `object_name`（字符串，默认 `""`）—— 来自 `show()` 的命名对象；空 = 当前形状。

**返回：** JSON `{spec, note}`。`spec` 描述**已构建**的内容 —— `envelope_mm`/`volume_mm3`（±2% 带宽）、`solid {count, valid}`、`features`（识别到的 `hole`/`hole_pattern`/`boss`，已去重，避免阵列的孔被重复计数）以及 `parameters`（±10% 带宽）—— 并且可直接供 `verify_spec` 使用（起草的规格在未改动的零件上自洽）。**请先对照你的目标图纸审查并编辑**每个值。未被捕获的内容：绝对位置，以及识别器未覆盖的特征（倒圆、倒角、凹槽、加强筋）—— 请手动添加。

---

### `verify_spec`
> **实验性 —— 默认关闭。** 除非服务器以 `--experimental` / `BUILD123D_EXPERIMENTAL=1` 启动，否则不注册；默认部署不暴露此工具（#362）。

对照一份**声明的设计意图规格**检查已构建的实体 —— 即"我构建的是被要求的东西吗？"这道门禁。`validate` 证明实体*有效*，`design_audit` 探查其*参数*，而 `verify_spec` 证明请求 vs 实际构建：它对照实际几何检查每项请求的特征/约束，并返回**证据分级的一致性报告**（实现 Arko-T 的特征实现化理念，建议 #3）。

**输入：**
- `spec`（字符串）—— 作为内联 JSON 的设计意图规格，**或**
- `spec_path`（字符串）—— `.json` 规格文件的路径（经由输出路径策略）
- `object_name`（字符串，默认 `""`）—— 来自 `show()` 的命名对象；空 = 当前形状

**规格键：** `envelope_mm {x/y/z: [lo,hi]}`（包围盒尺寸在范围内）、`solid {count, valid}`、`volume_mm3 {min,max}`、`parameters: [{name, min, max}]`（顶层数值赋值在范围内），以及 `features: [...]`：
- `{kind:"hole", count, diameter_mm, depth_mm, through:bool, counterbore:{diameter_mm, depth_mm}|true|false, spotface:{...}}` —— 属性的任意子集；全部与坐标系无关（不匹配绝对位置）。`counterbore`/`spotface`：`true` 要求存在一个，`false` 要求不存在，对象则匹配其尺寸。注意 `counterbore`/`spotface` 上的 `depth_mm` 是与**识别器实测**的深度匹配，这可能与图纸标注不同 —— 不确定时按 `diameter_mm` 匹配。
- `{kind:"hole_pattern", pattern:"bolt_circle"|"linear_array", holes, bcd_mm (bolt_circle) | pitch_mm (linear_array), diameter_mm}`
- `{kind:"boss", diameter_mm, height_mm}`
- `{kind:"countersink", count, major_diameter_mm, drill_diameter_mm, included_angle_deg, depth_mm}` —— 任意子集；锥形螺钉头沉孔（见 `find_countersinks`）。浅的引入/去毛刺倒角也会登记为小的沉孔。
- `{kind:"material_at_point", point:[x,y,z], expect:"solid"|"void"}` —— 询问*这个点是否在实体内部？*（`measured` 分级）。它绕开面识别，因此能验证识别器看不到的特征 —— 例如**增材 vs 减材的歧义**（凸台 vs 切入曲边的凹槽）：选一个在一种解读下为实、在另一种解读下为空的点。**与坐标系相关**（不同于其他所有检查）：该点是零件自身坐标系中的绝对坐标，因此它验证的是同一会话内的构建，但不能跨重定位后的零件通用。在包围盒之外的点上断言 `void` 是空洞的（报告会警告）。与体积/包络一样，它假定实体有效 —— 请与 `solid` 检查配对。
- `{kind:"wall_thickness_at", point:[x,y,z], direction:[dx,dy,dz], expect_mm:[lo,hi]}` —— 沿穿过该点的一条线测量局部壁厚（augura 的 BREP 精确射线查询，`measured` 分级）并做范围检查。填补**薄壁盲区**：加强筋/凹槽/壳体的壁可能与图纸标注相去甚远，而所有孔/包络检查都通过。与方向无关（测量穿过该点的实体弦长）。**与坐标系相关**，同 `material_at_point`。某点不在任何壁中 → UNVERIFIED（把它放在壁内/壁上并横穿之）。

`min_wall_mm` 现为一项真实检查：**全局最小壁厚 ≥ 值**（`measured` 分级，augura 的采样探针；在曲面/大面上为近似）。`targets: [{name, verifiable:false}]` 保持 UNVERIFIED（超出范围）。超出 hole/hole_pattern/boss/countersink 的特征种类（pocket、fillet、chamfer、rib、……）需要新的识别器，目前读作 UNVERIFIED。

**返回：** JSON `{conformance: [{requirement, status: PASS|FAIL|UNVERIFIED, tier, actual/found/hint}], summary: {pass, fail, unverified, checked, conforms}, note}`。每行带有其**证据分级** —— `measured`（内核查询）、`structural`（有效性门禁）、`recognised`（启发式特征识别）、`unverified`（无检查器 / 已推迟 / 声明不可验证）。`conforms` = **无 FAIL 且 ≥1 项需求被实际检查**（`summary.checked`）—— 一份什么都没验证的规格（所有键都未被识别/已推迟/不可验证）会报告 `conforms:false` 并带警告，绝不会空洞地为真；UNVERIFIED 的需求永不记为已满足。尺寸在 `max(0.1 mm, 1%)` 内匹配；计数精确；未识别的特征 `kind` 为 UNVERIFIED，绝不为假 FAIL。格式错误的规格会返回干净的报错并指出问题字段。它不是认证。规格是一份**可复用的契约** —— 任何编辑后都重新运行它作为回归/验收门禁，以捕捉连带破坏。参见 `docs/design-notes/design-conformance-proposal.md`。

---

### `clearance`
两个命名形状之间的空间关系 —— 距离、包含关系和重叠，一次调用完成。

**输入：** `object_a`、`object_b`（字符串）—— 来自 `show()` 的名称

**返回：** JSON，含：
- `clearance`（mm）—— 解释取决于 `status`（见下）
- `status` —— `apart` | `touching` | `containing` | `interpenetrating`
- `containment` —— `a_in_b` | `b_in_a` | `neither`
- `intersection_volume`（mm³）—— 两形状之间的重叠
- `a_volume_outside_b`、`b_volume_outside_a`（mm³）—— 每个形状有多少逃出另一个

状态语义：
- **apart**：表面不相触；`clearance` = 间隙距离
- **touching**：表面恰好相接；`clearance` = 0，`intersection_volume` = 0
- **containing**：一个形状完全在另一个内部；`clearance` = 最不利方向上的壁厚（从内形状表面到外壳的最小间隙）。用它验证凹槽/孔/内孔在板内且壁厚充足。
- **interpenetrating**：两形状重叠且互不包含 —— 即穿壁情形。`intersection_volume` 显示重叠多少；`a_volume_outside_b` 显示 A 有多少凸出 B 之外。

示例：
- 验证某孔有 1 mm 壁厚：`clearance(hole, plate)` → `status=containing, clearance≥1.0`
- 捕捉穿透板背面的孔：`clearance(hole, plate)` → `status=interpenetrating, a_volume_outside_b>0`
- 检查两个装配零件不碰撞：`clearance(part_a, part_b)` → `status=apart` 且 `clearance > required_gap`

---

### `cross_sections`
沿某轴在等间距平面上计算横截面积。

**输入：**
- `object_name`（字符串，默认 `""`）—— 来自 `show()` 的命名对象；空 = `current_shape`
- `axis`（字符串，默认 `"Z"`）—— `X`、`Y` 或 `Z`
- `num_slices`（整数，默认 `10`）—— 平面数量（最少 2）

**返回：** `{position, area}` 对的 JSON 数组。

用于检测内部空腔、壁厚变化，或对照参考验证形状的横截面轮廓。

---

### `export`
把形状导出到文件。

**输入：**
- `filename`（字符串）—— 目标路径；缺少扩展名时会自动追加
- `format`（字符串，默认 `"step"`）—— `"step"`、`"stl"`、`"3mf"`、`"glb"`、`"obj"`、`"dxf"`、`"svg"`，或逗号分隔的如 `"step,stl"` 或 `"dxf,svg"`。3D 实体 → step/stl/3mf/glb/obj；2D Sketch/带尺寸图纸 → dxf/svg。跨该边界混用维度会报错，并明确指向正确的工具。
- `object_name`（字符串，默认 `""`）—— 来自 `show()` 的命名对象；`"*"` 把所有命名对象作为组合装配导出；空 = `current_shape`
- `material`（字符串，默认 `""`）—— 面向 glb/obj/3mf 外观的工程牌号/家族（`45#钢`、`6061`、`304`、`brass`、`尼龙`）或 `#rrggbb`；代码里用 `set_material(shape, ...)` 打过的形状保留自身外观并优先于该参数

**返回：** 导出文件的路径，外加一行健全性检查，回显所导出形状的体积/包围盒/面数（2D 则为包围盒/边数）—— 确认写入了正确的、非退化的对象

STEP 为下游 CAD 工具保留精确几何。STL 用于基于网格的工作流（3D 打印、切片器、GitHub 预览）。OBJ、glb 与 3MF（`format="obj"` / `"glb"` / `"3mf"`）是零依赖的三角网格交换格式 —— glb/obj 面向 3D 查看器与 Web/GL 管线（three.js、Blender、pyvista），3MF 面向切片器 —— 三者复用与 STL 相同的剖分网格，顶点位置一致。已知材质时它们同时携带外观：glb 写 glTF `pbrMetallicRoughness`，obj 写配套 `.mtl`（Kd/Ns 加 Pr/Pm），3MF 写 `<basematerials>` 颜色组（`displaycolor="#RRGGBBAA"`，仅颜色）；查看器自行推导平面法线，STL 仍只有几何。

STEP 导出会带上会话名称作为标签，使下游 CAD 工具看到带命名实体的结构化装配：
- `export("part.step", object_name="bracket")` —— 实体标记为 `bracket`
- `export("asm.step", object_name="*")` —— 标记为 `assembly` 的 Compound，包含每个命名子项（`bracket`、`pin` 等）

标签设置在副本上 —— 你的会话形状不会被改动。

---

### `interference`
检查两个命名形状是否相交。

**输入：** `object_a`、`object_b`（字符串）—— 来自 `show()` 的名称

**返回：** JSON，含 `interferes`（布尔）、`volume`（重叠的 mm³）以及干涉区域的 `bounds`。

---

### `inspect_features`
检查一个 STEP 路径或已注册对象（默认当前形状）。已注册名称优先于完全相同的路径字符串。不带过滤器时，在 2 KB 以内返回度量值加特征族计数和尺寸范围。`families="holes,bosses"` 返回有界的调用者坐标系特征记录；`feature_ids` 选择解析面描述符，并附一个可执行的 `select_faces` 示例。`max_features` 为 1..100；计数仍精确。

在 `execute()` 内，三个显式的面编辑原语无需导入：

- `translate_faces(shape, faces, vector)` 刚性地移动一组选定的面，在其现有支撑上修剪或延长相邻的平面/圆柱面。把端盖及其相切的顶部倒圆一起选择，可在不丢失倒圆的情况下缩短凸台。对于凹槽壁，把壁及其拐角倒圆一起选择。
- `offset_faces(shape, faces, distance)` 沿外法线偏移解析面；正距离增加材料（使孔收缩）。OCCT 的逐面相交偏移会对照每个请求的/未改动的支撑进行检查；拒绝相切传播。
- `split_face_chord(shape, face, p0, p1)` 用一条从边界到边界的直线内部弦封装 OCCT 面分割，适用于明确诊断出的网格尖点。两个端点及整条弦必须位于该面上，误差在 1e-7 mm 内。体积漂移至多 1e-9 相对量（浮点求积）。

每个都返回一个新的 Solid，且不触动输入。每个都使用现有的有效性门禁并检查自相交；不受支持的非解析邻面、非直线连接边、面塌缩以及壳/拓扑变化都会被拒绝。当锥/球/环面邻面的支撑无法容纳移动后的边界时，这些邻面上边界的刚性平移会被拒绝。不发生任何自动选择、注册、显示或入库。先用 `diff_step` 检查，再显式 `show()`；导出的交付物仍需经过所写入 STEP 的导出门禁。这些是智能体编写的操作，不是自动修复工具。配方见 `build123d://skill/edit` 和 `build123d://skill/repair`。

在 `execute()` 内，`select_faces(part, faces=<单个描述符或列表>)` 按调用者坐标系中的解析几何返回实时的 build123d `ShapeList` 面。描述符 id 是元数据，绝不是 `part.faces()` 的索引。每个描述符必须恰好匹配一个不同的面；零个或多个匹配、空列表、重复解析到同一个面，以及与 `faces=` 组合使用的过滤器都会报出诊断。多特征示例会分别选择每个返回的特征，使共享面的特征仍可用。关键字模式返回所有匹配，例如 `select_faces(part, kind="plane", direction=(0, 0, 1), area=100)`。过滤器：`kind`、`centroid`、`area`、`direction`、`radius`。平面方向是外法线；曲面的轴与符号无关。默认容差：长度 `max(1e-5 mm, 包围盒对角线 * 1e-7)`，面积 `max(1e-5 mm², 面面积 * 1e-7)`，方向距离/角度 `1e-5`（固定）。`tol` 是以 mm 为单位的长度容差；给定后，面积容差为 `2*sqrt(面面积)*tol + tol²`（mm²），即边长为 `sqrt(面面积)` 的正方形扩张 `tol` 的面积变化。它绝不放松方向检查。`radius` 是锥面上的参考半径（取决于曲面参数坐标系），以及环面上的次半径。在描述符模式下歧义总是失败，即便给了 `tol`。

逐字复制返回的 id，例如 `holes:7@<digest>`：后缀把该 id 绑定到 STEP 内容。任何改动后都要重新检查；未绑定/过期的 id 会被拒绝。

### `diff_step`
比较 `old` 和 `new`，各自为一个 STEP 路径或已注册对象名称。已注册名称优先于完全相同的路径字符串。返回适配/孤立/新增特征、完整度量、解析平面运动以及未被认领的变化。`feature_boundary_changes` 标识边界随某特征一同改变的相邻宿主面；它们的质心变化不会被标为平面运动。列表是有界的，附省略计数。解析签名不能证明修剪轮廓相等。`render=True` 会包含 specify-core 的原生 diff 叠加。

用它做修订验证。原先的形状比较路径现在返回一个错误，把调用者引导到这里，包括裸的 `compare(a, b)`。`compare(kind="fit"|"align"|"snapshot")` 仍可用。一个八条目的内容缓存保留已加载零件及其识别结果：在 diff 一份基线之前检查它，会复用同一识别结果。叠加渲染通过 Python API 使用同一比较。

### `edit_feature`
也可以用 `deepen_by`（增量 mm，不传 `diameter`）编辑开口矩形直槽或台阶的 +Z 平底。用 `inspect_features` 查询 `section_recesses,through_steps`。`execute()` 中的 `measure_feature` 可独立测量，有源模型用 `execute_file` 重建；见[阶段三使用说明](feature-generators.md#实测与重建)。

按其内容绑定的 `feature_id` 和 `diameter` 调整一个普通通孔的大小。`object_name` 默认当前形状；`result_name` 可保留一个命名源。`protected_refs` 是一个 JSON 列表，含来自同一零件的内容绑定 id。拒绝过期 id、不匹配的实时面描述符以及复合孔堆叠。只有在预测的材料变化、其他孔和外包络均通过验证后，才注册结果。坐标是调用者的坐标系。

---

### `import_cad_file`
把一个 STEP 或 STL 文件作为命名对象导入会话。

**输入：**
- `path`（字符串）—— 文件的绝对或相对路径（`.step`、`.stp` 或 `.stl`）
- `name`（字符串，默认 `""`）—— 注册所用的名称；默认为文件名主干

**返回：** 体积、拓扑、包围盒、`execute_name` 和 `execute_example`（或绑定警告）。该形状同时成为命名对象和 `current_shape`。作为 `part` 导入后，在 `execute()` 中直接使用 `part`；`get_object("part")` 始终检索到精确的已注册对象。多对象 3MF 导入在安全时也会绑定每个生成的成员名。

用 `inspect_features` 检查导入的零件，用 `diff_step(old="reference.step", new="model")` 验证修订。

---

### `search_library`
按关键词搜索零件库——任何标准件或重复件（轴承、紧固件、轴、密封圈、支架）都应**先查这里**，再考虑 `bd_warehouse` 或手工建模。

**输入：** `query`（字符串，默认 `""`）—— 按空白分词，每个词元对 name + description + tags + category 做**忽略大小写的子串**匹配（所有词元都需命中）；空则返回所有零件。只要库作者打了中文 tag，`轴承`、`深沟球轴承` 这类中文词就能直接命中。

**返回：** 名称、类别、描述、标签以及完整参数规格（类型、默认值、描述）

**路由：** 命中项优先于对应的 `bd_warehouse` 类——它承载项目自己的约定。未命中再读 `build123d://bd_warehouse`；仍未命中才从图元手搓。若用户要的是可独立交付的产物（可导入的 `.py` 脚本、STEP 文件），就写纯 build123d 代码。

*需要以 `--library PATH` 或 `BUILD123D_PART_LIBRARY` 环境变量启动服务器。*

---

### `load_part`
从库中加载一个命名零件到会话。

**输入：**
- `name`（字符串）—— 来自 `search_library()` 的零件名
- `params`（字符串，默认 `""`）—— 可选的 JSON 对象，含参数覆盖，例如 `'{"od": 8.0, "length": 20.0}'`；未指定的参数使用其默认值

**返回：** 确认信息；该零件被注册为命名对象并成为 `current_shape`。

*需要以 `--library PATH` 或 `BUILD123D_PART_LIBRARY` 环境变量启动服务器。*

---

### `last_error`
返回上一次失败的 `execute()` 调用的详情。

**无输入。**

**返回：** JSON，含异常类型、消息，以及（对运行时/语法错误）行号和失败行附近 5 行的摘录。若上一次 `execute()` 成功或尚无失败，返回 `{"error": null}`。

在 `execute()` 出错后立即调用，可在不重读已提交代码的情况下拿到确切的失败行。

---

### `repair_hints`
为 `execute()` 错误消息获取针对性的修复建议。

**输入：** `error_text`（字符串）—— 来自 `execute()` 或 `last_error()` 的完整错误字符串

**返回：** 来自修复库的匹配提示，覆盖常见的 build123d 错误（错误的 Location 语法、缺少 `.part`、CadQuery 惯用法、被阻断的导入、退化布尔、fillet 边选择等）。

注意：`execute()` 出错时已经内联追加了相关提示 —— 用 `repair_hints()` 获取额外建议，或在你持有错误字符串时使用。

---

### `workflow_hints`
返回关于如何有效使用这些工具的指导。

**无输入。**

**返回：** 纯文本指南，涵盖先定向、渲染前先测量、布尔验证、形状命名、检查点、横截面，以及零件库路由优先级（`search_library` 命中 → `bd_warehouse` → 手工建模；并含“用户明确要独立脚本”的豁免条款）。

在会话开始时，或不确定下一步该用哪个工具时调用。

---

### `save_snapshot`
保存当前几何状态的命名检查点。

**输入：** `name`（字符串）—— 快照标签

**返回：** 列出所捕获内容的确认信息

**保存的内容：** `current_shape` 和 `show()` 对象注册表。
**命名空间行为：** 恢复后的已注册名称会重新绑定到恢复后的对象；快照中不存在的对象绑定会被移除。替换了对象变量的用户值会被保留，当无法绑定某个恢复后的对象时，restore 会报告 `get_object(name)`。其他 Python 变量和导入仍留在作用域中。对先前几何的别名不会被重写；恢复后请使用已注册名称或 `get_object(name)`。

---

### `restore_snapshot`
从先前保存的快照恢复几何状态。

**输入：** `name`（字符串）—— 快照标签

**返回：** 列出所恢复几何的确认信息，或名称不存在时的错误。

---

### `diff_snapshot`
按几何指标比较两个快照。

**输入：**
- `snapshot_a`（字符串）—— 基线快照名
- `snapshot_b`（字符串，默认 `""`）—— 对照快照；默认为当前会话状态
- `format`（字符串，默认 `"text"`）—— `"text"` 为人类可读输出，`"json"` 为结构化

**返回：** 体积差值、拓扑变化以及新增/移除/变更的对象。

JSON 格式返回 `{"a": {"label": ..., "current_shape": ..., "objects": ...}, "b": {...}}`。

---

### `reset`
把会话清空回空状态，包括所有快照。

**无输入。**

**返回：** `"Session reset."`

---

## 推荐工作流

1. `version` —— 确认服务器版本
2. `health_check` —— 验证依赖（可选；首次会话或怀疑有问题时运行）
3. 阅读 `build123d://quickref` —— 在编写任何 `execute()` 代码前获取准确的 API 语法
4. `reset` —— 从头开始
5. `execute` —— 导入和初始几何；对命名零件使用 `show()`
6. `measure` —— 数值验证几何（每次布尔后检查 `volume` 和 `topology.faces`）。**measure 通过之前不要进入 render_view** —— 失败的布尔不会改变计数。
6a. 对装配体：`clearance` —— 在渲染前检查配合零件为 `touching` 或 `apart`，而非 `interpenetrating`。
7. `session_state` —— 任何复杂步骤后确认激活的形状
8. `render_view` —— **仅在 measure（装配体则加 clearance）确认几何正确之后**才可视化验证（先试 `iso`；曲面对 `quality="high"`）
9. `save_snapshot` —— 在复杂或有风险的操作前设检查点
10. `execute` —— 添加特征；若出问题，`restore_snapshot`
11. `diff_snapshot` —— 确认改了什么（做程序化检查时用 `format="json"`）
12. 重复 6–11 直到满意
13. `export` —— 用 `format="step,stl"` 一次调用写出 STEP + STL

对于有两个或更多、且具有机械关系（安装、铰接、滑动）的零件的装配体，请使用 build123d Joints（`RigidJoint`/`RevoluteJoint`/`LinearJoint`/`CylindricalJoint`/`BallJoint`），而不是用 `.move()` 摆放零件。该关系在日后父件变更后依然成立。示例见 `build123d://quickref`。

### 提案 —— 在不触碰规范模型的情况下评估"如果……会怎样？"

当被要求评估某项可能的修改（"在这里加个孔会不会削弱壁？"、"把这个槽加宽到 6mm 会怎样？"）时，把快照当作草稿层。不要用 matplotlib 重画几何来评估它 —— 那是有损的，且与模型不一致。

```
save_snapshot("before")            # 廉价；仅几何
execute("plate = plate - Cylinder(2, 5).move(Location((10, 0, 0)))")
clearance("hole_proxy", "plate")   # 检查壁厚、穿壁等
cross_sections(plate, axis="Z")    # 查看每个 Z 处的内部空腔
render_view(format="dxf")          # 几何作为模型坐标中的真实 CIRCLE/LINE 实体，而非重画
restore_snapshot("before")          # 规范模型未被触动
```

3D 变更 + 3D 分析的循环更快、更准确，且使用与工作流其余部分相同的原语。

---

---

## MCP 资源

只读资源，LLM 客户端无需花费工具调用往返即可获取：

| URI | MIME 类型 | 内容 |
|-----|-----------|----------|
| `build123d://quickref` | `text/plain` | build123d API 快速参考：原语、布尔、定位、草图到 3D、选择器、倒圆。每个示例都会在每次发布时测试。资源顶部显示示例所对照测试的已安装 build123d 版本。 |
| `build123d://selectors` | `text/plain` | 按任务索引的选择器手册：获取顶面、查找圆边、按面积/长度/半径过滤、构建器上下文中的 `Select.LAST`、倒圆检测以及运算符快捷方式。每个示例都经过测试。资源顶部显示已安装的 build123d 版本。 |
| `build123d://drafting` | `text/plain` | 代码优先的 2D 工程图手册：把 3D 零件投影到视图、用 `ExtensionLine`/`DimensionLine` 标注尺寸、添加公差、组成 `TechnicalDrawing` 标题栏、多视图图幅布局、孔表阵列、导出到 DXF。使用 build123d 现有的 `build123d.drafting` 原语 —— LLM 在代码中选择尺寸，库确定性地渲染它们。 |
| `build123d://session` | `application/json` | 实时会话状态：当前形状诊断、命名对象、快照以及 Python 命名空间变量。等价于调用 `session_state()`。 |
| `build123d://bd_warehouse` | `text/plain` | 来自 bd_warehouse 的预制参数化零件目录：Bearings 轴承、Fasteners 紧固件、Gears 齿轮、Pipes 管路、Sprockets 链轮、Threads 螺纹——各分类标题为中英对照。含类名、描述、构造器签名以及可用尺寸（含轴承的 孔径-外径-宽度 尺寸串格式）。用于标准件前先查 `search_library`。 |

在会话开始时阅读这些资源，以免为定向数据花费工具往返。

---

## Prompt

### `start-cad-session`
用任务描述和工作流提醒启动一个新的 CAD 设计会话。

**输入：** `description`（字符串）—— 你想构建的东西

**返回：** 一条用户消息，含任务描述以及一个 8 步工作流提醒（reset → execute → measure → render → snapshot → export）。

---

## build123d 快速参考

```python
from build123d import *

# 原语
Box(length, width, height)
Cylinder(radius, height)
Sphere(radius)
Cone(bottom_radius, top_radius, height)

# 布尔运算（使用 mode=）
Box(5, 5, 5, mode=Mode.SUBTRACT)   # 从当前零件中减去
Box(5, 5, 5, mode=Mode.INTERSECT)  # 与当前零件求交

# 位置 / 移动
Pos(x, y, z)
Rot(x_deg, y_deg, z_deg)

# 上下文管理器模式（推荐）
with BuildPart() as part:
    Box(10, 10, 10)
    with Locations(Pos(0, 0, 5)):
        Cylinder(radius=3, height=10, mode=Mode.SUBTRACT)
result = part.part

# 独立形状之间的布尔
combined = part_a + part_b
cut = part_a - part_b
intersection = part_a & part_b
```

默认所有单位均为毫米。

---

## 常见错误

- **还没有形状：** 如果不存在形状，`render_view`、`measure` 和 `export` 都会失败。始终先 `execute` 几何。
- **忘了导入：** 命名空间初始为空。在你的第一次 `execute` 调用中加上 `from build123d import *`。
- **形状未被检测到：** 如果服务器没有拾取你的形状，把它显式赋给 `result` 或使用 `show()`。
- **脏会话：** 意外结果往往意味着遗留状态。先调用 `reset`，或用 `session_state` 检查什么处于激活状态。
- **布尔成功但几何错误：** 每次布尔后都要调用 `measure()` 并检查 `topology.faces` —— 失败的切除不会改变计数。
- **用 render_view 作为几何证据：** 渲染看起来正确，几何却可能错误。先用 `measure()` 做数值验证。
- **在大实体上做点网格 `is_inside()`：** 数千次点探测很慢，且可能触发操作超时。检查内部时优先用 `cross_sections()` 或 `render_view(clip_plane=...)`。
- **对大型导入做沉重的裁剪/高质量渲染：** `render_view` 可能和一次几何操作一样昂贵。对大型导入形状先做数值检查，把裁剪/高质量渲染留作针对性检查。
- **曲面薄板上的孔中心：** 在曲面或 BSpline 面上使用 `find_holes` 时，信任返回的孔轴。面中心或包围盒中心可能不在轴上；"已经在目标位置"是重新测量的理由，而非编辑完成的证明。
- **重合面无法可靠融合：** 不要让增材特征与基体精确共面地对接。稍微互穿、把特征埋入基体，或用一次干净的平面切削做延长并修剪。
- **修复导入的实体：** 优先做针对性的实体修复，而非全局形状修复；大范围修复可能重新定向面或使体积塌缩。当重型布尔超出 worker 超时时，把它作为独立脚本运行，然后重新导入并验证。
- **用裸 `.move()` 而非关节装配：** 用绝对位置摆放零件只成功一次，一旦有任何变化就会失效 —— 子件与父件没有关系。使用 `RigidJoint`/`RevoluteJoint`/等，以保留关系。
- **失败的 execute 推进了状态：** 它不会 —— 失败的代码保留之前的 `current_shape`。
- **没有 --library 时使用库工具：** 若服务器未以 `--library PATH` 启动，`search_library` 和 `load_part` 会返回错误。
