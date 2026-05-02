---
name: jingyi-lab
description: 算力服务器 jingyi-lab 的使用指南。涉及 GPU 训练、大规模计算、Docker 部署、科研数据处理时使用此 skill。优先将计算密集型任务调度到 jingyi-lab，减轻 Mac mini 负担。
---

# jingyi-lab 算力服务器

## 连接

```bash
ssh jingyi-lab          # passwordless SSH 已配置
```

**原则：计算密集型任务优先用 jingyi-lab，别薅 Mac mini。**

## 运维 CLI：`lab.sh`

所有日常操作通过 `~/clawd/scripts/lab.sh` 完成：

```bash
# 电源
lab up              # 启动服务器（插座 ON + 等待 SSH）
lab down            # 优雅关机（sudo shutdown）
lab restart         # 软重启
lab hard-restart    # 硬重启（插座断电→5s→上电）
lab plug status     # 智能插座状态

# 服务
lab services        # 服务状态（一次 SSH 批量查询）+ 写趋势数据
lab health          # 完整健康检查（插座+服务+待办）
lab trend show 10   # 查看最近 10 条趋势数据
lab evermemos start # EverMemOS 管理
lab gpu status      # GPU 信息
lab gpu powerlimit 250  # 限功耗到 250W
lab proxy on/off    # 代理开关

# 运维
lab ssh [cmd]       # SSH 进服务器
lab task list                           # 待办（按优先级排序）
lab task add "任务" [cat] [pri] [est] [dep]  # 加待办
lab task done <编号|#id>                # 完成任务并归档
```

**关键文件：**
- CLI 脚本：`~/clawd/scripts/lab.sh`
- 插座控制：`~/clawd/scripts/xiaomi-plug.py`（实时功率 siid=11 piid=2，单位 W）
- 任务管理：`~/clawd/scripts/checklist.py`
- 服务配置：`~/clawd/skills/jingyi-lab/services.json`（配置驱动，增删服务无需改代码）
- 待办数据：`~/clawd/skills/jingyi-lab/todo.json`
- 已完成归档：`~/clawd/skills/jingyi-lab/done.json`
- 趋势数据：`~/clawd/skills/jingyi-lab/trends.jsonl`

**设计要点：**
- `services` 命令用**一次 SSH** 批量查询所有服务（避免 N+1 SSH 问题）
- sudo 通过服务器 `~/.bashrc` 里的 `$Server_SUDO` 环境变量传密码，无硬编码
- 任务 ID 全局唯一，`next_id()` 同时扫 todo + done，避免重复
- `task` 支持 category（ops/experiment/infra/research）、priority（P0-P3）、依赖关系
- 所有用户输入走 `sys.argv`（防命令注入）

## JIT 电源管理

服务器 312W idle，通过 `jingyi-lab-patrol.sh`（每 15min）实现按需启停：

### server-needed 判断逻辑

```bash
python3 ~/clawd/scripts/checklist.py server-needed
# exit 0 = 有需要服务器的待办（打印摘要）
# exit 1 = 无需服务器的待办（打印 "no"）
```

**需要服务器的 category**：`experiment`、`ops`、`research`
**不需要服务器的 category**：`infra`（需要物理接触）

### 巡检决策表

| 有 server-needed todo | 服务器状态 | 操作 |
|---|---|---|
| ✅ 是 | 关机 | WOL 唤醒 + Telegram 通知 |
| ✅ 是 | 开机 | 不动（heartbeat 执行任务） |
| ❌ 否 | 关机 | 不动 |
| ❌ 否 | 开机 + GPU 空闲 | 优雅关机 + Telegram 通知 |
| ❌ 否 | 开机 + GPU 有进程 | 不动（有人在跑任务） |

### 相关文件

- 巡检脚本：`~/clawd/scripts/jingyi-lab-patrol.sh`
- 日志：`~/clawd/logs/patrol.log`
- cron：`*/15 * * * *`（Mac mini）

## 硬件概况

| 组件 | 规格 |
|------|------|
| CPU | 2× Intel Xeon Gold 5218R (40 核 / 80 线程) |
| GPU0 | NVIDIA RTX 3090 24GB VRAM（可用，Bus AF:00.0） |
| GPU1 | NVIDIA RTX 3090（死卡，Bus 3b:00.0，已解绑驱动） |
| 内存 | 125 GB |
| CUDA | 13.1 (Driver 590.48) |
| 系统 | Ubuntu 24.04, kernel 6.17.0-19, multi-user.target |
| 主板 | ASUS WS-C621E-SAGE Series |

