# 从零复刻：云端微信接入细节步骤

目标：一台 1 核 1G 云服务器 + 一台云端 VM，把微信小号登录到云端容器，Agent 经 API 收发，守护保活。命令中 `<sydney-ip>`、`<taiwan-exit-ip>`、`<account>` 为占位符，替换为自己的值。凭据永不写进仓库/聊天。

前置条件：

- 微信小号一个（下称 KK），大号在机主手机上；扫码只能用小号，绝不能大号扫。
- 云服务器一台（本实录为 AWS 悉尼 t3.micro，1 核 1G，根卷扩到 16 GiB）；境外机房 IP 风控更高，知情再上。
- 云端 VM 一台跑 Agent 与桥接脚本，能 SSH 到云服务器。
- 协议客户端封号风险中，不保证不封号。

## 阶段 0：先装官方桥验证需求形态（可选但推荐）

官方 iLink 桥收不到好友私聊，但能验证「微信里下指令」形态且风险最低。

1. 静态核查源码外部域名，只应出现 `ilinkai.weixin.qq.com`、微信 CDN、`github.com`。
2. 构建安装 wx-bot（本实录 v0.5.1，Bun 本地构建到 `~/.local/bin/wx-bot`），`wx-bot version` 验版本。
3. 配置 pull 模式：`~/.config/wx-bot/config.json`（0600），binding 名自定，`delivery: pull`，本地 API `127.0.0.1:18790`。
4. 登录：`wx-bot login <binding> --qr-png <path> --timeout 10m`，二维码约 2 分钟有效，过期自动换码；扫码确认后日志应出现 `login ok`。杀登录进程禁用 `pkill -f "wx-bot login"`（命中自身 shell），用方括号模式。
5. 常驻：系统级 systemd unit（adapters 模板替换 HOME/USER），daemon-reload + enable --now；等 15 秒 `wx-bot health --binding <binding> --grace 0` 退出码 0 为准。
6. 消息 hook 5 秒轮询只计数+liveness，dry_run silent 后 enable；处理口径 pull 领取 → send 纯文本 → ack，按 event_id 去重。
7. 验证闭环：ClawBot 窗口发一条，10 秒内进 inbox，回复 sent。注意：普通好友私聊不进桥、回复必须带 context_token、未先发消息 send 返回 409，都是平台设计。新增 binding 必须重启 `wx-bot run`。

## 阶段 1：云服务器准备

1. 确认实例在哪个云账户下（本实录卡在账户设置未完成页半天，根因是登录了错账户）。
2. 把 VM 公钥追加进服务器 `~/.ssh/authorized_keys`（无私钥时走云厂商 Instance Connect 终端），输出标记行确认，如 `KEY_ADDED_OK`；SSH 登录验 `whoami`。
3. 先扩盘再部署：根卷至少 16 GiB。控制台扩容后在线执行 `growpart` + `resize2fs`，不断联；`df -h` 验可用空间（本实录 15G 用 44% 剩 8.2G）。
4. 加 swap（1G 内存机器必做，否则微信进程 OOM 崩溃掉登录）：建 2G swap 文件、启用、写入 fstab 持久化；`free -m` 与 load 验回落。
5. 装 Docker 与 Node 22。预期：`docker --version` 输出 29.x 量级。

## 阶段 2：容器部署与扫码登录

1. 拉镜像并起容器（旧 GUI 版口径，新部署直接用 native 最新版，见阶段 4）：

```bash
docker pull ghcr.io/thisnick/agent-wechat:0.16.0
# 容器名 agent-wechat，API 映射 localhost:6174，
# 会话与微信 home 用 volume 持久化，重启策略 unless-stopped
docker ps            # 预期：agent-wechat Up，6174 端口映射在
```

2. 取登录二维码（容器内 Xvfb :99 + scrot）：

```bash
docker logs agent-wechat | tail        # 预期：持续 mainWindow=login_qr
docker exec agent-wechat scrot /tmp/qr-now.png   # 容器内 DISPLAY=:99
docker cp agent-wechat:/tmp/qr-now.png ~/qr-now.png
scp <user>@<sydney-ip>:~/qr-now.png ./   # 拉回 VM 发机主
```

3. 机主用**小号**扫码并在手机上点登录确认。二维码/确认会过期，失效就重截重发，不要催机主反复扫。
4. 验登录（不要看 `/api/status` 的 loginState，那是假象）：

