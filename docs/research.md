# build123d-mcp 代码库研究报告

版本：0.3.10 | Python 3.10–3.12 | 测试：198 项通过（74% 覆盖率）

---

## 架构

### 组件图

```
server.py (FastMCP, 299 行)
  - 通过 @mcp.tool() 注册 20 个 MCP 工具
  - 持有模块级 _session 单例（WorkerSession）
  - CLI：--library、--allow-all-imports、--version

WorkerSession (worker.py, 307 行)
  - 父进程侧代理；管理子进程生命周期
  - 通过 multiprocessing.Pipe（spawn 上下文）通信
  - 崩溃或超时时杀死并重启 worker
  - 各操作超时：execute=30s、render=120s、export=60s、measure=10s

worker_main() (worker.py)
  - 子进程入口点
  - 拥有 Session 实例及所有工具实现
  - 单线程派发循环：接收 op 字典，调用工具，发送结果

Session (session.py, 230 行)
  - 进程内状态：namespace、current_shape、objects、snapshots、last_error_detail
  - 以三层安全模型执行用户代码
  - SIGALRM 超时（exec_timeout - 2s 余量，便于在父进程杀死之前先行报错）

security.py (183 行)
  - 第 1 层：exec 之前的 AST 检查
  - 第 2 层：exec 命名空间中的受限内置函数字典
  - 第 3 层：超时（Unix 用 SIGALRM，Windows 用父进程杀死）

tools/
  execute.py     — 薄封装 → session.execute()
  render.py      — VTK PNG + build123d SVG；430 行
  measure.py     — 几何查询 → JSON；100 行
  export.py      — STEP/STL；78 行
  interference.py — 布尔相交检查；41 行
  library.py     — 零件扫描/搜索/加载；带 mtime 缓存的索引
  diff.py        — 快照比较
  authoring.py   — validate_code、退役几何比较、repair_hints
  hints.py       — workflow_hints
```

### 为什么采用子进程隔离？

父进程从不加载 OCCT、VTK 或 OCC 几何。worker 崩溃不会拖垮服务器。
为未来的多客户端并发奠定基础。代价是每次调用都有 IPC 开销。

---

## 会话模型

### 哪些状态会持久保留

| 状态 | 跨 execute() 持久 | 跨 restore_snapshot() 持久 |
|-------|--------------------------|-------------------------------------|
| namespace（变量） | 是 | 否 —— 快照不会恢复 namespace |
| current_shape | 是（自动检测） | 是 |
| objects 字典 | 是 | 是 |
| snapshots | 是 | — |
| last_error_detail | 直到下一次成功 | — |

### current_shape 的自动检测

每次 execute() 之后，按以下优先级扫描新增变量：

1. 名为 `result` 且为 Shape 的变量
2. 第一个为 BuildPart 的新变量 → 提取 `.part`
3. 第一个为 Shape 的新变量

跳过以 `_` 开头的名称。`show(shape, name)` 也会作为副作用设置 current_shape。

### 快照的坑

`restore_snapshot()` 只恢复几何。快照点之后定义的 Python 变量仍留在作用域中。
这一点在 CLAUDE.md 中有记录，但代码本身没有。

```python
execute("x = 10; result = Box(x, x, x)")
save_snapshot("v1")
execute("x = 20")
restore_snapshot("v1")
# current_shape 是 Box(10,10,10)，但 x 仍是 20
```

### 错误回滚

在执行 execute() 期间发生任何异常时，会话会原子化回滚：

- namespace 恢复到执行前状态（删除新增键，恢复被覆盖的值）
- current_shape 恢复
- objects 恢复

例外：`AssertionError` 会得到特殊的 "Constraint failed" 消息。超时会让
namespace 保持脏状态 —— 调用方必须 reset() 或 restore_snapshot()。

---

## 安全模型

### 第 1 层：AST 检查（check_ast）

在 exec 之前运行。拒绝：

- `import X` 或 `from X import`，其中 X 根不在 IMPORT_ALLOWLIST 中
- 对以下函数的裸调用：`__import__`、`eval`、`exec`、`compile`、`open`、`breakpoint`、`input`
- 内省调用：`getattr`、`vars`、`dir`、`hasattr`
- 任何属性名以两个下划线开头并以两个下划线结尾的属性访问

**导入白名单（26 个模块）：** build123d、bd_warehouse、math、numpy、decimal、fractions、statistics、numbers、random、collections、itertools、functools、copy、operator、struct、typing、abc、dataclasses、enum、re、string、textwrap、pprint、json、base64、hashlib、io、warnings、contextlib