## 存储

| 挂载点 | 容量 | 可用 | 用途 |
|--------|------|------|------|
| `/` | 115GB | 33GB | 系统（别塞大文件） |
| `/mnt/data` | 3.9TB | 3.3TB | **主数据盘** — 项目、数据集、模型 |
| `/mnt/nas` | 102TB | 15TB | 网盘 (NAS Montana，只读) |

**大文件一律放 `/mnt/data/`。**

## 已有项目

| 路径 | 说明 |
|------|------|
| `/mnt/data/AutoResearchClaw/` | 自动研究流水线 |
| `/mnt/data/AttnResVID/` | 注意力机制视频理解研究 |
| `/mnt/data/CTresults/` | CT 实验结果 |
| `/mnt/data/DATA/` | 通用数据集 |
| `/mnt/data/projects/` | 项目目录 |

## 运行服务

| 服务 | 说明 |
|------|------|
| Docker | ✅ 运行中 |
| EverMemOS | ✅ 运行中（docker-compose，memsys-* 容器） |
| Clash Verge | ✅ 代理服务 |
| NVIDIA Persistence Daemon | ✅ GPU 常驻 |
| caffeine | ✅ 内核级 sleep inhibitor |
| gpu1-disable | ✅ GPU1 自动解绑 |
| tailscaled | ✅ Tailscale VPN |

## 软件环境

| 工具 | 状态 |
|------|------|
| Python | 3.12.3 |
| CUDA Toolkit | 13.1 (`/usr/local/cuda`) |
| Docker | ✅ |
| uv / conda | ❌ 未安装 |
| PyTorch | ❌ 未安装 |

## 何时用 jingyi-lab vs Mac mini

**用 jingyi-lab：**
- 模型训练 / 微调 / 推理
- 大规模数据处理（GB 级）
- GPU 加速任务（图像/视频/NLP）
- Docker 容器部署
- 长时间运行任务（>10min）
- 科研实验和数据处理
- 大文件下载和存储

**用 Mac mini：**
- 轻量脚本（<1min）
- 文本编辑和文档操作
- Git 操作
- API 调用（无需 GPU）
- OpenClaw 日常运行

## 🔒 网络拓扑

```
互联网 → Mac mini (PF防火墙 + NAT + 网络共享)
              ↓ 点对点网线直连 (192.168.2.0/24)
         jingyi-lab (纯算力，零公网暴露)
```

- Mac mini bridge100: `192.168.2.1`
- Mac mini en1 (tsinghua-secure): `192.168.1.108`
- jingyi-lab enp5s0: `192.168.2.2`
- 智能插座: `192.168.1.127`（与 Mac mini 同 WiFi）
- jingyi-lab 无公网 IP，躲在 Mac mini 防火墙后面

## 🔒 硬件状况 ⚠️

**双卡 RTX 3090 水冷，GPU1 (Bus 3b:00.0) 已死亡：**
- GPU1 GSP 固件启动失败，驱动每次 boot 重试 15 次
- 已通过 udev 规则自动解绑 + systemd service 双重保险
- **不要尝试插拔 GPU** — 双卡水冷一体，拆水冷头 = 漏液风险
- GPU0 (Bus AF:00.0) 正常工作，32°C idle，24W

**已知稳定性问题：**
- GPU1 虽已解绑，PCIe 总线上仍存在
- 密集 PCIe 活动（多实验 CUDA init/release）可能触发 GPU1 端口异常 → 总线阻塞 → 内核冻死
- 已缓解：`pci=noaer` GRUB 参数 + GPU 功耗限制 250W + 实验间 30s 冷却间隔
- 根治需：物理断 GPU1 供电线或拔卡

## 🔒 远程管理

### 智能插座（米家智能插座3）

- IP: `192.168.1.127`，ID: `78fa0dd2`
- 通过 `lab.sh plug` 或 `xiaomi-plug.py` 控制
- **硬重启流程**：断电 → 5s → 上电 → 等 SSH
- 用于服务器冻死时远程恢复

