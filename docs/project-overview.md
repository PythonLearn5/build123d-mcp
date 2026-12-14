# 项目总览

## 这是什么

build123d-mcp 是一个 **MCP（Model Context Protocol）服务器**，封装了
[build123d](https://github.com/gumyr/build123d) Python CAD 库。它让 AI 助手
（Claude、Cursor、VS Code Copilot、Cline 等）能够通过 MCP 协议交互式地创建、
修改、测量和导出 3D CAD 模型。

**核心定位**：它不是独立的聊天机器人或 CAD 程序，而是一个 CAD 工具箱——AI 助手
调用它来完成具体的建模操作，就像调用一个函数库。

## 解决什么问题

传统 AI 生成 CAD 代码的方式是一次性生成整个脚本，然后盲目执行。这种方式的问题：

- 生成的脚本经常有语法错误或逻辑错误
- 无法在中间步骤检查几何是否正确
- 错误难以定位和修复

build123d-mcp 的方案是 **增量构建 + 实时验证**：

1. 一步构建一个特征
2. 每步之后渲染或测量验证
3. 导出前运行有效性检查
4. 出错时检查 `last_error` 并修复

## 架构概述

```
┌─────────────┐     MCP (stdio/http)     ┌──────────────────┐
│  AI 应用     │ ◄──────────────────────► │  build123d-mcp   │
│  Claude/     │    工具调用 + 资源读取     │   服务器进程       │
│  Cursor/     │                           │                  │
│  VS Code     │                           │  ┌────────────┐  │
└─────────────┘                           │  │ MCP Server  │  │
                                          │  │  (工具注册)  │  │
                                          │  └─────┬──────┘  │
                                          │        │          │
                                          │  ┌─────▼──────┐  │
                                          │  │  Session   │  │
                                          │  │ (持久命名空间)│  │
                                          │  └─────┬──────┘  │
                                          │        │          │
                                          │  ┌─────▼──────┐  │
                                          │  │  Worker    │  │
                                          │  │  子进程     │  │
                                          │  │ (OCC/build123d)│
                                          │  └────────────┘  │
                                          └──────────────────┘
```

### 关键设计决策

| 决策 | 说明 |
|------|------|
| **Worker 子进程隔离** | OCC（OpenCascade）内核在独立子进程中运行，崩溃不影响服务器；支持 SIGKILL 超时控制 |
| **持久会话** | 所有工具调用共享一个 Python 命名空间，变量和形状跨调用保持，支持增量构建 |
| **三层安全沙箱** | AST 检查（阻止危险导入/调用）+ 受限 builtins（移除 open/eval/exec）+ 执行超时 |
| **InProcessSession 降级模式** | 当 MCP 宿主阻止子进程创建时（如 Windows 沙盒环境），回退到进程内运行 |

## 工作流程

典型的一次 CAD 建模会话：

```
用户: "做一个 60×40×6mm 安装板，两个 5mm 通孔间距 40mm"

AI 助手:
  1. execute("from build123d import *\nresult = Box(60,40,6)")     → 创建基础板
  2. measure()                                                      → 验证尺寸
  3. execute("... Cylinder(2.5,20,mode=Mode.SUBTRACT) ...")        → 减去两个孔
  4. measure()                                                      → 验证体积变化
  5. render_view(direction="iso")                                   → 渲染预览
  6. validate()                                                     → 有效性检查
  7. export("plate.step", format="step")                            → 导出 STEP
  8. export("plate.stl", format="stl")                              → 导出 STL
```

## 传输模式

| 模式 | 适用场景 | 命令 |
|------|---------|------|
| **stdio**（默认） | 本地 AI 应用（Claude Code/Cursor/VS Code） | `build123d-mcp` |
| **http** | Web 部署、容器、远程访问 | `build123d-mcp --transport http` |

## 依赖技术栈

| 组件 | 技术 | 用途 |
|------|------|------|
| CAD 内核 | OpenCascade (OCP) | B-Rep 几何建模内核 |
| CAD 库 | build123d | Python CAD API |
| 渲染 | VTK | 3D 光栅化渲染 (PNG) |
| 线投影 | build123d HLR | 2D 工程图 (SVG/DXF) |
| MCP 协议 | mcp (Python SDK) | 工具/资源/Prompt 注册 |
| 标准件库 | bd_warehouse | 螺纹/紧固件/齿轮/轴承 |
| 可打印性分析 | augura | 3D 打印可行性检查 |

## 性能指标

在 [CADGenBench](https://huggingface.co/spaces/HuggingAI4Engineering/CADGenBench)
基准测试中（2026 年 6 月），使用 build123d-mcp 将同一模型的得分从 0.360 提升到
0.457，CAD 有效性从 88% 提升到 100%。

## 相关文档

- [项目结构](project-structure.md) — 目录布局、源码模块、关键文件
- [项目能力](capabilities.md) — 完整工具列表和能力详解
- [部署文档](deployment.md) — 两种接入模式（本地 stdio / Streamable HTTP）的部署与配置步骤
- [Live Viewer](live-viewer.md) — 实时 3D 查看器协议
- [完整工具参考](llms.md) — 面向 LLM 的工具 API 文档
