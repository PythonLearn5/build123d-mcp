# 可行性：面向 build123d 的 WASM + Python 沙箱

**状态：** 仅为评估 —— 无实现。
**背景：** [Simon Willison，"Running Python code in a sandbox with MicroPython and WASM"](https://simonwillison.net/2026/Jun/6/micropython-in-a-sandbox/)（2026 年 6 月 6 日），宣布 [`micropython-wasm`](https://github.com/simonw/micropython-wasm) alpha 包。

> **更正说明。** 本文档的早期版本声称，在 WASM Python 中运行 build123d 是 *绝对不可能的*，
> 理由是 OCP/OpenCASCADE 和 numpy 都是 C 扩展。该推理 **仅对 MicroPython 成立**。它在一般情况
> 下是 **错误的**：Pyodide（WASM 上的完整 CPython）能加载编译为 WASM 的 C 扩展，且
> OCP/OpenCASCADE 已被移植 —— **build123d 今天就能在 Pyodide+WASM 中运行**。本文档是更正后的评估。

## 结论

- **Simon 的 `micropython-wasm`（文章中的工具）：无法运行 build123d。** MicroPython 没有
  CPython C-API / pybind11 ABI，因此无法加载 OCP、OpenCASCADE 或 numpy。
- **Pyodide + `OCP.wasm`：*能* 运行 build123d，且今天已在交付的项目中如此运行。** 这是一条真实的
  WASM+Python 路径，此前被错误地否定了。
- **它是否是 *更强* 的沙箱，则是一个单独的问题。** 真正的隔离边界是宿主运行时的能力模型
  （Deno / WASI），**而非** Pyodide 本身 —— Pyodide 存在活跃的沙箱逃逸严重 CVE。采纳它是一个
  大型的重新平台化，且会带来显著损失（VTK 渲染、文件 I/O），其隔离强度大致与用 OS 原语把现有
  CPython worker 限制住相当。

---

## 1. MicroPython-wasm：仍然不行

build123d 的依赖链是：

```
build123d  →  OCP (pybind11 bindings)  →  OpenCASCADE (libTK*.so, C++)  +  numpy (C ext)
```

MicroPython-WASM 运行一个精简的解释器，**没有 CPython C-API、没有 pybind11 ABI，也无法 `dlopen`
原生库**。它无法 `import OCP` 或 `import numpy`。`security.py` 已经把 OCP 当作一种特殊的
C 扩展情形处理（`OCP_ALLOWLIST`），其传递性检查器会在非 `.py` 模块处放弃。对 MicroPython 而言
具体来说，这道 ABI 墙是真实存在的。

Simon 的工具针对的是 **纯 Python 插件逻辑**（他的例子："抓取 JSON → 重排为字典列表 → 插入行"），
这恰与 build123d 的 C++ 内核工作负载相反。

## 2. Pyodide 不同 —— 且 OCP.wasm 已经存在

Pyodide 是 **编译为 WASM（Emscripten）的完整 CPython**，且 **能加载编译为 WASM 的 C 扩展**
—— 这就是 numpy/scipy 在浏览器中运行的方式。关键在于，CAD 内核已被移植：

- **[`Yeicor/OCP.wasm`](https://github.com/Yeicor/OCP.wasm)** —— 通过 Pyodide 把 OCP + OpenCASCADE
  （以及 lib3mf）移植到 WASM。build123d 可在浏览器的 Pyodide REPL 中运行。
- **`build123d-sandbox`** 和 **[yet-another-cad-viewer](https://github.com/yeicor-3d/yet-another-cad-viewer)**
  —— 通过 Pyodide+WASM 完全在客户端运行 build123d 的已交付 Web 应用。
- 上游跟踪于 [CadQuery Discussion #1876](https://github.com/CadQuery/cadquery/discussions/1876)。

所以"build123d 无法在 WASM Python 中运行"是 **错误的**。早先那种绝对化的断言，把 MicroPython 的
局限与 WASM-Python 整体混为一谈了。

## 3. 对 *本项目* 而言要紧的那些坑

**a. Pyodide 是浏览器/Node 原生的（Emscripten），而非服务端 WASI/wasmtime。** OCP.wasm 在浏览器中
运行，或在 Node/Deno 下运行 —— *并非* Simon 文章所讲的那种 wasmtime 模型。Simon 明确拒绝了把
Pyodide 用于服务端（"只能在浏览器或 Node.js 中运行"），这正是他构建 micropython-wasm 的 *原因*。
要在服务端使用 OCP.wasm，你需要在 **Deno 下运行 Pyodide**（见 [Simon 的 TIL](https://til.simonwillison.net/deno/pyodide-sandbox)）
或 Node。

**b. Pyodide 本身不是安全边界 —— 且存在活跃的严重逃逸。** 这是最关键的一点：

- **CVE-2026-5752（CVSS 9.3）：Pyodide 沙箱逃逸 → root 命令执行**（报告称未修补）。
- Grist 的 Pyodide-formula 沙箱逃逸（"Cellbreak"，Cyera Research）。
- **`langchain-sandbox`** —— 经典的"Deno 下的 Pyodide"服务端沙箱 —— 已 **于 2026 年 1 月归档，
  "不再维护"**，建议改用托管的沙箱 API。它自己的文档指出 *"实际的安全保证取决于 …… Deno 权限。"*

换言之，**Deno（或某个 WASI 运行时）的能力模型才是那道墙，而不是 Pyodide。** "通过 WASM+Python
获得更强沙箱" 解码后就是 "在一个拒绝网络/文件系统能力的宿主下运行 WASM Python" —— 这与你可以施加
在现有 CPython worker 上的外层边界限制，是同 *一种类* 的。

**c. 重新平台化的成本很大，且专门砸在 build123d-mcp 上：**

- 替换后端：CPython 子进程 → Deno 下的 Pyodide，带 JS↔Python↔WASM 的编组（marshaling）。
- **没有 VTK**（该移植是 `cadquery-ocp-novtk`）。`tools/render.py` 基于 pyvista/VTK，
  **将无法工作** —— 渲染必须改为经网格导出 + JS/three.js 查看器重做。
- **Pyodide 沙箱模型不支持文件访问** —— `export`、`import_cad_file` 必须经虚拟 FS 重新打通。
- 50–70 MB 的 WASM 载荷、数秒的启动延迟、Pyodide 版本滞后，且 OCP.wasm 在很大程度上是一个
  未充分测试的部分移植。

## 4. 现有架构已经完成了外层边界的部分

`security.md` 的首要加固建议 —— *"把每次 execute() 调用放到子进程中运行 …… 超时则硬杀死"* ——
已在 `worker.py` 中实现：一个 `spawn` 上下文的子进程持有 `Session`，通过 `Pipe` 通信，并在超时时被
`SIGKILL`（`WorkerSession._call`）。这在结构上正是 Simon 所描述要构建的那种持久会话模式。

由于 *两种* 路径（Deno 下的 Pyodide 与 OS 受限子进程）真正的隔离都来自 **外层能力层**，所以更便宜、
更低风险的收益是限制现有 worker，而非重新平台化到 WASM。

---

## 对比

| 方案 | 能运行 build123d？ | 更强的沙箱？ | 成本 |
|---|---|---|---|
| **MicroPython-wasm**（Simon 的工具，文章所述） | **不能** —— 不支持 C 扩展 | 不适用 | 不适用 |
| **Deno/WASI 下的 Pyodide + OCP.wasm** | **能**（真实、已交付） | 相对 *今天* 的配置更强（拒绝网络/FS）—— 但边界是 Deno/WASI 而非 Pyodide，后者有 CVSS-9.3 逃逸 | **大型** 重新平台化；失去 VTK 渲染 + 文件 I/O；参考工具链不再维护 |
| **当前 CPython worker + OS 限制**（container / seccomp / `RLIMIT_AS`） | 能（不变） | 隔离强度相当 | **小**，契合现有 `worker.py` |

## 建议

1. **不要为 build123d 去搞 MicroPython-wasm** —— 它无法加载内核。
2. **把 Pyodide + OCP.wasm 视为一个真实但重大的选项**，主要在一个 *浏览器原生、零安装* 部署本身
   就是目标时才值得（如在 build123d-sandbox 中）。作为纯服务端加固手段，它成本高昂，且依赖一个
   带有活跃严重 CVE 和不再维护的参考工具链的技术栈。
3. **ROI 最高的加固（与 WASM 无关）：** 限制现有 worker —— 在 `worker_main` 中
   `resource.setrlimit(RLIMIT_AS)` 以封堵无界内存 DoS（`security.md` 中那个最易触发的缺口），
   再针对文件系统/网络面可选地加上 container/seccomp/`--network none`。在每一种方案里，真正的隔离
   都在这里，而工程成本只是其中一小部分。
