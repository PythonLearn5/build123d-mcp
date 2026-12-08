# 提案：设计符合性 —— 一道从意图到实体的验证门

**状态：** MVP 已交付 —— 跟踪于 [#335](https://github.com/pzfreo/build123d-mcp/issues/335)。见下文 *实现（MVP）*。
**作者：** 设计伙伴评审，2026-07-01
**灵感来源：** Arko-T（arXiv:2606.30429，"要一个可编辑的设计，而非一个可渲染的形状"）以及
`armpro24-blip/cad-cae-copilot`（aieng 工作台）。建立于 `design_audit()`（#330）和
[`arko-t-design-state-analysis.md`](arko-t-design-state-analysis.md) 之上。

---

## 唯一的一件事

加入一份 **声明的设计意图规格（design-intent spec）** 和一道 **`verify_spec()` 符合性门**，它对照
*实际被请求的东西* 逐特征、逐参数地检查已构建的实体，并返回一份 **按证据分级的符合性报告**，说明
哪些是 *已证实* 的、哪些是 *未验证* 的，且绝不说"设计是正确的"。

就这样。一项能力：**诚实闭合意图与几何之间的回路。**

今天 build123d-mcp 能证明一个实体是 *有效* 的（`validate`）、定位它 *哪里* 错了
（`locate_gate_defects`）、测量它（`measure`）、识别其特征（`find_holes` / `find_hole_patterns` /
`find_bosses`），并检查其 *参数* 是否稳健（`design_audit`）。它 **无法** 做的是回答用户真正
问的那个问题：*"我造出被请求的那个东西了吗？"* 一个零件可以通过所有现有检查，却仍然缺了一根
加强筋、螺栓圆位于错误的 PCD，或违反包络 —— 模型"得分不错却漏掉一个特征"（Arko-T §5.5）。
符合性正是缺失的那道门。

## 为什么这是正确的"唯一的一件事"

**它是三个来源的综合，各自贡献了其最好的想法：**

- **Arko-T** 给出框架：一个设计是 `z = (F, Θ, C, H, A)` —— 特征、参数、约束、历史、附着。
  `design_audit` 已覆盖 **Θ**（稳健性）。一份规格把 **F**（特征）和 **C**（约束）变成
  *一等且可检查* 的东西，并直接实现了该论文自己的建议 #3（特征实现性评估）—— 即我们推迟的那部分。
  它把意图从提示中隐含的东西，变成一份带版本、机器可检查的工件。

- **cad-cae-copilot** 给出我们所缺的纪律：**证据/主张的诚实性**。它最强、最新颖的想法，是拒绝让
  "它执行了" 等同于 "它有效"，以及它的 **可信度分级**（executed > proxy > surrogate > critique）。
  我们正好采纳这一点：每一行符合性结果都携带其背后的 *证据分级*，报告从不提出未获支持的主张。

- **build123d-mcp** 给出使其 *真实* 的护城河：一个真正的 B-rep 有效性门 + 内核测量 + 特征识别。
  cad-cae-copilot *有* 证据框架，却 **没有 B-rep 有效性门** —— 所以它的"符合性"永远只能是工件级的。
  我们能对照真实几何检查符合性。这是我们比它们更深的唯一之处，而规格门正是这份深度兑现价值的地方。

**它契合我们的定位。** 它是一道 *门*，不是一个工作台。没有 CAE、没有 UI、没有 agent 驱动、没有新的
重依赖 —— 那些是 cad-cae-copilot 的押注，对我们而言超出范围（见 非目标）。它是一两个锋利的工具，
完全建立在我们已经交付的机制之上。

## 它长什么样

### 1. 规格 —— 一份小的声明式意图契约

agent（或用户）把意图声明为可检查的谓词，而非散文。示例：

```yaml
# design.spec.yaml  （或作为 JSON 内联传入）
envelope_mm:   { x: [0, 100], y: [0, 60], z: [0, 20] }   # C: 包围约束
solid:         { count: 1, valid: true }                   # C: 一个水密/流形实体
features:                                                   # F: 请求的特征
  - kind: hole_pattern
    pattern: bolt_circle
    holes: 4
    bcd_mm: 40
    diameter_mm: 6.6
  - kind: boss
    diameter_mm: 12
    height_mm: 8
min_wall_mm:   2.0                                          # C: 可制造性约束
parameters:                                                 # Θ: 期望的旋钮（供 design_audit 使用）
  - { name: plate_thickness, min: 4, max: 8 }
targets:                                                    # 我们在此无法验证的东西
  - { name: fatigue_life_cycles, min: 1.0e6, verifiable: false }
```

刻意保持小且以几何为中心。每个字段都映射到一个已有的查询。

### 2. `verify_spec(spec, object_name="")` —— 门

用我们已有的工具，对照当前形状检查每一项要求，并按 **证据分级** 对每个结果分类：

| 分级 | 含义 | 来源 |
|---|---|---|
| `measured` | 直接读自内核 —— 置信度最高 | `measure`、包围盒、体积、`clearance` |
| `structural` | 通过 B-rep/网格有效性门 | `validate` / `_gate_report` |
| `recognised` | 由启发式特征识别找到 —— 不错，但非绝对可靠 | `find_holes` / `find_hole_patterns` / `find_bosses` |
| `robust` | 经受住 ±ε 参数扰动 | `design_audit` |
| `asserted` | 作者声明的一条设计规则 `require()` | 用户断言，几何未检查 |
| `unverified` | 被请求，但 **我们无工具可证明**（如疲劳、热） | 声明 `verifiable: false` |

### 3. 报告 —— 从构造上就诚实

```jsonc
{
  "conformance": [
    {"requirement": "envelope x∈[0,100]", "status": "PASS", "tier": "measured", "actual": 98.2},
    {"requirement": "1 valid solid",       "status": "PASS", "tier": "structural"},
    {"requirement": "4× Ø6.6 bolt circle Ø40",
     "status": "FAIL", "tier": "recognised", "found": "3 holes on Ø40 BCD",
     "hint": "one hole missing or off-pattern — see find_hole_patterns"},
    {"requirement": "min wall ≥ 2.0mm", "status": "PASS", "tier": "measured", "actual": 2.4},
    {"requirement": "plate_thickness robust ±10%", "status": "PASS", "tier": "robust"},
    {"requirement": "fatigue_life ≥ 1e6", "status": "UNVERIFIED", "tier": "unverified",
     "note": "no solver in build123d-mcp; declared unverifiable — do not claim as met"}
  ],
  "summary": {"pass": 4, "fail": 1, "unverified": 1, "conforms": false},
  "note": "verify_spec proves REQUESTED-vs-BUILT for the geometry-checkable requirements only. "
          "UNVERIFIED requirements are NOT met — they are out of scope for this gate. This is not a "
          "certification; a human must sign off."
}
```

`note` 和逐行分级正是 cad-cae-copilot 纪律的体现：该工具在结构上就无法报告"设计是正确的"，只能说
"这些具体的要求已被证明，依据是这些证据，而这些没有。"

## 为什么它大于现有工具之和

- **它是一份契约，所以可复用。** 一次性编写的规格成为一道 **回归/验收门**：在任何 `execute()` 编辑
  之后重跑 `verify_spec`，附带性破坏（某次布尔静默丢了一个孔、某次编辑刺穿了一堵壁）会被立即捕获
  —— 这正是 cad-cae-copilot 的"每次编辑都做回归 diff"，以我们的有效性/识别深度实现。
- **它补上 CADGenBench 的盲区。** 几何一致性评分（CD/IoU）会掩盖缺失的特征；特征实现性门能捕获
  体积增量会隐藏的"4 个孔里只有 3 个"。
- **它让意图可被检查。** 规格 *就是* 设计的 `F`+`C`；与 `design_audit`（Θ）、`script()`（H）、
  `resolve` 引用（A）结合，完整的 Arko-T `z` 在一次会话中成为一等之物。

## 范围

**MVP（一个 PR）：** 规格 schema（包络、实体数量/有效性、孔阵列与凸台特征、最小壁厚、参数范围）
+ `verify_spec()` + 分级报告，建立于现有工具之上。交付读取内联 JSON 规格或 `.spec.yaml` 路径的
`verify_spec`。

**之后（独立、可选）：**（a）`suggest_spec()` —— 从当前形状草拟一份规格，让 agent 可以确认/编辑
意图，而非从头编写；（b）把符合性判定 + 规格 + `script()` + STEP + 有效性报告折叠为单个
**可复现的设计包（reproducible design bundle）**（我们对 `.aieng` 包的回应 —— 但以几何正确性优先）；
（c）自动修复循环（`verify_spec` FAIL → `locate_gate_defects` / 特征 diff → 有针对性的 `execute`
→ 重新验证）。

## 实现（MVP —— 已交付）

`verify_spec(spec="", spec_path="", object_name="")` 位于 `tools/verify_spec.py`，仅组合已有的检查器
（无新几何代码、无子进程、无新依赖；`_GEOMETRY_TIMEOUT` op）。

**为 MVP 做出的决定：**
1. **`min_wall_mm` —— 推迟。** 今天没有干净的内核查询（`measure` 未暴露它），所以与其现在把它经
   `analyze_printability` 绕一圈，一份请求它的规格会返回 **UNVERIFIED**（诚实，而非静默忽略）。
   留待后续 PR 重访。
2. **规格输入 —— 两者都支持。** 内联 JSON（`spec=`）*和* `.json` 文件路径（`spec_path=`，经由
   现有的 `safe_output_path` 策略）。
3. **`conforms` —— 排除 UNVERIFIED。** `conforms = (fail == 0)`；UNVERIFIED 的要求从不计为通过，
   也不计为失败 —— 它们明确超出这道门的范围。

**已交付的检查：** `envelope_mm`、`solid {count, valid}`、`volume_mm3`、features
（`hole_pattern`/`hole`/`boss`）、`parameters`（顶层数值范围）。尺寸在 `max(0.1 mm, 1%)` 内视为匹配；
计数精确匹配；未识别的特征 `kind` → UNVERIFIED（绝不误报 FAIL）。输出的分级：`measured`、
`structural`、`recognised`、`unverified`。

**仍推迟（后续 PR）：** `robust` 分级（接入 `design_audit`）、`min_wall_mm`、YAML 规格、
`suggest_spec()`、可复现设计包，以及 验证→修复→再验证 循环。

## 非目标（刻意的克制）

- **无 CAE/FEA。** 需要求解器的 `targets` 被声明为 `unverifiable` 并报告 UNVERIFIED —— 我们不假装。
  （那是 cad-cae-copilot 的领域，是另一种押注。）
- **无 UI，无 agent 驱动，无新的重依赖。** 保持为一个专注的 MCP 服务器。
- **不是认证。** 报告每次都明确这么说。
- **不是 DSL。** 规格是一份薄的声明式映射，映射到已有查询，而非一种新建模语言。

## 风险 / 开放问题

- **特征识别是启发式的**（`recognised` 分级对此诚实）—— 一份要求未识别特征类型的规格会返回
  UNVERIFIED，而非误报 FAIL。分级体系将这一点纳入受控范围。
- **规格编写负担** —— 通过保持 schema 小、以及后续的 `suggest_spec()` 来缓解。
- **匹配语义** —— "Ø40 上的 4× Ø6.6" 有多严格？需要合理的公差（复用 `find_hole_patterns` /
  图纸 lint 中已有的标注匹配逻辑）。

## 成功指标

在编辑/规格驱动的 CADGenBench 夹具上：**"通过有效性门却漏掉/错放一个被请求特征" 的情形可测量地
下降** —— 这正是 Arko-T §5.5 点名、而我们现有任何门都抓不到的失效模式。次要：agent 不再过度宣称
（"零件是正确的"），因为该工具只会递给它们分级、有界的证据。

---

**一句话：** 把 build123d-mcp 从 *"这有一个有效形状"* 变成 *"这是你请求的要求中，哪些已被证明、
依据什么证据、哪些尚未"* —— Arko-T 的设计状态变得可检查，带上 cad-cae-copilot 的证据诚实性，
建立在我们独有的 B-rep 有效性深度之上。
