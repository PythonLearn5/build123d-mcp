# 参数化特征生成配方

七个函数都已注入 `execute()`，无需导入，也不自动修改毛坯或注册对象。用 `list_helpers()` 查签名，`build123d://quickref` 有可运行的组合示例。尺寸为 mm，局部原点在起始面，沿 +Z 构造；可选关键字 `frame=Plane.XY` 指定安装平面。所有长度参数须有限且大于 0.00001 mm；这不是制造公差，也不保证接近内核容差的组合能成功构造。

| 函数及参数 | 返回什么、如何定位 | 不支持或拒绝 |
|---|---|---|
| `keyway_tool(radius, width, depth, length)` | 平底方端直键槽刀体。`radius` 为毛坯半径，位于轴的 +X 侧；槽底 x=`radius-depth`，槽长从 z=0 起算 | 深度须小于半径，宽度须小于槽底弦长；不是圆头铣刀槽 |
| `ring_groove_tool(radius, depth, width)` | 环形切削体，内半径为 `radius-depth`，`width` 是轴向宽度 | 深度不能达到轴心 |
| `stepped_hole_tool(diameter, counter_diameter, depth, counter_depth)` | 两级同轴圆柱刀体；小径在底，大径在孔口 `z=depth`。毛坯范围决定是盲孔还是通孔 | 大径必须大于小径，扩孔深度须小于总深 |
| `pocket_tool(points, depth)` | 简单 XY 多边形拉伸刀体，接受凹轮廓及顺/逆时针顶点 | 3 至 128 个不同顶点，不重复首点，不接受自交、零面积、内环或曲线 |
| `gusset_rib(length, height, thickness)` | 直角三角筋沿 +X、+Z 展开，厚度沿 Y 居中；用 `safe_fuse` 与毛坯有体积重叠地连接 | 不自动延伸至相邻壁，不自动加圆角 |
| `helical_shaft(radius, depth, length, pitch, starts=1, *, kind, fraction, hand, phase)` | 完整凸棱轴（`ridge`，默认）或开槽轴（`groove`），不是螺旋刀具。外半径 `radius`、根半径 `radius-depth`；每节距的凸棱或槽占比 `fraction` 默认 0.4 | 支持 1 至 12 头，长度/导程在 0.01 至 12 转，`0<fraction<1`，`depth<radius`；不支持变导程、圆滑退尾或标准牙型 |
| `transition_tube(square, diameter, length, wall)` | 开口方管直线放样至同轴圆管，参数为方口外宽、圆口外径、轴向长度、端面壁厚 | `2*wall` 须小于两端外尺寸；不支持弯曲中心线、偏心出口或保证中段等壁厚 |

**螺旋定位**：导程 = `starts × pitch`。每个高度的横截面由圆弧和径向侧边组成；`phase`（默认 0°）是起始面上第一条棱或槽的中心角。右旋（默认 `hand="right"`）沿 +Z 前进时相位增加，左旋相反。两端在 z=0、z=`length` 平截。

```python
from build123d import *
blank = Solid.make_cylinder(10, 40)
shaft = safe_cut(blank, keyway_tool(10, 4, 3, 24),
                 ring_groove_tool(10, 2, 3, frame=Plane.XY.offset(30)))
show(shaft, "shaft")
```

```python
from build123d import *
plate = Box(50, 40, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))
hole = stepped_hole_tool(6, 12, 10, 4)
pocket = pocket_tool([(8,0),(16,0),(16,3),(12,3),(12,8),(8,8)], 5,
                     frame=Plane.XY.offset(6))
rib = gusset_rib(8, 7, 2, frame=Plane(origin=(-20,0,9.5)))
result = safe_fuse(safe_cut(plate, hole, pocket), rib)
show(result, "plate")
```

```python
rotor = helical_shaft(6, 2, 15, pitch=4, starts=3, phase=26)
show(rotor, "rotor")
tube = transition_tube(24, 18, 24, 2)
show(tube, "adapter")
```

生成器检查构造结果是一个有效的正体积实体，但不替代对成品的验证。布尔后应确认实体数、实际切入深度与剩余壁厚，并在导出前运行 `validate`。阶段一的[独立基准](reference-parts.md)保留不变。

## 实测与重建

`measure_feature(shape, kind, *, point=(0,0,0), frame=Plane.XY, declared=None, tol_mm=0.01)` 是 `execute()` 内的只读函数。`frame` 是安装平面，`point` 以其局部坐标表示。导入的单实体也可测，不要求原生成参数。

| `kind` | 探针放置与实测依据 | `measured` 字段 |
|---|---|---|
| `pocket` | 放在槽腔空隙中；沿局部 X 找两侧平行平面，沿 −Z 找平底。要求两壁从同一底面延伸到等高槽口，向 +Z 开放 | `width_mm`、`depth_mm`（该截面，不是任意腔体全局尺寸） |
| `wall` | 放在材料内部；沿局部 X 测到两张相对且垂直于探针的平面 | `wall_mm`（局部壁厚，不是全件最薄处） |
| `helix` | 原点在轴线上，轴朝局部 +Z；检查两组半径上的完整螺旋边、转角随高度的变化以及各头的相位间距 | `lead_mm`、`pitch_mm`、`starts`、`hand`。适用于阶段二的矩形恒导程凸棱/槽，不支持任意牙型和拆分棱线 |

例如 `measure_feature(plate, "pocket", point=(0,0,8), declared={"width_mm":8})`。`declared` 是设计输入的副本；`measured` 仅含实测。`status="measured"` 表示有测量证据，**不表示符合声明**：逐项看 `checks` 中的 `pass`、`mismatch` 或 `unverified`。缺少可确认的几何时返回 `status="unverified"`（未验证）及原因，不用声明补值。长度以 `tol_mm` 绝对容差比较，头数和旋向精确比较。

**有源模型**：运行 `execute_file(path="examples/editable_channel.py", result_name="result")`（路径须满足服务端输入目录限制）。该[样例](../examples/editable_channel.py)用槽宽驱动孔中心位置，改变槽宽不会改变孔到槽边的净距。编辑 `design_parameters` 后重跑同一文件即可；实测断言失败会回滚。成功修订的 SHA、`declared_parameters` 和体积分开记录。仅当参数表为 1 至 64 个有限、绝对值小于 `1e100` 的数值，且键为不超过 80 字符的标识符时才留档；不自动推断任意脚本的参数或依赖图。

**仅有 STEP**：先导入并注册为 `part`，再调用 `inspect_features(target="part", families="section_recesses,through_steps")`。将返回的完整绑定 ID 原样传给 `edit_feature(feature_id=..., object_name="part", deepen_by=1.5, result_name="deeper")`；调用后重新检查新件，不能沿用旧 ID。`deepen_by` 是增量，单位 mm，与改通孔用的 `diameter` 互斥。

仅接受底面法向为调用者 **+Z** 的简单矩形贯通槽或台阶，沿 −Z 加深；底下需额外留有至少 0.01 mm 材料。提交前核对去料棱柱、非目标面和 `diff_step`，任一检查失败则保持原件。倒角、盲端、倾斜底面和任意特征树的反向编辑不在本阶段范围内。
