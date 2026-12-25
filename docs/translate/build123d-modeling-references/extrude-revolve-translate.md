> 本文是 [src/build123d_mcp/skills/b123d-modeling/references/extrude-revolve.md](../../../src/build123d_mcp/skills/b123d-modeling/references/extrude-revolve.md)
> 的中文译本，仅供阅读理解，**不是安装进技能目录的生效文件**。原文为准；原文改动后本译本需同步。
> 工具名、参数名、文件路径、API 名一律保留英文。

---

# 拉伸、旋转及其他从草图到实体的操作

把二维轮廓变成三维实体时阅读本文件：拉伸（extrude）、旋转（revolve）、扫掠（sweep）、
放样（loft）或加厚（thicken）。轮廓必须闭合；开放的线框会抛异常。

## 两种构建方式

**builder 模式**——在 `BuildPart` 内部，一个 `BuildSketch` 成为轮廓，随后的操作直接消费它：

```python
from build123d import *
with BuildPart() as p:
    with BuildSketch() as sk:            # 默认平面：XY
        Circle(10)
        Rectangle(6, 6, mode=Mode.SUBTRACT)
    extrude(amount=15)
result = p.part
```

**代数（algebra）模式**——把轮廓建成一个面，然后对它调用该操作：

```python
profile = Circle(10) - Rectangle(6, 6)
result = extrude(profile, amount=15)
```

## extrude

```python
extrude(to_extrude, amount, dir=None, both=False, taper=0.0, clean=True, mode=Mode.ADD)
```

- 除非给出 `dir`，拉伸沿轮廓面的**法向**进行。顺时针的轮廓朝向 −Z 并向下拉伸；
  传入 `dir=(0, 0, 1)`，或按逆时针列出点。
- `amount` 是距离。`both=True` 时两个方向各拉伸一半的量；`taper` 是以度为单位的拔模角。
- `mode` 选择布尔运算：`Mode.ADD`（默认，求并）、`Mode.SUBTRACT`（切除）、`Mode.INTERSECT`
  （保留重叠部分）、`Mode.PRIVATE`（一个不并入零件的参照形状）。
- `thicken(face, amount)` 给一个二维面加上厚度；`offset(sketch, amount=...)` 改变它的大小。
- 在 builder 模式下，`until=` 拉伸到下一个面为止，而不是固定的 `amount`。

## revolve

```python
revolve(profiles, axis=Axis.Z, revolution_arc=360.0, clean=True, mode=Mode.ADD)
```

- 轮廓是一个（或多个草图构成的）面，与旋转轴之间偏移开。与轴相切的轮廓能产生实体；
  跨越轴的轮廓会失败。
- 把轮廓放在包含该轴的平面里——`Axis.Z` 对应 `Plane.XZ`——再把它偏移开：

  ```python
  with BuildPart() as p:
      with BuildSketch(Plane.XZ):
          with Locations((12, 0)):
              Rectangle(4, 8)
      revolve(axis=Axis.Z)            # 整圈 360°
  result = p.part
  ```

- `revolution_arc` 小于 360° 时做部分旋转（例如 180° 得到一半）。
- 折线轮廓每个线段给出一个锥面；在表面会被看见的地方改用圆弧或样条。
  `EllipticalCenterArc` 和 `CenterArc` 接受 `start_angle` 和 `arc_size`，而不是起始角和
  终止角。

## sweep、loft、thicken、mirror

- `sweep(profile, path=...)` 拖着轮廓沿一条路径走——管材、装饰线条，以及任何沿曲线
  截面恒定的东西。
- `loft()` 按顺序桥接两个或更多截面；各轮廓的形状可以不同（从矩形到圆就是一个过渡件）。
  截面需要一致的特征顺序、边的对应关系和朝向——仅样本数量相等并不能保证放样是对的，
  而平滑放样是一条穿过所有截面的样条。当它必须只走截面指定的位置时，用 `ruled=True`。
- `thicken(face, amount=...)` 通过加上壁厚把一个曲面变成实体。
- `mirror(shape, about=Plane.YZ)` 关于一个平面做镜像反射；它**不会**求并，所以要自己
  把它们合起来（`half + mirror(half, about=Plane.YZ)`），或者在 `BuildPart` 内部构建。

## 构建之后

- 每次布尔运算之后都调用 `measure()`，并检查 `topology.faces` 是否变化——面数/边数没变，
  说明布尔运算静默失败了。
- 导出之前调用 `validate()`；写出的 STEP 还会被 `export()` 再检查一遍。
- 当操作数可能共享一个面时（重合的面会静默丢掉一个体），优先用
  `safe_fuse()` / `safe_cut()`，而不是 `+` / `-`。

改编自 text-to-cad（MIT，https://github.com/earthtojake/text-to-cad）。
