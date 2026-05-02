#!/usr/bin/env python3
"""Task tracker for jingyi-lab - with categories, priorities, dependencies, and cron scheduling."""
import json, sys, os, subprocess
from datetime import datetime, timezone
from pathlib import Path

# Add venv to path for croniter
_VENV_SITE = Path(os.path.expanduser("~/clawd/.venv/lib"))
if _VENV_SITE.exists():
    import site
    for p in sorted(_VENV_SITE.glob("python*/site-packages")):
        site.addsitedir(str(p))

from croniter import croniter

TODO_PATH = os.path.expanduser("~/clawd/skills/jingyi-lab/todo.json")
DONE_PATH = os.path.expanduser("~/clawd/skills/jingyi-lab/done.json")
SERVICES_PATH = os.path.expanduser("~/clawd/skills/jingyi-lab/services.json")
TRENDS_PATH = os.path.expanduser("~/clawd/skills/jingyi-lab/trends.jsonl")

# ─── Data I/O ───

def load(path):
    if not os.path.exists(path):
        return {"items": []}
    with open(path) as f:
        return json.load(f)

def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def next_id(todo_items, done_items=None):
    all_items = list(todo_items) + (done_items or [])
    return max((i["id"] for i in all_items), default=0) + 1

# ─── Task CRUD ───

def cmd_list(path, filter_cat=None, filter_pri=None):
    """List pending tasks, optionally filtered."""
    data = load(path)
    items = data["items"]
    if filter_cat:
        items = [i for i in items if i.get("category") == filter_cat]
    if filter_pri:
        items = [i for i in items if i.get("priority") == filter_pri]
    if not items:
        print("📋 无待办事项")
        return
    # Sort: priority (P0 first) then id
    pri_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    items.sort(key=lambda x: (pri_order.get(x.get("priority", "P3"), 9), x["id"]))
    cat_icons = {"experiment": "🧪", "ops": "🔧", "infra": "🏗️", "research": "🔬"}
    print(f"📋 待办 ({len(items)} 项):")
    for i, x in enumerate(items, 1):
        icon = cat_icons.get(x.get("category"), "📌")
        pri = x.get("priority", "P3")
        est = x.get("estimate", "")
        dep = x.get("depends", [])
        dep_str = f" ← #{','.join(str(d) for d in dep)}" if dep else ""
        est_str = f" [{est}]" if est else ""
        # Server-needed indicator
        if "server_needed" in x:
            sn = " 🖥️" if x["server_needed"] else " 💻"
        else:
            sn = " ⚠️"
        cron_str = f" 🔄{x['cron']}" if x.get("cron") else ""
        action = x.get("action", "")
        act_short = ""
        if action.startswith("script "):
            act_short = f" 🔧{os.path.basename(action.split()[-1])}"
        elif action == "agent":
            act_short = " 🤖"
        print(f"  {i}. #{x['id']} {icon} [{pri}]{est_str}{sn}{cron_str}{act_short} {x['task']}{dep_str}")

def cmd_add(path, task, category="ops", priority="P2", estimate="", depends=None, server_needed=None, cron=None, action=None):
    """Add a new task.
    
    server_needed: True/False
    cron: cron expression (e.g. "0 2 * * *") for recurring tasks.
    action: "script <path>" to run a script, "agent <prompt>" to spawn agent.
           If not set for cron tasks, defaults to "agent".
    """
    data = load(path)
    dep_ids = []
    if depends:
        for d in depends.split(","):
            d = d.strip()
            if d.startswith("#"):
                d = d[1:]
            if d.isdigit():
                dep_ids.append(int(d))
    done_data = load(DONE_PATH)
    item = {
        "id": next_id(data["items"], done_data["items"]),
        "task": task,
        "category": category,
        "priority": priority,
        "estimate": estimate,
        "depends": dep_ids,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "blocked_by": [],  # auto-computed
    }
    if server_needed is None:
        print("❌ 必须指定 --server-needed 或 --no-server", file=sys.stderr)
        sys.exit(1)
    item["server_needed"] = server_needed
    if cron:
        # Validate cron expression
        try:
            croniter(cron)
        except ValueError as e:
            print(f"❌ 无效的 cron 表达式: {e}", file=sys.stderr)
            sys.exit(1)
        item["cron"] = cron
        item["last_done"] = None
        if action:
            item["action"] = action
        else:
            item["action"] = "agent"
    data["items"].append(item)
    save(path, data)
    sn_str = " 🖥️" if server_needed else " 💻"
    cron_str = f" 🔄{cron}" if cron else ""
    act_str = f" [{action}]" if action else ""
    print(f"✅ 已添加: #{item['id']} [{priority}]{sn_str}{cron_str}{act_str} {task}")