### 第 2 层：受限内置函数

exec 命名空间获得一个过滤后的 `__builtins__` 字典。移除：`open`、`eval`、
`exec`、`compile`、`breakpoint`、`input`、`getattr`、`vars`、`dir`、`hasattr`。
`__import__` 被替换为一个在运行时强制执行相同白名单的包装器，从而提供独立于
AST 检查的纵深防御。

### 第 3 层：超时

- Unix/主线程：SIGALRM 在 `exec_timeout - 2` 秒触发，在 worker 内部干净地
  抛出 ExecutionTimeout
- 父进程侧：轮询管道；若在操作超时内无响应则发送 SIGKILL
- 杀死后：worker 重启（全新会话，所有几何丢失）

### 已知缺口

| 缺口 | 严重性 | 缓解措施 |
|-----|----------|------------|
| 内存耗尽（`[0]*10**10`） | 中 | 操作系统 OOM killer |
| 超时会让 namespace 变脏 | 低 | 调用方必须 reset() |
| build123d 内部实现可调用 open/subprocess | 低 | os/subprocess 的导入被阻断；攻击者需了解 API 内部 |
| 无 seccomp/容器隔离 | 开发环境低，不可信环境中 | 在部署层添加 |

---

## 工具

### execute

三层安全 → 编译 → 捕获 stdout/stderr → exec → 自动检测形状 →
返回输出 + 自动诊断（若没有 stdout 且创建了新形状，则含体积、面数、包围盒）。

### render_view

两种后端：

- **PNG**：VTK 光栅（800×600）。在无头 Linux 上启动 Xvfb。对形状做细分，
  构建 VTK polydata，可选在网格包围盒中点处应用裁剪平面，从方向预设 +
  方位角/仰角设置相机，Phong 着色。
- **SVG**：build123d ExportSVG（HLR 投影）。可见边为实线，隐藏边为虚线。
  裁剪平面在投影前分割形状。

若 PNG 失败，会自动回退到 SVG，并在响应中带一个 error 键。对象颜色：
用户以 `"name:color"` 指定，或从调色板自动分配。

**路径安全：** `save_to` 由 `safe_output_path()` 校验 —— 阻断符号链接逃逸和
`..` 遍历，限制在 cwd / tempdir / /tmp 内。

### measure

查询：`bounding_box`、`volume`、`area`、`topology`、`min_wall_thickness`、
`clearance`、`summary`。

`min_wall_thickness` 从每个面中心沿其内法线向内做射线投射；返回最小距离。
`clearance` 使用 OCCT 的 `distance_to()`。二者都需要命名对象，或回退到
current_shape。

### export

格式：`step`、`stl`、`step,stl`。`object_name=""` → current_shape；
`object_name="*"` → 所有命名对象的 Compound（装配体导出）。

STL 使用自定义二进制写入器（细分 + struct.pack），而非 build123d 的 Mesher ——
这是为规避复杂形状上 Lib3MF 校验失败而有意为之的变通方案。

### interference

对两个命名形状做布尔相交。体积阈值 1×10⁻⁶ mm³，用于抑制浮点噪声。
返回 `{interferes, volume, bounds}`。

### library 工具

`search_library`：扫描 .py 文件，用 AST `literal_eval` 提取 `PART_INFO` 字典
（不 exec）。以 mtime 跟踪缓存；任一文件或目录变化时自动重扫。

`load_part`：在与 execute() 相同的安全检查下，于隔离命名空间中执行零件文件，
调用 `make(**params)`，并通过 show() 注册结果。

### authoring 工具

`validate_code`：只做语法 + 安全检查而不执行。返回被阻断的导入、危险调用
以及警告（未导入 build123d、未调用 result/show）。

`repair_hints`：对错误消息做正则模式匹配。覆盖 NoneType、Location 语法、
fillet 边选择、缺少导入、退化形状、ExecutionTimeout。仅供参考。

`退役几何比较`：按体积、拓扑、包围盒、中心偏移距离比较两个命名对象，
外加一个局部化表面偏差 diff（在何处几何发生了变化，配以精确布尔量级的
度量 —— 表面位移 + 增加/移除的体积 —— 在子进程中有界执行）。

`diff_snapshot`：按体积差、拓扑差、增加/移除的对象比较两个快照
（或一个快照与当前状态）。返回文本或 JSON。

