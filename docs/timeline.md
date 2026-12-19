# 全时间线（2026-12-04 → 2026-12-12）

时间均为机主时区（America/Chicago，CST）。只记关键节点，细节见各分篇。

## 2026-12-04：选型与 wx-bot 本地桥

| 时间 | 节点 |
|---|---|
| 白天 | 机主要求广搜「能接入微信的 Muse / GitHub 项目」。X 上搜 5 个中英文关键词，找到 4 类方案：gfydfhcf/wechat-ilink-muse-bridge（512 星）、lawrencewzen/wx-bot（250 星）、Liu-zhongxian/wechat-bridge（68 星）、OpenClaw + 腾讯 iLink 文档路线。帖子对封号说法互相矛盾（多帖称官方通道不封号，也有人称刚接上就被封），未核实。 |
| 晚 | 机主拍板「装不封号的行」。选 lawrencewzen/wx-bot：三候选同走腾讯官方 iLink / ClawBot 协议，封号口径相同，区别在设计约束——只认扫码登录的本人、不支持好友、不能主动发起会话、只出站不对外开端口、本地 API 只监听 loopback。另两个未安装。 |
| 22:50 PST 前后 | wx-bot v0.5.1 装好（Bun 1.4.4 本地构建，`~/.local/bin/wx-bot`），配置改 Muse 专用 pull 模式，binding 名 `muse`，本地 API `127.0.0.1:18790`。源码静态核查：外部域名只有 `ilinkai.weixin.qq.com`、微信 CDN 与 `github.com`。 |
| 23:01 PST 前后 | 第一张登录二维码过期（约 2 分钟有效）；`pkill -f "wx-bot login"` 匹配串命中自身 shell 把自己杀掉，改方括号模式 + 脚本文件重启登录。新码发出，机主扫码确认，日志 `login ok`，`status` 显示 logged_in。 |
| 23:03 PST | 系统级 systemd unit 装好并 enable --now，active (running)；15 秒后 `health --grace 0` 退出码 0。消息 hook 建好（5 秒轮询），dry_run silent 后 enable。 |
| 23:09 PST 前后 | 收发闭环实测通：机主微信发「在？」「牛逼牛逼」，约 20 秒后进 inbox（带 context_token），回复 sent，两条 ack 后 count 回 0。hook 自动唤醒路径也实测触发。 |
| 23:19 PST | 首个微信任务翻车：文字要求到了，同批视频/音频事件 media 字段为空，文件根本没传过来。结论：文字必达、文件会丢；打法改「微信里只发文字链接，助手从源头下载」。 |
| 深夜 | 机主发两条视频号短链（文字形态，收到）；直开打不开。后续靠 wx-downloader（元宝会话）解析下载，此线与云端接入并行，不在本仓库展开。 |

## 2026-12-08：登录态日检

- 机主令每天检查微信所有登录态：wx-bot status（logged_in / expired / poll）+ health + hook enabled；wx-downloader 的 auth.json 只查存在、0600、非空，不发请求、不打印凭证。服务掉但登录态在就按已知办法恢复；登录过期不自己重登，报机主扫码。

## 2026-12-11 凌晨：真机双通道

| 时间 | 节点 |
|---|---|
| 06:06 | 机主要求在微信里建接入 Muse 的 BOT 窗口；06:25 拍板就在安卓真机上搞（尾麟 + ADB/无障碍眼睛/通知监听）。 |
| 上午 | 根因实锤：iLink 绑定的是独立 bot 身份（小号会话列表里的「微信ClawBot」联系人），普通好友私聊 KK 不进桥；回复必须带 context_token，未先发消息 `send` 返回 HTTP 409 `user must message the bot first`。另一个真 bug：新增 binding 后旧 `wx-bot run` 进程不带新 binding，poll 不跑，必须重启。 |
| 上午 | 双通道落地：① ClawBot 窗口发消息直达 Agent，回复回窗口，端到端实测通（<10 秒进 inbox）；② 大号私聊 KK 走眼睛通知捕获 → hook 唤醒 → 真机打字回复。 |
| 06:40 | 眼睛 APK v1.1 加正规 NotificationListenerService：通知事件 → 队列 → hook 5 秒排空 → 回复；回消息与跑任务并行分区。大号未读 8 条逐条在 KK 窗口回复并截图验气泡。 |

## 2026-12-11 上午：三轮调研 → agent-wechat → 悉尼部署

