#!/usr/bin/env bash
# lab.sh - jingyi-lab server management CLI v3.0
# Config-driven services, rich task model, trend data
set -euo pipefail

SSH_HOST="jingyi-lab"
SSH_OPTS="-o ConnectTimeout=5 -o StrictHostKeyChecking=no"
PLUG_SCRIPT="$HOME/clawd/scripts/xiaomi-plug.py"
PLUG_CMD="uvx --with python-miio python $PLUG_SCRIPT"
CL="$HOME/clawd/scripts/checklist.py"
SKILL_DIR="$HOME/clawd/skills/jingyi-lab"
SERVICES_CFG="$SKILL_DIR/services.json"

ok()   { printf "  ✅ %s\n" "$1"; }
fail() { printf "  ❌ %s\n" "$1"; }
warn() { printf "  ⚠️  %s\n" "$1"; }
info() { printf "  ℹ️ %s\n" "$1"; }

# --- SSH ---
ssh_alive() { ssh $SSH_OPTS "$SSH_HOST" true >/dev/null 2>&1; }
require_ssh() { ssh_alive && return 0; fail "服务器不可达"; return 1; }
run() { ssh $SSH_OPTS "$SSH_HOST" "source ~/.bash_env 2>/dev/null; $1" 2>/dev/null; }

# --- Plug ---
plug() { $PLUG_CMD "$@" 2>&1 | grep -v -e Warning -e partial -e Bool; }

# --- Power ---
cmd_up() {
  echo "▶️ 启动服务器..."
  if plug status | grep "电源:.*OFF" >/dev/null 2>&1; then plug on >/dev/null; info "插座已打开"; fi
  echo "  ⏳ 等待 SSH..."
  local i=0; while ! ssh_alive && [ $i -lt 120 ]; do sleep 3; i=$((i+3)); done
  ssh_alive && { ok "服务器在线"; echo; cmd_services; return 0; }
  fail "启动超时"; return 1
}
cmd_down() {
  require_ssh || exit 1
  echo "⏸ 关闭服务器..."
  run "echo \$Server_SUDO | sudo -S shutdown -h now" || true
  local i=0; while ssh_alive && [ $i -lt 60 ]; do sleep 2; i=$((i+2)); done
  ssh_alive && { warn "关机超时，强制断电"; plug off; }
  ok "服务器已关闭"
}
cmd_restart() {
  if ! ssh_alive; then warn "无响应，硬重启"; cmd_hard_restart; return; fi
  echo "🔄 重启..."
  run "echo \$Server_SUDO | sudo -S reboot" || true
  local i=0; while ssh_alive && [ $i -lt 30 ]; do sleep 2; i=$((i+2)); done
  echo "  ⏳ 等待 SSH..."
  local j=0; while ! ssh_alive && [ $j -lt 120 ]; do sleep 3; j=$((j+3)); done
  ssh_alive && { ok "服务器在线"; echo; cmd_services; return 0; }
  fail "重启超时"; return 1
}
cmd_hard_restart() {
  echo "⚡ 硬重启..."
  plug off >/dev/null; sleep 5; plug on >/dev/null
  echo "  ⏳ 等待 SSH..."
  local i=0; while ! ssh_alive && [ $i -lt 120 ]; do sleep 3; i=$((i+3)); done
  ssh_alive && { ok "服务器在线"; echo; cmd_services; return 0; }
  fail "启动超时"; return 1
}

# --- Services (config-driven) ---
cmd_services() {
  require_ssh || exit 1
  echo "╔══════════════════════════════════════╗"
  echo "║     jingyi-lab 服务状态              ║"
  echo "╚══════════════════════════════════════╝"
  echo ""

  # Read service config
  local svc_names=""
  if [ -f "$SERVICES_CFG" ]; then
    svc_names=$(python3 -c "
import json, sys
data = json.load(open(sys.argv[1]))
for s in data.get('services', []):
    print(s['name'])
" "$SERVICES_CFG" 2>/dev/null)
  fi
  # Fallback to defaults if no config
  [ -z "$svc_names" ] && svc_names="docker evermemos clash-verge-service nvidia-persistenced caffeine gpu1-disable tailscaled"

  # Build check commands
  local checks=""
  for svc in $svc_names; do
    checks+="echo SVC:$svc:\$(systemctl is-active $svc 2>/dev/null || echo unknown);"
  done

  local out
  out=$(run "
    echo \"UPTIME:\$(uptime -p)\"
    echo \"GPU:\$(nvidia-smi --query-gpu=name,temperature.gpu,power.draw,power.limit --format=csv,noheader 2>/dev/null || echo N/A)\"
    echo \"MEM:\$(free -m | awk 'NR==2{printf \"%.1f%%\", \$3*100/\$2}')\"
    $checks
    echo \"DOCKER:\$(docker ps -a --filter name=memsys --format '{{.Names}}: {{.Status}}' 2>/dev/null)\"
    df -h /mnt/data /mnt/nas 2>/dev/null | awk 'NR>1{print \"DISK:\" \$6, \$2\"/\"\$3\" (\"\$4\" 可用)\"}'
  ")

  while IFS= read -r line; do
    case "$line" in
      UPTIME:*) printf "  🖥️  %s\n" "${line#UPTIME:}" ;;
      GPU:*)    printf "  🎮 GPU: %s\n" "${line#GPU:}" ;;
      MEM:*)    printf "  💾 内存: %s\n" "${line#MEM:}" ;;
      SVC:*)
        s="${line#SVC:}"; name="${s%%:*}"; st="${s##*:}"
        [ "$st" = "active" ] && ok "$name" || fail "$name ($st)"
        ;;
      DOCKER:*) printf "  🐳 %s\n" "${line#DOCKER:}" ;;
      DISK:*)   printf "  💾 %s\n" "${line#DISK:}" ;;
    esac
  done <<< "$out"

  # Append trend data
  _trend_record "$out"
  echo ""
}

