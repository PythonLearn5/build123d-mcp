> 本文是 [src/build123d_mcp/skills/b123d-modeling/references/sketch-and-profiles.md](../../../src/build123d_mcp/skills/b123d-modeling/references/sketch-and-profiles.md)
> 的中文译本，仅供阅读理解，**不是安装进技能目录的生效文件**。原文为准；原文改动后本译本需同步。
> 工具名、参数名、文件路径、API 名一律保留英文。

---

# 草图、轮廓与 DXF

在构建二维轮廓、外轮廓、板件、垫片（gasket）或展开图（flat pattern），或者要导出
`.dxf` 时阅读本文件。二维轮廓是 build123d 的草图几何，它会成为一个面，随后你再对它
做拉伸、旋转、偏移或导出。

## 草图是平面上的一个面

在某个 `Plane` 上，用 `BuildSketch` 上下文（或以代数方式）构建轮廓；结果是一个 `Face`、
`Sketch` 或 `ShapeList`：

```python
from build123d import *

HOLE_D = 4.5

with BuildSketch() as cut:            # 默认平面：Plane.XY
    Rectangle(60, 40)
    Circle(HOLE_D / 2, mode=Mode.SUBTRACT)
result = cut.sketch                   # 单个面
show(result, "gasket_profile")
```

- **是局部轴，不是全局轴。**`BuildSketch(Plane.XZ)` 在该平面自己的 XY 里构建。
  用全局 `Axis.Z` 给它的边排序会得到不可预测的结果（在平面坐标里每个点的 Z≈0）；要改用
  对应的局部轴（XZ 草图用 `Axis.Y`）。
- **绕行方向决定拉伸方向。**闭合轮廓的面法向朝外由点序决定：`Polygon` 的点按逆时针
  列出（从 +Z 看）时朝 +Z、向上拉伸；顺时针的点朝 −Z、向下拉伸。
  `extrude(face, amount, dir=(0, 0, 1))` 可以覆盖它，而对采样点做镜像会把它们翻转。
- **让轮廓闭合。**`Rectangle`、`Circle`、`Ellipse`、`Polygon` 和 `Text` 构建封闭几何；
  在 `BuildLine` 内部，`Line`、`CenterArc`、`RadiusArc`、`JernArc` 和 `Spline` 构建的是边，
  一个闭合的 `BuildLine` 再加上 `make_face()` 才得到一个面。用 `edge @ t`（位置）和
  `edge % t`（切向）把曲线串起来，而不重复写坐标。
- **用 offset，不要手算偏移坐标。**`offset(amount=...)` 放大（正值）或缩小（负值）一个
  轮廓，并且除非给出 `kind=Kind.INTERSECTION`，外角会被圆角化。负值达到或超过最窄特征的
  一半时，轮廓会被吃掉并抛异常。
- **文字**是 `Text("REV B", font_size=6)`，以字形轮廓写出——切割和打标工序链消费的是
  几何，不是一个文本实体。

## 把轮廓铺到 Z=0 上，得到干净的平面导出

从三维零件派生的展开图就是它的某一个面，按它是什么把它选出来并铺到 z=0 上：
对平行于 XY 的面用 `Pos(0, 0, -z) * face`（其中 `z` 是该面的高度）。轮廓要从零件真实的
拓扑派生，而不是手工重画；只有在没有可靠的三维拓扑可依据时，才手工画外轮廓。

## 导出 DXF

MCP 的出口是 `export("gasket.dxf", "dxf", object_name="gasket_profile")`——它写出一个已注册的
二维草图，并把导出的包围盒与边数回显出来作为健全性检查。该格式不接受三维实体；先投影或取其面。

需要按工序自定义图层时，在 `execute()` 里用 `ExportDXF`（来自 build123d）构建文件。请传绝对
路径——相对路径是相对 MCP 服务器的工作目录解析的，不是项目目录：

```python
from build123d import ExportDXF

exp = ExportDXF()
exp.add_layer("CUT", line_weight=0.5)
exp.add_layer("ENGRAVE", line_weight=0.25)
exp.add_shape(profile, layer="CUT")
exp.add_shape(mark, layer="ENGRAVE")
exp.write("/absolute/path/out/gasket.dxf")  # 绝不要只写一个相对文件名
```

- 让每一个画出来的形状都留在 z=0 上、1:1、单位为毫米。从实体上取下的面位于该实体的
  那个高度，所以要先把它移下来。
- 给每个 CAM 工序单独一个图层；图层名要说明它的用途（切割图层里的轮廓必须闭合）。
- **曲线仍然是曲线：**每条边写成一个实体，因此圆角处导出为一段圆弧，孔导出为圆。

## 检查轮廓

- `measure()` 确认面积、包围盒和拓扑；每个切割轮廓都必须闭合。
- `render_view(direction="top", projection="orthographic", save_to="tmp/gasket.png")`
  按车间阅读图纸的方式来画它——平面的、从上往下看。
- 这里没有 DXF 阅读器：`export()` 会报告写出的包围盒与边数，拿它们和轮廓比对即可，图层和
  布局到 CAM 软件里再看。曲线相互重叠或端点之间留有空隙，
  属于绘图错误，不是车间自行决定的事。

改编自 text-to-cad（MIT，https://github.com/earthtojake/text-to-cad）。