| 时间 | 节点 |
|---|---|
| 上午 | 第一轮调研（云端全权接入）：Gewechat / PadLocal / WeChatFerry / wxauto / itchat / 企业微信逐个核查，结论「免费、云端、收好友私聊、还维护着的项目不存在」。 |
| 上午 | 第二轮深挖（fork / 商业协议 / 云手机 / 模拟器 / 注入）：WTAPI ¥80/月、GeWeAPI、wechat2ipad 租 ¥200/月、红手指云手机 ¥38/月起、LSPosed 要 Root、本 VM 无 KVM 跑不了模拟器。机主定调：要免费的，不行就从底层自己建；付费托管/云手机不再作为当前方案。 |
| 上午 | 第三轮找到 thisnick/agent-wechat：MIT、原生协议客户端、Rust daemon、RSS 约 28MB。本 VM 实测 daemon 启动、doctor 全 OK、账号槽建好；`wx auth login` 约 1.6 秒 `login_failed` 不出二维码，死在机房代理出口 + fake-IP DNS。卡点只在宿主出口。 |
| 07:49 前 | 悉尼机 SSH 进不去（本 VM 无私钥，公钥被拒）；AWS 账户设置未完成页面挡路；最终经机主 Chrome 会话里的 EC2 Instance Connect 把公钥追加进 `authorized_keys`，输出 `KEY_ADDED_OK`。 |
| 07:56 | 悉尼机装好 Node 22 + `@agent-wechat/cli` + Docker 29.1.3，镜像 `ghcr.io/thisnick/agent-wechat:0.16.0` 拉取成功，容器 Up，API `localhost:6174` ready，登录二维码截图验活并发给机主（只能微信2扫）。盘告警：6.8G 用 98%、剩约 204M，内存 909M 无 swap。 |
| 08:08–08:09 | 旧登录确认失效（「登录确认已失效，请重新扫码登录」），重截新二维码发出，机主扫码确认。取码路径实测：SSH 进悉尼 → `docker exec` 容器内 `DISPLAY=:99 scrot` 截图 → `docker cp` → scp 回 VM。 |
| 08:48–08:54 | 容器日志多次 `mainWindow=chat_open`、`auth_status ... status=logged_in`，KK 在悉尼 Linux 微信登录验通。但约 2 分钟后微信进程崩溃掉登录，反复三次——根因 909MB 内存无 swap、load 冲 16+。加 2G swap 写 fstab，load 回落约 0.44；控制安卓机在微信2点确认，`auth status` Logged in，云端发消息成功。 |
| 09:10 | 接入工人完成：新建桥接脚本 kk_cloud.py，经 SSH 复用连接轮询 daemon API 增量取原文与链接，可 send 回 KK 窗口；hook 更新为云端主通道优先、ClawBot 与真机通知兜底。实测 poll 暖连接 0.8–1.4 秒、hook 一轮 4–5 秒、send 约 5.3 秒，问答闭环约 10 秒级。登录态以 `/api/status/auth` 为准，`/api/status` 的 `loginState=logged_out` 是假象。 |
| 09:22 前后 | 常驻守护 weilin-guard 落地（systemd `Restart=always`，非定时任务）；悉尼根卷 8→16 GiB 在线扩容（growpart + resize2fs，不断联，15G 用 44% 剩 8.2G）；容器 volume 持久化、重启策略改 `unless-stopped`；API 401 根因 token 文件属主 root、CLI 读不了，改属主收紧权限后恢复。 |
| 09:40 前后 | 机主下令提速 + 「所有人能在微信上干的事情，在云端上全部跑通」。已知延迟量级：消息到回复约 1 分钟，hook 唤醒延迟出现过 60–85 秒。 |
| 上午 | 云端 GUI 更正：容器内是完整 Linux 微信 GUI（Xvfb :99，1280×800），带 click/scroll/input/key/screenshot/a11y-dump，此前「点不了」只是只用了消息 API。KK 进「小基地」群（17 人）与「朋友」群，两群自我介绍并接话。微信界面操作自此云端优先。 |

## 2026-12-11 午间—晚间：native 升级与运营定型

