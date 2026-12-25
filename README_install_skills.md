# 把 build123d-mcp 技能装进 OpenHands

本文只讲 **skill 的安装**：怎么让 OpenHands 里的 agent 知道该怎么用这台 CAD 服务。
服务本身的装、起、参数见 [README_install.md](README_install.md)。

装的是 [src/build123d_mcp/skills/](src/build123d_mcp/skills/) 下的 11 个技能。原先承担
常驻硬规则的 `b123d-rules`（spec gate、几何只经 MCP、验证先于渲染、导出顺序）已删除，
这部分内容改由系统提示词承载——OpenHands 写在自定义说明里，其他客户端写进 MCP 服务的
instructions。更早版本写在工作区根的 `AGENTS.md` 同样不再产出。

---

## 1. 装到哪：两种作用域

| 作用域 | 落点 | 生效范围 |
| --- | --- | --- |
| **用户级**（默认） | `~/.agents/skills/b123d-*/SKILL.md` | 该用户的**所有**会话 |
| 工作区级 | `<工作区>/.agents/skills/b123d-*/SKILL.md` | 仅该工作区的会话 |

- 同名时**工作区级覆盖用户级**，不是合并。
- 装完必须**新建会话**才生效：技能目录在会话开始时构建。
- 用户级只覆盖本机 backend。若会话跑在 Docker 沙箱里，`~` 是容器目录，宿主看不见，
  这种 backend 请走工作区级。

## 2. 三条前提

