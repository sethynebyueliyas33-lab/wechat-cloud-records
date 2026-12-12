# 选型与 wx-bot / iLink 桥

## 需求

机主需求（2026-12-04 首提，12-11 加码）：在微信里发消息直接转到云端 Agent，回复回到微信窗口；随后加码普通好友私聊小号也要通；最终目标大号给小号发消息 = 云端直接收到并回复，不依赖真机/尾麟常在线。

## 第一轮选型（2026-12-04）：官方 iLink 桥三候选

X 广搜 5 个中英文关键词（热门排序；Live 排序页不稳定，可能漏低热度新帖），找到 4 类方案：

| 候选 | 星标（调研时） | 路线 | 结论 |
|---|---|---|---|
| gfydfhcf/wechat-ilink-muse-bridge | 512 星、85 fork、MIT | 腾讯 iLink / ClawBot | 未装 |
| lawrencewzen/wx-bot | 250 星、41 fork、MIT | 同上，通用 Agent 桥带 adapters/muse，TypeScript + Bun | **选中** |
| Liu-zhongxian/wechat-bridge | 68 星、16 fork、MIT，Python | 同上 | 未装 |
| OpenClaw + tencent/openclaw-weixin | 协议文档 | 插件里连 OpenClaw + 提示词 | 非 Muse 专用桥，未采用 |

封号口径：三候选本质同走腾讯官方 iLink / ClawBot 协议，风险口径相同。帖子说法互相矛盾——多帖称官方通道「不封号」，也有人称刚接上就被封；另有消息返回慢（轮询延迟）的反馈。机主拍板「装不封号的行」，据此选设计约束最严的 wx-bot：

- 只认扫码登录的本人微信，不支持好友；
- 助手不能主动发起会话（须用户先发消息）；
- 只出站连接，不对外开端口；本地 API 只监听 loopback；
- SQLite 先落盘再推进游标，webhook/pull 双模式，白名单只认本人。

**不保证不封号**，这是选型时就写明的口径。

### 安装前静态核查（只读文本 + grep）

wx-bot 源码里出现的外部域名只有三个：`ilinkai.weixin.qq.com`、微信 CDN `novac2c.cdn.weixin.qq.com`、`github.com`。未发现读 SSH / 系统密码文件一类的代码（`health.ts` 命中只是普通词）。此为静态 grep 结论，不等于完整安全审计。

### 安装步骤与错误日志

1. 本机 Bun 1.4.4 从克隆源码本地构建，装到 `~/.local/bin/wx-bot`，版本 v0.5.1，`wx-bot version` 实测输出 v0.5.1；`wx-bot-keepalive` 一并装好。
2. 配置改 Muse 专用 pull 模式（覆盖安装脚本写的 webhook 示例配置）：`~/.config/wx-bot/config.json`（0600），binding 名 `muse`、`delivery: pull`、本地 API `127.0.0.1:18790`。pull 模式不需要 webhook URL / key。安装脚本把 shell 代理变量抄进 `~/.config/wx-bot/env`（值不记录）。

错误与修复：

| 现象 | 根因 | 修复 |
|---|---|---|
| `--service` 只装上 user unit，连不上 systemd user bus（Failed to connect to bus），linger 没开成 | 当时环境无 user bus | 改装系统级 unit `/etc/systemd/system/wx-bot.service`（仓库 adapters/muse 模板替换 HOME/USER），daemon-reload + enable --now，active (running) |
| 第一张登录二维码过期没赶上，登录进程 10 分钟超时结束 | 二维码约 2 分钟有效 | 重发新码；登录命令 `wx-bot login muse --qr-png <path> --timeout 10m`，码过期进程自动换新码 |
| `pkill -f "wx-bot login"` 把执行命令自身的 shell 杀掉（SIGTERM） | 匹配串命中自身命令行 | 改方括号模式 `pkill -f "wx-bot log[i]n"`，并把重启登录写成脚本文件再执行 |

### 登录与收发闭环验证