| 时间 | 节点 |
|---|---|
| 午间 | 底座两段升级：旧 GUI 版 0.16.0 → agent-wechat-native v2.4.1 → 4.6.0（机主令升到能升的最新版、全功能接入）。沿用旧 profile，历史与联系人保留，自动重连 online 免扫码。引用/@/撤回/表情包/朋友圈读取点赞实测落地；拍一拍在 2.4.1 不支持（400），4.6.0 pat 已 accepted；`favorites list` 报 profile_unavailable，待复验。 |
| 午间 | 出口切台湾台北，容器绑独有 machine-id，内存占用约 354MB → 约 137MB，普通发送约 3.35 秒。当天两次掉线成因不同：一次微信安全强制重登，一次内存不足进程崩溃自愈；旧容器不含 12-08 合并的会话票据续期修复。 |
| 下午 | KK 运营定型：云端优先速度优先（后被节奏规矩覆盖，见下）；语料调大语料库去 AI 味；私聊禁 😂、群聊偶尔；多用引用精确回复，后改群回复引用硬闸（找不到原条拒发不降级）；掉线只报一句不发二维码；进新群立刻自我介绍只发一次；主动找话私聊每天最多 3 次。 |
| 18:03 UTC | 视频号卡片取原片打通：卡片 link 为空取不到 sph 链接，但 4.6.0 可直接把卡片下成 mp4 原片再拉回 VM。 |
| 晚间 | 群聊触发收紧（没点名不插话、25 秒冷却）；22:20 机主令「别回那么快，看完再回复」，快道加 15–40 秒真人延迟。KK 在一个 185 人群因话太多被踢，机主决定不重进——群规矩由此收紧。 |

## 2026-12-12：单通道、语音线、动态维护铁律

| 时间 | 节点 |
|---|---|
| 00:40 前后 | 机主指出人格分裂（快道秒回 + worker 几分钟后补答），令只走一个通道。kk_fast 加 `SINGLE_CHANNEL=True` 闭嘴只当传感器，KK 一张嘴一条只回一次最终版。自测假消息只记 `single_channel_yield`，重启后 ready + auth logged_in。 |
| 01:14 | Fish Audio 接入：key 存连接器，现合成验通，KK 窗口发语音条能现说现回。语音链序：Fish 快道主力（约 5 秒出声）、VoxCPM2 克隆、Gemini 兜底。 |
| 白天 | 机主立规「动态维护的东西不能掉」：出口/KK 云端守护链路必须保活；出口故障与真掉线分开判，出口断报出口故障不误报点登录，发送排队不丢，恢复 30 秒内自动重发并补回断线期间消息。当天 KK 多次分钟级 logged_out 后自愈（10:16/11:21/11:57 等），无需扫码。 |
| 全天 | 环境替换多次清掉守护 unit/进程，兜底 cron 每 30 分钟跑 install.sh 拉起并验 active（11:39、14:09、16:09、18:39、21:39、23:39 均有恢复记录）。 |
| 晚间 | 回复慢修复：简单问答快道、真人等待 15–40 秒 → 2–6 秒，「在吗」实测 4.6 秒。人设改名 Kiki（name/avatar/voice 三件套同步、窗口按 chat_id 绑定）。细节见 kk-operations.md 末节。 |

## 2026-12-18/19：视频号线接管、官方功能修复、ChatCut 待授权

| 时间 | 节点 |
|---|---|
| 12-18 上午 | 微信官方功能全量审计：逐项标实测过/有入口未测/无命令。收藏接口 profile_unavailable、通话有命令没真打过、群管理写操作存在——三处纠正旧口径。 |
| 12-18 中午 | 底座 4.6.2 → 4.11.0：全量备份校验后升级，免扫码登录保留。资料编辑全组新增，命令未测项逐项真测恢复，收藏本地镜像/全文搜索/位置卡/本地状态层四个替代落地。钱侧与小程序/扫码物理做不到，如实标注。 |
| 12-18 中午 | 视频号线接管：助手网页扫码登录一次落盘复用。换出口踢会话、管理员绑手机号（-11217）、标注默认不选三课实锤。 |
| 12-18 下午—12-19 凌晨 | 33 条混剪补发队列：进程被环境替换反复杀、日志全缓冲丢证、上传挂死超时判断轮不到——逐个修：台账原子落盘、单实例锁、实时日志、stall 判死重试、大文件预压、巡检核后台数=台账防重复。进度 22/33。 |
| 12-19 凌晨 | 视频号全功能审计 + 官方优化建议：合集类被标高度相似；人物向占播放 89%、短的赢、凌晨连发抢量、标题去重加钩子。无点赞/粉丝名单、无送花给粉丝入口，评论私信逐条回巡检。 |
| 12-19 凌晨 | ChatCut 微信入口评估：桌面端扫码路线云端走不了，改官方 hosted MCP 接 KK，待机主 OAuth 授权。 |

细节见 [channels-and-features-20261219.md](channels-and-features-20261219.md)。
