# 提案：合并默认 MCP 工具面

**状态：** 提议中
**日期：** 2026-07-11
**相关：** [#417](https://github.com/pzfreo/build123d-mcp/issues/417)、
[PR #420](https://github.com/pzfreo/build123d-mcp/pull/420)

---

## 目标

为 CAD 生成与编辑提供同一个常规 MCP 工具面。模型应看到一小组围绕用户意图组织的工具，而专家级与
实验性操作保持内部，或需要显式的 CLI 启用。

当前默认暴露约 38 个工具。其中若干是同一意图在实现层面的变体，增加了 schema 成本与工具选择错误。
本提案不引入生成、编辑或其他工作流档位（profile）。只有一个默认产品面。

## 设计原则

1. 一个默认面同时支持生成与编辑。
2. 工具按工作流意图组织，而非按其底层算法。
3. 专家级分析器保持为独立的、直接测试的 Python 函数。
4. 默认工具无需 CLI 配置即可支持完整工作流。
5. 实验性工具除非显式启用，否则保持隐藏。
6. 更小的面不得变成一个带几十种模式与参数的工具。
7. CLI 开关可以新增专家级工具，但不替换或改变常规面。

## 提议的默认面

### 建模与工件

- `execute(code)`
- `import_cad_file(path, name)`
- `export(filename, format, object_name)`
- `render_view(...)`

### 检查

- `inspect_part(object_name="", expected="", section_axis="Z", section_slices=7)`
- `diff_step(old="", new="")`
- `validate(object_name="")`

独立的 `measure` MCP 工具在迁移期间保持可见。常规的快循环应在每次布尔运算后使用现有的
`execute()` 内 `measure(shape)` Python 辅助函数；`inspect_part` 是较重的检查点，而不是对每一次
快速测量的替代。

### 会话

- `session_state()`
- `save_snapshot(name)`
- `restore_snapshot(name)`
- `script(save_to="")`
- `reset()`
- `last_error()`

### 图纸

在 #421 就图纸工具做出明确的、基于基准的决策之前，它们留在默认面中：

- `inspect_drawing`；
- `view_axes`；
- `lint_drawing`；
- `render_drawing`；
- `save_drawing_annotations`；
- `suggest_view_layout`。

图纸是一个真实受支持的工作流，有自己的技能。不得为了凑一个任意的工具数量目标而静默删除它。
把它包含进来意味着，第一个合并后的面很可能包含约 18 到 20 个工具，而非原先估计的 12 到 14 个。

`validate` 保持独立，因为"这是一个有效实体吗？"是一个频繁的操作，且契约小而明确。`compare` 保持
独立，因为前后比较是编辑的核心，且天然作用于两个对象。

## `inspect_part` 契约

```text
inspect_part(
    object_name="",
    expected="",
    section_axis="Z",
    section_slices=7
)
```

默认响应紧凑，且始终包含：

- 包围包络；
- 实体与拓扑摘要；
- 分组的孔；
- 分组的凸台；
- 识别出的阵列及其成员数量；
- 横截面变化；
- 警告；
- 一个可选的期望判定。

在初次合并中不要加入 `detail` 模式。紧凑默认值加一套结构化期望语言已经足够可观；加入多种诊断模式
有把 `inspect_part` 变成本提案明确拒绝的那种"上帝工具"的风险。后续取证应首先使用 `execute()` 内的
分析辅助函数。自动主轴选择日后或许能移除 `section_axis` 与 `section_slices`，但只有在其可靠性被
证明之后才行。

## 期望契约

保持所接受的 schema 窄小、以几何为中心：

```json
{
  "bbox": [100, 80, 20],
  "solid_count": 1,
  "holes": [
    {
      "count": 4,
      "diameter": 6,
      "axis": [0, 0, 1],
      "through": true
    }
  ],
  "bosses": [
    {
      "count": 2,
      "diameter": 12,
      "height": 8
    }
  ],
  "patterns": [
    {
      "type": "bolt_circle",
      "count": 1,
      "member_count": 4,
      "diameter": 50
    }
  ],
  "section_varying": true,
  "tolerance": 0.1
}
```

报告可以返回更丰富的证据，如中心、方向、沉孔（counterbores）、锪平（spotfaces）以及截面采样。
这些字段不必都变成期望语言。未知的期望字段必须失败关闭（fail closed），而非静默弱化判定。

## 被合并的专家级分析器

以下操作成为供 `inspect_part` 使用的内部分析器：

- `cross_sections`；
- `find_holes`；
- `find_hole_patterns`；
- `find_bosses`；
- `find_bored_bosses`；
- `find_countersinks`；
- `locate_gate_defects`；
- `inspect_part` 中相关的实现部分。

它们应保持为独立测试的 Python 函数。合并适用于 MCP 暴露，而非实现结构。

`measure` 被刻意排除在这份初步移除清单之外。只有当基准日志显示 agent 能可靠地对紧致的布尔验证循环
使用 `execute()` 内辅助函数之后，才可以重新考虑其独立 MCP 暴露。

`resolve` 应成为一个 `execute()` 命名空间辅助函数，除非用量证据表明 agent 需要它作为独立的 MCP 调用。

修复建议、工作流提示、快速参考、cookbook 以及技能安装操作，不应占据常规建模工具面。技能、资源
以及结构化的工具错误应承载这些引导。

## 专家级与实验性访问

保留现有的 `--experimental` 门，用于 `verify_spec`、`suggest_spec` 等未完成的工具。实地证据显示，
这些工具可能降低生成得分，因此默认工作流不得依赖它们。

新增一个显式的专家级开关：

```bash
build123d-mcp --specialist-tools
```

这会为维护者和高级调试新增底层识别器与诊断工具。它不是一个单独的档位：所有常规工具仍然存在，
并保持相同的契约。

如需要，可加入更细粒度的兼容性启用：

```bash
build123d-mcp --enable-tool find_holes
```

现有的退出式 `--disable-tool-groups` 方式最终应被替换。一个小默认加显式新增，比注册一切再移除选定
分组更容易理解。

## 实施计划

### 1. 盘点并分类工具

把当前每个 MCP 工具归入以下之一：默认、内部、专家级、实验性、资源或废弃。在改变暴露之前，
检查技能引用、测试以及生成/编辑基准日志。

### 2. 定稿 `inspect_part`

在 issue-417 的 `inspect_part` 检查点基础上构建。收窄其公开参数与期望 schema。加入自动截面轴
选择与有界、紧凑的输出。

### 3. 复用内部分析器

让识别器与测量函数留在其现有模块中。把 `inspect_part` 实现为对这些函数的编排，而不是把几何逻辑
搬进一个巨大的模块。

### 4. 证明编辑覆盖度

确认紧凑报告加 `execute()` 内辅助函数能覆盖带孔凸台（bored bosses）、沉孔（countersinks）、
可能的目标孔，以及其他编辑证据。只有当基准追踪展示出某个具体未解决的需求时，才新增一个公开契约。

### 5. 减少默认注册

先把提议的注册变更放在一个临时的、仅供开发的 CLI 标志之后，并与未改变的默认做 A/B 对照。这是迁移
脚手架，不是永久的用户档位。只有在基准门通过后，才翻转常规注册的默认值；随后保留
`--specialist-tools` 作为显式的新增开关。保持 worker 方法与内部 Python API 不变。

### 6. 更新技能与提示

常规生成工作流变为：

```text
execute -> inspect_part -> render_view -> revise if needed -> inspect_part -> export
```

常规编辑工作流变为：

```text
save_snapshot -> inspect_part -> execute edit -> compare -> inspect_part -> export
```

两个工作流都不使用特殊的服务器档位。

### 7. 提供一段兼容窗口

为现有集成，通过 CLI 让专家级暴露保持可用。记录迁移过程，并避免无限期地维护重复的默认别名。

### 8. 在最终移除前做基准

在生成与编辑任务上，把合并后的面与当前默认做对比。测量得分、有效完成率、工具调用次数、schema
令牌数、重试次数，以及错误的工具选择。

## 验收标准

- 默认面实质性变小；其目标数量明确包含保留的图纸工作流，而不是靠丢弃能力来凑出一个数字。
- 一个默认配置同时支持生成与编辑。
- MCP 中不存在任何针对特定基准的行为或期望。
- `inspect_part` 取代例行为独立的特征识别器与横截面调用；`execute()` 内的快速测量循环仍然可用。
- 专家级识别器可通过显式的 CLI 选择启用。
- 实验性验证默认保持禁用。
- 生成与编辑得分不回退。
- 分析调用的中位数与工具 schema 的令牌成本下降。
- 现有的几何分析器保持直接的单元覆盖。
- 大形状检查仍受子进程限界。

## 对 PR #420 的建议

把 PR #420 作为独立有用的 `inspect_part` 检查点交付。不要因 #421 中跟踪的更广泛的面迁移而阻塞它。

在一个后续 PR 中，把现有的各个独立检查工具移到专家级 CLI 启用之后，并在此之前先由基准对比确认
`inspect_part` 对编辑的覆盖与对生成的一样好。
