#!/usr/bin/env bash
# jingyi-lab-patrol.sh - JIT 电源管理
#
# 逻辑：
#   有 server-needed todo + 服务器关着 → WOL 唤醒
#   无 server-needed todo + 服务器开着 + GPU 空闲 → 优雅关机
#   其他情况 → 不动
#
# server-needed 规则（见 checklist.py cmd_server_needed）：
#   category = experiment / ops / research → 需要服务器
#   category = infra → 需要物理接触，不算

set -euo pipefail

CL="$HOME/clawd/scripts/checklist.py"
SSH_HOST="jingyi-lab"
SSH_OPTS="-o ConnectTimeout=5 -o StrictHostKeyChecking=no -o BatchMode=yes"
WOL_CMD="wakeonlan -i 192.168.2.255 24:4b:fe:cb:73:58"
LOCK_FILE="/tmp/jingyi-lab-patrol.lock"
LOG_PREFIX="$(date '+%Y-%m-%d %H:%M:%S') [patrol]"

# ─── 防重叠 ───
if [[ -f "$LOCK_FILE" ]]; then
    OLD_PID=$(cat "$LOCK_FILE" 2>/dev/null || echo 0)
    if kill -0 "$OLD_PID" 2>/dev/null; then
        exit 0
    fi
fi
echo $$ > "$LOCK_FILE"
trap 'rm -f "$LOCK_FILE"' EXIT

# ─── 工具函数 ───
notify() {
    openclaw message send --target "telegram:8569595684" --message "$1" 2>/dev/null || true
}

ssh_alive() {
    ssh $SSH_OPTS "$SSH_HOST" true >/dev/null 2>&1
}

gpu_busy() {
    # 有 compute 进程则返回 0（busy）
    local procs
    procs=$(ssh $SSH_OPTS "$SSH_HOST" \
        "nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null" 2>/dev/null || echo "")
    [[ -n "$procs" ]]
}

# ─── 主逻辑 ───
# 1. 判断是否需要服务器
if python3 "$CL" server-needed > /tmp/patrol-server-needed.txt 2>&1; then
    SERVER_NEEDED=true
    NEEDED_SUMMARY=$(cat /tmp/patrol-server-needed.txt)
else
    SERVER_NEEDED=false
    NEEDED_SUMMARY="no"
fi

# 2. 判断服务器是否在线
if ssh_alive; then
    SERVER_UP=true
else
    SERVER_UP=false
fi

echo "$LOG_PREFIX server_needed=$SERVER_NEEDED server_up=$SERVER_UP ($NEEDED_SUMMARY)"

# 3. 决策
if $SERVER_NEEDED && ! $SERVER_UP; then
    # 有任务，但服务器关着 → WOL
    echo "$LOG_PREFIX 发送 WOL 唤醒..."
    $WOL_CMD 2>/dev/null || true
    notify "🌅 jingyi-lab: 有待办任务（$NEEDED_SUMMARY），已发送 WOL 唤醒"

elif ! $SERVER_NEEDED && $SERVER_UP; then
    # Auto-shutdown DISABLED (DEV-160) — keep server running unless explicitly asked to shut down
    echo "$LOG_PREFIX 无待办任务，保持开机（自动关机已禁用）"

else
    # 其他情况：服务器该开开着、该关关着，不动
    echo "$LOG_PREFIX 无需操作"
fi
