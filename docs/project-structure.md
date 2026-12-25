# 项目结构

## 目录布局

```
build123d-mcp/
├── src/build123d_mcp/          # 源码主目录
│   ├── server.py               # MCP 服务器：工具/资源/Prompt 注册
│   ├── cli.py                  # 命令行入口：参数解析 + 启动
│   ├── session.py              # CAD 会话：持久命名空间 + 执行引擎
│   ├── worker.py               # Worker 子进程代理 + InProcessSession
│   ├── security.py             # 安全沙箱：AST 检查 + 受限 builtins
│   ├── viewer.py               # Live Viewer 发布器（UDS 网格流）
│   ├── session_registry.py     # HTTP 多会话注册表
│   ├── selection.py            # 面选择器（描述符 + 关键词匹配）
│   ├── face_edit.py            # 面编辑原语（平移/偏移/分割）
│   ├── quickref.py             # build123d API 快速参考资源
│   ├── drafting_cookbook.py    # 2D 工程绘图手册资源
│   ├── presentation_cookbook.py # 演示文档生成手册
│   ├── selectors_cookbook.py   # 选择器手册资源
│   ├── bd_warehouse_resource.py # 标准件库目录资源
│   ├── _ocp_compat.py          # OCP 版本兼容层
│   ├── tools/                  # 工具实现
│   │   ├── execute.py          # execute() 工具 + 错误分类
│   │   ├── execute_file.py     # execute_file() 文件执行
│   │   ├── render.py           # render_view() VTK/SVG 渲染
│   │   ├── export.py           # export() STEP/STL/DXF/SVG 导出
│   │   ├── measure.py          # measure() 几何测量
│   │   ├── validate.py         # validate() 有效性门
│   │   ├── inspect_part.py     # inspect_part() 零件检查
│   │   ├── inspect_features.py # inspect_features() 特征检查
│   │   ├── edit_features.py    # edit_feature() 特征编辑
│   │   ├── find_features.py    # find_holes/bosses/countersinks
│   │   ├── cross_sections.py   # cross_sections() 横截面分析
│   │   ├── mesh_analysis.py    # mesh 分析工具
│   │   ├── align_check.py      # align_check() 对齐检查
│   │   ├── analyze_printability.py # 3D 打印可行性分析
│   │   ├── design_audit.py     # design_audit() 设计鲁棒性审计
│   │   ├── diff.py             # diff() 快照差异比较
│   │   ├── diff_step.py        # diff_step() STEP 差异比较
│   │   ├── export.py           # 导出工具
│   │   ├── health_check.py     # health_check() 端到端检查
│   │   ├── import_step.py      # import_cad_file() 导入
│   │   ├── library.py          # 零件库搜索/加载
│   │   ├── list_objects.py     # session_state() 会话状态
│   │   ├── locate.py           # locate_gate_defects() 缺陷定位
│   │   ├── measure.py          # measure() 测量
│   │   ├── render.py           # render_view() 渲染
│   │   ├── render_drawing.py   # render_drawing() 绘图渲染
│   │   ├── repair_advice.py    # repair_hints() 修复建议
│   │   ├── repair_hints.py     # 错误修复提示模式
│   │   ├── resolve.py          # resolve() 选择器解析
│   │   ├── save_drawing_annotations.py # 绘图标注保存
│   │   ├── script.py           # script() 会话代码导出
│   │   ├── session_state.py    # 会话状态工具
│   │   ├── suggest_view_layout.py # suggest_view_layout() 视图布局建议
│   │   ├── validate.py         # validate() 验证
│   │   ├── validate_code.py    # 代码验证
│   │   ├── verify_spec.py      # verify_spec() 规格验证（实验性）
│   │   ├── version.py          # version() 版本信息
│   │   ├── view_axes.py        # view_axes() 坐标轴可视化
│   │   ├── drawing_evidence.py # 绘图证据
│   │   ├── inspect_drawing.py  # inspect_drawing() 绘图检查
│   │   ├── lint_drawing.py     # lint_drawing() 绘图检查
│   │   ├── prepare_drawing.py  # prepare_drawing() 绘图准备
│   │   ├── install_skill.py    # install_skill() 技能安装
│   │   ├── drafting_api.py     # drafting_api() 绘图 API
│   │   ├── last_error.py       # last_error() 错误详情
│   │   ├── _bounded.py         # 有界几何操作基类
│   │   ├── _budget.py          # 操作预算常量
│   │   ├── _marshal.py         # 渲染结果序列化
│   │   ├── _paths.py           # 路径工具
│   │   ├── _recognition.py     # 特征识别适配器
│   │   └── recognizers/        # 特征识别器
│   │       ├── countersink.py  # 沉孔识别
│   │       └── __init__.py
│   ├── skills/                 # 工作流技能（安装到 AI 应用）
│   │   ├── b123d-rules/        # 常驻硬规则（原 AGENTS.md，spec gate / MCP-only 几何）
│   │   ├── b123d-modeling/     # 3D 建模工作流（含 references/）
│   │   ├── b123d-edit/         # 模型编辑工作流
│   │   ├── b123d-repair/       # 模型修复工作流
│   │   ├── b123d-dfm-*/        # 工艺规则（printing/cnc/sheet/molding）
│   │   └── b123d-drawing/      # 工程绘图工作流（已 DEPRECATED，#465）
│   └── _gate_subprocess.py     # 导出门子进程
│       _design_audit_subprocess.py # 设计审计子进程
│       _locate_subprocess.py   # 缺陷定位子进程
│       _shape_op_subprocess.py # 有界几何操作子进程
│       _tessellate_subprocess.py # 网格化子进程
│       _vtk_render_subprocess_worker.py # VTK 渲染子进程
├── tests/                      # 测试套件（76 个文件）
├── examples/                   # 示例
│   ├── live_viewer_client.py   # Live Viewer 最小客户端
│   ├── live_viewer_pyvista.py  # PyVista 图形查看器
│   └── openhands/verify.py     # 校验 --target openhands 装出来的工作区
├── docs/                       # 文档（含 llms.md 面向 LLM 的完整工具参考）
├── scripts/                    # 脚本
├── .mcp.json                   # MCP 服务器配置（Claude Code 等）
├── .vscode/mcp.json            # VS Code MCP 配置
├── pyproject.toml              # 项目元数据和依赖
├── server.json                 # MCP 服务器描述（注册表）
├── README.md                   # 项目说明
└── CLAUDE.md                   # Claude Code 指导
```

