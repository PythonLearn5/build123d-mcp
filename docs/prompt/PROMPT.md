# 会话提示词 — build123d-mcp

> **历史文档 — 不再维护。** 这是用于启动本项目的最初 kickoff 提示词（按 `SPEC.md` 实现、五个工具、SVG 渲染）。它仅作为项目起源的记录保留；它并不描述当前的服务器——后者现在已有 37 个工具，并采用 pyvista/VTK 渲染路径。要了解当前系统，请阅读 `README.md`（安装配置）、`llms.md`（权威工具参考）以及 `default_prompt.md`（驱动在线服务器的系统提示词）。仍然适用的设计伙伴准则见 `CLAUDE.md`。

## 我们在构建什么

一个 MCP（Model Context Protocol）服务器，封装了 build123d——一个 Python CAD 库。目标是让 AI 助手能够交互式地构建三维几何体——调用工具来创建几何、渲染视图、测量尺寸、导出文件——而不是盲写完整脚本。

## 仓库

https://github.com/pzfreo/build123d-mcp

仓库中已包含：
- `README.md` — 项目概览
- `SPEC.md` — 完整规格说明（请先阅读这个）

## 你的任务

按 `SPEC.md` 实现该服务器。关键点：

- 使用官方 `mcp` Python SDK（PyPI：`mcp`）
- stdio 传输（不是 HTTP）
- 有状态会话——跨工具调用保持持久的 build123d 命名空间
- 五个工具：`execute`、`render_view`、`measure`、`export`、`reset`
- 对于 `render_view`，v1 版本使用 build123d 的 `export_svg`——以文本形式返回 SVG
  内容（MCP image/svg 或纯文本）。不要尝试三维渲染。
- 遵循 `SPEC.md` 中的文件结构

## 约束

- 遵循本仓库中的 CLAUDE.md 准则（简洁优先、不添加臆测性功能、
  外科手术式改动）
- 为每个工具编写测试
- 实现完成后，在报告完成前，先验证服务器能够启动且工具可调用

## 完成的定义

- 服务器启动无错误
- 五个工具均已注册且可调用
- `execute` 在调用之间正确持久化状态
- `render_view` 能对简单测试形状返回 SVG
- `measure` 能对已知形状返回正确的包围盒
- `export` 写出有效的 STEP 文件
- `reset` 清空会话状态
- 测试通过
