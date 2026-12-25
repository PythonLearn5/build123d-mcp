> 本文是 [src/build123d_mcp/skills/b123d-rules/SKILL.md](../../src/build123d_mcp/skills/b123d-rules/SKILL.md)
> 的中文译本，仅供阅读理解，**不是安装进技能目录的生效文件**。原文为准；原文改动后本译本需同步。
> 工具名、参数名、文件路径、frontmatter 键名一律保留英文。技能自带的 `references/` 译本放在同级目录
> [b123d-rules-references/](b123d-rules-references/) 下，与源文件同名对应；`assets/` 的说明见文末
> 「配套译本」。

---
name: b123d-rules
description: >-
  驱动一个 build123d-mcp 会话的常驻硬规则：规格门禁（首次建模 execute 之前先有特征提示词模板
  填出的提示词，加上 参数.json 台账）、默认工作循环、几何只能通过 MCP 工具产生、helper 发现、
  为可编辑性而编写、渲染之前先做数值校验、冒险之前先存档、标准件先查库、导出顺序、以及允许根
  目录内的写入。在此仓库中任何涉及构建、修改、测量、导出或审查 3D 几何的任务，都应先加载本技
  能，再加载更长的流程技能。不适用于本服务器之外的 CAD 问题。
triggers: ["build123d-mcp", "MCP", "规则", "会话", "零件", "模型", "几何", "实体", "3D", "导出", "execute", "measure", "validate", "snapshot", "geometry", "hard rules", "提示词", "模板", "参数.json", "feature prompt"]
---

# build123d-mcp 会话的硬规则

本工作区驱动的是 **build123d-mcp** 这个 MCP 服务器：它是一个**有状态的建模会话**，不是代码生成
器。除非另有说明，长度单位毫米、角度单位度。仓库根目录的 `default_prompt.md` 是同一套内容的
系统提示词形态；在会话之内以本技能为权威，早先安装留下的 `AGENTS.md` 段落应当清掉。只消费工具
（tools-only）的宿主框架永远拿不到 `build123d://…` 这些资源——改用 `workflow_hints()` 和
`list_helpers()`，两者都是工具，或者读下面的 references。

## 硬规则

0. **规格门禁——先有两件产物，再有几何。** 任何由图纸驱动的零件，`specs/<drawing-number>.md`
   （分步建模提示词）与 `specs/<drawing-number>_参数.json`（参数台账）必须在首次建模
   `execute()` 之前就存在并且已被读过，而且构建只允许使用它们声明的参数名称。提示词由
   `assets/feature_prompt_template_v1.md` 填写——每行一个编号特征：它是什么、依赖什么、它的控制
   尺寸、它的验收证据；台账按同样的父子树为每个特征建一个节点。两者先冻结；未解决的条目只冻结
   它自己的下游依赖，不冻结整个零件。详见 `references/prompt-template.md`、
   `references/params-json.md`。

1. **几何只能通过 MCP 工具产生。** 不要靠写一个 Python 脚本再在 shell 里运行来建模；不要用
   trimesh / numpy / cadquery 重新实现 build123d。要用 `execute` / `execute_file`。被禁止的是
   *在 shell 里运行*，不是文件本身：当用户要一个独立脚本或一个 STEP 交付物时，把那份普通的
   build123d 代码写出来，但几何仍然要通过 `execute` 来证明。

2. **会话模型。** 新零件之前先 `reset()`。每次负载都以 `from build123d import *` 开头，最终形状
   绑定到 `result`，且绝不在 `execute()` 内部 import `build123d_mcp`。命名空间是持续的，所以一个
   特征就是再一次 `execute()`。`show(shape, "name")` 登记一个零件，供 `render_view(objects=)`、
   `measure(object_name=)`、`compare(a=,b=)` 和 `export(object_name=)` 使用。

3. **写构建代码之前调用一次 `list_helpers()`** —— 它给出注入 helper 的真实签名（`safe_cut`、
   `safe_fuse`、`clean_shape`、`wire_from_segments`、`inspect_window`、`save_json` ……）。它们无需
   import，而且**不是** build123d 的东西，所以 `from build123d import safe_cut` 会失败。优先用
   `safe_cut` / `safe_fuse` 而不是裸的布尔运算——它们会在「切了个空」以及内核隐藏的共面陷阱上
   发出警告。

4. **为可编辑性而编写——要一份能改的设计，不是一张能看的形状。** 顶部一个区块声明带单位的命名
   参数，然后从这些参数构建，绝不用内联魔法常数或手算坐标。位置要从参数、选择器（selectors）和
   基准（datums）推导；构建顺序为基体 → 次要特征 → 修饰；一个特征一次 `execute()`。

5. **先数值校验，再视觉检查。** 每次布尔之后用 `measure()`，确认面数和体积按预期变化。零件定位
   之后 `compare(a=…, b=…, kind="fit")` 必须是 `touching` 或 `apart`，绝不能是 `interpenetrating`。
   这些都过了，才 `render_view()`。`measure` 已经确认过的东西不要再渲染——何时渲染、怎么渲染见
   `references/session-loop.md`。

