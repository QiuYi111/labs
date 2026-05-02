#!/usr/bin/env python3
"""
xiaomi-plug - CLI for 米家智能插座3 (cuco.plug.v3)
Control jingyi-lab server power via Xiaomi smart plug on LAN.

Usage:
    xiaomi-plug.py status          Show power state, wattage, and total energy
    xiaomi-plug.py on              Turn plug ON
    xiaomi-plug.py off             Turn plug OFF
    xiaomi-plug.py toggle          Toggle power state
    xiaomi-plug.py restart         OFF → wait 30s → ON (hard reboot)
    xiaomi-plug.py monitor         Monitor power usage (update every 5s, Ctrl+C to stop)
    xiaomi-plug.py server-status   Check if server (192.168.2.2) is reachable
"""
import sys, json, time, subprocess

PLUG_IP = "192.168.1.127"
PLUG_TOKEN = "c92ced82785e0970475e131e5706c9d2"
SERVER_IP = "192.168.2.2"

# MIoT spec for cuco.plug.v3
PROP_POWER = {"siid": 2, "piid": 1}  # bool: on/off
PROP_WATT = {"siid": 11, "piid": 2}  # int: watts (real-time, confirmed)
PROP_ENERGY = {"siid": 12, "piid": 2}  # int: cumulative energy (unit TBD)
PROP_MAX_POWER = {"siid": 3, "piid": 3}  # int: max power limit (W)
PROP_THRESHOLD = {"siid": 3, "piid": 4}  # int: power threshold (W)
PROP_LED = {"siid": 3, "piid": 2}       # bool: LED indicator

def _send(method, params=None):
    """Send raw miIO command to plug."""
    from miio import Device
    dev = Device(PLUG_IP, PLUG_TOKEN)
    if params is None:
        return dev.send(method, [])
    return dev.send(method, params)

def _get_props(*props):
    """Get MIoT properties."""
    result = _send("get_properties", [dict(p) for p in props])
    values = {}
    for i, p in enumerate(props):
        r = result[i] if i < len(result) else {}
        key = f"{p['siid']}.{p['piid']}"
        values[key] = r.get("value") if r.get("code") == 0 else None
    return values

def _set_prop(siid, piid, value):
    """Set a single MIoT property."""
    return _send("set_properties", [{"siid": siid, "piid": piid, "value": value}])

def _server_alive():
    """Check if server is reachable."""
    try:
        r = subprocess.run(
            ["/sbin/ping", "-c", "1", "-t", "2", SERVER_IP],
            capture_output=True, timeout=5
        )
        return r.returncode == 0
    except:
        return False

def _format_watts(w):
    """Format wattage with unit."""
    if w is None:
        return "N/A"
    if w >= 1000:
        return f"{w/1000:.1f} kW"
    return f"{w} W"

def cmd_status():
    """Show plug status."""
    v = _get_props(PROP_POWER, PROP_WATT, PROP_ENERGY, PROP_MAX_POWER, PROP_THRESHOLD, PROP_LED)
    
    def key(p): return f"{p['siid']}.{p['piid']}"
    power = v.get(key(PROP_POWER))
    watts = v.get(key(PROP_WATT), 0)
    energy = v.get(key(PROP_ENERGY), 0)
    max_w = v.get(key(PROP_MAX_POWER))
    thresh = v.get(key(PROP_THRESHOLD))
    led = v.get(key(PROP_LED))
    server = _server_alive()
    
    status_icon = "🟢" if power else "🔴"
    server_icon = "✅" if server else "❌"
    
    print(f"  {status_icon} 电源: {'ON' if power else 'OFF'}")
    print(f"  ⚡ 功率: {_format_watts(watts)}")
    print(f"  📊 累计: {energy/1000:.2f} kWh" if energy else "  📊 累计: N/A")
    if max_w is not None:
        print(f"  🔌 功率上限: {max_w} W")
    if thresh is not None:
        print(f"  📏 功率阈值: {thresh} W")
    if led is not None:
        print(f"  💡 LED: {'ON' if led else 'OFF'}")
    print(f"  🖥️  服务器 ({SERVER_IP}): {server_icon} {'在线' if server else '离线'}")
    
    return 0 if power else 1

def cmd_on():
    """Turn plug ON."""
    result = _set_prop(PROP_POWER["siid"], PROP_POWER["piid"], True)
    if result and result[0].get("code") == 0:
        print("✅ 插座已打开")
        return 0
    else:
        print(f"❌ 操作失败: {result}")
        return 1

def cmd_off():
    """Turn plug OFF."""
    result = _set_prop(PROP_POWER["siid"], PROP_POWER["piid"], False)
    if result and result[0].get("code") == 0:
        print("✅ 插座已关闭")
        return 0
    else:
        print(f"❌ 操作失败: {result}")
        return 1

def cmd_toggle():
    """Toggle plug power."""
    v = _get_props(PROP_POWER)
    current = v.get("2.1", False)
    new_state = not current
    action = "打开" if new_state else "关闭"
    result = _set_prop(PROP_POWER["siid"], PROP_POWER["piid"], new_state)
    if result and result[0].get("code") == 0:
        print(f"✅ 插座已{action}")
        return 0
    else:
        print(f"❌ 操作失败: {result}")
        return 1

def cmd_restart():
    """Hard restart: OFF → wait 30s → ON."""
    import argparse
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--wait", type=int, default=30, help="Seconds to wait between OFF and ON")
    args = parser.parse_args(sys.argv[2:])
    
    # Check current state
    v = _get_props(PROP_POWER)
    if v.get("2.1"):
        print("⏸ 关闭插座...")
        cmd_off()
    else:
        print("⏸ 插座已经是关闭状态")
    
    wait = args.wait
    print(f"⏳ 等待 {wait} 秒...")
    time.sleep(wait)
    
    print("▶️ 打开插座...")
    return cmd_on()

def cmd_monitor():
    """Monitor power usage."""
    print("📊 实时监控 (Ctrl+C 退出)\n")
    print(f"{'时间':<10} {'状态':<5} {'功率':<10} {'服务器':<8}")
    print("-" * 35)
    
    try:
        while True:
            v = _get_props(PROP_POWER, PROP_WATT)
            power = v.get("2.1")
            watts = v.get("2.2", 0)
            server = _server_alive()
            
            ts = time.strftime("%H:%M:%S")
            state = "ON" if power else "OFF"
            srv = "✅" if server else "❌"
            print(f"{ts:<10} {state:<5} {_format_watts(watts):<10} {srv:<8}")
            time.sleep(5)
    except KeyboardInterrupt:
        print("\n👋 停止监控")

def cmd_server_status():
    """Check server reachability."""
    alive = _server_alive()
    icon = "✅" if alive else "❌"
    print(f"  服务器 ({SERVER_IP}): {icon} {'在线' if alive else '离线'}")
    return 0 if alive else 1

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    
    cmd = sys.argv[1]
    
    # Suppress warnings
    import warnings
    warnings.filterwarnings("ignore")
    
    commands = {
        "status": cmd_status,
        "on": cmd_on,
        "off": cmd_off,
        "toggle": cmd_toggle,
        "restart": cmd_restart,
        "monitor": cmd_monitor,
        "server-status": cmd_server_status,
        "server": cmd_server_status,
    }
    
    if cmd not in commands:
        print(f"未知命令: {cmd}")
        print(f"可用命令: {', '.join(commands.keys())}")
        sys.exit(1)
    
    sys.exit(commands[cmd]())

if __name__ == "__main__":
    main()
