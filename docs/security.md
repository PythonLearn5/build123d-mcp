# 安全

## 威胁模型

build123d-mcp 通过 `exec()` 执行由 AI 生成的 Python 代码。主要威胁是
**提示注入（prompt injection）**：用户要求 AI 分析的文件或网页中的恶意内容，
诱导 AI 以读取文件、窃取数据、运行 shell 命令或建立网络连接为意图调用
`execute()`。

这是一个本地开发工具，并非面向多租户或生产部署设计。

---

## 防御措施

每次 `execute()` 调用都应用三层防御。

### 1. AST 检查（执行前）

在调用 `exec()` 之前，先解析代码并遍历 AST。该检查会拒绝：

- `import <module>` 或 `from <module> import ...`，其中根模块不在白名单中
- 对 `eval`、`exec`、`compile`、`open`、`__import__`、`breakpoint`、`input` 的直接调用
- 对 `getattr`、`vars`、`dir`、`hasattr` 的直接调用（防止基于字符串的 dunder 绕过）
- 任何对 dunder 属性（名称以两个下划线开头并以两个下划线结尾）的显式访问

**导入白名单：** `build123d`、`math`、`numpy`、`typing`、`collections`、`itertools`、`functools`、`copy`

这会在任何代码运行之前阻断常见的注入模式：

- shell 访问：`import os`、`import subprocess`
- 文件系统：`import pathlib`、`import shutil`、`from os.path import ...`
- 网络：`import socket`、`import urllib`、`import requests`、`import http`
- 代码注入：`eval(...)`、`exec(...)`
- 文件 I/O：`open(...)`
- 子类遍历：`().__class__.__bases__[0].__subclasses__()`
- 基于字符串的 dunder 绕过：`getattr(obj, '__class__')`、`vars(obj)['__class__']`

**关于 dunder 拦截的说明：** Python 的运算符语法（`+`、`-`、`with`、`for` 等）
和上下文管理器编译为字节码操作，而非显式的 `ast.Attribute` 节点。在 AST 中
拦截 dunder 属性访问不会影响 build123d 使用的运算符重载或 `with` 语句。

### 2. 受限内置函数（命名空间级）

exec 命名空间的 `__builtins__` 被替换为一个过滤后的副本：

- `open`、`eval`、`exec`、`compile`、`breakpoint`、`input` 被直接移除
- `getattr`、`vars`、`dir`、`hasattr` 被移除（与 AST 级拦截对应；纵深防御）
- `__import__` 被替换为一个白名单包装器，在命名空间级强制执行相同的导入白名单

这提供了独立于 AST 检查的第二层防御。即使 AST 检查被某种方式绕过
（例如未来某条跳过它的代码路径），命名空间级限制仍会在运行时生效。

### 3. 执行超时

每次 `execute()` 调用都在守护线程中运行，具有可配置的挂钟时限（默认：30 秒）。
若超出该时限，则抛出 `ExecutionTimeout`，并把错误返回给调用方。

这可以防止通过死循环或高开销计算进行的拒绝服务攻击。

---

## 已知局限

这些在现有实现中尚未修复。记录在此，以便用户在部署时做出知情决定。

### Python 沙箱逃逸

最常见的子类遍历模式现在已被 AST 的 dunder 检查以及从内置函数中移除
`getattr`/`vars` 所阻断：

```python
# 已被阻断 —— ast.Attribute 会检测到 __class__、__bases__、__subclasses__
[c for c in ().__class__.__bases__[0].__subclasses__()
 if 'Popen' in c.__name__][0](['id'])

# 已被阻断 —— getattr 已从内置函数中移除
getattr((), '__class__')

# 已被阻断 —— vars 已从内置函数中移除
vars(())['__class__']
```

剩下的未阻断路径是字符串拼接，使其在解析时避开 `__...__` 模式：

```python
# 未被阻断 —— AST 看到的是字符串拼接，而非 dunder 属性
attr = '__cla' + 'ss__'
# ……但 getattr 同样被阻断，因此这样也无法被有效调用
```

实践上，这条残留路径需要 `getattr`，而它已从内置函数中移除。能触达某个内部
会对用户可控输入调用 `getattr` 的 build123d 函数的、有决心的攻击者仍可能
找到一条路径，但这比直接遍历的门槛高得多。

### build123d 内部实现

一旦 `from build123d import *` 执行，build123d 的符号便进入 exec 命名空间。
如果任何 build123d 函数内部封装了文件或子进程操作，就可能被用户代码在不触发
导入检查的情况下调用。

### 内存耗尽

未执行任何内存限制。用户代码可以无限制地分配内存：

```python
x = [0] * 10**10  # 未阻断
```

### 超时线程仍在继续

运行 exec 代码的守护线程在超时后仍会继续。命名空间可能处于部分修改的状态。
调用方在超时后应将会话视为脏状态，并调用 `reset()` 或 `restore_snapshot()`。

### Windows

`signal.SIGALRM` 在 Windows 上不可用。超时使用线程 join，可跨平台工作，
但无法强制终止失控的线程。

---

## 更高安全性部署建议

如果你在不信任输入的环境中运行本服务器（例如暴露给外部用户，或在共享环境中），
命名空间级防御并不充分。请考虑：

1. **在容器中运行**：禁止网络访问（`--network none`），并使用只读文件系统挂载
   （除受控的输出目录外）。
2. **使用 seccomp/AppArmor** 将系统调用限制为 build123d 所需的那些
   （临时目录内的文件 I/O，无 fork，无网络）。
3. **使用 RestrictedPython** 作为 exec 之前的额外一层，不过它需要仔细配置
   白名单才能与 build123d 配合。
4. **把每次 execute() 调用放在子进程中运行**，并通过管道通信；超时时可以硬性
   杀死子进程。

---

## 报告安全问题

请在 https://github.com/pzfreo/build123d-mcp/issues 提交 issue 并打上
`security` 标签。
