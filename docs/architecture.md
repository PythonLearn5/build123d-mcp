# build123d-mcp 架构文档

> 本文描述 build123d-mcp 的系统架构：组件划分、进程/传输模型、请求生命周期、
> 核心模块职责、关键设计决策、数据模型与扩展点。
>
> 相关文档：
> - [项目总览](project-overview.md) — 定位与使用方式
> - [项目结构](project-structure.md) — 目录布局与逐文件说明
> - [项目能力](capabilities.md) — 工具清单与能力详解
> - [安全模型](security.md) — 沙箱与信任边界
> - [Live Viewer](live-viewer.md) — 实时查看器协议
> - [ADR 0001](adr/0001-worker-ipc-concurrency.md) · [ADR 0002](adr/0002-worker-subprocess-crash-containment.md) · [ADR 0003](adr/0003-http-cad-session-handles.md)
> - 权威工具参考（面向 LLM）：[llms.md](llms.md)

---

## 1. 系统定位

build123d-mcp 是一个 **MCP（Model Context Protocol）服务器**，把
[build123d](https://github.com/gumyr/build123d)（基于 OpenCascade 的 Python CAD 库）
封装为一组 MCP 工具，供 AI 助手（Claude / Cursor / VS Code Copilot / Cline / Codex 等）
调用。它不是独立的 CAD 程序或聊天机器人，而是一个**带持久会话的 CAD 工具箱**。

核心价值是 **增量构建 + 实时验证** 的反馈闭环，替代"一次性盲写脚本"：

```
execute() 建一步  →  measure()/render_view() 验证  →  validate() 门禁  →  export() 导出
        ↑                                                                      │
        └──────────────── 出错则 last_error() / repair_advice() ───────────────┘
```

---

## 2. 组件总览

```
┌──────────────────────────────────────────────────────────────────────┐
│                          MCP 客户端 (AI 应用)                          │
│              Claude / Cursor / VS Code / Cline / Codex CLI            │
└───────────────────────────────┬──────────────────────────────────────┘
                                │  MCP 协议 (stdio 默认 / http 可选)
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│                     build123d-mcp 服务器进程                            │
│                                                                        │
│  cli.py ──启动──► server.py  (MCPServer：工具 / 资源 / Prompt 注册)      │
│                        │  工具闭包 (_report_failures → ToolError)        │
│                        │  _resolve_session()  (ContextVar: HTTP 多租户)  │
│                        ▼                                                │
│              ┌──────────────────────┐        ┌───────────────────────┐  │
│              │   WorkerSession      │        │  SessionRegistry      │  │
│              │  (父进程代理 + 锁)    │◄──────►│  (HTTP 每句柄会话)      │  │
│              └──────────┬───────────┘        └───────────────────────┘  │
│                         │                                               │
│   viewer.py ──(后台线程)──► UDS 广播 glb 网格增量（POSIX，可选）           │
│   CadSessionMiddleware ──► 解析 Mcp-Cad-Session 头（HTTP 多会话）         │
└─────────────────────────┬────────────────────────────────────────────────┘
                          │  multiprocessing.Pipe (spawn)
                          ▼
┌──────────────────────────────────────────────────────────────────────┐
│                        Worker 子进程 (OCC 单线程)                       │
│                                                                        │
│   worker_main ▸ Session (持久命名空间) ▸ exec(用户 build123d 代码)        │
│              ▸ security (AST 检查 + 受限 builtins + SIGALRM 超时)         │
│              ▸ tools/*  处理器 (fn(session, **args))                    │
│              ▸ 有界子进程：_bounded / _gate / _tessellate / _vtk_render  │
└──────────────────────────────────────────────────────────────────────┘
```

要点：**OCC 内核、用户代码、几何数据全部只存在于 Worker 子进程**，父进程（服务器）
从不接触 OCC。父进程只做协议、路由、会话生命周期与查看器广播。

---

## 3. 进程与部署模型

| 模式 | 触发 | 进程结构 | 适用场景 |
|---|---|---|---|
| **stdio（默认）** | `build123d-mcp` | 服务器进程 + 1 个 Worker 子进程 | 本地 AI 应用，一进程一会话 |
| **HTTP 单会话** | `--transport http` | 服务器进程 + 1 个共享 Worker | 单用户 Web/容器部署 |
| **HTTP 多会话** | `--transport http --max-sessions N` | 服务器进程 + 至多 N 个 Worker（按 `Mcp-Cad-Session` 句柄隔离） | 多租户（需前置认证网关） |
| **in-process（降级）** | `--in-process` | 单进程（无 Worker） | MCP 宿主阻止创建子进程的沙箱（如 Windows 沙箱宿主） |

- **stdio**：`server.mcp.run()`，模块级单例会话；`_resolve_session()` 恒返回该单例。
- **HTTP**：`uvicorn.run(server.http_app())`；`http_app()` 挂载 `CadSessionMiddleware`
  （纯 ASGI，避免 `BaseHTTPMiddleware` 缓冲流式 body / 破坏 ContextVar 传播）。
  中间件按 `Mcp-Cad-Session` 头把请求绑定到 `SessionRegistry` 中的独立会话。
- **传输安全**：HTTP 模式默认启用 SDK 的 DNS-rebinding 防护（Host/Origin 校验，
  默认仅放行 localhost）；`--allowed-hosts` / `--allowed-origins` 追加白名单，
  `--allow-all` 关闭校验（仅限可信网关之后）。
- **in-process**：`InProcessSession` 覆写 `_start_worker()`，把 `Session` 直接建在
  服务器进程内；以牺牲崩溃隔离与操作超时换取在受限宿主的可用性（见 §9）。

---

## 4. 请求生命周期（以 `execute()` 为例）

```
客户端                      server.py                 WorkerSession        Worker 子进程
  │  tools/call execute        │                            │                   │
  ├───────────────────────────►│                            │                   │
  │                            │ _resolve_session()         │                   │
  │                            │ session.execute(code)      │                   │
  │                            ├───────────────────────────►│ _call (加锁)       │
  │                            │                            │ _do_call          │
  │                            │                            │ conn.send(op,args)│
  │                            │                            ├──────────────────►│ worker_main 循环
  │                            │                            │                   │ _dispatch(op)
  │                            │                            │                   │ Session.execute(code)
  │                            │                            │                   │  1) check_ast  (AST 检查)
  │                            │                            │                   │  2) compile
  │                            │                            │                   │  3) signal.alarm(超时)
  │                            │                            │                   │  4) exec → 几何生成
  │                            │                            │                   │  5) 捕获输出/异常
  │                            │                            │◄──────────────────┤ conn.send({ok,...})
  │                            │◄───────────────────────────┤ conn.recv()       │
  │◄───────────────────────────┤ (ToolError 包装)            │ 记录 execute 历史  │
```

关键点：

1. **父进程一侧串行化**：`WorkerSession._call` 用一把锁包住 `send → poll → recv`
   临界区，避免 HTTP 并发线程在单条 Pipe 上交错（ADR 0001）。
2. **父进程看门狗**：`_do_call` 用 `conn.poll(timeout)` 等待；超时则 `kill()` 并重启
   Worker，再按历史重放恢复（见 §9）。
3. **Worker 内二级超时**：`Session.execute` 用 `SIGALRM`（早于父进程 2s 触发）让挂死的
   用户代码自行返回错误，而非拖到被 SIGKILL。
4. **注册对象与绑定**：成功执行后，`Session` 扫描命名空间中新增的变量、推断
   `current_shape`、维护对象注册表，并附上绑定告警/变更诊断。
5. **查看器旁路**：若启用了 viewer，工具执行后父进程调用 `pull_viewer_deltas()`
   拉取变化形状的网格增量并广播——此路径永不阻塞或影响工具返回值。

---

## 5. 分层视图

| 层 | 职责 | 代表模块 |
|---|---|---|
| **协议/表现层** | MCP 工具、资源、Prompt 注册；注解；错误→`ToolError`；HTTP ASGI/中间件 | `server.py` |
| **启动/配置层** | CLI/环境变量解析；装配会话类；安全开关与传输配置 | `cli.py` |
| **会话编排层** | 会话生命周期、锁、超时、崩溃恢复、每句柄注册 | `worker.py` (`WorkerSession`/`InProcessSession`)、`session_registry.py` |
| **执行/沙箱层** | 持久命名空间、AST 检查、受限 builtins、超时回滚 | `session.py`、`security.py` |
| **工具实现层** | 每个工具一个处理器函数（`fn(session, **args)`） | `tools/*.py` |
| **内核/几何层** | build123d / OCC / VTK / bd_warehouse / augura | 第三方库 + 有界子进程 |

---

## 6. 核心模块职责

| 模块 | 角色 | 关键内容 |
|---|---|---|
| [server.py](../src/build123d_mcp/server.py) | MCP 服务器 | `_BuildServer`(MCPServer 子类，统一把异常包成 `ToolError`)、50 个 `@mcp.tool`、11 个 `@mcp.resource`、1 个 `@mcp.prompt`；`configure()` / `_resolve_session()`；`CadSessionMiddleware` + `http_app()`；`start_viewer()` / `_publish_deltas()`；`apply_tool_visibility()`；`register_experimental_tools()` |
| [cli.py](../src/build123d_mcp/cli.py) | 入口 | argparse + 环境变量 → 安全开关 → 选 `WorkerSession`/`InProcessSession` → `server.configure()` → 传输启动；含 `install-skill` 子命令 |
| [worker.py](../src/build123d_mcp/worker.py) | 进程隔离与代理 | `worker_main` 子进程循环；`_OPS` 操作表 + `@_op` 装饰器（把带类型签名的 stub 方法变成"绑定实参→发送"的代理，签名即线格式文档）；超时看门狗；崩溃恢复（`_restart_and_replay`）；每操作时间预算 |
| [session.py](../src/build123d_mcp/session.py) | 持久会话/执行引擎 | `Session`：`namespace`/`objects`/`current_shape`/`snapshots`/`execute_history`；`execute()`（AST→compile→alarm→exec→诊断→回滚）；`_inject_builtins()` 注入分析原语与布尔卫生助手；`show()`/`get_object()`；快照保存/恢复 |
| [security.py](../src/build123d_mcp/security.py) | 沙箱 | `check_ast()`（拒绝危险导入/调用/dunder 逃逸）、`make_restricted_builtins()`、`IMPORT_ALLOWLIST`、`ExecutionTimeout`；全局开关 `ALLOW_ALL_IMPORTS`/`DISABLE_SANDBOX`/`EXTRA_ALLOWED_IMPORTS` |
| [viewer.py](../src/build123d_mcp/viewer.py) | 实时查看器 | `ViewerPublisher`：后台守护线程 + UDS（0600）；自定义零依赖 glb 编码器；长度前缀帧协议 `HELLO/UPSERT/REMOVE/RESET`；按客户端有界缓冲（丢旧） |
| [session_registry.py](../src/build123d_mcp/session_registry.py) | HTTP 多会话 | 句柄→`WorkerSession`；`Lease`（防在用会话被回收）+ 创建屏障（同句柄并发不重复 spawn）；硬上限 + 空闲回收 |
| [selection.py](../src/build123d_mcp/selection.py) | 面选择器 | 描述符/关键词匹配，供 `select_faces` 等 |
| [face_edit.py](../src/build123d_mcp/face_edit.py) | 面编辑原语 | 平移/偏移/分割面；`_gate_context`（在 exec 期间追踪显式形状注册） |
| [geometry_helpers.py](../src/build123d_mcp/geometry_helpers.py) | 几何助手（注入 execute） | `involute_spur_gear`(别名 `spur_gear`)、`safe_fuse`、`safe_cut`（fuzzy 容差 + 结果校验）、`clean_shape` |
| [tools/](../src/build123d_mcp/tools) | 工具实现 | 每工具一处理器；横切关注点：`_bounded.py`（大形体隔离）、`_budget.py`（预算常量）、`_marshal.py`（渲染序列化）、`_paths.py`（路径安全）、`_recognition.py`（特征识别适配）、`recognizers/` |
| [tools/_bounded.py](../src/build123d_mcp/tools/_bounded.py) | 有界几何计算 | 面数 ≥ 800 时把 `measure`/`cross_sections`/`clearance` 等不可中断的原生分析放到**可硬杀的子进程**，避免拖死 Worker |
| `*_subprocess.py` | 隔离子进程 | `_gate_subprocess`（导出门禁）、`_shape_op_subprocess`、`_tessellate_subprocess`、`_vtk_render_subprocess_worker`、`_design_audit_subprocess`、`_locate_subprocess` |
| [skills/](../src/build123d_mcp/skills) | 工作流技能 | 11 个技能，经 `install_skill()` 安装到 AI 应用项目；技能的 `references/`、`assets/` 随包一起复制。常驻硬规则（原 `b123d-rules`）已删除，改由系统提示词承载 |

---

## 7. 关键设计决策

| 决策 | 动机 | 实现要点 |
|---|---|---|
| **Worker 子进程隔离** | OCC 偶发段错误/挂死不能拖垮服务器 | `spawn` 启子进程，`Pipe` 通信；OCC/TBB 线程只在 Worker；父进程从不触 OCC（ADR 0002） |
| **持久命名空间** | 增量构建、跨调用保留变量与形状 | `Session.namespace` 常驻；`show(part,"name")` 注册对象；`get_object()` 取回 |
| **父进程看门狗 + 崩溃恢复** | 超时/崩溃不应清空整个会话 | 记录成功 `execute()` 代码历史；重启后**重放**重建前缀（仅 execute 驱动状态，快照/导入几何不恢复） |
| **单 Pipe 加锁** | HTTP 多请求共享一个 Worker 会交错收发 | `_lock` 串行化 `send→poll→recv`；OCC 本就串行，无吞吐损失（ADR 0001） |
| **每句柄 HTTP 会话** | 单共享会话会互相 `reset` 抹掉模型 | `Mcp-Cad-Session` 头 + `SessionRegistry`；句柄来自**客户端外部**（网关/静态配置），非 MCP 协议 session id（ADR 0003） |
| **三层沙箱** | 抵御提示注入 | AST 检查 + 受限 builtins + 超时（§8） |
| **有界子进程** | 大形体原生分析不可中断，超时会 SIGKILL Worker | 面数门限触发隔离子进程，设预算 < 父看门狗，先于 Worker 被杀而退出 |
| **工具注解** | 让客户端可自动放行只读查询 | `_READ_ONLY`/`_MUTATING`/`_IDEMPOTENT`/`_DESTRUCTIVE`；仅 UX 提示，非强制 |
| **工具面裁剪** | 缩减每请求 schema 开销 | `--disable-tool-groups drawing`（opt-out）；无 `--library` 时自动隐藏库工具；`--tools` 精确白名单 |
| **查看器旁路** | 人可实时观察但不拖慢 agent | 服务器进程后台线程；仅追加到有界缓冲；无 client 时零成本 |
| **零依赖 glb 编码** | 避免为查看器引入新依赖 | `viewer.py` 内自包含 glTF 2.0 writer（stdlib `struct/array/json`） |

---

## 8. 安全模型

三层纵深防御，仅在 `execute()` 路径生效；默认开启，可用 CLI/环境变量逐级放宽。

| 层 | 机制 | 说明 |
|---|---|---|
| **L1 AST 检查** | `security.check_ast()` | 解析 AST，拒绝危险导入（`os`/`subprocess`/`socket` 等，按 `IMPORT_ALLOWLIST` 白名单）与危险属性访问（`__class__`/`__subclasses__` 等 dunder 逃逸）；允许 `__name__`/`__doc__`/`__class__` 少数只读 dunder |
| **L2 受限 builtins** | `make_restricted_builtins()` | 移除 `open`/`eval`/`exec`/`compile`/`getattr`/`vars`，`__import__` 过滤为白名单 |
| **L3 执行超时** | `Session` SIGALRM + `WorkerSession` 看门狗 | Worker 内 SIGALRM 提前 2s 自返回；父进程 `poll` 超时则 SIGKILL 并重启（重放恢复） |

放宽开关（见 `cli.py`）：

- `--allow-imports mod1,mod2` / `BUILD123D_ALLOW_IMPORTS`：在默认白名单上追加模块。
- `--allow-all-imports` / `BUILD123D_ALLOW_ALL_IMPORTS`：关闭导入白名单。
- `--no-sandbox` / `BUILD123D_NO_SANDBOX`：跳过 AST 检查并放开 builtins（隐含 allow-all-imports）——**仅限可信隔离环境**。

信任边界：

- 沙箱只覆盖服务器 `execute()` 的 exec 命名空间；build123d/OCC 内部导入不受此限。
- 查看器发布器位于服务器进程、沙箱之外；UDS 权限 `0600` 作为兜底。
- 沙箱**不是**完整隔离（ctypes、C 扩展、build123d 内部未进一步限制）。
- HTTP 传输**无内建认证**——须前置认证网关；`Mcp-Cad-Session` 句柄不可枚举但非认证。

---

## 9. 数据与状态模型

一个 CAD 会话（`Session` 或 Worker 内实例）持有的可变状态：

| 状态 | 用途 |
|---|---|
| `namespace: dict` | 持久 Python 命名空间（用户变量 + 注入的助手/原语） |
| `current_shape` | 默认目标形状（`measure()`/`render_view()` 缺省对象） |
| `objects: dict[str, shape]` | `show()` 注册的命名对象 |
| `object_groups` | 多对象导入的聚合→成员映射（默认渲染只显示聚合，避免重叠） |
| `snapshots: dict` | `save_snapshot`/`restore_snapshot` 的命名几何快照 |
| `execute_history: list[str]` | 成功执行的代码，供崩溃重放 |
| `_viewer_baseline` | 查看器增量追踪（`name → id(shape)`） |
| `last_error_detail` | 供 `last_error()` 结构化读取 |
| `drawing_annotations` / `drawing_page` | 2D 绘图标注与页面状态 |

**注入到 `execute()` 命名空间的助手**（`Session._inject_builtins`，不计入回滚/新键检测）：
`show`、`get_object`、`select_faces`、`translate_faces`、`offset_faces`、`split_face_chord`、
`named_face`、`find_edges`、`find_faces`、`annotate`、`register_centerline`、`set_page`、`save_json`，
以及**分析原语** `measure`/`clearance`/`cross_sections`/`find_holes`/`find_bosses`/
`find_bored_bosses`/`find_countersinks`/`find_hole_patterns`/`find_teeth`/`align_check`，
和**布尔卫生/构造助手** `spur_gear`/`safe_fuse`/`safe_cut`/`clean_shape`。

---

## 10. MCP 接口面

| 类型 | 数量 | 说明 |
|---|---:|---|
| **工具** | 50（+2 实验性） | 执行/渲染/测量/验证/特征/分析/导入导出/绘图/诊断/会话。实验性 `verify_spec`/`suggest_spec` 需 `--experimental` |
| **资源** | 18 | `build123d://quickref`、选择器/绘图/演示手册、`session/state`、`bd_warehouse`，以及 11 个 `build123d://skill/*` 工作流技能 |
| **Prompt** | 1 | `start-cad-session` |

工具按功能分组（详见 [capabilities.md](capabilities.md)）：执行、渲染、测量、验证、
特征识别/编辑、几何分析、导入导出、2D 绘图、错误诊断、会话管理。

> 2D 绘图工作流已逐步迁移到独立的 **draftwright** 项目（其可在 `execute()` 内导入），
> 本服务器的绘图工具仍在，但部分已标记弃用。

---

## 11. 扩展点

**新增一个 MCP 工具**（推荐路径）：

1. 在 `tools/<name>.py` 写处理器 `fn(session, **args) -> str|dict`。
2. 在 `worker.py` 的 `WorkerSession` 上加一个**带类型签名的 stub 方法**并用 `@_op(...)`
   装饰（`_tool("build123d_mcp.tools.<mod>:<fn>")` 用于常规情形；需要父进程侧逻辑则写
   专用 handler，如 `_op_execute`）。签名即线参数格式，超时预算通过 `_op` 的第二个参数指定。
3. 在 `server.py` 用 `@mcp.tool(annotations=...)` 声明并转调
   `_resolve_session().<stub>(...)`。
4. 视情况加入 `_TOOL_GROUPS`（可裁剪组）或 `_LIBRARY_TOOLS`。

**新增资源 / Prompt**：在 `server.py` 用 `@mcp.resource("build123d://...")` /
`@mcp.prompt(...)` 注册。资源正文可放在专用模块（如 `quickref.py`、`*_cookbook.py`）。

**新增工作流技能**：在 `src/build123d_mcp/skills/<name>/SKILL.md` 增加（随包的
`references/`、`assets/` 会被一并复制），并在 `tools/install_skill.py` 的 `SKILLS`
登记 `dir`/`tier`/`triggers`（`triggers` 只在 `target="openhands"` 安装时注入 SKILL.md，
`claude`/`dot-agents` 保持原样）；`tier` 取 `always`/`specialist`/`deprecated`，与服务器的
`--specialist-tools` 门控保持一致。同时补一个 `build123d://skill/<name>` 资源——
`tests/test_install_skill.py` 会断言两者一一对应。

**新增有界子进程操作**：参考 `tools/_bounded.py`，对不可中断的大形体计算走隔离路径，
预算对齐父看门狗（`_budget.op_budget()`）。

---

## 12. 运行时与依赖

| 组件 | 依赖 | 用途 |
|---|---|---|
| MCP 协议 | `mcp>=2,<3` | 工具/资源/Prompt 注册、stdio 与 streamable-HTTP 传输 |
| CAD 内核 | `build123d>=0.10,<0.14` + OCP | B-Rep 建模（CI 覆盖 0.10/0.11/0.13） |
| 三维渲染 | `vtk>=9.3` | `render_view` 光栅化（PNG） |
| 二维光栅化 | `resvg-py` | SVG→PNG（绘图审阅） |
| 绘图助手 | `build123d-drafting-helpers` | 标注/视图/`lint_drawing` |
| 标准件库 | `bd_warehouse` | 螺纹/紧固件/齿轮/轴承 |
| 形状识别/建模 | `specify-core`, `scipy` | STEP 特征检查与差异 |
| 可打印性 | `augura` | FDM 可行性（BREP 精确） |
| 图像/XML | `pillow`, `defusedxml` | 图像处理与安全 XML 解析 |
| HTTP 传输（可选） | `uvicorn` | `--transport http` |

- Python：3.11–3.14；打包：hatchling；入口点：`build123d-mcp = build123d_mcp.cli:main`。
- 质量门：`ruff`（F/I/UP/C4）、`mypy`（`src`）、`pytest`。

---

## 13. 已知限制与权衡

| 限制 | 说明 |
|---|---|
| **Windows 无 SIGALRM** | Worker 内超时保护仅 Unix 主线程生效；Windows 依赖父进程看门狗 SIGKILL |
| **in-process 为降级模式** | 无崩溃隔离、无操作超时；OCC/TBB 线程与事件循环同进程 |
| **macOS `RLIMIT_DATA` 为空操作** | `--memory-limit-mb` 在 macOS 不生效（内核忽略）；建议用容器 cgroup |
| **`--memory-limit-mb` 不覆盖 mmap** | 仅限堆/数据段；大 OCC 缓冲不受控 |
| **崩溃恢复仅覆盖 execute() 状态** | 快照与 `import_cad_file`/`load_part` 几何不随重放恢复；重放步骤可能因非确定值而异 |
| **HTTP 无认证** | 须前置认证网关；多会话需会话感知负载均衡 |
| **Live Viewer 仅 POSIX** | 基于 AF_UNIX；Windows 不可用 |
| **沙箱非完整隔离** | 见 §8 信任边界 |

---

## 14. 一句话总结

build123d-mcp 以 **服务器进程（协议/路由/会话生命周期）** +
**OCC Worker 子进程（几何与用户代码）** 的双进程结构，把一个有状态 CAD 库安全地
暴露为 MCP 工具面；用**持久命名空间**支撑增量建模，用**三层沙箱 + 有界子进程 +
崩溃重放**保证健壮性，用**工具注解与可见性裁剪**适配不同客户端与部署规模。
