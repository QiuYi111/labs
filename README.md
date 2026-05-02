# jingyi-lab 运维套件

算力服务器 jingyi-lab 的完整运维工具链：电源管理、服务监控、GPU 管理、任务调度、自动巡检。

## 结构

```
├── scripts/           # 运维脚本
│   ├── lab.sh         # 主 CLI（电源/服务/GPU/任务管理）
│   ├── xiaomi-plug.py # 智能插座控制（米家）
│   ├── checklist.py   # 任务管理（server-needed 判断）
│   └── jingyi-lab-patrol.sh  # 巡检脚本（cron 驱动）
├── skills/
│   └── jingyi-lab/    # Hermes Agent skill 定义
│       ├── SKILL.md   # skill 文档
│       ├── services.json  # 服务配置（声明式）
│       └── scripts/healthcheck.sh
└── README.md
```

## 快速开始

```bash
# 脚本部署到 ~/clawd/scripts/ 和 ~/clawd/skills/jingyi-lab/
# 需要：python-miio（uv 安装）、wakeonlan、sshpass

# 查看 GPU 状态
./scripts/lab.sh gpu status

# 服务状态
./scripts/lab.sh services

# 健康检查（插座+服务+待办）
./scripts/lab.sh health
```

## 硬件

| 组件 | 规格 |
|------|------|
| CPU | 2× Intel Xeon Gold 5218R (40C/80T) |
| GPU0 | NVIDIA RTX 3090 24GB（可用） |
| GPU1 | NVIDIA RTX 3090（已死亡，自动解绑） |
| RAM | 125 GB |

## 依赖

- `python-miio`（通过 `uv tool install python-miio`）
- `wakeonlan`
- `jq`
- SSH 免密登录到 jingyi-lab