## 核心模块详解

### server.py — MCP 服务器

MCP 服务器的入口点，负责：

- 注册所有 MCP **工具**（execute、render_view、measure、export 等）
- 注册 MCP **资源**（build123d://quickref、build123d://session 等）
- 注册 MCP **Prompt**（start-cad-session）
- 管理会话单例（stdio）和每请求会话（http）
- 工具注解（read-only / mutating / idempotent / destructive）

关键函数：
- `configure(session)` — 设置模块级会话单例
- `_resolve_session()` — 返回当前请求的会话

### cli.py — 命令行入口

解析命令行参数和环境变量，创建会话，启动服务器。支持的关键参数：

| 参数 | 说明 |
|------|------|
| `--transport` | stdio（默认）或 http |
| `--in-process` | 进程内运行（无子进程隔离） |
| `--library` | 零件库目录路径 |
| `--exec-timeout` | 执行超时（秒，默认 120） |
| `--allow-all-imports` | 禁用导入白名单 |
| `--no-sandbox` | 禁用所有沙箱层 |
| `--viewer-socket` | Live Viewer Unix 域套接字路径 |
| `--transport http` 相关 | `--host`、`--port`、`--max-sessions`、`--allowed-hosts` 等 |

### session.py — CAD 会话

持久化 Python 命名空间，所有工具调用共享。核心职责：

- 执行 build123d 代码（`execute()`）
- 维护命名对象注册表（`show()`、`get_object()`）
- 快照保存/恢复（`save_snapshot()`、`restore_snapshot()`）
- 注入分析原语（`measure`、`find_holes`、`clearance` 等可在 execute() 内调用）
- 注入面选择器（`select_faces`、`translate_faces`、`offset_faces`）
- SIGALRM 超时保护（Unix）

### worker.py — Worker 子进程

两种模式：

- **WorkerSession**（默认）：OCC 在独立子进程中运行，通过 `multiprocessing.Pipe`
  通信。崩溃隔离 + 超时 SIGKILL。子进程崩溃后自动重启并重放执行历史。
- **InProcessSession**（`--in-process`）：OCC 在服务器进程中运行。降级模式，
  无崩溃隔离、无超时保护（Windows 上）。适用于 MCP 宿主阻止子进程创建的场景。

### security.py — 安全沙箱

三层纵深防御：

1. **AST 检查** — 解析代码 AST，拒绝危险导入（os、subprocess、socket 等）和
   危险属性访问（`__class__`、`__subclasses__` 等）
2. **受限 builtins** — 移除 `open`、`eval`、`exec`、`compile`、`getattr`、`vars`
   等；保留 `hasattr`、`dir()`
3. **执行超时** — 默认 120 秒，WorkerSession 通过 SIGKILL 强制

允许导入的模块：build123d、bd_warehouse、math、numpy、inspect，以及安全 stdlib
子集（collections、itertools、functools、copy、typing、dataclasses、re、json 等）。

### viewer.py — Live Viewer

通过 Unix 域套接字（UDS）实时流式传输网格更新：

