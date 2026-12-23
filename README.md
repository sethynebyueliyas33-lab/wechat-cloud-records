# 云端微信接入实录

![status](https://img.shields.io/badge/status-running-green) ![license](https://img.shields.io/badge/license-MIT-green)

把一个微信小号（下称 KK）完整接入云端 AI Agent：大号给 KK 发消息，云端直接收到、理解、回复；KK 在群里被 @ 能接话、引用回复、发表情包和语音条；整条链 24 小时动态维护，掉线自愈，修不好才报人。不依赖家里安卓机常开，不靠截图转指令。

本仓库记录 2026-12-04 至 2026-12-19 的完整构建过程。协作模式贯穿全程：**人提出想法和要求，AI 设计并构建技术，实测验证，错误日志与修复一并留档。** 每个组件按同一条链记录：需求 → 技术设计 → 实现 → 错误日志与修复 → 实测验证。没验到的如实标注「未记录 / 待复验」，不预支结论。

## 快速结论

1. **个人微信没有官方 API。** 官方 iLink / ClawBot 桥绑定的不是账号本人，而是一个独立 bot 身份：普通好友私聊小号不进桥，只能被动回复。这是平台设计，不是配置问题（[docs/wx-bot-ilink.md](docs/wx-bot-ilink.md)）。
2. **免费、云端、收好友私聊、还在维护的项目，2026-12 调研时只剩一个**：开源原生协议客户端 agent-wechat（thisnick/agent-wechat，MIT）。其余路线（iPad 协议租用、PadLocal、Gewechat、注入类、网页协议、云手机、模拟器）要么付费、要么停维护、要么封号风险与宿主条件不成立（[docs/wx-bot-ilink.md](docs/wx-bot-ilink.md) 选型表）。
3. **最终形态三层**：悉尼云服务器上 Docker 容器跑 agent-wechat（后升级 agent-wechat-native 4.6.0）登录 KK；云端 VM 上的桥接脚本经 SSH 轮询 daemon API 收发；24 小时常驻守护保活登录态与出口。真机双通道降级为兜底。
4. **宿主资源是真瓶颈**：1 核 1G 机器上微信进程因内存不足崩溃掉登录，反复三次；加 2G swap + 扩盘 8→16 GiB 后稳定。原生版底座内存占用从旧 GUI 版约 354MB 降到约 137MB。
5. **出口 IP 决定风控**：机房 IP 登录触发安全强制重登；出口切台湾台北 + 容器绑定独有 machine-id（镜像默认 ID 所有同镜像共用，有设备农场嫌疑）后稳定。

## 目录结构

```
wechat-cloud-records/
├── README.md                        # 本文档：架构、分区导航、快速结论
├── docs/
│   ├── timeline.md                  # 全时间线（2026-12-04 → 12-19）
│   ├── wx-bot-ilink.md              # 选型 + wx-bot/iLink 桥 + 双通道
│   ├── agent-wechat-sydney.md       # 悉尼机 Docker 部署全过程
│   ├── agent-wechat-native.md       # native 2.4.1 → 4.6.0 升级与功能实测
│   ├── kk-operations.md             # KK 运营：语料、引用、语音线、单通道
│   ├── guard-and-recovery.md        # 保活守护与掉线自愈
│   ├── troubleshooting.md           # 错误 / 根因 / 修复成对表
│   ├── channels-and-features-20261219.md  # 视频号线 + 官方功能修复（12-18/19）
├── scripts/
│   ├── check_links.py               # 相对链接断链检查（CI 同跑）
│   └── test_check_links.py          # 断链检查单测（18 例，CI 同跑）
└── manuals/
    └── deploy-from-scratch.md       # 从零复刻：命令级细节步骤
```

## 总体架构

```mermaid
flowchart LR
    subgraph Phone["机主手机"]
        Big["大号微信"]
        Small["小号 KK（微信2）"]
    end
    subgraph Sydney["悉尼云服务器（1 核 1G）"]
        C["Docker 容器<br/>agent-wechat-native 4.6.0<br/>API localhost:6174"]
        TW["台湾台北出口转发<br/>宿主机脚本启停"]
    end
    subgraph VM["云端 VM（AI Agent 所在）"]
        Bridge["桥接脚本 kk_cloud.py<br/>SSH 复用连接轮询 /v1 API"]
        Hook["消息 hook（5 秒一轮）<br/>云端主通道优先"]
        Guard["常驻守护 weilin-guard<br/>登录态 / 出口 / 节点探活"]
        Worker["Agent worker<br/>理解 → 执行 → 回复"]
    end
    Big -->|"私聊 / 群 @ "| Small
    Small -.->|"同一账号登录态"| C
    C --> TW
    Bridge -->|"SSH 隧道"| C
    Hook --> Worker --> Bridge
    Guard -.->|"探活 / 自愈 / 告警"| C
```

设计约束（实测确认，非假设）：

- **砍掉中间层**：纯视觉转指令要过四五条链路（发消息 → 出口 → 视觉转代码 → 转发 → 反馈 → 回消息），每层丢信息（链接截断、原文改写、上下文丢失）。目标是消息以数据形态直达 Agent，指令原文 + 链接无损传递。
- **登录态是命根子**：容器 volume 持久化会话与微信 home，重启策略 `unless-stopped`；守护掉线只告警、不重启容器保会话；掉线不发二维码，只报一句，机主在手机上点一下登录确认即可。
- **单通道一张嘴**：KK 只有 Agent worker 一个回复者。快道脚本只当传感器，不抢答、不 ack、不补答；一条消息只回一次最终版。
- **出口故障 ≠ 真掉线**：守护分开判。出口断时报出口故障、不误报点登录；发送排队不丢，恢复后 30 秒内自动重发并补回断线期间消息。

## 分区导航

| 主题 | 文档 | 一句话 |
|---|---|---|
| 全时间线 | [docs/timeline.md](docs/timeline.md) | 12-04 选型装桥 → 12-11 云端登录 → 12-12 单通道与语音 |
| 选型与 iLink 桥 | [docs/wx-bot-ilink.md](docs/wx-bot-ilink.md) | 为什么官方桥收不到好友私聊；三轮项目调研全表 |
| 悉尼部署 | [docs/agent-wechat-sydney.md](docs/agent-wechat-sydney.md) | Docker 容器版、扫码、崩溃根因、扩盘、swap、401 |
| native 升级 | [docs/agent-wechat-native.md](docs/agent-wechat-native.md) | 2.4.1 → 4.6.0、台湾出口、独有指纹、功能实测矩阵 |
| KK 运营 | [docs/kk-operations.md](docs/kk-operations.md) | 语料形状、引用硬闸、群规矩、Fish 语音线 |
| 守护与自愈 | [docs/guard-and-recovery.md](docs/guard-and-recovery.md) | weilin-guard 探活矩阵、掉线分型、排队重发 |
| 故障全记录 | [docs/troubleshooting.md](docs/troubleshooting.md) | 每个错误：现象 / 根因 / 修复 / 验证 |
| 视频号与官方功能 | [docs/channels-and-features-20261219.md](docs/channels-and-features-20261219.md) | 视频号线接管 + 官方功能修复（12-18/19） |
| 从零复刻 | [manuals/deploy-from-scratch.md](manuals/deploy-from-scratch.md) | 命令级步骤，含预期输出与坑位 |

## 文档自查

相对链接断链检查（离线，只查仓内文件存在性，CI 同跑）：

```bash
python3 scripts/check_links.py
```

## 安全说明

- 本仓库已脱敏：无真实 IP、无实例 ID、无账号 ID / 微信号、无 token / cookie / 密码 / 二维码、无真实姓名与学校信息、无订阅链接。`<sydney-ip>`、`<taiwan-exit-ip>` 为占位符。
- 凭据只存在于各机器的本地状态目录（权限收紧），不进仓库、不进聊天。
- 扫码登录只能用小号扫，绝不能用大号扫；登录确认、付费、升配等动作由机主本人拍板。
- 协议客户端封号风险为中，异地机房 IP 叠加更高；本实录的每一步风险口径都写在对应章节，不保证不封号。

## 许可

MIT
