> 本文是 [src/build123d_mcp/skills/b123d-modeling/references/heavy-builds.md](../../../src/build123d_mcp/skills/b123d-modeling/references/heavy-builds.md)
> 的中文译本，仅供阅读理解，**不是安装进技能目录的生效文件**。原文为准；原文改动后本译本需同步。
> 工具名、参数名、文件路径、API 名一律保留英文。

---

# 重负载构建与裸 OCCT 配方

当某个 `execute()` 步骤装不进超时，或者你要做的编辑恰好针对**一个面**——沿自身法线延伸
一个凸台、删掉一个圆角——此时整块地加一个图元或切一刀都会把旧面留在结果里面，就来读
本文件。

Builder／代数式语法在 `build123d://quickref` 里，本文件不重复。

> **build123d 0.15+** 用 `nanocct` 取代了 `OCP`。下面凡是写 `from OCP.X import ...` 的
> 例子，都改写成 `from nanocct.X import ...`；`version()` 会显示你手上是哪个 build123d。

## 为什么"面重合就并起来"会失败

对于"加料"式编辑，要避免完全重合的面：它们常常并不出一个干净的实体。改为轻微互穿、
把新增特征埋进基体，或者用一个平面切做"先延长再修剪"。偶尔出现 `validate()` 通过而
`export()` 仍然拒收，在这类接缝上正是预期；近相切面或巨大的导入 B-rep 也会如此，因为
导出闸门会重新检查写出的那个 STEP。对导入的实体，宁可有针对性的实体修复，也不要大范围
形状愈合；全局愈合可能翻转面的朝向或让体积塌陷。当一次有效性或导出失败呈现出可辨认的
拓扑模式时，在写修复代码之前先调用
`repair_advice(error_text=..., goal=..., context=...)`——它返回的是通用配方和停止条件，
由 agent 在 `execute()` 里显式实现，而不是偷偷改写 B-rep。要对一个带中心镗孔的凸台做
编辑时，先调 `find_bored_bosses()`，列举出可能的镗孔／端盖候选，并在选择构造方法之前
发现被分裂的端盖面。

## 延伸一个凸台，或把任何平面／环形面沿其自身法线重新定位

抬高镗孔的沉孔开口、移动一个台肩，都是"重合面"陷阱的常见实例，而且有比互穿更好的
解法。这些特征在接缝处的截面是恒定的，所以在上面并一个新的圆柱、管子或环——不管是
顶对顶相接还是带重叠埋入——经常会把旧面留成一片融不掉的重复内部面（`validate()` 会因
"N mesh non-manifold edge(s) — faces meet >2-ways" 而 FAIL、两块仍然是分离的实体，或者
`validate()` 通过但 STEP 往返在旧面残片上重新检查朝向之后 `export()` 失败）。

如果 `find_bored_bosses()` 报告的是单个完整的端盖面，那就拉伸特征*自己*的那个面，而不是
另建一个图元放上去——从零件自身边界拉伸出的面共享完全相同的底层几何，因此后续的并运算
能干净地把它溶掉，而一个"位置刚好完全吻合"的新图元做不到。

如果端盖被分裂成多个面，**不要**只拉伸其中一个面然后试图把损坏的结果缝合起来。要用实测
的镗孔轴线和开口平面，显式地建出一段完整轮廓的延长段／套筒，以小重叠量并上去，然后把
中心镗孔连续地重新切穿新旧材料。这正是 `repair_advice()` 以
`split_bored_boss_extension` 返回的那个通用配方。

如果凸台／环形面的编辑仍然失败，把门禁报错文本和编辑目标一起交给 `repair_advice()`。
`split_bored_boss_extension` 和 `export_roundtrip_sliver_cleanup` 两个配方给出了更安全的
兜底做法：量出真实的特征轴线，显式建出完整轮廓的延长段，连续地重切镗孔，然后只有在写出的
STEP 往返把它暴露出来时，才移除贴近旧平面的极薄碎屑（sliver）。

### 单侧（只朝一端的某个目标延伸或重新定位——更常见的情况）

`BRepFeat_MakePrism` 会把该面变成一个棱柱*特征*，就地延长已有拓扑，因此根本不存在第二个
需要并上去的实体。方向取承面（seat）自身的法线——绝不要硬写一个轴，因为一个不沿零件主轴
的凸台（倾斜的、水平的、铸在壳体上的）需要它自己的方向；方向弄错会静默地把结果塌成零体积，
而 `IsDone()` 仍然是 True：

```python
from OCP.BRepFeat import BRepFeat_MakePrism
from OCP.gp import gp_Dir
# seat = 要移动的那个平面（如果它环绕一个镗孔或同轴孔，则是个圆环面）
n = seat.normal_at(seat.center())
mk = BRepFeat_MakePrism(part.wrapped, seat.wrapped, seat.wrapped, gp_Dir(n.X, n.Y, n.Z), 1, True)
mk.Perform(delta)  # delta = 沿轴移动的距离
if not mk.IsDone():
    raise RuntimeError("BRepFeat_MakePrism failed — seat face may not belong to part's topology")
extended = Solid(mk.Shape())
```

### 对称（凸台两端按相同的总量生长）

不需要裸 OCCT——把两端的端盖面各自沿自身法线 `extrude()` 总生长量的一半，然后把两段都并到
同一个滚动结果上（如果把第二段并到原始的 `part` 上、而不是并到已经延长过的结果上，会静默
丢掉第一端的生长量）：

```python
half = delta / 2   # delta = 总生长量；两端各长一半
top_ext = extrude(top_seat, amount=half)       # top_seat, bottom_seat = 凸台的两个端盖面
bottom_ext = extrude(bottom_seat, amount=half)
extended = part.fuse(top_ext).fuse(bottom_ext)
```

两种做法都一样：拉伸实际的那个面能保持截面完全不变——同轴的镗孔或孔会跟着外径一起延长——
所以校验方式是重新测量被移动面的新位置，而不只是看 `validate()` 是否通过；这种构造即使
`validate()` 通过，仍可能在更严格的 `export()` 往返检查上失败，而那个失败正是"该从加图元
再并换成本技法"的信号（如果你还没换的话）。

## 移除一个小特征（一个圆角、倒角或碎屑）

这是同一个陷阱的"减法"镜像。一次范围大到足以够着该特征的布尔切除，几乎总会带走比特征本身
更多的材料——切刀自己的轮廓很少与该特征的精确几何吻合，因此它也会削掉相邻面的材料，并可能
在零件别处引发无关的拓扑合并。应当改为精确地去除那个面：`BRepAlgoAPI_Defeaturing` 只移除
指定的那个面，并把相邻面延长以闭合缺口，除该特征自身的体积之外什么都不改变。

代码、严格的"单实体"解包，以及必须做的体积核对，都在 `build123d://skill/repair` 的第 3 级
（Rung 3）——运行 defeating 之前先读那一段，因为 defeaturing 可能静默填掉一个内孔，如果被
移除的那个面正是该内孔的壁。

在一个带根部圆角的凸台上验证过：一次大范围的环形切除移除了圆角自身体积的 **13 倍**（它同时
还削掉了相邻的凸台直壁），并让面数增加；而对精确的那个环面做 defeating 只移除了圆角的体积，
并且让面数*减少*，因为相邻面是延长并合并，而不是新增。如果一次切除带来的体积差远大于你本来
想移除的特征，这个不符就是"该换成本技法"的信号，而不是"再调调切刀尺寸"。
