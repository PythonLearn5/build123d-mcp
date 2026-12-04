# 部署文档 — 局域网服务器（Ubuntu · HTTP 传输）

> 本文以局域网服务器 **192.168.15.110**（Ubuntu）为例，说明如何把 build123d-mcp
> 以**原生进程 + systemd 服务**的方式常驻运行，并通过 **HTTP 传输**供局域网内的
> AI 客户端接入。**不使用 Docker。**
>
> 相关文档：
> - [项目总览](project-overview.md) — 定位与使用方式
> - [架构文档](architecture.md) — 传输模式与进程模型（§3、§8）
> - [安全模型](../security.md) — 沙箱与信任边界
> - [Live Viewer](live-viewer.md) — 实时查看器（POSIX）

---

## 1. 部署目标与拓扑

| 项 | 取值（示例） |
|---|---|
| 服务器地址 | `192.168.15.110`（Ubuntu 22.04/24.04） |
| 传输模式 | HTTP（`--transport http`） |
| 监听端口 | `8000` |
| 接入地址 | `http://192.168.15.110:8000/mcp` |
| 常驻方式 | systemd 服务（开机自启、崩溃自动重启） |
| 运行用户 | 专用用户 `b123d` |
| 工作目录 | `/srv/build123d`（STEP/STL 等导出文件落盘） |

```
┌─────────────────── 局域网 192.168.15.0/24 ───────────────────┐
│                                                              │
│  AI 客户端 A            AI 客户端 B                            │
│  (Claude Code/          (VS Code/Cursor)                      │
│   Cursor ...)                                                 │
│        │   HTTP (streamable)   │                             │
│        └──────────┬───────────┘                              │
│                   ▼                                           │
│        192.168.15.110:8000/mcp                               │
│        ┌──────────────────────────────────────────┐          │
│        │  build123d-mcp (systemd 服务)              │          │
│        │  服务器进程 ── 1..N 个 Worker 子进程(OCC)  │          │
│        └──────────────────────────────────────────┘          │
└──────────────────────────────────────────────────────────────┘
```

> **重要前置认知**：HTTP 模式**没有内建认证**，且暴露一个可执行代码的工具面。
> 请仅在**受信任的局域网**内使用；若需对不可信网络开放，必须在前面加认证网关 /
> 反向代理（见 §11）。

---

## 2. 前置条件

- Ubuntu 22.04 / 24.04，具备 `sudo` 权限。
- 服务器可访问 PyPI（或已准备离线 wheel）。
- 端口 `8000` 未被占用，且已在防火墙放行（见 §8）。
- 硬件建议：
  - **内存 ≥ 4 GB**。每个 CAD 会话对应一个加载了 OCC 内核的 Worker 子进程，
    常驻内存数百 MB；`--max-sessions` 按可用内存设定。
  - 磁盘：预留导出文件空间即可。

---

## 3. 步骤一：安装系统渲染依赖

`render_view`（VTK）在无显示器服务器上需要一组图形库，先安装：

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    libegl1 libgl1 libsm6 libxext6 libxrender1
```

这些是 VTK 无头光栅化所需的运行时库；缺失会导致 `render_view` 渲染失败。

---

## 4. 步骤二：创建运行用户与目录

```bash
# 创建专用用户（带 home 目录）
sudo useradd --create-home --shell /bin/bash b123d

# 创建工作目录并授权
sudo mkdir -p /srv/build123d
sudo chown b123d:b123d /srv/build123d
```

用专用用户运行，便于隔离文件权限与做资源限制。

---

## 5. 步骤三：安装 uv 与 build123d-mcp

以 `b123d` 用户安装（`-H` 确保 `HOME` 指向该用户）：

```bash
# 安装 uv
sudo -u b123d -H bash -lc 'curl -LsSf https://astral.sh/uv/install.sh | sh'

# 安装带 HTTP 传输（uvicorn）的 build123d-mcp
sudo -u b123d -H bash -lc 'uv tool install --python 3.12 "build123d-mcp[http]"'