1. 机主扫码确认，日志 `login ok`；`wx-bot status` 显示 `logged_in: true`、`expired: false`、`delivery: pull`。
2. 等 15 秒后 `wx-bot health --binding muse --grace 0` 退出码 0。
3. 消息 hook：脚本只计数 + liveness 检查，不领取不确认；hook 轮询 5 秒，dry_run silent 后 enable。唤醒处理口径：pull 领取 → alert 事件翻中文发主聊天不回微信 → 普通事件当作机主直接说的话处理 → 纯文本 send 回复 → 每条 ack、按 event_id 去重。
4. 闭环实测：机主发「在？」「牛逼牛逼」，收件箱先查为 0、约 20 秒后到 2 条，均带 context_token；send 回复返回 sent，两条 ack 后 count 回 0。hook 自动唤醒处理测试消息并回微信、已 ack——wake 路径实测能触发，不只是 silent。

### 媒体透传丢文件（实测教训）

首个微信任务：文字要求到达，同批视频/音频事件 text/voice_text/media 全为空，媒体目录为空，inbox 原始 payload 确实没有 media 字段，桥状态正常。**文字必达、文件会丢**，不是处理失败。打法改：微信里只发文字形式的视频链接，助手从链接源头下载原视频，不走微信传文件。两条视频号短链以文字形态到达即为实证（链接本身直开打不开，靠后续 wx-downloader 元宝会话解析，不在本篇展开）。

## 根因实锤（2026-12-11）：iLink 绑的不是账号本人

机主加码「普通好友私聊小号也要通」后实测推翻最初形态：小号扫码后 binding 显示已登录、未过期，但大号普通私聊 KK 的消息始终不进 inbox。

根因两层：

1. **平台设计**：iLink（微信 ClawBot 插件）扫码绑定的是一个独立 bot 身份，绑定后作为「微信ClawBot」联系人出现在扫码账号的会话列表里。后果：
   - 普通好友私聊小号（大号→小号）**不进桥**，inbox 永远空；
   - 只有发给「微信ClawBot」窗口的消息进桥；
   - 回复必须携带入站消息的 context_token；对方没先发过消息时 `send` 直接 HTTP 409：`user must message the bot first`；
   - bot 只能被动回复、不能主动推送；只支持一对一，不进群。
   证据：桥的 409 原文；社区教程同口径（绑定后是普通联系人、先发一条解锁 context_token、只能回复不能主动找人）。
2. **真 bug**：新增 binding 后旧的 `wx-bot run` 进程不带新 binding，poll 永远不跑、inbox 永远空。**新增 binding 必须重启 `wx-bot run`。**

allowlist 里的 wxid = 扫码账号本人（两个 binding 同值是因为大号桥与小号桥扫的都是机主自己的账号体系）。

## 双通道形态（真机兜底，云端上线前正路）

监听 hook 5 秒一轮，双路检测，有新消息唤醒 Agent 侧聊处理，只认机主本人，陌生人不执行不回复。

### 通道一：ClawBot 窗口（官方接口）

1. 桥上建 binding（`xiaohao`），机主用**微信2（小号）**扫码确认。扫码账号决定 BOT 落在哪个账号，必须用小号扫。
2. 机主在小号的「微信ClawBot」窗口发消息 = 下指令。
3. Agent `inbox pull` 领取 → 执行 → `send --binding xiaohao` 纯文本回窗口 → `inbox ack`。
4. 实测（2026-12-11）：窗口发测试消息，10 秒内进 inbox，回复在窗口可见，端到端通。

### 通道二：普通好友私聊小号（真机闭环）

1. 常驻眼睛 APK 通知事件捕获（`TYPE_NOTIFICATION_STATE_CHANGED`，v1.1 起用正规 NotificationListenerService）：微信新消息通知标题/正文进队列，`{"cmd":"notifs"}` 排空。启用：`enabled_notification_listeners` 写入 + `cmd notification allow_listener`。
2. hook 5 秒轮询排空并过滤微信包名，payload 带发送者与正文唤醒 Agent；正文被折叠截断时进会话小图截图读全文。回消息与跑其他任务并行分区，不截图轮询。
3. 回复走真机触点：打开微信2（默认直进分身）→ 进会话 → 打字 → 发送 → 截图验气泡。坐标铁律：眼睛小图 415×924，点按全尺寸 1260×2800，换算 ×3.03，小图坐标绝不直接点（曾误进公众号/服务号）。
4. 实测：listener 连接后 active notifications 全量入队；大号未读 8 条逐条在 KK 窗口回复并截图验绿气泡。

