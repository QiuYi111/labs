#!/usr/bin/env bash
# jingyi-lab 算力服务器健康检查
# 输出 JSON 格式，供 heartbeat / cron 消费
set -euo pipefail

extract_section() {
  # 用 awk 提取两个标记之间的内容
  local start="$1" end="$2"
  echo "$INFO" | awk -v s="$start" -v e="$end" '
    $0 == s { found=1; next }
    $0 == e { found=0; next }
    found { print }
  '
}

ALERT=false
ALERTS=()

# --- SSH 连接检查 ---
INFO=$(ssh -o ConnectTimeout=5 -o BatchMode=yes jingyi-lab \
  'echo "===GPU==="; nvidia-smi --query-gpu=memory.free,temperature.gpu,utilization.gpu --format=csv,noheader,nounits 2>/dev/null || echo "FAIL";
   echo "===MEM==="; free -g | awk "/^Mem:/{print \$3,\"/\",\$2}";
   echo "===DISK_DATA==="; df -h /mnt/data | awk "NR==2{print \$5}";
   echo "===DISK_ROOT==="; df -h / | awk "NR==2{print \$5}";
   echo "===SERVICES==="; systemctl is-active caffeine evermemos watchdog nvidia-persistenced;
   echo "===GPU1==="; ls /sys/bus/pci/devices/0000:3b:00.0/driver 2>/dev/null && echo "BOUND" || echo "UNBOUND";
   echo "===LOAD==="; uptime' 2>&1) || {
  echo '{"status":"CRITICAL","error":"SSH连接失败","alerts":["无法连接 jingyi-lab"]}'
  exit 1
}

# --- 解析 ---
GPU_LINE=$(extract_section "===GPU===" "===MEM===")
GPU_MEM_FREE=$(echo "$GPU_LINE" | awk -F', ' '{print $1}' | tr -d ' ')
GPU_TEMP=$(echo "$GPU_LINE" | awk -F', ' '{print $2}' | tr -d ' ')
GPU_UTIL=$(echo "$GPU_LINE" | awk -F', ' '{print $3}' | tr -d ' ')

MEM_LINE=$(extract_section "===MEM===" "===DISK_DATA===")
MEM_USED=$(echo "$MEM_LINE" | awk '{print $1}' | tr -d ' ')
MEM_TOTAL=$(echo "$MEM_LINE" | awk '{print $3}' | tr -d ' ')

DISK_DATA_PCT=$(extract_section "===DISK_DATA===" "===DISK_ROOT===" | tr -d ' %')
DISK_ROOT_PCT=$(extract_section "===DISK_ROOT===" "===SERVICES===" | tr -d ' %')

SERVICES_LINE=$(extract_section "===SERVICES===" "===GPU1===")
GPU1_STATUS=$(extract_section "===GPU1===" "===LOAD===" | tr -d ' \n')

LOAD=$(extract_section "===LOAD===" "===EOF===")

# --- 阈值检查 ---
# GPU 温度 > 85°C
if [[ "$GPU_TEMP" != "FAIL" ]] && [[ "$GPU_TEMP" =~ ^[0-9]+$ ]] && (( GPU_TEMP > 85 )); then
  ALERT=true
  ALERTS+=("GPU温度过高: ${GPU_TEMP}°C")
fi

# 关键服务检查（caffeine 和 evermemos 必须 active，watchdog 可以 inactive 因为 wd_keepalive 会接管）
CAFFEINE_ST=$(echo "$SERVICES_LINE" | head -1)
EVERMEMOS_ST=$(echo "$SERVICES_LINE" | head -2 | tail -1)
if [[ "$CAFFEINE_ST" != "active" ]]; then
  ALERT=true
  ALERTS+=("caffeine 服务异常: $CAFFEINE_ST")
fi
if [[ "$EVERMEMOS_ST" != "active" ]]; then
  ALERT=true
  ALERTS+=("EverMemOS 服务异常: $EVERMEMOS_ST")
fi

# GPU1 被绑定（应该 UNBOUND）
if [[ "$GPU1_STATUS" == "BOUND" ]]; then
  ALERT=true
  ALERTS+=("GPU1 死卡被重新绑定驱动")
fi

# 系统盘 > 90%
if [[ "$DISK_ROOT_PCT" =~ ^[0-9]+$ ]] && (( DISK_ROOT_PCT > 90 )); then
  ALERT=true
  ALERTS+=("系统盘使用率: ${DISK_ROOT_PCT}%")
fi

# 数据盘 > 90%
if [[ "$DISK_DATA_PCT" =~ ^[0-9]+$ ]] && (( DISK_DATA_PCT > 90 )); then
  ALERT=true
  ALERTS+=("数据盘使用率: ${DISK_DATA_PCT}%")
fi

# --- 输出 ---
STATUS="OK"
[[ "$ALERT" == true ]] && STATUS="WARNING"

# 构建 alerts JSON 数组
if [[ "$ALERT" == true ]] && (( ${#ALERTS[@]} > 0 )); then
  ALERTS_JSON=$(printf '%s\n' "${ALERTS[@]}" | jq -R . | jq -s .)
else
  ALERTS_JSON="[]"
fi

jq -n \
  --arg st "$STATUS" \
  --argjson al "$ALERTS_JSON" \
  --arg gpu_mem_free "${GPU_MEM_FREE}MiB" \
  --arg gpu_temp "${GPU_TEMP}°C" \
  --arg gpu_util "${GPU_UTIL}%" \
  --arg mem "${MEM_USED}/${MEM_TOTAL} GB" \
  --arg disk_data "${DISK_DATA_PCT}%" \
  --arg disk_root "${DISK_ROOT_PCT}%" \
  --arg services "$SERVICES_LINE" \
  --arg gpu1 "$GPU1_STATUS" \
  --arg load "$LOAD" \
  '{
    status: $st,
    alerts: $al,
    gpu: { mem_free: $gpu_mem_free, temp: $gpu_temp, util: $gpu_util, gpu1: $gpu1 },
    memory: $mem,
    disk: { data: $disk_data, root: $disk_root },
    services: $services,
    load: $load
  }'
