# build123d-mcp —— 规格说明

> **历史文档 —— 不再维护。** 本规格写于初始实现之前，仅作为原始设计意图的记录保留。代码库已远超本文所述：现在有 **37 个工具**（而非五个），渲染使用 pyvista/VTK 而非 SVG，服务器还增加了有效性门禁、缺陷定位、特征识别、可打印性分析、工程图纸/GD&T 支持、实时查看器、会话快照以及设计状态（`design_audit`）工具。**任何最新内容请以 `docs/llms.md`（权威工具参考）和 `README.md`（安装指南）为准** —— 请勿把下方工具清单或行为当作准确描述。

## 目的

一个封装 build123d 的 MCP 服务器，使 AI 助手能够交互式地构建、检查并迭代
3D CAD 几何。AI 调用工具来创建几何、渲染视图、检查尺寸并导出文件 ——
补全 AI 盲写脚本时所缺失的反馈闭环。

## 架构

### 传输

stdio —— MCP 客户端把服务器作为子进程启动，并通过 stdin/stdout 通信。
简单、无需网络，适合本地使用。

### 状态

服务器在多次工具调用之间在内存中维护一个持久的 build123d 会话。
一个全局 `BuildPart` 上下文（或等价物）保存当前模型。
每次 `execute` 调用都在该上下文中运行，从而支持增量构建。

`reset` 工具把会话清空回空状态。

### Python SDK

使用官方 `mcp` Python SDK（PyPI：`mcp`）。

---

## 工具（v1）

### `execute`

在持久会话中运行任意 build123d Python 代码。

- 输入：`code`（字符串）—— 要执行的 Python 源码
- 返回：stdout/stderr 输出，或执行失败时的错误信息
- 会话命名空间在多次调用之间持续存在

### `render_view`

渲染当前模型并返回图像。

- 输入：`direction`（字符串）—— 取值为 `top`、`front`、`side`、`iso` 之一
- 返回：PNG 图像（MCP image 内容类型）
- 使用 build123d 的 export 或 OCP viewer 生成图像

### `measure`

查询当前模型的几何信息。

- 输入：`query`（字符串）—— 取值为 `bounding_box` 之一
- 返回：含尺寸（x、y、z 范围与中心）的 JSON

### `export`

把当前模型导出到文件。

- 输入：`filename`（字符串）、`format`（字符串）—— `step` 或 `stl`
- 返回：含文件路径的确认信息

### `reset`

把当前会话清空到空状态。

- 无输入
- 返回：确认信息

---

## 渲染

build123d 没有内置的无头渲染器。可选方案：

- 使用 `export_svg` 做快速 2D 投影（简单、无依赖）
- 使用 pythonOCC/VTK 离屏渲染获得真正的 3D 视图（更复杂）
- 使用 `export_stl` 后再用无头工具渲染（例如 Blender CLI、trimesh）

v1 从 SVG 投影开始 —— 简单且无依赖。v2 再升级到 3D 渲染。

---

## 文件结构

```
build123d-mcp/
  server.py        # MCP 服务器入口
  session.py       # 持久 build123d 会话管理
  tools/
    execute.py
    render.py
    measure.py
    export.py
  requirements.txt
  README.md
```

---

## 要求

- Python 3.10+
- `mcp`（官方 MCP Python SDK）
- `build123d`

## 非目标（v1）

- 多会话支持
- 远程/HTTP 传输
- 历史记录/撤销
- 完整渲染（3D 着色视图）—— 目前仅 SVG 投影
