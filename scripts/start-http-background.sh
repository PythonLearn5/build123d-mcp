#!/usr/bin/env bash
#
# 后台常驻启动 build123d-mcp（Streamable HTTP）。
#
# 用法：
#   bash scripts/start-http-background.sh start     # 启动（后台）
#   bash scripts/start-http-background.sh stop      # 停止
#   bash scripts/start-http-background.sh restart   # 重启
#   bash scripts/start-http-background.sh status    # 查看状态
#
# 所有配置项都可以用同名环境变量临时覆盖，例如只开默认工具面、关专家级：
#   SPECIALIST_TOOLS=0 bash scripts/start-http-background.sh restart
# 最小工具面（削减每请求 schema 开销）：
#   TOOLS=execute,execute_file,session_state,validate,export bash scripts/start-http-background.sh restart
#
# 用哪个用户运行，就用哪个用户执行本脚本（方式 A 用 b123d，方式 B 用 root），
# 并相应设置下面的 EXEC_BIN：
#   方式 B（root，默认）：EXEC_BIN=/root/.local/bin/build123d-mcp
#   方式 A（b123d）：     EXEC_BIN=/home/b123d/.local/bin/build123d-mcp
#
set -euo pipefail

# ---------- 配置（按需修改，也可用环境变量覆盖） ----------
APP_DIR="${APP_DIR:-/data/build123d-mcp}"                 # 工作目录：导出文件落这里，也是文件读写白名单根
EXEC_BIN="${EXEC_BIN:-/root/.local/bin/build123d-mcp}"    # 可执行文件（uv tool install 装出来的）
HOST_IP="${HOST_IP:-192.168.15.110}"                      # 对外访问地址，用于 Host 白名单
PORT="${PORT:-8796}"
MAX_SESSIONS="${MAX_SESSIONS:-4}"
IDLE_TIMEOUT="${IDLE_TIMEOUT:-3600}"
EXTRA_ROOTS="${EXTRA_ROOTS:-}"                            # 额外读写授权根，多个用 : 分隔（BUILD123D_ALLOWED_ROOTS），留空即不加
SPECIALIST_TOOLS="${SPECIALIST_TOOLS:-1}"                 # 启用专家级诊断（check_model/inspect_interference/dfm_check/export_drawing/section_loops/overlay_section_loops，+6），置 0 关闭
EXPERIMENTAL_TOOLS="${EXPERIMENTAL_TOOLS:-0}"             # 启用实验性工具（verify_spec/suggest_spec，+2），尚未生产就绪，默认关
TOOLS="${TOOLS:-}"                                        # 工具面白名单（逗号分隔精确工具名）；设了就只暴露这些，其余全部摘除
DISABLE_TOOL_GROUPS="${DISABLE_TOOL_GROUPS:-}"            # 整组摘掉的可选工具组，目前只有 drawing（6 个已 DEPRECATED 的 2D 绘图工具）
ALLOW_IMPORTS="${ALLOW_IMPORTS:-}"                        # 沙箱额外放行的 import，逗号分隔，如 scipy,pandas；留空即不加
NO_SANDBOX="${NO_SANDBOX:-0}"                             # 1=完全禁用 execute() 沙箱，仅可信环境使用
EXEC_TIMEOUT="${EXEC_TIMEOUT:-0}"                         # execute() 超时秒数，0=用内置默认 120
PART_LIBRARY="${PART_LIBRARY:-}"                          # 部件库目录（启用 search_library/load_part），留空即不启用
# ---------------------------------------------------------

RUN_DIR="${RUN_DIR:-$APP_DIR/.run}"                       # 存放 PID 与日志
PID_FILE="${PID_FILE:-$RUN_DIR/build123d-mcp.pid}"
LOG_FILE="${LOG_FILE:-$RUN_DIR/build123d-mcp.log}"

start() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "已在运行（PID $(cat "$PID_FILE")）。如需重启请执行 restart。"
    exit 0
  fi
  [ -x "$EXEC_BIN" ] || { echo "找不到可执行文件：$EXEC_BIN（先按部署文档步骤 2 安装）" >&2; exit 1; }
  [ -d "$APP_DIR" ] || { echo "工作目录不存在：$APP_DIR" >&2; exit 1; }

  mkdir -p "$RUN_DIR"

  export BUILD123D_TRANSPORT=http
  export BUILD123D_HOST=0.0.0.0
  export BUILD123D_PORT="$PORT"
  export BUILD123D_ALLOWED_HOSTS="${HOST_IP},${HOST_IP}:*"
  export BUILD123D_MAX_SESSIONS="$MAX_SESSIONS"
  export BUILD123D_SESSION_IDLE_TIMEOUT="$IDLE_TIMEOUT"
  export BUILD123D_SPECIALIST_TOOLS="$SPECIALIST_TOOLS"
  export BUILD123D_EXPERIMENTAL="$EXPERIMENTAL_TOOLS"
  # 空值必须 unset：脚本可能被设过这些变量的 shell 调用，残留会让工具面意外变窄
  if [ -n "$PART_LIBRARY" ]; then export BUILD123D_PART_LIBRARY="$PART_LIBRARY"; else unset BUILD123D_PART_LIBRARY || true; fi
  if [ -n "$TOOLS" ]; then export BUILD123D_TOOLS="$TOOLS"; else unset BUILD123D_TOOLS || true; fi
  if [ -n "$DISABLE_TOOL_GROUPS" ]; then export BUILD123D_DISABLE_TOOL_GROUPS="$DISABLE_TOOL_GROUPS"; else unset BUILD123D_DISABLE_TOOL_GROUPS || true; fi
  if [ -n "$ALLOW_IMPORTS" ]; then export BUILD123D_ALLOW_IMPORTS="$ALLOW_IMPORTS"; else unset BUILD123D_ALLOW_IMPORTS || true; fi
  if [ -n "$EXTRA_ROOTS" ]; then export BUILD123D_ALLOWED_ROOTS="$EXTRA_ROOTS"; else unset BUILD123D_ALLOWED_ROOTS || true; fi
  export BUILD123D_NO_SANDBOX="$NO_SANDBOX"
  if [ "$EXEC_TIMEOUT" != "0" ] && [ -n "$EXEC_TIMEOUT" ]; then
    export BUILD123D_EXEC_TIMEOUT="$EXEC_TIMEOUT"
  else
    unset BUILD123D_EXEC_TIMEOUT || true
  fi

  if [ "$NO_SANDBOX" = "1" ]; then
    echo "警告：NO_SANDBOX=1，execute() 沙箱（AST 检查 / 受限 builtins / import 白名单）已完全禁用。" >&2
  fi

  # 启动前打印对外工具面，便于和客户端配置对账（数量口径见 docs/capabilities.md）
  surface=51
  drawing_state=开
  if [ "$SPECIALIST_TOOLS" = "1" ]; then surface=$((surface + 6)); fi
  if [ "$EXPERIMENTAL_TOOLS" = "1" ]; then surface=$((surface + 2)); fi
  if [ -z "$PART_LIBRARY" ]; then surface=$((surface - 2)); fi
  case ",${DISABLE_TOOL_GROUPS}," in
    *,drawing,*) surface=$((surface - 6)); drawing_state=关 ;;
  esac
  if [ -n "$TOOLS" ]; then
    tool_count=$(printf '%s' "$TOOLS" | tr ',' '\n' | grep -c . || true)
    echo "工具面：白名单 ${tool_count} 个（TOOLS=${TOOLS}）"
  else
    echo "工具面：约 ${surface} 个（专家级=${SPECIALIST_TOOLS} 实验性=${EXPERIMENTAL_TOOLS} 部件库=${PART_LIBRARY:-无} 绘图组=${drawing_state}）"
  fi

  echo "后台启动 build123d-mcp（$HOST_IP:$PORT），日志：$LOG_FILE"
  cd "$APP_DIR"
  nohup "$EXEC_BIN" >>"$LOG_FILE" 2>&1 &
  local pid=$!
  echo "$pid" >"$PID_FILE"

  sleep 1
  if kill -0 "$pid" 2>/dev/null; then
    echo "启动成功：PID $pid"
    echo "验证：curl -i http://$HOST_IP:$PORT/mcp"
  else
    echo "启动失败，日志末尾：" >&2
    tail -n 20 "$LOG_FILE" >&2 || true
    rm -f "$PID_FILE"
    exit 1
  fi
}

stop() {
  if [ ! -f "$PID_FILE" ]; then
    echo "未在运行（无 PID 文件）。"
    return 0
  fi
  local pid
  pid="$(cat "$PID_FILE")"
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    local i
    for i in $(seq 1 10); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
      echo "优雅退出超时，强制结束。"
      kill -9 "$pid" 2>/dev/null || true
    fi
    echo "已停止（PID $pid）。"
  else
    echo "进程已不存在，清理 PID 文件。"
  fi
  rm -f "$PID_FILE"
}

status() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "运行中：PID $(cat "$PID_FILE")，监听 $HOST_IP:$PORT"
  else
    echo "未运行。"
  fi
}

case "${1:-start}" in
  start)   start ;;
  stop)    stop ;;
  restart) stop; sleep 1; start ;;
  status)  status ;;
  *) echo "用法：$0 {start|stop|restart|status}" >&2; exit 2 ;;
esac
