# 故障全记录（现象 / 根因 / 修复 / 验证）

按链路分组。没查到实录的环节标注「未记录」，不编造。

## wx-bot / iLink 桥

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| `--service` 装不上常驻，连不上 systemd user bus | 环境无 user bus，linger 没开成 | 改系统级 unit `/etc/systemd/system/wx-bot.service`，daemon-reload + enable --now | active (running)，15 秒后 health 退出码 0 |
| 登录二维码过期，登录进程 10 分钟超时 | 二维码约 2 分钟有效 | 重发新码，登录命令带 `--timeout 10m` 自动换码 | 日志 `login ok`，status logged_in |
| `pkill -f "wx-bot login"` 杀掉自身 shell | 匹配串命中自身命令行 | 方括号模式 + 重启写成脚本文件执行 | 登录进程正常重启 |
| 大号私聊 KK 消息不进 inbox，inbox 永远空 | iLink 绑定独立 bot 身份（「微信ClawBot」联系人），普通好友私聊不进桥，平台设计 | 双通道：ClawBot 窗口直达 + 真机通知捕获；云端 agent-wechat 上线后云端主通道 | ClawBot 窗口 <10 秒进 inbox，端到端通 |
| `send` 返回 HTTP 409 `user must message the bot first` | 回复必须带入站 context_token，对方没先发过消息 | 先让对方在 ClawBot 窗口发一条解锁 | 回复 sent |
| 新增 binding 后 poll 不跑 | 旧 `wx-bot run` 进程不带新 binding | 新增 binding 必须重启 run | poll 恢复，消息进 inbox |
| 视频/音频事件 media 字段为空，文件没传过来 | 上游 payload 本就没有 media 字段，桥状态正常 | 微信只发文字链接，源头下载；先核 media 落盘再开工 | 两条视频号短链文字形态收到 |
| 环境替换清 /etc 丢 systemd unit | 环境替换机制 | hook 自动重装 unit，登录态没丢；无普通用户改 User=root | 服务恢复，登录态在 |
| `muse` binding expired | 登录过期 | 不自己重登，报机主扫码（记录时未解决） | — |

## agent-wechat 本地测试（本 VM）

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| `wx auth login` 约 1.6 秒 `login_failed`，不出二维码（`--force-qr`、交互终端都试过） | 本机出口数据中心代理 IP + fake-IP DNS，长连接域名 TCP 通但 HTTPS 不通 | 换宿主：悉尼云服务器部署 | 悉尼容器二维码正常生成 |
| 部署形态记录写错（记成无 Docker daemon 版） | 本 VM 测试形态与悉尼实际形态混淆 | 更正记录：悉尼是 Docker 容器版 | 容器 Up、API 6174 ready |

## 悉尼部署与登录

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| SSH 可达但公钥被拒 | 本 VM 无悉尼机私钥 | EC2 Instance Connect 终端追加公钥进 `authorized_keys` | 输出 `KEY_ADDED_OK`，SSH 登录成功 |
| AWS 控制台 EC2/IAM 被重定向到账户设置未完成页 | 登录账户不对，实例不在该账户下 | 改走机主 Chrome 已打开的账户 | 实例运行中、3/3 检查通过 |
| 登录确认页「登录确认已失效，请重新扫码登录」 | 二维码/确认过期 | 容器内 scrot 重截当前二维码发机主重扫 | 扫码后日志 `chat_open` + `logged_in` |
| API 根路径回 `Unauthorized` | 未带授权访问 | 只当服务存活证据，不当登录证据；登录看 `/api/status/auth` | — |
| SSH 验证 `Broken pipe` / banner exchange 超时 | 机器当时不可达（load 高） | 不催重扫，恢复可达后立刻验 | 容器 Up 25 分钟，日志 logged_in |
| 登录约 2 分钟后微信进程崩溃掉登录，反复三次 | 909MB 内存无 swap，load 冲 16+，OOM 杀进程 | 加 2G swap 写 fstab；控制安卓机点确认 | load 回落约 0.44，auth Logged in，云端发消息成功 |
| 盘 6.8G 用 98%、剩约 204M | 根卷 8 GiB 太小 | 控制台扩 16 GiB + 在线 growpart/resize2fs，不断联 | 15G 用 44% 剩 8.2G，容器与节点保持运行 |
| API 401，CLI 读不了 token | token 文件属主 root | 改属主并收紧权限 | API reachable 恢复 |
| `/api/status` 显示 `loginState=logged_out` 但实际能收发 | 该字段是假象 | 登录态判据改 `/api/status/auth` | kk_cloud_login 检查以此为准 |
| 消息进了 daemon 数据库但 Agent 收不到 | 没有事件到 Agent 的桥 | 新建 kk_cloud.py SSH 轮询 API + hook 云端主通道优先 | poll 0.8–1.4 秒，闭环约 10 秒级 |

