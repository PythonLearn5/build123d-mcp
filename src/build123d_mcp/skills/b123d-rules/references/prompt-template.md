# Producing the feature prompt

`assets/feature_prompt_template_v1.md` is the skeleton, and its own sentences are the rules — do not
paraphrase them back into the output. Copy it to `specs/<drawing-number>.md`, replace every `{{…}}`,
delete the F03 示例 block, and keep the template's section order. This file covers only what the
template leaves undecided: the reading order, the judgements it cannot make for you, the hand-off to
参数.json, and the check before the prompt is called done.

## Order of work

1. `inspect_drawing()` / `prepare_drawing()` the views first, then list candidate features. Count from
   the views and sections, not from intuition about what such parts usually have.
2. Fix 全件基准 before any feature row — a child's position is meaningless without it.
3. Write the whole tree (ids, indentation, `依赖`) for every feature before detailing any one of them.
   Detailing as you go is how a later discovery forces a renumber.
4. Then per id, the four elements.
5. Finally the acceptance column: one measurable item per id, minimum.

## Judgements the template does not make

**Splitting granularity.** One id = one `execute()` = one acceptance record. Split when a feature needs
its own `profile`, its own 终止面, or its own distinguishing measurement; merge only genuinely identical
instances of one array. A part with 12 ids you cannot describe in 12 steps is split wrong.

**Where the datum comes from.** 原点 / 主轴正向 / 角度零位 are frequently implied by the drawing frame
rather than printed. If you cannot point at the line that fixes it, it is a `缺失值`, not a licence to
pick a convenient origin — record the question, then locate every dependent feature by relation to the
printed geometry so the answer only has to be applied once.

**修饰类特征 (圆角 / 倒角 / 抽壳).** Give them their own ids at the end of the tree and list every
upstream id in `依赖`; they are the features most likely to fail on a face a neighbour consumed, so they
need their own snapshot boundary rather than riding along with F04.

**数量与阵列.** The template's rule is the constraint; the practical tell is that a bolt circle gives you
count and diameter but not the starting angle. If 角度零位 is unresolved, the array is unresolved too —
put it in the same `缺失值` entry as `blocks`.

**Reading a value off a raster drawing.** A pixel read or a scale-bar interpolation is never a `确认值`;
it goes to `待确认值` with `needs` naming the question that would promote it. Copy that wording into the
prompt's 参数 bullet too, so the number is not laundered into certainty by passing through the prompt.

**Unresolvable conflict between two views.** Report both values and the conflict. Choosing one and
modelling it is the failure mode this whole gate exists to prevent.

## Hand-off to 参数.json

Every field you fill has exactly one home in the ledger (see `references/params-json.md`):

| Prompt field | 参数.json |
|---|---|
| 全件基准 line | `基准` (each datum with `source`, or a `缺失值` entry) |
| tree row + `依赖` | feature node's `id` / `名称` / `类型` / `依赖` / `子特征` |
| 定位 offsets and angles | that feature's `确认值` / `待确认值` / `缺失值` |
| 参数 variables and `profile` | the same keys, plus `派生` for anything computed from them |
| values the step leaves behind | `产出基准` |
| 验收 items | `验收[]` — 期望 / 允差 filled now, 实测 / 状态 after the build |

Write the ledger node immediately after finishing each feature block, not in one pass at the end; a
number that has to be remembered across nine features will be remembered wrongly.

## Before the prompt counts as frozen

- No `{{…}}` and no 示例 block left; nothing in `docs/prompt/` is referenced instead of copied in.
- Every id has all four elements, and every `依赖` target exists and appears earlier.
- Every number in the prompt appears in the ledger under that feature, in some bucket, with a `source`
  or a `needs` or a `question`.
- Each 验收 item is measurable on the solid — a face/edge quantity, a distance between named datums, or
  a section offset. "Looks right in iso" is not an item.
- `design_audit` / `validate` / `export`, the snapshot boundary and the one-feature-per-`execute()` rule
  come from SKILL.md — cite them, do not restate them per feature.