### Wake-on-LAN

```bash
wakeonlan -i 192.168.2.255 24:4b:fe:cb:73:58
```

- MAC: `24:4b:fe:cb:73:58` (enp5s0, Intel I210)
- WOL 已验证 ✅，冷启动后约 50-60s SSH 可用
- **注意**：WOL 只对睡眠/软关机有效，内核冻死无效（需用智能插座硬重启）

### sudo

- 服务器 `~/.bash_env` 里设了 `Server_SUDO` 环境变量（**不是** ~/.bashrc，bashrc 有交互式 guard）
- `lab.sh` 的 `run()` 函数通过 `source ~/.bash_env; echo $Server_SUDO | sudo -S` 传密码
- ⚠️ **永远不要在非交互 SSH 中 source ~/.bashrc** — 它有 `if [[ $- != *i* ]] then return` guard

### ⚠️ 远程管理安全规则

1. **hard-restart 仅用于内核冻死/完全无响应**。正常关机后只用 WOL 唤醒。hard-restart 会导致反复断电上电，可能跳闸。
2. **watchdog.service 已禁用** — softdog 60s 超时会导致 shutdown 变 reboot。不要重新启用。
3. WOL 冷启动后约 80s SSH 可用，耐心等待。

## 关键配置文件

| 文件 | 用途 |
|------|------|
| `/etc/systemd/system/caffeine.service` | 内核级 sleep inhibitor |
| `/etc/udev/rules.d/99-disable-gpu1.rules` | GPU1 自动解绑 |
| `/etc/systemd/system/gpu1-disable.service` | GPU1 解绑备用 |
| `/etc/modprobe.d/nvidia-gsp.conf` | NVreg_EnableGpuFirmware=0 |
| `/etc/modprobe.d/igb-wol.conf` | WoL 启用 |
| `/etc/sysctl.d/99-server-stability.conf` | panic=10, OOM 策略 |
| `/etc/default/grub` | cmdline: pci=noaer, NVreg, mem_sleep_default |
| `/mnt/data/EverMemOS/docker-compose.yaml` | EverMemOS 容器配置 |

## 故障恢复

| 场景 | 处理方式 |
|------|---------|
| 服务器睡眠 | `wakeonlan -i 192.168.2.255 24:4b:fe:cb:73:58` |
| 内核冻死 | `lab hard-restart`（⚠️ 仅限冻死，正常关机别用） |
| kernel panic | 10s 后自动重启（sysctl panic=10） |
| 正常关机后唤醒 | WOL（❌ 不要 hard-restart，会跳闸） |
| 磁盘故障预警 | `ssh jingyi-lab 'sudo smartctl -a /dev/sda'` |
| 服务异常 | `lab services` 查看状态，`lab evermemos restart` 等 |

## ⚠️ 注意事项

- **GPU 功耗限制**: 已设 250W（`nvidia-smi -pl 250`），长时间训练安全
- **GPU1 已死**: 不要尝试使用 GPU1，不要尝试插拔
- **存储**: 大文件放 `/mnt/data/`，系统盘空间有限
- **网络**: 通过 Clash Verge 代理访问外网（`lab proxy on/off`）
- **NAS**: `/mnt/nas` 只读挂载，IO 较慢，适合冷数据
- **点对点连接**: Mac mini 重启/睡眠会导致 jingyi-lab 断网
- **代理**: `ssh jingyi-lab 'source ~/proxy.sh status'` 查看

## AttnResVID 实验

项目路径：`/mnt/data/AttnResVID/`
进度文件：`/mnt/data/AttnResVID/progress.txt`

**Phase 0（验证）**: ✅ 全部通过（H1-H4）
**Phase 1（实验）**: 待执行

| 实验 | 说明 | 状态 |
|------|------|------|
| E0 | Baseline（--attnres-enabled false，min 50 epochs） | PENDING |
| E1 | Bottleneck AttnRes（beat E0 val_loss） | PENDING |
| C1 | Concat Fusion 消融 | PENDING |
| C2 | Gate Only 消融 | PENDING |
| E4 | Stage-wise Injection（history-len 4） | PENDING |

**实验顺序依赖**: E0 → E1 → C1 → C2 → E4
**注意**: 实验间加 30s 冷却间隔，防止 PCIe 密集活动触发冻死