# 验证（可执行文件位于 /home/b123d/.local/bin/build123d-mcp）
sudo -u b123d -H bash -lc 'build123d-mcp --version'
```

说明：

- `[http]` 额外依赖提供 HTTP 传输所需的 `uvicorn`；不装它就无法使用 `--transport http`。
- Python 3.11–3.14 均受支持，示例固定 3.12；`uv` 会在缺失时自动下载。
- 如需部署源码仓库的某个版本（而非 PyPI 最新），改为在 checkout 内执行
  `uv tool install --python 3.12 ".[http]"`。

---

## 6. 步骤四：手动试运行（先验证再常驻）

在写 systemd 之前，先以前台方式确认配置正确（以 `b123d` 用户运行）：

```bash
sudo -u b123d -H bash -lc 'cd /srv/build123d && \
  BUILD123D_TRANSPORT=http \
  BUILD123D_HOST=0.0.0.0 \
  BUILD123D_PORT=8000 \
  BUILD123D_ALLOWED_HOSTS="192.168.15.110,192.168.15.110:*" \
  BUILD123D_ALLOWED_ORIGINS="http://192.168.15.110:8000" \
  build123d-mcp'
```

### 6.1 为什么必须设置 `ALLOWED_HOSTS`

HTTP 传输默认启用 MCP SDK 的 **DNS-rebinding 防护**：仅接受 Host 头为
`127.0.0.1` / `localhost` / `::1` 的请求，**无论 `--host` 绑定成什么**。用
`192.168.15.110` 访问时，Host 头是 `192.168.15.110:8000`，不在默认白名单里，
会被拒绝。因此要把该地址显式追加进白名单：

- `192.168.15.110`：匹配默认端口（80/443）。
- `192.168.15.110:*`：匹配任意端口，**覆盖本例的 `:8000`**。

两者通常都列出。`--allowed-origins` 只对**浏览器类客户端**生效；非浏览器客户端
可省略，但列出更省事（条目须带 `scheme://`）。约定：本地回环默认项**始终保留**，
不会被子级条目替换。

### 6.2 冒烟测试

在**另一台**局域网机器上：

```bash
curl -i http://192.168.15.110:8000/mcp
```

只要返回的是 **MCP 协议层错误**（如 `400`/`406` 一类，而**不是**连接被拒绝或超时），
就说明服务已在监听。真正的端到端验证用 §10 的 MCP 客户端。

确认无误后 `Ctrl+C` 退出前台进程，进入下一步常驻配置。

---

## 7. 步骤五：配置 systemd 常驻服务

创建 `/etc/systemd/system/build123d-mcp.service`：

```ini
[Unit]
Description=build123d-mcp (MCP CAD server, HTTP transport)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=b123d
Group=b123d
WorkingDirectory=/srv/build123d

# 传输与监听
Environment=BUILD123D_TRANSPORT=http
Environment=BUILD123D_HOST=0.0.0.0
Environment=BUILD123D_PORT=8000

# DNS-rebinding 白名单（追加到 localhost 默认项）
Environment=BUILD123D_ALLOWED_HOSTS=192.168.15.110,192.168.15.110:*
Environment=BUILD123D_ALLOWED_ORIGINS=http://192.168.15.110:8000

# 会话与超时
Environment=BUILD123D_MAX_SESSIONS=4
Environment=BUILD123D_SESSION_IDLE_TIMEOUT=3600
Environment=BUILD123D_EXEC_TIMEOUT=120

ExecStart=/home/b123d/.local/bin/build123d-mcp

Restart=always
RestartSec=3

# 可选：进程级资源上限（Linux 生效）
# MemoryMax=6G
# CPUQuota=200%

[Install]
WantedBy=multi-user.target
```

