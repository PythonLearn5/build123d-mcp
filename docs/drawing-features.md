# 按图约束的孔、窗口与局部齿带

六个 helper 在 `execute()` 的几何 worker 内可直接调用，不新增 MCP 工具。尺寸单位 mm、角度 °，位置和截取高度均相对于 `frame`。以下试件是**独立给定完整约束的教学件**，不是原图右下窗的定稿轮廓。

## P0：解析轮廓与独立量测

```python
from build123d import *
datum = dict(view="fixture XY", datum="O", source="fixture", target="window d")
points = [(0,-300),(400,-300),(400,-120),(0,-120)]
rows = [dict(datum, kind="line", points=[p,q]) for p,q in zip(points, points[1:]+points[:1])]
rows[1]["end_fillet"] = 100
rows[2]["end_fillet"] = 50
host = Pos(-10,-340,0) * Solid.make_box(420,240,12)
ends = host.faces().sort_by(Axis.Z)
termination = dict(datum, mode="through_web", start_face=ends[0], face=ends[-1])
result = safe_cut(host, drawing_pocket(rows, termination))
checks = [dict(metric=k, at=p, target=v, tol=0.01, source="fixture acceptance") for k,p,v in [
    ("horizontal_y",(160,-120),-120), ("radius",(371,-149),100),
    ("radius",(15,-135),50), ("depth",(160,-120),12),
    ("join_error",(300,-120),0), ("tangent_deg",(300,-120),0)]]
evidence = inspect_window(result, 4, (200,-200), checks)
assert evidence["status"] == "pass"
```

每条边携带 `view`、`datum`、`target`、`source`；其 `points` 或 `end_fillet` 是对应几何值。`source` 仅接受 `drawing`、`derived` 或 `fixture`；推导过程应另记在约束表。`pending` 以及未选定的多解不能交给生成器。它校验**显式**输入，不从位图决定引线指向，也不会自动识别被错误标为“已确定”的坐标。

`drawing_pocket` 接受 2–128 条有序边：`line` 为起终点，`arc` 为起点、弧上点、终点（确定弧向）。`end_fillet` 在对应顶点求二维相切圆角，不把圆弧折线化。单环，无内岛或样条。`blind` 用正 `depth`；`to_face` 和 `through_web` 要传入宿主上选定的两个**有界平行平面**，两面均须覆盖刀体截面，起始面须位于局部 Z=0。后两种模式构造到同一个终止面，不代表已证明中间没有其它宿主；用保留量规独立检查。无解或未确认时抛错，不切料。

`inspect_window` 以内部测点选取截面上的唯一内环，不依赖生成参数或面序号。`at` 指定待验边或切点附近的独立测点，不能拿实际轮廓反推预期值。返回实测边及 `target/measured/delta/tolerance/source`。位置、半径与深度用 mm，切向偏差用 °。空检查表仅返回 `measured`；不能选定边环时为 `unverified`。`depth` 是指定直壁的轴向跨度，**不等于通底证明**。加工圆角或有退刀结构时应避开口沿、改选直壁或放弃判定。数值构造容差与工程验收容差分开。

| 原图窗口 | 可记录的独立约束 | 尚缺或待核实，不生成刀体 |
|---|---|---|
| a 右上 | 正视图 O，水平下边 `y=+250`，端部 R50 | R550/R755 的实际弧、切点和终止面 |
| b 左上 | 正视图 O，19 偏移及 30° 方向 | 偏移基线、R774/R665/R531 所指实体边及剖面 |
| c 左下 | 正视图 O，101、25°、15° 和局部 19 | 辅助线至轮廓边的尺寸链与两端面 |
| d 右下 | 正视图 O，水平上边 `y=-120`，R50 与 R100 分别定位 | 40° 方向与邻弧归属、实际切点和终止面 |

## P1：逐孔定位与材料保护

