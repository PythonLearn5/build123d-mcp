# 实时会话查看器

通过 Unix 域套接字（UDS）把 build123d 会话的几何流式传输到一个交互式 3D 查看器，
让人可以在 agent 驱动 MCP 服务器时观看并旋转模型。agent 照常获得其固定视角的
`render_view` PNG；人则获得一个随会话变化实时更新的视图。

本页记录 **服务器端发布者**（UDS 接口）。原生查看器窗口是一个独立的、可选的消费端。
一个极简的 stdlib 示例随仓库提供：
[`examples/live_viewer_client.py`](../examples/live_viewer_client.py)，更丰富的图形化
查看器可基于同一协议构建。

## 启用方式

以套接字路径启动服务器：

```bash
build123d-mcp --viewer-socket /tmp/b123d.sock
# 或
BUILD123D_VIEWER_SOCKET=/tmp/b123d.sock build123d-mcp
```

仅限 POSIX（使用 `AF_UNIX`）。未设置该标志时此功能完全休眠，纯 agent 运行不付出任何代价。
设置该标志后，服务器会保留当前场景的缓存（在每次变动几何的工具调用后对发生变化的形状做网格化），
因此任何时刻接入的查看器 —— 无论早晚 —— 都能拿到一份正确的全场景快照；向零个客户端广播是空操作。

用随附的示例消费端试用：

```bash
python examples/live_viewer_client.py /tmp/b123d.sock
# 加上 --save-dir DIR 可同时把每个形状的 glb 写入磁盘
```

## 工作原理

- 发布者运行在 **服务器** 进程中的一个后台守护线程上。它绝不阻塞 agent：广播以追加方式写入
  每个客户端的有界缓冲区，慢客户端会丢弃其最旧的整帧排队帧，而不是拖住生产者。每个客户端的
  积压限制为 256 帧，且保留帧字节数不超过 `--viewer-max-client-bytes`
  （环境变量 `BUILD123D_VIEWER_MAX_CLIENT_BYTES`，默认 256 MiB），部分发送的帧按整帧计入。
  连接时的场景快照不受帧数限制，但受字节限制：如果该快照或任何单帧放不下，该查看器会被断开，
  服务器把原因记录到 stderr。对于超大场景请调高该限制。只有发布者的循环线程会关闭查看器套接字。
- 在每次变动几何的工具（`execute`、`reset`、`restore_snapshot`、`import_cad_file`、`load_part`）
  之后，服务器向 worker 索取 **逐形状增量**。只有身份发生变化的形状会被网格化，走的是与
  `render_view` 相同的、有界且可硬杀死的进程外路径，并用一个小型自包含写入器编码为
  glTF-binary（glb）（不引入额外依赖，编码步骤中不使用 OCC/VTK）。
- 在会话中途连接的查看器会先收到 `HELLO`，随后收到当前场景中每个形状的 `UPSERT`，
  因此晚接入也是正确的。
- 如果 worker 被重启（例如在一次 `execute` 超时之后），发布者会发出 `RESET`，
  让客户端清空其已过期的场景。
- 当配置了查看器时，服务器为每个命名形状保留一份编码后的 glb（即服务于连接时快照的缓存），
  因此场景几何被保存了两份：worker 中的 OCC 几何，以及服务器中的 glb 字节。对典型 CAD 零件
  而言这可以忽略不计。

更新是按工具调用、而非按 `show()` 触发的：查看器反映的是每次 MCP 调用之后的会话状态，
这正是人做审查时所关注的粒度。

## 线协议

带长度前缀的帧：

```
[u32 BE json_len][json header (utf-8)][u32 BE bin_len][binary payload]
```

JSON 头为 `{type, session_id, seq, name?, units:"mm"}`，其中 `seq` 对每个发布者单调递增。
事件类型：

| type     | payload      | 含义                                                  |
|----------|--------------|------------------------------------------------------|
| `HELLO`  | 无           | 连接时首先发送；携带 `session_id`                     |
| `UPSERT` | 二进制 glb   | 用该网格添加或替换命名形状                            |
| `REMOVE` | 无           | 从场景中移除命名形状                                  |
| `RESET`  | 无           | 清空整个场景（worker 重启 / `reset()`）               |

`UPSERT` 的 payload 是单个形状的标准二进制 glTF（glb），可被 three.js 的 `GLTFLoader`、
`trimesh`、`pyvista`、Blender 等读取。顶点位于世界坐标系，单位为毫米。

一个极简客户端读取一帧的方式为：读 4 字节 → `json_len`；读 `json_len` 字节 → 头；
读 4 字节 → `bin_len`；读 `bin_len` 字节 → payload。完整的、无依赖的读取器见
`examples/live_viewer_client.py`。

## 范围与限制

- 仅限 POSIX（AF_UNIX）。远程或无头主机需要 UDS 到 WebSocket 或 TCP 的桥接，此处不包含。
- 逐形状增量按对象身份检测。就地修改某个形状而未通过 `show()` 重新注册它，其身份不变，
  因此在下一次 `show()` 重新绑定该名称（即既定的"编辑后重新 show"约定）之前不会被重新发送。
- 套接字以 0600 模式创建，因此只有服务器所属用户能连接。发布者也运行在服务器进程中，
  位于沙箱化的 `execute()` worker 之外，因此在默认沙箱下用户代码无法触达该套接字。
  以 `--no-sandbox` 或 `--allow-all-imports` 启动服务器会解除导入白名单，此时 worker 代码
  就能像任何本地进程一样连接。0600 权限始终作为兜底。