启用并启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now build123d-mcp
sudo systemctl status build123d-mcp
```

查看日志（含启动时的单会话告警，见 §11）：

```bash
journalctl -u build123d-mcp -f
```

> **文件落盘位置**：`WorkingDirectory=/srv/build123d`，该目录（进程 cwd）默认就在
> 读写白名单内，导出的 STEP/STL 会落在此目录。若还需访问其他目录，追加
> `Environment=BUILD123D_ALLOWED_ROOTS=/srv/build123d/shared`（多个根用 `:` 分隔）。

---

## 8. 步骤六：防火墙放行

仅放行本网段访问 `8000`（推荐，最小暴露面）：

```bash
sudo ufw allow from 192.168.15.0/24 to any port 8000 proto tcp
sudo ufw status
```

若不用 `ufw`，用 `iptables`/`nftables` 做等价规则；云主机还需在安全组放行。

---

## 9. 步骤七：客户端接入

接入地址统一为 `http://192.168.15.110:8000/mcp`。常见客户端配置示例：

**Claude Code（CLI）**

```bash
claude mcp add --transport http build123d-mcp http://192.168.15.110:8000/mcp
```

**VS Code（`.vscode/mcp.json` 或用户设置）**

```json
{
  "servers": {
    "build123d-mcp": {
      "type": "http",
      "url": "http://192.168.15.110:8000/mcp"
    }
  }
}
```

**Cursor（`~/.cursor/mcp.json`）**

```json
{
  "mcpServers": {
    "build123d-mcp": {
      "url": "http://192.168.15.110:8000/mcp"
    }
  }
}
```

> 不同客户端对远程 MCP 的字段名可能略有差异，以客户端文档为准；核心是**一个指向
> `/mcp` 的 URL**。

### 9.1 多客户端隔离（可选）

默认所有客户端**共享一个 CAD 会话**（同一命名空间）——适合单人使用。若要让多个
客户端各自独立，需同时满足两点：

1. 服务端设置 `BUILD123D_MAX_SESSIONS` > 1（本例已设 `4`）。
2. 客户端为每个用户携带 `Mcp-Cad-Session` 头，值为稳定的句柄（如用户名）。

VS Code 示例：

```json
{
  "servers": {
    "build123d-mcp": {
      "type": "http",
      "url": "http://192.168.15.110:8000/mcp",
      "headers": { "Mcp-Cad-Session": "alice" }
    }
  }
}
```

句柄由**外部**提供（网关或静态配置），服务端首次见到即在容量内创建、空闲超时后
回收。服务端**不认证**句柄，勿把句柄当作口令。

---

## 10. 验证与健康检查

- 服务状态：`systemctl status build123d-mcp`
- 日志：`journalctl -u build123d-mcp -f`
- 端到端：在客户端连接后，让助手调用 MCP 的 `health_check` 工具，应返回成功。

---

## 11. 安全加固要点

| 项 | 建议 |
|---|---|
| 网络暴露 | 仅限受信任局域网；对外须加认证网关 / 反代，勿直接暴露 8000 |
| 沙箱 | **保持默认开启**。不要在生产服务上加 `--no-sandbox` 或 `--allow-all-imports` |
| 会话容量 | `BUILD123D_MAX_SESSIONS` 按内存设定，避免子进程无上限膨胀 |
| 空闲回收 | 设 `BUILD123D_SESSION_IDLE_TIMEOUT`（默认 3600 秒）及时回收子进程 |
| 执行超时 | `BUILD123D_EXEC_TIMEOUT`（默认 120 秒）防止死循环占用 |
| 文件边界 | 仅授权必要目录；导出仅落到 `/srv/build123d` |
| 资源上限 | systemd `MemoryMax` / `CPUQuota` 或 `--memory-limit-mb`、`--cpu-limit-s`（Linux 生效） |
| 句柄 | `Mcp-Cad-Session` 只是命名空间标识，非认证，勿复用为凭证 |

> 启动日志会打印单共享会话告警。这是**预期提示**：单用户部署可忽略；多用户场景
> 请按 §9.1 配置 `max-sessions` + 句柄。

---

## 12. 运维

**升级**

```bash
sudo -u b123d -H bash -lc 'uv tool upgrade build123d-mcp'
sudo systemctl restart build123d-mcp
```