6. **冒险之前先存档。** 在任何圆角链、抽壳（shell）、放样（loft）、对导入件做布尔运算或修复之前，
   先 `save_snapshot(name)`。失败时用 `restore_snapshot` 或 `reset` 恢复——不要往一个已经坏掉的
   状态上叠加修复。注意：快照只恢复几何，不恢复命名空间；`result` 及其后的变量需要重新同步。

7. **标准件与重复出现的零件——先查库。** 对轴承、紧固件、轴、密封圈、支架，在动用 `bd_warehouse`
   **之前**先 `search_library("keyword")`，命中就 `load_part()`；命中项优先于等价的目录类
   （catalogue class）。这两个工具只在带 `--library` 时存在。只有两者都落空时才用原语手工搭建。

8. **派生产物绝不编辑；写入留在允许根目录之内。** 改源文件、重新 `execute()`，而不是去动
   STEP / STL / 3MF。输出必须落在 `BUILD123D_ALLOWED_ROOTS` 之下，否则导出失败；预览文件名要与
   正式文件名明确区分。

9. **最终导出之前：** `design_audit()` → `validate()` →
   `export(filename=…, format="step,stl")`。`design_audit` 会把在 ±10% 扰动下就崩掉的参数标出来；
   `validate()` 是循环内的快速筛查，`export()` 是权威门禁、仍然可能拒绝。对一张需要符合图纸的
   零件，用 `export_drawing(…)`，依据的是建模**之前**就冻结好的需求清单——绝不要从成品实体反推
   需求。

10. **二维图纸只用内置的 drafting 栈** —— `build123d.drafting` 加 `build123d_drafting` helpers，
    并且只有当 `lint_drawing()` 报告零违规时才算完成。不要用 reportlab / matplotlib / cairosvg /
    svgwrite；缺包就装上再重试。循环与约定见 `references/session-loop.md`。

## 参数.json —— 三种参数状态

每个特征节点自带它的构建参数，按证据强度分桶，并用该特征在 `execute()` 里实际使用的名字作为键
（F03 → `f03_depth`）：

| 桶 | 含义 | 必填字段 | 后果 |
|---|---|---|---|
| `确认值` | 图纸上印着的、被冻结尺寸链证明的、或用户批准的 | `value`、`unit`、`source` | 可以驱动已放行的几何 |
| `待确认值` | 临时值——像素读数、惯例、假设 | 上述字段 + `needs` | 可以建模，但要按 待确认 汇报，永远不算正式通过 |
| `缺失值` | 还没有站得住的值 | `question`、`blocks` | 该特征及其下游冻结；禁止凭空编值 |

公式放在 `派生` 里，写成对已确认键的表达式，不要重抄绝对坐标。exec 命名空间里没有 `open()`：
台账用文件工具读写，在该特征的 `execute()` 顶部重新声明它自己的那些键，再用
`save_json(stem, data)` 把实测结果取回来合并。一个数字、一个键名，提示词、台账、代码三方共用。

## 按需加载 reference 或技能

| 需求 | 读什么 |
|---|---|
| 填写逐特征提示词的各节 | `references/prompt-template.md` + `assets/feature_prompt_template_v1.md` |
| 编写或核对参数台账 | `references/params-json.md` |
| 工作循环、渲染技巧、几何陷阱、出图 | `references/session-loop.md` |
| 构建 / 重建一个零件或装配 | 技能 `b123d-modeling` |
| 修改已有模型并证明改动量 | 技能 `b123d-edit` |
| 某个实体通不过有效性门禁 | 技能 `b123d-repair`、`b123d-repair-loop` |
| 定位或配合多个零件 | 技能 `b123d-positioning` |
| 多零件布局、包络、工程结构 | 技能 `b123d-project-layout` |
| 可制造性（DFM）审查（`--specialist-tools`） | 技能 `b123d-dfm-cnc`、`-molding`、`-printing`、`-sheet` |

## 汇报

汇报时用 `measure` 测出的数值，不要用估计值；导出路径要原样照抄工具返回的内容。`execute` 报错时，
先展示错误、解释原因，然后才重试。描述一张渲染图**实际**显示了什么，这样不一致会被发现，而不是被
默认当成通过。点明哪些验收项仍是 `unverified`——挂着 `待确认值` 或 `缺失值` 不是通过。

---

## 配套译本（译者附注，非原文内容）

技能目录 `src/build123d_mcp/skills/b123d-rules/` 的结构，与本译本目录一一对应：

| 生效文件（英文，安装进技能目录） | 中文译本 |
|---|---|
| `SKILL.md` | 本文 |
| `references/prompt-template.md` | [prompt-template-translate.md](./b123d-rules-references/prompt-template-translate.md) |
| `references/params-json.md` | [params-json-translate.md](./b123d-rules-references/params-json-translate.md) |
| `references/session-loop.md` | [session-loop-translate.md](./b123d-rules-references/session-loop-translate.md) |
| `assets/feature_prompt_template_v1.md` | 无需翻译——它本身就是中文模板（源自 `docs/prompt/零件_feature_prompt_模板v1.md`） |

安装时 `references/` 与 `assets/` 会随 `SKILL.md` 一并复制，因此技能是自包含的；`docs/translate/`
下的译本不参与安装。