云端 agent-wechat 上线后，hook 改为云端主通道优先、ClawBot 与真机通知兜底（见 [agent-wechat-sydney.md](agent-wechat-sydney.md)）。

## 三轮云端全权接入调研（2026-12-11）

目标：大号给小号发消息 = 云端 Agent 直接收到并回复，不依赖真机常在线。价格为调研时公开标价，未下单。

### 第一轮：主流项目

| 项目 | 收好友私聊 | 登录 | 封号风险 | 价格 | 维护 | 本 VM 可跑 |
|---|---|---|---|---|---|---|
| Gewechat（iPad 协议） | 能 | 扫码 | 中（异地 IP 易封，要求同省服务器） | 框架免费，第三方 token ¥50–100/月 | 官方仓已声明「因相关法律原因不再维护及可用」 | 否：需 Docker 特权容器（本机无容器运行时）、推荐 4 核 8G、出口非同省 |
| Wechaty + PadLocal | 能 | 扫码 + 付费 token | 中 | 约 ¥200/月、¥1200/年（另有 ¥299/年说法） | puppet 2022-06 后无发布，本体停滞 | Node 可跑，但付费且上游停维护 |
| WeChatFerry / ComWeChat / vxbot 类 | 能 | Windows 微信客户端扫码 | 中（DLL 注入） | 免费 | WeChatFerry 已归档，锁微信 3.9.x | 否：必须常开 Windows + 指定版本 |
| wxauto | 能（轮询） | Windows 客户端 | 较低（UIA） | 免费 | 2025-10 停维护，微信 4.0.5 改 Qt Quick 后读不到控件树 | 否：Windows 专属且已失效 |
| itchat / itchat-uos / Web 协议 | 能（老号） | 网页扫码 | 高 | 免费 | 已弃；2017 年后注册账号登不了网页版，UOS 绕法 2022 年初失效 | 能跑但登不上 |
| 企业微信 / 微信客服 / 公众号 | 不能以小号身份收私聊 | 企业主体开通 | 无（官方） | 免费起，服务号认证 ¥300/年 | 官方维护 | 能跑，但身份变成企业/公众号；企微机器人只对内部成员，外部个人微信无双向回调 |

结论：个人微信无官方 API；免费、云端、收好友私聊、还维护着的项目，2026-12 调研时不存在（当时尚未找到 agent-wechat）。

### 第二轮：fork / 商业协议 / 云手机 / 模拟器 / 注入

机主补充云手机、模拟器都可，逐个核查：

| 方案 | 收发好友私聊 | 价格 | 封号风险 | 本 VM 可跑 |
|---|---|---|---|---|
| WTAPI（托管 iPad/Mac 协议 SaaS） | 能，HTTPS+Webhook | 单号 ¥80/月，7 天全功能试用 | 中：建议号龄≥3 个月、实名、忌分身多开 | 能：纯 HTTPS |
| GeWeAPI（Gewechat 商业版） | 能，HTTP+回调 | 控制台公示，无公开单价 | 中 | 能：纯 HTTP |
| wechat2ipad 协议 | 能，WS 同步 | 租 ¥200/月/号；私有化 ¥5k；源码 ¥10k | 中 | 租用 SaaS 能调 |
| 云手机（红手指/雷电云/VMOS） | 能：真安卓装微信+眼睛 APK | 红手指 VIP ¥38/月；雷电云 ¥39/月；VMOS 按量 | 中高：云机 IP 段+指纹集中 | 不占 VM，需 ADB/API 接入 |
| 本 VM 跑模拟器（waydroid/redroid/雷电/MuMu） | 理论能 | 免费/付费 | 高 | 否：实测 x86_64、无 /dev/kvm、无容器运行时、可用内存约 1.8G |
| LSPosed 微信模块 | 能：进程内自动回复 | 免费版可用 | 中高：Root+Hook 特征，锁微信 8.0.80 | 需真机 Root，现机未 Root |
| Frida/Magisk 注入 | 能 | 免费 | 高 | 需 Root |
| AutoJs/无障碍自动化 | 能 | 付费/破解版流传 | 较低 | 已有自研眼睛 APK，等价 |
| wxlink 类新项目 | 不能收好友私聊：全是 iLink Bot SDK 换皮 | 免费 | 低 | 与 ClawBot 通道同物 |