## 云端 GUI 与群

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| 以为云端点不了邀请卡 | 此前只用了消息 API | 实测容器内完整 Linux 微信 GUI（Xvfb :99 1280×800，click/scroll/input/screenshot/a11y） | 云端翻会话、滚动截图验过，未碰手机 |
| native 4.6.0 接不了邀请卡入群 | 底座无此功能 | 真机点邀请卡或机主直接拉入 | 入群后验会话列表并打招呼 |
| KK 在 185 人群被踢 | 话太多，群友投诉 | 机主决定不重进；群触发收紧（没点名不插话、25 秒冷却） | 快道分类用例全过，auth logged_in |

## native 升级与功能

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| 拍一拍 v2.4.1 返回 400 | 该版本不支持 pat | 升 4.6.0 | pat accepted |
| `favorites list` 报 `profile_unavailable` | 未查明 | 待复验，不记作已通 | — |
| 群回复没带引用（假引用） | 引用查找只拉最近 30 条，查不到静默降级普通消息 | 窗口扩 200 条 + `--quote-msg` 直传 + 查不到报 `quote_not_found` 拒发；群发不带 --quote 直接拒 | 群回复引用硬闸生效 |
| 视频号卡片 link 为空，取不到 sph 链接 | 卡片数据只有作者/描述/时长 | `wx messages download` 直接下 mp4 原片，SSH 拉回 | 两条原片下载成功 |
| 图片/语音发送落盘失败风险 | 容器 rootfs 只读 | 文件经 docker exec stdin 落 /tmp tmpfs | 发送通 |
| machine-id 所有同镜像共用 | 镜像默认值 | 容器绑定独有 machine-id | 出口切台湾后稳定 |
| 升配 t3.micro→small 卡住 | AWS CLI 会话过期 | 需机主重新登录 AWS；原生版内存约 137MB 不升也能跑 | 未落地，不记作已升 |

## KK 运营与节奏

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| 快道连发哈哈/收到/在呢/行，撤回时已过 2 分钟 | 废话应声连发 | 一条最多回一次有内容的，没内容只回一句或不回 | 规矩写入风格卡 |
| 秒回不像真人 | 速度优先过度 | 快道加 15–40 秒真人延迟，提前登记去重 | py_compile 通过，重启 auth logged_in |
| 人格分裂：秒回后 worker 几分钟再补答 | 双通道抢答 | 单通道：快道只当传感器，worker 一张嘴一条只回最终版 | 自测假消息只记 yield，状态未动 |
| 群语境撞车（发图被回错话、问几点答两遍） | 发送前不查上下文、认领标记写太晚、投诉类走快道、提示词无北京时间 | already_replied 四路拦截、提前认领/ack、worker 说过话快道让路、投诉走 worker、注入北京时间 | 真实撞车回放拦截命中 |
| KK 私聊语音不像真人 | 音色/语境没学到位 | 认错 + VoxCPM2 重录口语化语音 | server_accepted |
| Fish key 存不进连接器、调用 401 | 录入链接 iOS 打不开，云端浏览器开录入页被策略拒绝 | 官网确认登录与 Active key，机主存 key 进连接器 | 现合成 200，语音条发 KK 窗口 |

## 守护与掉线

| 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|
| 守护误报 KK 掉线 | Muse 侧出口代理断，KK 全程没掉 | 出口故障与真掉线分开判，出口断不误报点登录；发送排队，恢复 30 秒内重发补回 | 规矩落地 |
| 环境替换清守护 unit/进程 | 环境替换机制 | 兜底 cron 每 30 分钟 install.sh 拉起验 active | 一天多次恢复记录，静默自愈 |
| 守护子进程调 Tailscale status 弹审批卡刷屏 | status CLI 触发确认卡 | peers 检查改纯 TCP 探活，不再周期调 status | 不再刷卡 |
| 整条 tailnet 路径断误报「手机离线」 | 探活分型粗 | 连常在线节点都探不到直接判出口故障，跳过端口扫描 | 一轮探活约 120 秒降到约 8 秒 |
| KK 分钟级 logged_out 反复 | 安全强制重登 / 内存崩溃 / 票据续期（旧容器缺修复） | 升 native 4.6.0 + 台湾出口 + 独有指纹 + swap | 多次短掉线自愈，无需扫码 |

## 未记录 / 待复验

- favorites list profile_unavailable 根因：未记录。
- chats pin/mute、contacts、groups、calls 逐项实测细节：已接入，逐项记录未全量留档。
- 机主对 Fish 音色的评价：未给。
- AWS 升配：未落地。
- wx-bot `muse` binding expired 重扫：记录时未解决。