- 发布器在服务器进程后台线程运行，不阻塞 AI 助手路径
- 每次几何变更后，请求 worker 子进程计算每形状网格增量
- 编码为 glTF-binary (glb)，标准格式，可被 three.js、pyvista、Blender 读取
- 查看器中途连接会收到完整场景转储
- POSIX only（AF_UNIX）

### tools/ 目录 — 工具实现

每个工具一个文件，由 `server.py` 注册为 MCP 工具。按功能分组：

| 分组 | 文件 | 说明 |
|------|------|------|
| 执行 | execute.py, execute_file.py, script.py | 代码执行与会话代码导出 |
| 渲染 | render.py, render_drawing.py | 3D/2D 渲染 |
| 测量 | measure.py, inspect_part.py | 几何测量与零件检查 |
| 验证 | validate.py, verify_spec.py | 有效性门与规格验证 |
| 特征 | inspect_features.py, find_features.py, edit_features.py | 特征识别与编辑 |
| 分析 | cross_sections.py, mesh_analysis.py, align_check.py, analyze_printability.py | 几何分析 |
| 导入导出 | export.py, import_step.py, library.py | 文件 I/O 与零件库 |
| 绘图 | inspect_drawing.py, lint_drawing.py, prepare_drawing.py, drawing_evidence.py | 2D 工程绘图 |
| 诊断 | last_error.py, repair_advice.py, repair_hints.py, locate.py | 错误诊断与修复 |
| 会话 | session_state.py, health_check.py, version.py | 会话状态与健康检查 |
| 子进程 | _bounded.py, _budget.py, _gate_subprocess.py 等 | 有界几何操作子进程 |

## 测试套件

`tests/` 目录包含 76 个测试文件，覆盖：

- 执行与会话（execute、session、namespace、sandbox）
- Worker 子进程（并发、超时、崩溃恢复、Windows stdio）
- 几何分析（测量、验证、横截面、网格分析）
- 特征检查与编辑（孔/凸台/沉孔识别、面编辑、差异比较）
- 绘图（绘图 API、标注、视图布局）
- 导入导出（STEP/STL 导出、路径安全）
- 服务器与工具元数据（工具注解、工具组、序列化）

运行测试：

```bash
uv run pytest
```

## 工作流技能

`src/build123d_mcp/skills/` 下有 12 个工作流技能，通过 `install_skill` 工具（或
`build123d-mcp install-skill` 子命令）安装到 AI 应用项目中，指导 AI 助手按正确流程
使用 CAD 工具。技能按 tier 分组，只有 `always` 默认安装：

| 技能 | tier | 用途 |
|------|------|------|
| b123d-rules | always | 常驻硬规则：spec gate、几何只经 MCP、验证先于渲染、导出顺序 |
| b123d-modeling | always | 从描述/图纸/规格/STEP 文件构建 3D 零件 |
| b123d-edit | always | 修改现有模型（改尺寸、加孔、适配配合件） |
| b123d-repair | always | 修复无效实体（水密性、流形、BRepCheck） |
| b123d-repair-loop | specialist | 带回归门的闭环修复（`check_model`） |
| b123d-positioning | specialist | 放置/对齐/配合与数值装配校验 |
| b123d-project-layout | specialist | 可复现的项目结构与 `execute_file()` |
| b123d-dfm-printing / -cnc / -sheet / -molding | specialist | 各工艺设计规则 + `dfm_check()` |
| b123d-drawing | deprecated | 2D 工程绘图（SVG + DXF），迁往 draftwright（#465） |

`specialist` 需要 `with_specialist=True`（CLI `--with-specialist`），`deprecated`
需要 `include_deprecated=True`（CLI `--include-deprecated`），与服务器的
`--specialist-tools` 工具面保持一致。`skill="all"` 一次装齐当前 tier 集合。原先写在工作区
根的常驻 `AGENTS.md` 已由 `b123d-rules` 技能取代，`skill="agents-md"` 与
CLI 的 `--no-agents-md` 一并移除。

`target` 决定落盘位置和文件形状：`claude` 写 `.claude/skills/`，`dot-agents` 和
`openhands` 都写 `.agents/skills/`（OpenHands 只读这个位置），区别在于只有
`openhands` 会给 SKILL.md 注入 `triggers:` 并补 `references/` 指针块——OpenHands
不会列出没有 triggers 的技能。因此给 OpenHands / Agent Canvas 装整套技能时用
`--target openhands --skill all`，再跑
[examples/openhands/verify.py](../examples/openhands/verify.py) 自检。

## 配置文件

| 文件 | 用途 |
|------|------|
| `.mcp.json` | Claude Code / Cursor 的 MCP 服务器配置 |
| `.vscode/mcp.json` | VS Code Copilot 的 MCP 服务器配置 |
| `pyproject.toml` | Python 项目元数据、依赖、工具配置 |
| `server.json` | MCP 注册表服务器描述 |
| `glama.json` | Glama MCP 目录元数据 |