**① 必须 `--target openhands`。** OpenHands 只在 frontmatter 声明了 `triggers:` 时才列出
并自动加载该 skill，而这个字段只有 `openhands` 分支会注入（顺带剥掉 `[SEND: …]` 这类
Claude 专属标记、补 `references/` 指针，见
[install_skill.py](src/build123d_mcp/tools/install_skill.py#L437-L462）。
`dot-agents` 写同一个目录但不注入 triggers——那份 OpenHands 看不见。

**② installer 只认进程 cwd。** CLI 没有 `--cwd`，MCP 工具 `install_skill` 也没有。
**装到哪儿 = 你在哪个目录运行它**，所以用户级安装要先 `cd ~`。

**③ 别用 uv tool 装的旧版本。** 它滞后于仓库，装出去的 SKILL.md 就是旧的。先
`uv tool upgrade build123d-mcp`，或直接调用仓库 venv 里的可执行文件。

---

## 3. 方式 A：让会话 agent 自己装（推荐）

把对应平台这段发给新会话里的 agent。

**Windows**（仓库 `d:\GITHUB_3d\build123d-mcp`）

```text
cd ~
& "d:\GITHUB_3d\build123d-mcp\.venv\Scripts\build123d-mcp.exe" install-skill `
  --target openhands --skill all --with-specialist --force

列出 $env:USERPROFILE\.agents\skills 下的目录名，逐个确认 SKILL.md 的 frontmatter
里有 triggers: 行。最后告诉我装了几个、装在哪个绝对路径。
```

**Linux / macOS**（仓库 `/data/build123d-mcp`）

```text
cd ~
/data/build123d-mcp/.venv/bin/build123d-mcp install-skill \
  --target openhands --skill all --with-specialist --force

列出 ~/.agents/skills 下的目录名，逐个确认 SKILL.md 的 frontmatter
里有 triggers: 行。最后告诉我装了几个、装在哪个绝对路径。
```

## 4. 方式 B：手工装

同一条命令，落点由你在哪儿运行它决定。

**用户级**（默认，装一次全平台可用）：

```powershell
cd $env:USERPROFILE
d:\GITHUB_3d\build123d-mcp\.venv\Scripts\build123d-mcp.exe install-skill `
  --target openhands --skill all --with-specialist --force
```

**工作区级**（想给某个项目单独一套规则时才用）：

```powershell
cd D:\GITHUB_3d\cad-work          # 或某个已存在的会话目录
d:\GITHUB_3d\build123d-mcp\.venv\Scripts\build123d-mcp.exe install-skill `
  --target openhands --skill all --with-specialist --force
```

固定工作区的好处是产物落点也固定；代价是所有指向它的会话共享同一目录。

会话目录规则（需要时）：默认 base 是 `~/.openhands/agent-canvas/workspaces`
（可用 `VITE_WORKING_DIR` 覆盖），每个会话一个子目录，目录名 = conversationId 去横线
（`015d5266-…-c62ffd1165ea` → `015d52664c404142918bc62ffd1165ea`）。该目录只在该会话
**第一次启动时**才创建，别提前猜 hex。装到本仓库时产物落在 `d:\GITHUB_3d\build123d-mcp\.agents\`，
这条路径在 git 里，提交前想清楚要不要收。

> 服务在跑时 agent 也能调 `install_skill` 工具，但它落在**服务进程**的 cwd：HTTP 常驻
> 模式下那是仓库根，和 OpenHands 会话无关。HTTP 模式请用上面的命令行。

---

## 5. 参数怎么选

```text
build123d-mcp install-skill [-t TARGET] [-f] [-k SKILL]
                            [--with-specialist] [--include-deprecated]
```

| 参数 | 建议 | 说明 |
| --- | --- | --- |
| `--target openhands` | **必带** | 只有它注入 `triggers:` |
| `--skill all` | 推荐 | 装 tier-gated 全套；想小步试水用默认 `modeling` |
| `--with-specialist` | 服务端开了专家工具就带 | `start-http-background.ps1` 的 `-SpecialistTools` 默认为 1 |
| `--include-deprecated` | **别带** | drawing 已 DEPRECATED（#465），工程图移到 draftwright |
| `--force` | 重复运行必带 | 已存在时 CLI 退出码 1；`force` 是**整目录替换**，本地改动会丢 |

### skill 清单与 tier

| tier | `-k` 取值 | 数量 |
| --- | --- | --- |
| always | `modeling` `edit` `repair` | 3 |
| specialist（需 `--with-specialist`） | `repair-loop` `positioning` `project-layout` `dfm-printing` `dfm-cnc` `dfm-sheet` `dfm-molding` | 7 |
| **deprecated**（需 `--include-deprecated`） | `drawing` — 别装 | 1 |

`--skill all` 不带 `--with-specialist` 装 3 个，带了装 10 个。没选中的 tier 会打
`off b123d-xxx (specialist tier; add --with-specialist)`，不会静默跳过。
旧的 `--no-agents-md` 与 `skill="agents-md"` 已随 `AGENTS.md` 移除。

### 与服务端工具面对齐

skill 点名的工具服务端没开，就是"教了个用不了的动作"。详见
[README_install.md](README_install.md) §4.1：`-SpecialistTools 1` ↔ specialist 层 7 个；
`-ExperimentalTools 1` ↔ `repair-loop` 的 `verify_spec` / `suggest_spec`；
`-PartLibrary <路径>` ↔ `modeling` 的 `search_library` 路由。

---

## 6. 验证

```powershell
# 1) 装了哪些
Get-ChildItem $env:USERPROFILE\.agents\skills -Directory -Filter b123d-* |
  Select-Object -ExpandProperty Name

# 2) 关键：有没有 triggers（没有 = OpenHands 不会列它）
Select-String -Path $env:USERPROFILE\.agents\skills\b123d-modeling\SKILL.md -Pattern '^triggers:'

# 3) 旧版常驻规则技能是否还残留（已删除，应为 False）
Test-Path $env:USERPROFILE\.agents\skills\b123d-rules\SKILL.md
```

第 2 条必须有输出，形如 `triggers: ["建模", "三维", "齿轮", …]`。若命令报
`that copy carries no triggers:, so OpenHands will not list it`，说明目录里躺着
`dot-agents` 或手工拷贝的版本，带 `--force` 重跑一次即可。

OpenHands 侧（**新建会话后**才看得到）：

- **Customize > Skills** 应列出 `b123d-*`。该页默认是"推荐项"白名单，本地自定义 skill
  可能需要手动启用；列出了却没生效就先查有没有被停用。
- 问一句"你现在有哪些可用技能"，应答里应出现 `b123d-modeling`。
- 发"帮我建模一个 608 轴承座"——命中 `建模` 触发词时应自动加载该 skill。
- 硬规则是否生效：看 agent 是否先 `reset()`、先 `list_helpers()`、布尔后先 `measure()`。
  硬规则不再由 skill 承载，只来自系统提示词（OpenHands 自定义说明）或服务端 instructions，
  所以每轮都在，不需要触发词。

---

## 7. 更新与卸载

**更新**：仓库或包版本变了之后，`uv tool upgrade build123d-mcp`（或 `uv sync --extra http`），
再回到**每个装过的落点**重跑带 `--force` 的命令。用户级只需重跑一次。

**卸载**：删掉落点下的 `b123d-*` 目录。

```powershell
Remove-Item -Recurse -Force "$env:USERPROFILE\.agents\skills\b123d-*" -ErrorAction SilentlyContinue
```

顺手清历史残留：早期版本在工作区根写过 `AGENTS.md`、装过 `b123d-rules`（已删除，落点残留
会让 agent 看到重复规则）、在 `~/.claude/skills/` 下装过**单文件**
`build123d-modeling.md`。它们与新装的目录形式并存会让 agent 看到重复流程。

---

## 8. 相关文件

| 内容 | 位置 |
| --- | --- |
| skill 源文件与打包 references/assets | [src/build123d_mcp/skills/](src/build123d_mcp/skills/) |
| 常驻硬规则（原 `AGENTS.md`、`b123d-rules`，均已删除） | agent 的系统提示词 / 服务端 instructions |
| 安装器实现（target 差异、triggers 注入） | [install_skill.py](src/build123d_mcp/tools/install_skill.py) |
| CLI 子命令 | [cli.py](src/build123d_mcp/cli.py) |
| 服务端安装 / 启停 / 工具面开关 | [README_install.md](README_install.md) |

作用域与优先级依据 OpenHands 官方文档：
[Adding Skills](https://docs.openhands.dev/overview/skills/adding)、
[Skills Overview](https://docs.openhands.dev/overview/skills)。