机主定调：**要免费的，不行就从底层架构自己建**；付费托管/云手机路线不再作为当前方案。不想让安卓机常开机、不想只凭视觉操控回复。

### 第三轮：免费路深挖 + 自建评估

- **agent-wechat（thisnick/agent-wechat）**：开源 MIT 原生微信协议客户端，Rust daemon（`wx serve`）直连微信，不需要官方客户端运行；收好友私聊、事件推送、REST+WS API。不是 iPad 协议租用，是完整逆向的独立客户端。部署 `npm install -g @agent-wechat/cli`，`wx daemon start` 无需 Docker。本 VM 实测 daemon 启动 RSS 约 28MB、doctor 全 OK、账号槽建好；`wx auth login`（含 `--force-qr`、交互式终端）约 1.6 秒返回 `login_failed`、无二维码。本机出口是数据中心代理 IP、DNS 返回 fake-IP，长连接域名 TCP 可达但 HTTPS 不通——登录请求大概率死在出口环境。软件免费活跃（498 星、4 天前更新），卡点只在宿主出口 IP；换干净出口常开机器 1 核 1G 够。封号风险中，异地机房 IP 叠加更高；登录扫码必须机主用微信2完成，绝不能大号扫。
- **Gewechat fork**：官方仓只剩 Java 客户端存档，服务端与 Docker 镜像已撤，无可直跑 fork 二进制。开源免费 iPad 协议服务端不存在。
- **MuMu 模拟器**：跑微信确实可以（ARM 转译），但宿主须 Windows/macOS + 虚拟化 + 数 GB 内存。本 VM 无 KVM、可用内存约 1.8G；悉尼 t3.micro 1 核 1G Linux 无嵌套虚拟化。免费服务器清单无可用 Windows/大内存机。微信官方帮助页明示模拟器操作是封号因素之一。
- **安卓机本机 Muse app 中转**：把消息喂进本机 app 仍要 UI 自动化，链路比现行「通知事件 → hook → VM」更长，不砍层反加层，不采用。
- **自建协议客户端**：从零逆向登录/心跳/长连接同步/加解密/设备指纹，单人以周/月计，微信更新即可能失效。agent-wechat 已是现成的自建成果，不重复造轮子；自建落点是宿主、出口与事件接入层。

### 设计原则：砍掉中间层

纯视觉转指令要过四五条链路：机主发消息 → 出口 VPN → 视觉转代码 → 转发其他聊天 → 反馈 → 再回机主，每层都丢信息（链接截断、原文改写、上下文丢失）。目标架构就是砍掉中间层：消息以代码/数据形态直达 Agent（协议/通知事件/回调），指令原文 + 链接无损传递。

## 备选路线评估（未采用）

- VM 装 Linux 微信/网页微信登小号：异地新设备 + 数据中心 IP 登录，风控/封号风险高；网页版多数账号已不可用。
- 云手机/模拟器登小号：模拟器特征 + 异地登录同样高风险，外部云手机还要花钱。
- wechat-selkies（nickrunning/wechat-selkies，Docker 里跑官方 Linux 微信 + Selkies WebRTC 浏览器访问）：2026-12-11 只读核实部署方式（3000 HTTP/3001 HTTPS，.env 设 PASSWORD）；本机无 Docker 未真起容器，改下同款官方 WeChatLinux deb（222MB，SHA256 与 upstream.env 一致，4.1.13.29）空 HOME + Xvfb 跑到扫码登录墙实拍，未登任何账号；Selkies 串流层未验。仅作装跑发素材，未进入接入链路。

## 安全边界

- 只认机主本人；陌生人消息不执行、不回复。
- 不接好友、不主动给任何人发消息（ClawBot 通道）；回复只回原窗口。
- 登录态过期不自动重登，报机主用小号重新扫码。
- 凭据只在桥的本地状态目录，不进仓库、不进聊天。
- 环境替换会清 /etc 丢 systemd unit，hook 自动重装（登录态没丢；若无普通用户改 User=root）。