_trend_record() {
  local out="$1"
  local ts gpu_temp gpu_power mem_pct disk_data_pct
  ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
  # GPU line format: "GPU: Name, 32, 24.80 W, 250.00 W"
  gpu_temp=$(echo "$out" | grep "^GPU:" | awk -F', ' '{gsub(/ /,"",$2); print $2}')
  gpu_power=$(echo "$out" | grep "^GPU:" | awk -F', ' '{gsub(/ W/,"",$3); print $3}')
  mem_pct=$(echo "$out" | grep "^MEM:" | awk -F: '{print $2}')
  disk_data_pct=$(echo "$out" | grep "DISK:.*mnt/data" | awk '{print $2}')
  [ -n "$gpu_temp" ] && [ -n "$gpu_power" ] && python3 "$CL" trend-append "{\"ts\":\"$ts\",\"gpu_temp\":$gpu_temp,\"gpu_power\":$gpu_power,\"mem_pct\":\"${mem_pct:-0}\",\"disk_data_pct\":\"${disk_data_pct:-?}\"}" 2>/dev/null || true
}

cmd_trend() {
  python3 "$CL" "trend-${1:-show}" "${2:-10}" 2>/dev/null
}

cmd_health() {
  plug status
  echo
  cmd_services
  python3 "$CL" check 2>/dev/null
}

# --- Apps ---
cmd_evermemos() {
  require_ssh || exit 1
  case "${1:-status}" in
    status)
      s=$(run "systemctl is-active evermemos.service")
      [ "$s" = "active" ] && ok "evermemos: $s" || fail "evermemos: ${s:-?}"
      run 'docker ps -a --filter name=memsys --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"'
      ;;
    start)   run "echo \$Server_SUDO | sudo -S systemctl start evermemos.service"; sleep 3; cmd_evermemos status ;;
    stop)    run "echo \$Server_SUDO | sudo -S systemctl stop evermemos.service"; ok "EverMemOS 已停止" ;;
    restart) cmd_evermemos stop; sleep 2; cmd_evermemos start ;;
    *)       echo "用法: lab evermemos {status|start|stop|restart}"; exit 1 ;;
  esac
}
cmd_gpu() {
  require_ssh || exit 1
  case "${1:-status}" in
    status)     run "nvidia-smi" ;;
    powerlimit) run "echo \$Server_SUDO | sudo -S nvidia-smi -pl ${2:-250}"; ok "GPU 功耗限制 ${2:-250}W" ;;
    *)          echo "用法: lab gpu {status|powerlimit [W]}"; exit 1 ;;
  esac
}
cmd_proxy() {
  require_ssh || exit 1
  case "${1:-status}" in
    on)     run "source ~/proxy.sh on"; ok "代理已开启" ;;
    off)    run "source ~/proxy.sh off"; ok "代理已关闭" ;;
    status) run "source ~/proxy.sh status" ;;
    *)      echo "用法: lab proxy {on|off|status}"; exit 1 ;;
  esac
}
cmd_ssh() { require_ssh || exit 1; ssh $SSH_OPTS "$SSH_HOST" "${1:-bash}"; }
cmd_plug() { plug "${1:-status}"; }

# --- Task ---
cmd_task() {
  local a="${1:-list}"
  case "$a" in
    list)
      python3 "$CL" list "${2:-}" "${3:-}"
      ;;
    add)
      local task="${2:-}"
      [ -z "$task" ] && { echo "用法: lab task add <任务> [category] [priority] [estimate] [depends]"; exit 1; }
      python3 "$CL" add "$task" "${3:-ops}" "${4:-P2}" "${5:-}" "${6:-}"
      ;;
    done)
      [ -z "${2:-}" ] && { echo "用法: lab task done <编号或#id>"; exit 1; }
      python3 "$CL" done "${2:-}"
      ;;
    clear) python3 "$CL" clear ;;
    *) echo "用法: lab task {list|add|done|clear}"; exit 1 ;;
  esac
}

# Legacy alias
cmd_checklist() { cmd_task "$@"; }

# --- Help ---
cmd_help() {
  cat <<'EOF'
lab.sh v3.0 - jingyi-lab 服务器运维 CLI

电源: up | down | restart | hard-restart | plug <status|on|off|toggle|restart>
服务: services | health | trend [show N|prune N] | evermemos | gpu | proxy
运维: ssh [cmd] | task <list|add|done|clear>
      task add "描述" [category] [priority] [estimate] [depends]
      task done <编号|#id>

category: ops|experiment|infra|research
priority: P0|P1|P2|P3
estimate: 30min, 2h, 1d 等
depends: #1,#2 (依赖的任务 ID)
EOF
}

# --- Dispatch ---
case "${1:-help}" in
  up)           cmd_up ;;
  down)         cmd_down ;;
  restart)      cmd_restart ;;
  hard-restart) cmd_hard_restart ;;
  plug)         cmd_plug "${2:-status}" ;;
  services)     cmd_services ;;
  health)       cmd_health ;;
  trend)        cmd_trend "${2:-show}" "${3:-10}" ;;
  evermemos|emo) cmd_evermemos "${2:-status}" ;;
  gpu)          cmd_gpu "${2:-status}" "${3:-}" ;;
  proxy)        cmd_proxy "${2:-status}" ;;
  ssh)          cmd_ssh "${2:-}" ;;
  task|todo)    cmd_task "${@:2}" ;;
  checklist)    cmd_checklist "${@:2}" ;;  # legacy
  help|--help|-h) cmd_help ;;
  *)            echo "未知: $1"; cmd_help; exit 1 ;;
esac