def cmd_done(path, done_path, num_or_id):
    """Complete a task by number or #id.
    
    For cron tasks: records last_done time and recreates the task immediately.
    """
    data = load(path)
    target = None
    # Try as #id first, then as list index
    if num_or_id.startswith("#"):
        tid = int(num_or_id[1:])
        target = next((i for i in data["items"] if i["id"] == tid), None)
    else:
        try:
            idx = int(num_or_id) - 1
            # Sort same as list for consistent indexing
            pri_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
            sorted_items = sorted(data["items"], key=lambda x: (pri_order.get(x.get("priority", "P3"), 9), x["id"]))
            if 0 <= idx < len(sorted_items):
                target = sorted_items[idx]
        except ValueError:
            pass
    if not target:
        print(f"❌ 未找到: {num_or_id}")
        sys.exit(1)
    
    cron_expr = target.get("cron")
    
    # Move to done
    done_data = load(done_path)
    done_entry = {
        "id": target["id"],
        "task": target["task"],
        "category": target.get("category", "ops"),
        "date": target.get("date", "?"),
        "completed": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    if cron_expr:
        done_entry["cron"] = cron_expr  # preserve cron info in done history
    done_data["items"].append(done_entry)
    data["items"] = [i for i in data["items"] if i["id"] != target["id"]]
    save(path, data)
    save(done_path, done_data)
    print(f"✅ 已完成: #{target['id']} {target['task']}")
    
    # For cron tasks: recreate immediately with updated last_done
    if cron_expr:
        new_item = {
            "id": next_id(data["items"], done_data["items"]),
            "task": target["task"],
            "category": target.get("category", "ops"),
            "priority": target.get("priority", "P2"),
            "estimate": target.get("estimate", ""),
            "depends": target.get("depends", []),
            "date": datetime.now().strftime("%Y-%m-%d"),
            "blocked_by": [],
            "server_needed": target.get("server_needed", False),
            "cron": cron_expr,
            "last_done": datetime.now().isoformat(),
            "action": target.get("action", "agent"),
        }
        data["items"].append(new_item)
        save(path, data)
        print(f"🔄 周期任务已重建: #{new_item['id']} (下次触发: {cron_expr})")

def _is_server_needed(item):
    """Check if a single task needs the server.
    
    Requires explicit 'server_needed' field. Items without it are skipped
    and logged as a warning (data integrity issue).
    """
    if "server_needed" not in item:
        print(f"[WARN] #{item.get('id','?')} missing server_needed field, skipping", file=sys.stderr)
        return False
    return item["server_needed"]

def cmd_server_needed(path):
    """Exit 0 (server needed) if any NON-cron todos need server, exit 1 otherwise.
    
    Cron tasks are excluded because they're scheduled by the cron system itself,
    not by user demand. Including them would prevent lab from ever shutting down.
    """
    data = load(path)
    # Warn about items missing the field (data integrity)
    missing = [i for i in data["items"] if "server_needed" not in i]
    if missing:
        for m in missing:
            print(f"[WARN] #{m.get('id','?')} '{m.get('task','?')[:30]}' missing server_needed", file=sys.stderr)
    # Exclude cron tasks from server-needed check
    needed = [i for i in data["items"] if _is_server_needed(i) and not i.get("cron")]
    if needed:
        cats = {}
        for i in needed:
            c = i.get("category", "ops")
            cats[c] = cats.get(c, 0) + 1
        summary = ", ".join(f"{v} {k}" for k, v in cats.items())
        cron_count = sum(1 for i in data["items"] if i.get("cron"))
        cron_note = f" (excluding {cron_count} cron tasks)" if cron_count else ""
        print(f"yes ({len(needed)} tasks: {summary}){cron_note}")
        sys.exit(0)
    else:
        print("no")
        sys.exit(1)

def cmd_check(path):
    """For heartbeat: compact summary of pending tasks."""
    data = load(path)
    items = data["items"]
    if not items:
        return  # silent
    pri_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    items.sort(key=lambda x: (pri_order.get(x.get("priority", "P3"), 9), x["id"]))
    p0 = [i for i in items if i.get("priority") == "P0"]
    p1 = [i for i in items if i.get("priority") == "P1"]
    rest = [i for i in items if i.get("priority", "P3") not in ("P0", "P1")]
    lines = []
    monitoring = [i for i in items if i.get("status") == "monitoring"]
    pending = [i for i in items if i.get("status") != "monitoring"]
    if monitoring:
        lines.append(f"👁 监控中 ({len(monitoring)}): " + ", ".join(f"#{i['id']} {i['task'][:25]}" for i in monitoring[:3]))
    p0 = [i for i in pending if i.get("priority") == "P0"]
    p1 = [i for i in pending if i.get("priority") == "P1"]
    rest = [i for i in pending if i.get("priority", "P3") not in ("P0", "P1")]
    if p0:
        lines.append(f"🔴 P0 ({len(p0)}): " + ", ".join(f"#{i['id']} {i['task'][:30]}" for i in p0[:3]))
    if p1:
        lines.append(f"🟡 P1 ({len(p1)}): " + ", ".join(f"#{i['id']} {i['task'][:30]}" for i in p1[:3]))
    if rest:
        lines.append(f"⚪ P2+ ({len(rest)}): " + ", ".join(f"#{i['id']} {i['task'][:20]}" for i in rest[:3]))
    print(f"📋 {len(items)} 项待办" + (f" (👁{len(monitoring)} 监控中)" if monitoring else ""))
    for l in lines:
        print(f"  {l}")

def cmd_monitor(path, num_or_id):
    """Mark a task as monitoring (long-running, agent started it)."""
    data = load(path)
    target = None
    if num_or_id.startswith("#"):
        tid = int(num_or_id[1:])
        target = next((i for i in data["items"] if i["id"] == tid), None)
    else:
        try:
            idx = int(num_or_id) - 1
            pri_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
            sorted_items = sorted(data["items"], key=lambda x: (pri_order.get(x.get("priority", "P3"), 9), x["id"]))
            if 0 <= idx < len(sorted_items):
                target = sorted_items[idx]
        except ValueError:
            pass
    if not target:
        print(f"❌ 未找到: {num_or_id}")
        sys.exit(1)
    target["status"] = "monitoring"
    save(path, data)
    print(f"👁 已标记监控中: #{target['id']} {target['task']}")

def cmd_cron_due(path):
    """Check which cron tasks are due and output them as JSON.
    
    A task is "due" if:
    1. It has a "cron" field
    2. The next scheduled run (based on cron expr + creation time or last_done) is in the past
    
    For never-done tasks, creation date is used as the reference point.
    This prevents all new cron tasks from firing immediately on creation.
    
    All times are in Asia/Shanghai (CST, GMT+8) — cron expressions are defined in local time.
    
    Output: JSON array of due tasks, empty array if none.
    This is meant to be consumed by lab-cron-scheduler.
    """
    import datetime as dt
    
    CST = dt.timezone(dt.timedelta(hours=8))
    data = load(path)
    now = datetime.now(CST)
    due = []
    
    for item in data["items"]:
        cron_expr = item.get("cron")
        if not cron_expr:
            continue
        
        last_done_str = item.get("last_done")
        created_str = item.get("date")  # "YYYY-MM-DD" format
        
        # Determine reference point:
        # - last_done: use it (task was completed, schedule from there)
        # - no last_done: use NOW (don't backfill — only schedule future runs)
        if last_done_str is not None:
            try:
                ref = datetime.fromisoformat(last_done_str)
                if ref.tzinfo is None:
                    ref = ref.replace(tzinfo=CST)
            except ValueError:
                continue
        else:
            # Never done — schedule from NOW, not from creation date.
            # This prevents new cron tasks from immediately firing for past slots.
            ref = now
        
        # Compute next scheduled run from reference point
        try:
            cron = croniter(cron_expr, ref)
            next_run = cron.get_next(datetime)
            if next_run <= now:
                due.append(item)
        except (ValueError, KeyError) as e:
            print(f"[WARN] #{item.get('id','?')} cron parse error: {e}", file=sys.stderr)
    
    # Output as JSON
    output = []
    for item in due:
        action = item.get("action", "agent")
        output.append({
            "id": item["id"],
            "task": item["task"],
            "cron": item["cron"],
            "action": action,
            "server_needed": item.get("server_needed", False),
            "last_done": item.get("last_done"),
        })
    
    print(json.dumps(output, ensure_ascii=False))

def cmd_cron_run(path, done_path, task_id):
    """Execute a due cron task and mark it done.
    
    For action "script <path>": runs the script via subprocess.
    For action "agent": does nothing here (caller spawns agent).
    """
    data = load(path)
    target = None
    for item in data["items"]:
        if item["id"] == int(task_id):
            target = item
            break
    
    if not target:
        print(f"❌ 未找到: #{task_id}", file=sys.stderr)
        sys.exit(1)
    
    action = target.get("action", "agent")
    
    if action.startswith("script "):
        script_path = os.path.expanduser(action[len("script "):])
        if not os.path.exists(script_path):
            print(f"❌ 脚本不存在: {script_path}", file=sys.stderr)
            sys.exit(1)
        
        print(f"▶ 执行脚本: {script_path}")
        result = subprocess.run(
            ["bash", script_path],
            capture_output=True, text=True, timeout=300
        )
        
        if result.stdout.strip():
            print(result.stdout.strip())
        if result.stderr.strip():
            print(f"[stderr] {result.stderr.strip()}", file=sys.stderr)
        
        if result.returncode != 0:
            print(f"❌ 脚本退出码: {result.returncode}", file=sys.stderr)
            sys.exit(result.returncode)
        
        # Success — mark done (auto-rebuilds for cron tasks)
        cmd_done(path, done_path, f"#{task_id}")
        print(f"✅ 任务 #{task_id} 执行完成")
    
    elif action == "agent":
        # Caller should spawn an agent with the task description
        print(f"AGENT_REQUIRED")
        print(json.dumps({
            "id": target["id"],
            "task": target["task"],
            "cron": target.get("cron"),
            "server_needed": target.get("server_needed", False),
        }))
    else:
        print(f"❌ 未知 action 类型: {action}", file=sys.stderr)
        sys.exit(1)

def cmd_clear(path):
    save(path, {"items": []})
    print("📋 已清空")

# ─── Service Config ───

def cmd_services(path):
    """List service config."""
    data = load(path)
    for svc in data.get("services", []):
        status = svc.get("status", "?")
        icon = "✅" if status == "active" else "❌"
        check = svc.get("check", "systemctl is-active {name}")
        print(f"  {icon} {svc['name']:25s} [{svc.get('category', '?')}] {check}")

def cmd_services_init(path):
    """Initialize default services config."""
    default = {
        "services": [
            {"name": "docker", "category": "runtime", "check": "systemctl is-active docker"},
            {"name": "evermemos", "category": "app", "check": "systemctl is-active evermemos.service"},
            {"name": "clash-verge-service", "category": "network", "check": "systemctl is-active clash-verge-service"},
            {"name": "nvidia-persistenced", "category": "gpu", "check": "systemctl is-active nvidia-persistenced"},
            {"name": "caffeine", "category": "stability", "check": "systemctl is-active caffeine"},
            {"name": "gpu1-disable", "category": "stability", "check": "systemctl is-active gpu1-disable"},
            {"name": "tailscaled", "category": "network", "check": "systemctl is-active tailscaled"},
        ],
        "docker_containers": [
            {"name": "memsys-elasticsearch", "filter": "name=memsys", "health": "{{.Status}}"},
        ],
        "gpu_query": "nvidia-smi --query-gpu=name,temperature.gpu,power.draw,power.limit --format=csv,noheader",
        "disk_mounts": ["/mnt/data", "/mnt/nas"],
    }
    save(path, default)
    print(f"✅ 服务配置已写入: {path}")

# ─── Trend Data ───

def cmd_trend_append(path, data_str):
    """Append a data point (called from lab.sh after services check)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(data_str.strip() + "\n")

def cmd_trend_show(path, last_n=10):
    """Show last N trend entries."""
    if not os.path.exists(path):
        print("📊 无趋势数据"); return
    with open(path) as f:
        lines = f.readlines()
    for line in lines[-last_n:]:
        line = line.strip()
        if not line:
            continue
        d = json.loads(line)
        ts = d.get("ts", "?")
        gpu_temp = d.get("gpu_temp", "?")
        gpu_power = d.get("gpu_power", "?")
        mem_pct = d.get("mem_pct", "?")
        disk_data_pct = d.get("disk_data_pct", "?")
        print(f"  {ts} | GPU {gpu_temp}°C {gpu_power}W | MEM {mem_pct} | DATA {disk_data_pct}")

def cmd_trend_prune(path, keep=500):
    """Keep only last N entries."""
    if not os.path.exists(path):
        return
    with open(path) as f:
        lines = f.readlines()
    if len(lines) > keep:
        with open(path, "w") as f:
            f.writelines(lines[-keep:])
        print(f"📊 裁剪到最近 {keep} 条 (原 {len(lines)} 条)")

# ─── Main ───
if __name__ == "__main__":
    cmd_name = sys.argv[1]
    if cmd_name == "add":
        # Parse args with optional flags: --server-needed / --no-server / --cron / --action
        task = None
        category = "ops"
        priority = "P2"
        estimate = ""
        depends = None
        server_needed = None
        cron = None
        task_action = None
        positional = []
        i = 2
        while i < len(sys.argv):
            arg = sys.argv[i]
            if arg == "--server-needed":
                server_needed = True
            elif arg == "--no-server":
                server_needed = False
            elif arg == "--cron" and i + 1 < len(sys.argv):
                i += 1; cron = sys.argv[i]
            elif arg == "--action" and i + 1 < len(sys.argv):
                i += 1; task_action = sys.argv[i]
            elif arg == "-c" and i + 1 < len(sys.argv):
                i += 1; category = sys.argv[i]
            elif arg == "-p" and i + 1 < len(sys.argv):
                i += 1; priority = sys.argv[i]
            elif arg == "-e" and i + 1 < len(sys.argv):
                i += 1; estimate = sys.argv[i]
            elif arg == "-d" and i + 1 < len(sys.argv):
                i += 1; depends = sys.argv[i]
            else:
                positional.append(arg)
            i += 1
        task = " ".join(positional)
        cmd_add(TODO_PATH, task, category=category, priority=priority,
                estimate=estimate, depends=depends, server_needed=server_needed, cron=cron, action=task_action)
    elif cmd_name in ("list", "check", "clear", "monitor"):
        globals()[f"cmd_{cmd_name}"](TODO_PATH, *sys.argv[2:])
    elif cmd_name == "done":
        cmd_done(TODO_PATH, DONE_PATH, *sys.argv[2:])
    elif cmd_name == "server-needed":
        cmd_server_needed(TODO_PATH)
    elif cmd_name == "cron-due":
        cmd_cron_due(TODO_PATH)
    elif cmd_name == "cron-run":
        cmd_cron_run(TODO_PATH, DONE_PATH, sys.argv[2])
    elif cmd_name == "services":
        cmd_services(SERVICES_PATH)
    elif cmd_name == "services-init":
        cmd_services_init(SERVICES_PATH)
    elif cmd_name.startswith("trend"):
        sub = cmd_name.split("-", 1)[1] if "-" in cmd_name else "show"
        if sub == "append":
            cmd_trend_append(TRENDS_PATH, sys.argv[2])
        elif sub == "show":
            cmd_trend_show(TRENDS_PATH, int(sys.argv[2]) if len(sys.argv) > 2 else 10)
        elif sub == "prune":
            cmd_trend_prune(TRENDS_PATH, int(sys.argv[2]) if len(sys.argv) > 2 else 500)
    else:
        print(f"未知命令: {cmd_name}")
        sys.exit(1)