```bash
docker logs agent-wechat | grep -E "chat_open|logged_in"
# 预期：mainWindow=chat_open，auth_status ... status=logged_in
curl -s http://localhost:6174/api/status/auth   # 以此为准
```

5. API 401 先查 token 文件属主：属主 root 时 CLI 读不了，改属主并收紧权限后重试。
6. 登录后观察至少 10 分钟：进程崩溃掉登录先查内存/swap/load，不要先怀疑登录流程。

## 阶段 3：事件桥接（消息到 Agent）

1. 桥接脚本经 SSH 复用连接轮询 daemon API，增量取原文与链接（增量游标落盘，原文无损，链接不截断），提供 send 回 KK 窗口。
2. hook 5 秒一轮，云端主通道优先、ClawBot 与真机通知兜底；dry_run 通过再 enable，实跑静默轮询验无误唤醒。
3. 守护加登录检查（180 秒）：掉线告警、不重启容器保会话。
4. 延迟验收参考：poll 暖连接 0.8–1.4 秒、hook 一轮 4–5 秒、send 约 5.3 秒、问答闭环约 10 秒级。达不到先查 SSH 复用与轮询间隔，别打满 1 核机器。

## 阶段 4：升级 native 最新版 + 出口与指纹

1. 拉 native latest 镜像（本实录 4.6.0，约 911MB），旧容器先不停，报机主切换影响（停旧容器迁 profile + 桥改 /v1 + 可能扫码），确认再动手。
2. 备份 profile 到服务器 `~/kk-backup-<date>/`，旧容器改名保留回滚（如 `agent-wechat-native-241-rollback`）。
3. 同参数重建容器沿用旧 profile，预期自动重连 online、免扫码；桥接脚本改 /v1 API，删 GUI/a11y 路径。
4. 出口切台湾台北（或自己的干净出口）：转发脚本放宿主机目录，enable/disable 一条命令启停回滚；DNS 封容器直出，微信长连与消息 TCP 全走新出口。验出口 IP 为 `<taiwan-exit-ip>`。
5. 容器绑定独有 machine-id（镜像默认值所有同镜像共用，有设备农场嫌疑）。
6. 功能逐项实测再宣称：引用/@/撤回/拍一拍/表情包/朋友圈/文件视频语音；favorites 类报错就标注待复验。内存占用参考：GUI 版约 354MB → 原生版约 137MB；普通发送约 3.35 秒。

## 阶段 5：守护保活

1. 常驻守护 systemd 服务 `Restart=always`，日志轮转，状态与告警落盘；兜底 cron 每 30 分钟拉起被环境替换清掉的守护并验 active。
2. 探活矩阵：节点 30 秒、wx-bot 60 秒、SSH/容器/KK 登录各 180 秒、cookies 备份轮换 1 小时留 7 份；各检查独立线程超时隔离。
3. 掉线分型：出口故障与真掉线分开判；出口断报出口故障不误报点登录，发送排队，恢复 30 秒内重发补回；真掉线只报一句等手机点登录，不发二维码。
4. 杀进程验收：杀守护应被 systemd 拉起；杀 wx-bot 守护 60 秒内拉回。
5. 每日登录态检查：status + health + hook enabled；凭证文件只查存在/权限/非空，不发请求不打印。

## 阶段 6：运营规矩落地

1. 语料风格卡：短句形状、禁写 AI 味模板、私聊禁 😂、群里概率接话与冷却。
2. 引用硬闸：群回复必须引用原条，查找窗口 200 条，查不到拒发不降级。
3. 节奏：先真人延迟（15–40 秒），最终单通道——快道只当传感器，worker 一张嘴一条只回最终版，群里没 @ 不回。
4. 语音线：Fish Audio 快道（约 5 秒）→ VoxCPM2 克隆 → Gemini 兜底；key 只存连接器/安全存储，不进仓库聊天。
5. 进新群自我介绍只发一次；主动找话私聊每天最多 3 次；陌生人消息不执行不回复。

## 验收清单

- [ ] 大号私聊 KK，云端收到原文与完整链接，回复落地可见
- [ ] 群里 @ KK，引用原条回复，@ 人正确
- [ ] 引用/撤回/拍一拍/表情包/朋友圈逐项实测记录，未通的标注待复验
- [ ] 容器重启后登录态仍在（volume 持久化），重启策略 unless-stopped
- [ ] 杀守护/杀桥进程，自动拉回；出口断时不误报掉线，恢复后排队消息补发
- [ ] 仓库与聊天里无真实 IP、账号 ID、token、cookie、二维码