**改配置**：编辑 service 文件的 `Environment=`，然后
`sudo systemctl daemon-reload && sudo systemctl restart build123d-mcp`。

**常见问题**

| 现象 | 原因 / 处理 |
|---|---|
| 客户端报 `Invalid Host header` / 连接被拒 | Host 头不在白名单。确认 `BUILD123D_ALLOWED_HOSTS` 含 `192.168.15.110:*` |
| 客户端报 Origin 校验失败 | 浏览器类客户端：在 `BUILD123D_ALLOWED_ORIGINS` 加实际 Origin（带 `://`） |
| 局域网连不上、本机可连 | 防火墙未放行 8000，或服务绑定成了 `127.0.0.1`；确认 `BUILD123D_HOST=0.0.0.0` |
| 启动报 `Worker process failed to start` | 受限环境阻止创建子进程；确认为普通 systemd 环境，勿用严苛沙箱包装 |
| 服务被 OOM 杀死 | 降低 `BUILD123D_MAX_SESSIONS`，或设 `MemoryMax` 并扩容 |
| 渲染失败 | 缺图形库，回看 §3 |
| `--transport http` 报缺 uvicorn | 安装时漏了 `[http]` 额外依赖 |

---

## 13. 参数速查（环境变量 ↔ CLI）

| 环境变量 | 对应 CLI | 默认 | 说明 |
|---|---|---|---|
| `BUILD123D_TRANSPORT` | `--transport` | `stdio` | 设 `http` 走局域网接入 |
| `BUILD123D_HOST` | `--host` | `127.0.0.1` | 对外服务设 `0.0.0.0` |
| `BUILD123D_PORT` | `--port` | `8000` | 监听端口 |
| `BUILD123D_ALLOWED_HOSTS` | `--allowed-hosts` | 空 | 追加 Host 白名单（DNS-rebinding 防护） |
| `BUILD123D_ALLOWED_ORIGINS` | `--allowed-origins` | 空 | 追加 Origin 白名单（浏览器客户端） |
| `BUILD123D_MAX_SESSIONS` | `--max-sessions` | `1` | >1 时按 `Mcp-Cad-Session` 头隔离会话 |
| `BUILD123D_SESSION_IDLE_TIMEOUT` | `--session-idle-timeout` | `3600` | 空闲回收秒数，`0` 表示不回收 |
| `BUILD123D_EXEC_TIMEOUT` | `--exec-timeout` | `120` | 单次 `execute()` 超时秒数 |
| `BUILD123D_MEMORY_LIMIT_MB` | `--memory-limit-mb` | 无 | Worker 堆/数据段上限（POSIX） |
| `BUILD123D_CPU_LIMIT_S` | `--cpu-limit-s` | 无 | Worker CPU 时间上限（POSIX） |
| `BUILD123D_ALLOWED_ROOTS` | — | cwd/tmp | 文件读写额外授权根，`:` 分隔 |
| `BUILD123D_PART_LIBRARY` | `--library` | 空 | 自定义零件库目录 |
| `BUILD123D_ALLOW_ALL` | `--allow-all` | 关 | 关闭 Host/Origin 校验，**仅限可信网关之后** |
| `BUILD123D_NO_SANDBOX` | `--no-sandbox` | 关 | 关闭全部沙箱，**危险，勿在生产使用** |

完整参数见 `build123d-mcp --help` 与 [架构文档](architecture.md)。

---

## 14. 一句话总结

在 Ubuntu 服务器上，用专用用户经 `uv tool install "build123d-mcp[http]"` 安装，
配好图形渲染库，把 `--transport http --host 0.0.0.0 --port 8000` 连同
`192.168.15.110` 的 Host/Origin 白名单写进 systemd 服务常驻；局域网客户端以
`http://192.168.15.110:8000/mcp` 接入，多用户再加 `--max-sessions` 与
`Mcp-Cad-Session` 头。**务必仅在受信任局域网内使用，对外须加认证网关。**