`drawing_holes(rows, frame=...)` 返回 `{孔编号: 刀体}`。每行包含上述证据、唯一 `target`、`xy`、`diameter`、`termination`；可逐行覆盖 `frame`。没有等分或补齐操作。16 个配作孔没有配准表时不建。`inspect_hole_table(shape,z,rows,frame=...,tol_mm=...)` 比对该截面**全部完整圆孔**（包括主孔和偏心孔）；位置或数量不符、多余孔、直径不符均不通过。应在各孔的直孔段分别选截面；该检查不验证螺纹或 H7 配合工艺。

`inspect_regions(shape,[(名称,"clear"或"material",检验实体),...],tol_mm3=...)` 比较**整块量规**与零件的交叠体积；净空目标为 0，余壁或盲底目标为量规体积。量规应由独立尺寸定义，略避开公切边；不得从待检孔复制。截面检查配合轴向量规，才能区分孔壁仍存在但孔中被局部加料、盲孔过深或背侧孔座消失。

## P2：局部齿带与扫描叠图

`inspect_sector(shape,z,teeth,phase,root,tip,frame=...,tol_mm=...,expected_count=...,expected_ends=...,tol_deg=...)`：`teeth` 为全周理论分度数，`phase` 为第零齿中心，`root/tip` 为半径。在齿宽内部取垂轴截面，只使用外轮廓；每个齿距按 64 个角间隔取样，在至少三个对称满高齿之间取中值轮廓，比较齿顶及两侧齿廓。输出重复完整轮廓数、异常工位、无齿工位及端齿中心角。支持绕基准轴呈星形、由线和圆弧组成的直齿截面，不要求主孔与偏心孔参与统计。没有可用参考齿时为 `unverified`。`partial_stations` 表示轮廓异常，也可能是曲柄端过渡，不能据此宣称测得缺损类型。该法不能排除所有齿同样画错、两个采样点间的小缺口或齿宽其它位置的缺陷，更不是啮合或齿轮精度检定。

扫描叠图在会话外运行：`python scripts/drawing_overlay.py scan.png overlay.json review.png`。JSON 含 `segments`（`inspect_window` 返回的实测线弧，每边三个 XY 点）和 `controls`（三个有标签的对应点，例如 `{"xy":[0,0],"pixel":[530,650]}`）。前两点定等比例旋转、平移并处理图像 Y 向下；第三个非共线点独立检查镜像或配准残差，默认限 3 px。不同视图分别配准。红线只用来发现漏线、错侧和边界偏离，不能用像素判定 H7/H9。扫描倾斜、非均匀伸缩或配准失败时不要强行叠图。

回归入口：`python -m pytest tests/test_drawing_features.py`。对照件包括旋转平面下的 STEP 回读、错圆角、水平边移位、错深度、五等分、主孔堵塞、背面误穿和截断端齿。

## 对已有曲柄齿轮 STEP 的复核

对象为 `zuo_qubing_chilun_H65A.1.38.1.step`，只读，以下不是对原图或制造件的验收：

- [四窗扫描叠图](crank-window-overlay.png)：黑线为原图，红线取自模型 `z=110` 的四个窗口内环，每环读出 54 段。原图按 1.72 倍 PDF 页面坐标栅格化；在裁剪前用主轴 O `(540,656)` 与右侧 R780 孔心 `(802,656)` 定位，用上方 R780 孔心 `(539,394)` 检查，残差 1 px。下方两窗的端部和下部曲柄边界明显不符；残差小不意味着窗口尺寸合格。
- 主孔净空：用 `z=10..200`、R254 的同轴检验圆柱（比名义孔半径小 1 mm）检查 `clear`，实际与材料重叠约 **6,418,295 mm³**，目标为 0。原来的孔识别只证实 Φ510 圆柱面存在，不能据此判定主孔畅通。
- 齿带：`z=110`，分度 102、相位 `180/102°`、R895/R935.714、轮廓比较阈值 0.75 mm。在这个截面上，83 个工位符合重复完整轮廓，4 个端部附近工位不符，其余 15 个为低于齿顶的平坦工位。**不能据此签收 85 个整齿**；需单独复查曲柄端部过渡。0.75 mm 是本次诊断的比较阈值，不是齿轮加工公差。
