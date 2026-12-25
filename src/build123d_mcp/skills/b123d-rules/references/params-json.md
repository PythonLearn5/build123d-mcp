# 参数.json — the per-feature parameter ledger

`specs/<drawing-number>_参数.json`, UTF-8, no comments, no trailing commas. One object per feature,
nested the way the feature tree is nested in the prompt, and each feature carries **its own** build
parameters inside its own node. There is no global dimension pool: a number lives exactly where the
step that consumes it lives.

## Shape

```json
{
  "图号": "AX-2201",
  "零件名称": "泵体端盖",
  "基准": {
    "长度单位": "mm", "角度单位": "deg",
    "原点": {"说明": "底面中心", "状态": "确认值", "source": "图纸标题栏 + 主视图"},
    "主轴": {"说明": "+Z 朝向观察者", "状态": "确认值", "source": "主视图"},
    "实体数": 1,
    "受保护区域": []
  },
  "特征": [
    {
      "id": "F01", "名称": "基体", "类型": "建立基体", "依赖": [],
      "确认值": {
        "f01_outer_d": {"value": 62.0, "unit": "mm", "source": "主视图 Φ62"},
        "f01_height":  {"value": 18.0, "unit": "mm", "source": "主视图"}
      },
      "待确认值": {},
      "缺失值": {},
      "派生": {"f01_outer_r": "f01_outer_d / 2"},
      "产出基准": ["top_face_z", "axis_z"],
      "验收": [
        {"检查": "包围盒", "期望": "62×62×18", "实测": null, "允差": 0.05, "状态": "unverified"}
      ],
      "子特征": [
        {
          "id": "F02", "名称": "盲腔", "类型": "去料", "依赖": ["F01"],
          "确认值": {"f02_depth": {"value": 9.5, "unit": "mm", "source": "剖视图 A-A"}},
          "待确认值": {
            "f02_floor_r": {"value": 1.5, "unit": "mm", "source": "剖面像素读数",
                            "needs": "腔底圆角是否计入加工面，需工艺确认"}
          },
          "缺失值": {},
          "派生": {"f02_floor_z": "top_face_z - f02_depth"},
          "产出基准": ["pocket_floor_z", "pocket_cx", "pocket_cy"],
          "验收": [],
          "子特征": [
            {
              "id": "F03", "名称": "腔底盲孔", "类型": "去料", "依赖": ["F02"],
              "确认值": {"f03_diameter": {"value": 6.0, "unit": "mm", "source": "详图"}},
              "待确认值": {},
              "缺失值": {
                "f03_depth": {"question": "孔深自腔底还是自外底面量起？图纸两处标注不一致",
                              "blocks": ["F03", "F04"]}
              },
              "派生": {"f03_floor_z": "pocket_floor_z - f03_depth"},
              "产出基准": [],
              "验收": [
                {"检查": "孔轴相对 F02 腔轴偏移", "期望": "0", "实测": null, "允差": 0.02,
                 "状态": "blocked"}
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

## What the bucket fields must contain

The buckets and their required keys are in SKILL.md; what makes an entry usable is the payload:

- `source` is what separates a `确认值` from a guess — name the view, section, note or user message that
  fixes the number, the thing you would quote back when someone challenges it.
- `needs` is what separates a `待确认值` from a `确认值` — say exactly which question would promote it,
  not "to be confirmed".
- `blocks` lists ids, so a frozen leaf does not silently freeze an unrelated branch.

`派生` expressions resolve against keys in the same ledger, so a re-run recomputes them. `产出基准`
names the variables a step leaves behind for its children (`pocket_floor_z`) — how a child derives
position instead of re-reading the drawing.

## Naming rule

The shared-name rule from SKILL.md resolves to four mechanical checks:

- Key = lowercased feature id + `_` + dimension name in snake_case: `F03` + depth → `f03_depth`.
- The prefix is mandatory even when the name looks unique; it is what makes `f02_depth` and
  `f03_depth` provably different numbers and keeps the ledger mergeable per feature.
- Derived keys use the same prefix (`f03_floor_z`). Keys in `产出基准` are unprefixed datum names and
  must not collide with parameter keys.
- Do not rename a key to fix a build error — fix the prompt, or update prompt + ledger + script
  together in one change.

## Moving through the build

1. Write the ledger skeleton while filling the prompt: ids, tree, 依赖, then one bucket per dimension
   as you read it off the drawing.
2. Inside the session, also re-declare any `待确认值` you were told to build, and evaluate `派生` from
   the locals rather than pasting numbers in.
3. Hand measured values back with `save_json(stem, data)`, then merge them into `验收[*].实测` and flip
   `状态` to `pass` / `fail` — the merge is the file-tool step outside the session.
4. A feature may not move to `pass` while it holds a `待确认值` or a `缺失值`. That status is what the
   final report repeats verbatim.
