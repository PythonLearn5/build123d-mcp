# build123d-mcp 安装与启停指南

面向**从源码仓库跑 HTTP 服务**的场景。只想在 Claude / Cursor / VS Code 里用 stdio
方式的请看 [README.md](README.md)，不需要本文。

---

## 1. 环境要求

| 项 | 要求 |
| --- | --- |
| Python | 3.11 – 3.14（本仓库实测 3.14.10） |
| 包管理器 | [uv](https://github.com/astral-sh/uv)（推荐）或 pip |
| 磁盘 | 虚拟环境约 1 GB（含 OCP 内核 + VTK） |
| 网络 | 首次安装需从 PyPI 下载约 200 MB |

装 uv（Windows，PowerShell）：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

装完重开终端，确认 `uv --version` 有输出。

---

## 2. 安装项目环境

```powershell
git clone https://github.com/pzfreo/build123d-mcp.git
cd build123d-mcp
uv sync --all-groups --extra http
```

`--extra http` 装的是 uvicorn，HTTP 模式必需；不加只能跑 stdio。

验证：

```powershell
.venv\Scripts\build123d-mcp.exe --version    # 期望输出 build123d-mcp 0.3.94.dev0
```

不想用 uv 的话：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[http]"
```

启动脚本查找 `.venv\Scripts\build123d-mcp.exe`，找不到会退回
`.venv\Scripts\python.exe -m build123d_mcp.cli`，两条路都可用。

---

## 3. 启动 / 关闭（脚本）

Windows 用 [scripts/start-http-background.ps1](scripts/start-http-background.ps1)，
Linux / macOS 用 [scripts/start-http-background.sh](scripts/start-http-background.sh)。

### Windows

```powershell
# 启动（首次会自动 uv sync）
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 start

# 看状态 / 探活 / 重启 / 关闭
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 status
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 probe
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 restart -SkipSync
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 stop
```

依赖已就绪时加 `-SkipSync` 跳过 `uv sync`，重启快很多。

推荐启动（全部推荐能力 + 去掉过时能力）——开齐 6 个专家级诊断工具，摘掉已 DEPRECATED 的
2D 绘图工具组（#465，绘图改由 [draftwright](https://github.com/pzfreo/draftwright) 承担），
未生产就绪的实验性工具（#362）保持关闭：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 start -SkipSync `
  -SpecialistTools 1 `
  -ExperimentalTools 0 `
  -DisableToolGroups drawing `
  -PartLibrary 'D:\parts'
```

有零件库目录就再加 `-PartLibrary 'D:\parts'`（多出 `search_library` / `load_part`）。
这套组合对外是 **49 个工具**（55 − 6）——数量与“全关”恰好相同，但组成不同：多 6 个诊断、
少 6 个过时绘图。启动日志会打印 `工具面：49 个（专家级=1 实验性=0 部件库=False 绘图组=关）`
供对账，口径见 §4.1。

### Linux / macOS

```bash
bash scripts/start-http-background.sh start
bash scripts/start-http-background.sh status
bash scripts/start-http-background.sh restart
bash scripts/start-http-background.sh stop
```

> sh 版走的是 `uv tool install` 装出来的全局可执行文件，且默认 `HOST_IP` 指向原作者
> 的局域网地址。用之前先按脚本头部的注释改 `EXEC_BIN` 和 `HOST_IP`。
> 两个脚本支持同样的特殊能力开关：ps1 用命令行参数，sh 用环境变量（见 §4.1–§4.3）。

推荐启动（全部推荐能力 + 去掉过时能力）——与上面的 Windows 示例等价，开关写成环境变量：

```bash
SPECIALIST_TOOLS=1 \
EXPERIMENTAL_TOOLS=0 \
DISABLE_TOOL_GROUPS=drawing \
PART_LIBRARY=/data/parts \
  bash scripts/start-http-background.sh restart
```

有零件库再加一行 `PART_LIBRARY=/data/parts`（多出 `search_library` / `load_part`）。
这套组合对外是 **49 个工具**（55 − 6：开 6 个专家级诊断、摘 6 个已 DEPRECATED 的绘图工具），
启动时会打印 `工具面：约 49 个（专家级=1 实验性=0 部件库=无 绘图组=关）`。

---

## 4. 可调参数（Windows 脚本）

优先级：**命令行参数 > 同名环境变量 > 默认值**。

| 参数 | 环境变量 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `-AppDir` | `APP_DIR` | 仓库根目录 | 工作目录，导出文件落这里 |
| `-BindHost` | `BIND_HOST` | `127.0.0.1` | 监听地址，`0.0.0.0` 表示对外 |
| `-Port` | `PORT` | `8796` | 监听端口 |
| `-HostIp` | `HOST_IP` | 空 | 对外访问地址，写入 Host 白名单 |
| `-MaxSessions` | `MAX_SESSIONS` | `4` | 并发会话数，每会话约占数百 MB |
| `-IdleTimeout` | `IDLE_TIMEOUT` | `3600` | 空闲会话回收秒数 |
| `-PartLibrary` | `PART_LIBRARY` | 空 | 部件库目录，启用后 `search_library`/`load_part` 才会出现在工具面上 |
| `-SpecialistTools` | `SPECIALIST_TOOLS` | `1` | 专家级诊断工具（+6），见 4.1 |
| `-ExperimentalTools` | `EXPERIMENTAL_TOOLS` | `0` | 实验性工具（+2），见 4.1 |
| `-Tools` | `BUILD123D_TOOLS` | 空 | 工具面白名单，只暴露列出的工具，见 4.1 |
| `-DisableToolGroups` | `DISABLE_TOOL_GROUPS` | 空 | 整组摘除的可选工具组，目前只有 `drawing`，见 4.1 |
| `-ExtraRoots` | `EXTRA_ROOTS` | 空 | 额外授权读写的目录，`;` 分隔，见 4.2 |
| `-AllowImports` | `ALLOW_IMPORTS` | 空 | 沙箱额外放行的 import，逗号分隔，见 4.2 |
| `-NoSandbox` | `NO_SANDBOX` | `0` | 完全禁用 `execute()` 沙箱，见 4.2 |
| `-ExecTimeout` | `EXEC_TIMEOUT` | `0`（内置 120） | `execute()` 超时秒数 |
| `-SkipSync` | — | 关 | 跳过 `uv sync` |

> 布尔项接受 `1/0`、`true/false`、`on/off`、`yes/no`；非法取值直接报错退出，不会静默按“关”处理。

### 4.1 特殊能力：工具面开关

服务端按分组暴露工具，脚本的参数与环境变量一一对应（口径见
[docs/capabilities.md](docs/capabilities.md)）：

| 开关 | 环境变量 | 增加的工具 | 数量 |
| --- | --- | --- | --- |
| `-SpecialistTools 1` | `BUILD123D_SPECIALIST_TOOLS=1` | `check_model`、`inspect_interference`、`dfm_check`、`export_drawing`、`section_loops`、`overlay_section_loops` | +6 |
| `-ExperimentalTools 1` | `BUILD123D_EXPERIMENTAL=1` | `verify_spec`、`suggest_spec`（尚未生产就绪，#362） | +2 |
| `-PartLibrary <路径>` | `BUILD123D_PART_LIBRARY=<路径>` | `search_library`、`load_part` | +2 |
| `-DisableToolGroups drawing` | `BUILD123D_DISABLE_TOOL_GROUPS=drawing` | 摘掉 6 个已 DEPRECATED（#465）的 2D 绘图工具 | −6 |
| `-Tools a,b,c` | `BUILD123D_TOOLS=a,b,c` | 只保留白名单内的工具，其余全部摘除 | =列表长度 |

对外暴露数量：

| 组合 | 工具数 |
| --- | --- |
| 全关（不含部件库） | 49 |
| `-SpecialistTools 1`（本脚本默认） | **55** |
| `-SpecialistTools 1 -ExperimentalTools 1` | 57 |
| 再加 `-PartLibrary <路径>` | 59（上限） |

> **默认值变化**：脚本此前不写这些环境变量（等价于全关，49 个），现在默认开启专家级工具，
> 与 sh 版和 [.trae/mcp.json](.trae/mcp.json) / [.mcp.json](.mcp.json) 里的 `--specialist-tools` 对齐。
> 想回到最小面：`restart -SpecialistTools 0 -SkipSync`。
>
> 启动时会打印实际工具面，便于和客户端配置对账：
> `工具面：55 个（专家级=1 实验性=0 部件库=False 绘图组=开）`。

```powershell
# 只开建模最小集，削减每次请求的 schema 开销（评测/流水线常用）
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 start `
  -Tools execute,execute_file,session_state,validate,measure,export

# 开专家级 + 实验性，并摘掉已废弃的绘图工具组
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 restart `
  -SpecialistTools 1 -ExperimentalTools 1 -DisableToolGroups drawing -SkipSync
```

注意 `-Tools` 是**精确工具名**白名单，写错的名字不会报错但也换不来任何东西；
`search_library`/`load_part` 在未配 `-PartLibrary` 时本就被服务端自动隐藏。

### 4.2 沙箱与文件权限

这三项放宽安全边界，只在可信环境使用；脚本默认全部关闭。

| 参数 | 作用 | 风险 |
| --- | --- | --- |
| `-ExtraRoots 'D:\proj;E:\cad'` | 除服务器 `cwd` 与临时目录之外，额外授权读写的根目录（路径按 `realpath` 校验，软链逃逸与 `..` 仍被拒） | 扩大可读写的磁盘范围 |
| `-AllowImports scipy,pandas` | 在沙箱默认白名单（build123d、bd_warehouse、math、numpy、安全 stdlib）之外放行指定包 | 放行包的副作用不受控 |
| `-NoSandbox 1` | 完全禁用 `execute()` 沙箱（AST 检查、受限 builtins、import 白名单），等价 `--allow-all-imports` | 代码可访问文件系统/网络；HTTP 模式下等于把机器交给调用方 |

`-ExecTimeout 600` 把 `execute()` 超时从默认 120 秒放宽，用于大网格或长扫描，不涉及安全性。

脚本在 `-NoSandbox 1` 时会打印黄色警告。**不要**把 `-NoSandbox 1` 与 §6 的局域网暴露组合使用。

### 4.3 Linux / macOS（sh 版）

sh 版没有命令行参数，同名开关走环境变量（默认值与 Windows 脚本一致）：

```bash
SPECIALIST_TOOLS=0 bash scripts/start-http-background.sh restart          # 关专家级
EXPERIMENTAL_TOOLS=1 bash scripts/start-http-background.sh restart        # 开实验性
TOOLS=execute,export bash scripts/start-http-background.sh restart        # 白名单
DISABLE_TOOL_GROUPS=drawing bash scripts/start-http-background.sh restart # 摘绘图组
PART_LIBRARY=/data/parts bash scripts/start-http-background.sh restart    # 部件库
EXTRA_ROOTS=/data/cad:/srv/jobs bash scripts/start-http-background.sh start # 额外读写根（: 分隔）
ALLOW_IMPORTS=scipy,pandas NO_SANDBOX=1 EXEC_TIMEOUT=600 \
  bash scripts/start-http-background.sh start                             # 沙箱放宽（危险）
```

留空即表示不启用该项（脚本会 `unset` 对应 `BUILD123D_*`，避免继承来的残留）。
sh 版启动时同样打印工具面数量。`--memory-limit-mb` / `--cpu-limit-s` / `--viewer-socket`
仅在 Linux/macOS 有效，见 §9。

---

## 5. 客户端接入

HTTP-capable 的 MCP 客户端填：

```text
http://127.0.0.1:8796/mcp
```

`probe` 动作会发一个 `initialize` 请求，返回 `HTTP 200` 即通了。
注意**不要**用 `GET /mcp` 验证——那是 SSE 长连接，会一直挂着不返回。

连上之后还要把**技能**装进 agent 的工作区，否则它不知道该怎么用这台服务：
见 [README_install_skills.md](README_install_skills.md)（含 OpenHands / Claude / Cursor 的
target 差异；常驻硬规则改由系统提示词承载）。

---

## 6. 暴露到局域网

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 start `
  -BindHost 0.0.0.0 -HostIp 192.168.15.110

# 放行防火墙（管理员权限）
New-NetFirewallRule -DisplayName build123d-mcp -Direction Inbound -LocalPort 8796 -Protocol TCP -Action Allow
```

`-HostIp` 是必需的：MCP SDK 有 DNS-rebinding 防护，只放行 localhost 的 Host 头，
用别的地址访问会被拒。

> HTTP 模式没有内置鉴权，且带代码执行工具。除非网络层完全可信，否则不要暴露到公网。

---

## 7. 日志与文件位置

| 内容 | 路径 |
| --- | --- |
| 进程号 | `.run/build123d-mcp.pid` |
| 标准输出 | `.run/build123d-mcp.log` |
| 错误输出 | `.run/build123d-mcp.err.log`（启动失败先看这个） |
| 导出的 STEP/STL 等 | `-AppDir` 指定目录下 |

`.venv/` 和 `.run/` 已在 [.gitignore](.gitignore) 中。

---

## 8. 常见问题

**端口已被占用 / 起不来**

```powershell
Get-NetTCPConnection -LocalPort 8796 -State Listen | Select-Object OwningProcess
```

拿到 PID 后 `Stop-Process -Id <PID>`，或换端口 `-Port 8899`。

**`stop` 之后仍有 python 进程**

脚本会先按父进程回收 worker 子进程。若进程是被外部强杀导致 PID 文件失效，
按上面的端口查询手动清理。

**PowerShell 报中文解析错误 / 乱码**

`.ps1` 必须是 **UTF-8 with BOM**。Windows PowerShell 5.1 读无 BOM 的 UTF-8 会按
ANSI 解码，中文注释会破坏字符串边界。`pwsh` 7 无此问题。

**`uv sync` 卡在下载**

主要是 `vtk`（约 79 MB）和 `cadquery-ocp-novtk`（约 44 MB）。换国内镜像：

```powershell
$env:UV_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"
```

**硬链接警告 `Failed to hardlink files`**

uv 缓存和项目在不同盘导致的，只影响安装速度，可忽略；想消掉就设
`$env:UV_LINK_MODE = "copy"`。

---

## 9. 不用脚本，前台手动起

调试时直接前台跑，日志就在控制台：

```powershell
$env:BUILD123D_TRANSPORT = "http"
$env:BUILD123D_HOST = "127.0.0.1"
$env:BUILD123D_PORT = "8796"
.\.venv\Scripts\build123d-mcp.exe
```

或用命令行参数（等价，且不依赖环境变量）：

```powershell
.\.venv\Scripts\build123d-mcp.exe --transport http --host 127.0.0.1 --port 8796
```

特殊能力同样可以直接传参（与脚本的环境变量等价）：

```powershell
.\.venv\Scripts\build123d-mcp.exe --transport http --port 8796 `
  --specialist-tools --experimental --disable-tool-groups drawing
```

全部可选项见 `--help`。Windows 上 `--memory-limit-mb`、`--cpu-limit-s`、
`--viewer-socket` 无效（依赖 RLIMIT / AF_UNIX，属 Linux/macOS 特性）。
