# 部署 — stdio 与 Streamable HTTP

> 本项目是基于开源版本修改、尚未发布的本地版本：所有安装/运行都指向**本地仓库路径**，
> 勿用 PyPI 上同名的 `build123d-mcp@latest`。

| 模式 | 传输 | 场景 | 服务器进程 |
|---|---|---|---|
| **stdio**（默认） | 标准输入输出 | 单机本地 | 客户端拉起的本地子进程 |
| **Streamable HTTP** | HTTP / ASGI | 局域网 / 远程 / 多人 | 常驻服务（systemd） |

> 相关：[项目总览](project-overview.md)、[架构文档](architecture.md)、[安全模型](security.md)、[Live Viewer](live-viewer.md)。

---

## 模式 A：stdio（单机，推荐）

前置：本机装 [uv](https://github.com/astral-sh/uv)（在 PATH 即可）+ 一个支持 MCP 的客户端。

1. 在本地仓库目录确认可启动（路径按实际替换）：

   ```bash
   uv run --directory "/data/build123d-mcp" --python 3.12 build123d-mcp --version
   ```

2. 把下面配置加进客户端（`args` 里的仓库路径改成实际路径）：

   ```json
   {
     "mcpServers": {
       "build123d-mcp": {
         "command": "uv",
         "args": ["run", "--directory", "/data/build123d-mcp", "--python", "3.12", "build123d-mcp"]
       }
     }
   }
   ```

   配置位置：Claude Code 项目 `.mcp.json` 或 `~/.claude/mcp.json`；Claude Desktop
   `~/.config/Claude/claude_desktop_config.json`；Cursor `~/.cursor/mcp.json`。

3. 重启客户端生效。

`uv run --directory` 始终用仓库当前代码——改完代码重启客户端即可，无需重新安装。

---

## 模式 B：Streamable HTTP（局域网 / 远程常驻）

下文以路径 `/data/build123d-mcp`、IP `192.168.15.110`、端口 `8796` 为例。
**前置**：`Ubuntu 22.04 / 24.04` + `sudo`；端口 `8796` 可用；内存 ≥ 4 GB（每个 CAD 会话对应一个
加载 OCC 的 Worker 子进程）。

### 1. 系统渲染依赖（无显示器服务器必需）

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends libegl1 libgl1 libsm6 libxext6 libxrender1
```

缺这些会导致 `render_view` 渲染失败。

### 2. 从本地仓库安装（带 HTTP 传输）

**方式 A：专用用户（推荐）**

```bash
sudo useradd --create-home --shell /bin/bash b123d
sudo -u b123d -H bash -lc 'curl -LsSf https://astral.sh/uv/install.sh | sh'
sudo -u b123d -H bash -lc 'uv tool install --python 3.12 "/data/build123d-mcp[http]"'
```

可执行文件位于 `/home/b123d/.local/bin/build123d-mcp`。

> **方式 B（直接用 root，不新建用户）**：去掉 `sudo -u b123d -H bash -lc '…'` 包裹，直接以 root
> 执行上面两条（若未装 uv，先 `curl -LsSf https://astral.sh/uv/install.sh | sh`，
> `export PATH="$HOME/.local/bin:$PATH"`）；可执行文件位于 `/root/.local/bin/build123d-mcp`。

> 从**本地仓库路径**安装，勿用 PyPI。`[http]` 提供 `uvicorn`，缺了无法用 `--transport http`。
> `uv tool install` 装的是快照，**改代码后要重跑 install**。

### 3. 前台试运行

```bash
sudo -u b123d -H bash -lc 'cd /data/build123d-mcp && \
  BUILD123D_TRANSPORT=http BUILD123D_HOST=0.0.0.0 BUILD123D_PORT=8796 \
  BUILD123D_ALLOWED_HOSTS="192.168.15.110,192.168.15.110:*" build123d-mcp'
```

> **方式 B**：去掉 `sudo -u b123d -H bash -lc '…'` 包裹，先 `export PATH="$HOME/.local/bin:$PATH"` 直接执行。

在**另一台**机器冒烟测试（返回 MCP 协议层错误即说明在监听，而非连接被拒）：

```bash
curl -i http://192.168.15.110:8796/mcp
```

确认无误后 `Ctrl+C`。

> **为什么必须配 `ALLOWED_HOSTS`**：HTTP 传输默认启用 DNS-rebinding 防护，只接受 Host 为
> `localhost` / `127.0.0.1` / `::1` 的请求，**与 `--host` 绑定无关**；用 IP 访问需显式加白名单，
> `:*` 表示匹配任意端口。

### 4. 常驻（systemd）

`/etc/systemd/system/build123d-mcp.service`：

```ini
[Unit]
Description=build123d-mcp (Streamable HTTP)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=b123d
Group=b123d
WorkingDirectory=/data/build123d-mcp

Environment=BUILD123D_TRANSPORT=http
Environment=BUILD123D_HOST=0.0.0.0
Environment=BUILD123D_PORT=8796
Environment=BUILD123D_ALLOWED_HOSTS=192.168.15.110,192.168.15.110:*
Environment=BUILD123D_MAX_SESSIONS=4
Environment=BUILD123D_SESSION_IDLE_TIMEOUT=3600
# 可选：额外读写授权根，多个用 : 分隔
# Environment=BUILD123D_ALLOWED_ROOTS=/data/build123d-mcp/shared

ExecStart=/home/b123d/.local/bin/build123d-mcp

Restart=always
RestartSec=3
# 可选：进程级资源上限
# MemoryMax=6G

[Install]
WantedBy=multi-user.target
```

```bash
sudo mkdir -p /data/build123d-mcp && sudo chown b123d:b123d /data/build123d-mcp
sudo systemctl daemon-reload
sudo systemctl enable --now build123d-mcp
journalctl -u build123d-mcp -f
```

> **方式 B**：`User/Group` 改 `root`、`ExecStart` 改 `/root/.local/bin/build123d-mcp`，`mkdir` 后
> 无需 `chown`。注意 `/root` 默认 `700`，**非 root 的 MCP 客户端无法执行其下文件**——此时改用方式 A。

导出文件落在 `WorkingDirectory`。

### 5. 防火墙

```bash
sudo ufw allow from 192.168.15.0/24 to any port 8796 proto tcp
```

### 6. 客户端接入

地址：`http://192.168.15.110:8796/mcp`。

```bash
claude mcp add --transport http build123d-mcp http://192.168.15.110:8796/mcp
```

```json
{ "mcpServers": { "build123d-mcp": { "url": "http://192.168.15.110:8796/mcp" } } }
```

> VS Code 用 `"servers"` + `"type": "http"`。
> 多客户端独立会话（可选）：服务端设 `BUILD123D_MAX_SESSIONS > 1`，客户端加 `Mcp-Cad-Session` 头
> （仅命名空间标识，**不是认证**）。

---

## 安全要点

- HTTP 模式**没有内建认证**，且暴露可执行代码 → **仅限受信任局域网**；对外必须加认证网关，勿直接暴露 `8796`。
- 保持沙箱默认开启，勿在生产用 `--no-sandbox` / `--allow-all-imports`。
- `BUILD123D_MAX_SESSIONS` 按内存设定，用 `BUILD123D_SESSION_IDLE_TIMEOUT` 及时回收子进程。

## 参数速查

| 环境变量 | CLI | 默认 | 说明 |
|---|---|---|---|
| `BUILD123D_TRANSPORT` | `--transport` | `stdio` | `stdio` 或 `http` |
| `BUILD123D_HOST` | `--host` | `127.0.0.1` | 仅 http；对外设 `0.0.0.0` |
| `BUILD123D_PORT` | `--port` | `8000` | 仅 http（本部署用 `8796`） |
| `BUILD123D_ALLOWED_HOSTS` | `--allowed-hosts` | 空 | 追加 Host 白名单（DNS-rebinding 防护） |
| `BUILD123D_ALLOWED_ORIGINS` | `--allowed-origins` | 空 | 追加 Origin 白名单（浏览器客户端） |
| `BUILD123D_MAX_SESSIONS` | `--max-sessions` | `1` | >1 时按 `Mcp-Cad-Session` 隔离会话 |
| `BUILD123D_SESSION_IDLE_TIMEOUT` | `--session-idle-timeout` | `3600` | 空闲回收秒数，`0` 不回收 |
| `BUILD123D_EXEC_TIMEOUT` | `--exec-timeout` | `120` | 单次 `execute()` 超时秒数 |
| `BUILD123D_ALLOWED_ROOTS` | — | cwd/tmp | 文件读写额外授权根，`:` 分隔 |
| `BUILD123D_NO_SANDBOX` | `--no-sandbox` | 关 | 关闭沙箱，**危险，勿在生产使用** |

完整参数见 `build123d-mcp --help`。

## 常见问题

| 现象 | 处理 |
|---|---|
| `Invalid Host header` / 连接被拒 | `BUILD123D_ALLOWED_HOSTS` 未含访问地址（含 `:*`） |
| 本机可连、局域网不可连 | 防火墙未放行 `8796`，或 `BUILD123D_HOST` 仍是 `127.0.0.1` |
| 启动报 `Worker process failed to start` | 环境阻止创建子进程；改用 `--in-process`（削弱崩溃隔离） |
| 渲染失败 | 缺图形库，见模式 B 步骤 1 |
| `--transport http` 报缺 uvicorn | 安装时漏了 `[http]` |
| 改了代码但行为没变 | `uv tool install` 是快照：重跑 install 并 `systemctl restart` |
| 服务被 OOM 杀死 | 降低 `BUILD123D_MAX_SESSIONS`，或设 `MemoryMax` |

## 一句话总结

- **单机**：装 `uv`，客户端配 `uv run --directory <本地仓库> …`，改代码重启客户端即生效。
- **局域网 / 远程**：仓库放服务器，`uv tool install --python 3.12 "/data/build123d-mcp[http]"`
  （**从本地路径、勿用 PyPI**），配图形库与 Host 白名单，systemd 常驻并监听 `8796`，
  客户端连 `http://<host>:8796/mcp`；**仅限受信任网络，对外加认证网关**。