`design_audit`：展示会话程序的顶层数值参数（Θ），并对每个参数做 ±ε 扰动，
重新运行有效性门禁，以标记那些微小改动就会使实体坍塌的 *脆弱* 参数
（Arko-T 设计状态鲁棒性）。重建 + 门禁循环在硬性有界的子进程中运行。

---

## 测试覆盖

```
tests/test_tools.py    — 116 项测试；核心工具、安全、状态、边界情况
tests/test_outcomes.py —  65 项测试；多步工作流、MCP 线协议（stdio）
tests/test_library.py  —  17 项测试；扫描、搜索、load_part、mtime、安全
```

全部 198 项通过。74% 行覆盖率。测试使用全新的 Session fixture 以保证隔离。
以结果为导向：验证几何数值，而非仅"无异常"。端到端 MCP stdio 往返测试见
test_outcomes.py。

**覆盖缺口（约 26%）：** 工具中的罕见异常路径、部分渲染边界情况
（基于坐标的裁剪）、零件库中格式错误的 PART_INFO、Windows 专有路径。

---

## 配置

CLI 标志及等价的环境变量：

| 标志 | 环境变量 | 作用 |
|------|---------|--------|
| `--library PATH` | `BUILD123D_PART_LIBRARY` | 启用零件库 |
| `--allow-all-imports` | `BUILD123D_ALLOW_ALL_IMPORTS=1` | 禁用导入白名单 |

超时值在 WorkerSession 中硬编码。exec_timeout 传给 Session（默认 30s）；
render/export/measure 超时是 worker.py 中的常量。

---

## 代码质量说明

### 值得解决的问题

1. ~~**快照存储的是引用而非深拷贝。**~~ **已在 PR #61 修复。** `save_snapshot()`
   现在在存储每个形状前调用 `copy.copy()`。

2. ~~**超时线程清理。**~~ **已在 PR #61 修复。** `exec()` 成功后立即取消 SIGALRM
   （在 exec 后的形状检测之前）；`TemporaryDirectory(ignore_cleanup_errors=True)`
   在 PNG 和 SVG 渲染路径中都防止了文件锁异常向外传播。

3. **类型提示稀疏。** 各工具中的 `session` 参数未标注类型。一个 `SessionLike`
   Protocol 可让 mypy 在不与具体类耦合的情况下，针对接口验证所有工具。
   追踪于 issue #60。

4. ~~**`health_check` 报告 `"bytes": len(png)`**~~ **已在 PR #61 修复。**
   元组解包为 `img_bytes, _warnings`；字节数现在正确反映 PNG 大小。

5. ~~**渲染回退的 UX。**~~ **已在 PR #61 修复。** 在 PNG→SVG 回退响应中增加了
   `"format": "svg"` 键，使客户端知道返回的是什么内容类型。

### 非问题

- 字典插入顺序稳定（Python 3.7+），因此对象渲染顺序是确定性的。
- `export(..., object_name="*")` 的 Compound 创建在实践中可行；类型不安全
  但无实际风险。
- 自定义 STL 写入器已有文档记录且是有意为之。

---

## 依赖

| 包 | 作用 |
|---------|------|
| `mcp` | FastMCP 协议框架 |
| `build123d` | CAD 几何（基于 OCCT） |
| `pyvista` | 用于 PNG 渲染的 VTK 封装 |
| `bd_warehouse` | build123d 标准件 |
| `OCP`（经由 build123d） | OpenCascade Python 绑定 |

要求 Python 3.10–3.12（3.13+ 尚未获得 VTK/OCP wheel 支持）。在无头 Linux 上，
会为 PNG 渲染自动启动 Xvfb。

---

## 总结

build123d-mcp 是一个工程良好、可投入生产的 MCP 服务器。三层安全模型、
事务化状态回滚以及子进程隔离是最值得注意的架构优势。测试套件全面且以结果
为导向，而非重度依赖 mock。

主要的实际限制是：内存耗尽不受限，超时会让 namespace 变脏（需要调用方自律），
以及 Windows 失去了 SIGALRM 的提前超时行为。快照现已深拷贝形状（PR #61）。
对于可信开发环境，这些都不是阻塞项。对于不可信输入，请在部署层添加容器或
seccomp 隔离。

剩下唯一的代码质量项是各工具函数类型提示稀疏（issue #60，第 3 条）：
增加一个 `SessionLike` Protocol 可让 mypy 针对会话接口验证所有工具实现。
