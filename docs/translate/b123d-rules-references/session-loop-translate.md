> 本文是 [src/build123d_mcp/skills/b123d-rules/references/session-loop.md](../../../src/build123d_mcp/skills/b123d-rules/references/session-loop.md)
> 的中文译本，仅供阅读理解，**不是安装进技能目录的生效文件**。原文为准；原文改动后本译本需同步。
> 工具名、参数名、文件路径、API 名一律保留英文。

---

# 会话循环（硬规则背后的细则）

仓库根目录的 `default_prompt.md` 是同样内容的系统提示词形态；本文件是会话加载不到它时的工作版本。

## 循环

```
reset (仅新零件)
  └─ 按提示词里的特征逐个执行:
       list_helpers() 一次，仅第一次
       save_snapshot(name)                       # 任何有风险的动作之前
       execute(from build123d import *; …; result = …)
       measure()                                 # 面数和体积的变化符合预期吗？
       compare(a=…, b=…, kind="fit")             # 定位零件之后
       render_view()                             # 只在数字已经对上一致之后
  └─ design_audit() → validate() → export(format="step,stl")
```

有东西看着不对：`restore_snapshot(name)`，或者 `reset()`。不要在一个已经坏掉的状态上继续叠补丁。

## 命名空间与对象

- 跨 `execute()` 调用只有一个持久命名空间，变量会存活。每段代码都以 `from build123d import *` 开头；
  最终实体绑定到 `result`（或者用 `with BuildPart() as bp:`，然后 `result = bp.part`）。绝不在
  `execute()` 里 import `build123d_mcp`。
- `show(shape, "name")` 注册一个零件：`render_view(objects="frame")`、
  `render_view(objects="frame:blue,axle:red")`、`measure(object_name="frame")`、
  `compare(a="axle", b="frame", kind="fit")`、`export(filename="frame", format="step",
  object_name="frame")`。光一个 `render_view()` 会把所有已注册对象各用一种颜色显示出来。
- 注入的 helper（`safe_cut`、`safe_fuse`、`clean_shape`、`wire_from_segments`、`inspect_window`、
  `annotate`、`save_json` …）不属于 build123d——从 `build123d` 导入它们会失败。它们不需要 import；
  用 `list_helpers()` 确认签名。
- 快照捕获的是几何（当前形状 + 所有 `show()` 注册的对象），**不是**命名空间。`restore_snapshot` 之后，
  需要把定义后续变量的那些 `execute()` 调用重跑一遍。`reset` 也会清掉快照。

## 编写方式

规则 4 和规则 9 在此适用；它们没说到的部分是：`design_audit()` 报出"没有具名参数"，意思是程序开头的
参数块缺失，不是这个零件没问题——把关键尺寸提出来重跑。这个参数块也是之后 `b123d-edit` 一轮能保持
廉价的原因：改参数会自动传播，而内联常量得先被找到。收尾步骤放到最后，因为它们会消耗邻居特征还需要
选取的那些面。

## 渲染

- 圆柱面和小特征用 `quality="high"`——它能减少网格化带来的伪影。
- 用 `clip_plane="x"|"y"|"z"` 在不导出的情况下检查孔和内腔。
- 大型导入件：高质量或被裁切的渲染可能撞上 worker 超时。先 `measure()` / `cross_sections()`，
  再取最小的目标视角。
- 首次装配后、圆角/抽壳/放样之后、或用户要求时渲染。布尔操作后 `measure()` 已经确认过了，就不再渲染。

## 几何陷阱

- 不要配合 `is_inside()` 构造大范围点阵；用 `cross_sections()` 或裁切渲染。
- 曲面或 BSpline 面上的孔：孔轴取自 `find_holes`。面中心和包围盒中心都可能不在轴上。
- 完全贴合的相加面不一定可靠地 fuse。让两者轻微互穿、把特征埋进基体，或者先延长再用一次平面切除修齐。
- 处理导入件时优先做定向的实体修复；大范围愈合可能翻转面的朝向或压掉体积。某次修复或布尔操作超时，
  就把它单独作为一次 `execute()` 运行，重新导入，再验证。

## 标准件

`search_library("keyword")` → `load_part(name, '{"bore": 8.0}')` → `bd_warehouse` → 基础几何体。
两个库工具都要求服务器带 `--library PATH`（或 `BUILD123D_PART_LIBRARY`）运行；搜索是对
name / description / category / tags 做大小写不敏感的子串匹配，所以中文标签（轴承）同样有效。
命中库件优于等价的 `bd_warehouse` 类，因为库件携带了项目自己的约定。用 `bd_warehouse` 时在
`execute()` 内部 import，例如
`from bd_warehouse.bearing import SingleRowDeepGrooveBallBearing`。

## 二维图纸

只用 `build123d.drafting` 加 `build123d_drafting` 的 helper。绝不用 reportlab / matplotlib /
cairosvg / svgwrite——如果 `build123d_drafting` 缺失，让用户 `pip install build123d-drafting-helpers`
后重试，而不是换一个库。

1. 写图纸代码之前先读 `build123d://drafting`；只有工具、没有资源的运行环境取不到它，所以依赖本节加
   `workflow_hints()`。
2. 先建好三维零件；对每个视图做 `view_axes(camera, up, look_at)`，并在放置任何标注**之前**确认轴的
   对应关系——一个翻转的轴会把你手工排布的所有东西都镜像掉。
3. 每个视图做一次 `project_to_viewport(...)`；`set_page(w, h, margin)`，这样边界才可检查。
4. 用 helper 类做标注——`Dimension(p1, p2, "above", offset, draft, label=…, basic=…)`、
   `Leader(callout=HoleCallout(...))`、`Centerline`、`DatumFeature`、`FeatureControlFrame`、
   `TitleBlock`——平行排布的一串用 `place_dims` / `place_labels`。每个 helper 本身**就是**一个
   `Sketch`；在同一个墨层上用 `Compound(children=[...])` 组合。不要手写带符号的偏移，不要裸装
   `ExtensionLine`。
5. 给每个标注做 `annotate(obj, name)`，然后 `lint_drawing()` 把违规清零：轴对调、标注重叠、
   标签与实测不符、引线穿过文字、越出边界。
6. `render_drawing()` 用眼睛过一遍；交工时 `export(name, "dxf")`，出文档时用 `"svg"` 或 `"pdf"`。

约定：每个特征只定位一次；标注到功能面/基准面，不要标到隐藏线上；尺寸不要跨视图；最小的尺寸最靠近
零件；每个方向只用一种体系（基准制或链式，不能混用）；`position` 公差需要 `basic=True` 的尺寸；
写明第一角还是第三角投影，并按此布置视图。

## 资源

`build123d://drafting`、`build123d://quickref`、`build123d://selectors`、`build123d://session`、
`build123d://bd_warehouse`。只有工具的运行环境取不到它们——改用 `workflow_hints()` 和
`list_helpers()`，不要在解析不了的 URI 上空耗轮次。
