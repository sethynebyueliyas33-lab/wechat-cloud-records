# agent-wechat-native 升级（0.16.0 → 2.4.1 → 4.6.0）

## 为什么升

旧底座 agent-wechat 0.16.0 是 GUI 版（容器内 Linux 微信 4.1.13.23），内存占用约 354MB，且不含 12-08 合并的会话票据续期修复——当天两次掉线，一次安全强制重登、一次内存不足崩溃。机主令：「升级到你能升级到的最新版本」「把微信最新版本给他放库里边，所有的最新功能全部接入」。

版本编号澄清：8.0.79 是手机版编号，云端 Linux 微信无此版本；云端能升的是 agent-wechat-native 镜像版本。

## 两段升级步骤

### 第一段：0.16.0 → native v2.4.1

1. 拉 native 镜像（latest 当时约 911MB）到悉尼机，旧容器未停、KK 正常，先在 KK 窗口报机主切换影响（停旧容器迁 profile + 桥改 /v1 + 可能扫码），等确认再动手。
2. 切换完成（2026-12-11 17:35 UTC）：v2.4.1 容器 `agent-wechat-native`，沿用旧 profile，历史与联系人保留。
3. 台湾出口同步启用（见下节），独有 machine-id 绑定。
4. 桥接脚本 kk_cloud / kk_fast 改 /v1 API；kk_fast 远程 agent 改 /v1 轮询与发送，删除 GUI/a11y 路径。
5. 旧容器 `agent-wechat` 停掉保留回滚；备份在悉尼机 `~/kk-backup-20261211/`。

### 第二段：v2.4.1 → 4.6.0

1. latest 镜像（4.6.0）同参数重建容器，升级后自动重连 online、**免扫码**，`kk_cloud.py status` 为 logged_in。
2. kk_cloud 新增 file/video/share/music/wx 直通（stickers/moments/favorites/chats/contacts/groups/calls 全面）；图片/语音因容器 rootfs 只读改走 `docker exec` stdin 落 /tmp tmpfs。
3. 备份悉尼机 `~/kk-backup-20261211-pre460`；旧容器改名 `agent-wechat-native-241-rollback` 保留回滚。

## 出口与指纹（与升级同批落地）

| 项 | 旧 | 新 |
|---|---|---|
| 出口 | 悉尼机房 IP | 台湾台北出口（占位 `<taiwan-exit-ip>`） |
| machine-id | 镜像默认值，所有同镜像共用（设备农场嫌疑成立） | 容器绑定独有 machine-id |
| 内存占用 | 约 354MB（GUI 版） | 约 137MB（原生版） |
| 普通发送 | — | 约 3.35 秒 |

实现要点：转发在宿主机 `~/kk-tw-exit/`，enable/disable 脚本一条命令启用、一条命令回滚；DNS 为封容器直出而非全代理，微信长连与消息 TCP 全走台湾出口。

## 功能实测矩阵（4.6.0）

| 功能 | 状态 | 备注 |
|---|---|---|
| 私聊/群聊收发文字 | 通 | 普通发送约 3.35 秒 |
| 引用回复 quote | 通 | 假引用 bug 已修（见下） |
| 群 @ 真提及 mentions | 通 | 长按头像=@某人等价能力 |
| 撤回 recall | 通 | 自己发的约 2 分钟内，文件 3 分钟 |
| 拍一拍 pat | 通（4.6.0 accepted） | v2.4.1 不支持（400），旧结论已被取代 |
| 表情包 stickers list/发送 | 通 | |
| 朋友圈 moments 读取/点赞 | 通 | |
| 收藏 favorites list | **待复验** | 曾报 `profile_unavailable`，不得记作已通 |
| chats pin/mute、contacts、groups、calls | 已接入 | 逐项实测记录未全量留档，未记录部分不宣称 |
| 图片/文件/视频/语音条发送 | 通 | rootfs 只读，文件经 docker exec stdin 落 /tmp |
| 视频号卡片下原片 | 通 | 见下节 |
| 接邀请卡入群 | 不支持 | 4.6.0 无此功能，靠真机/机主拉入 |
| 公众号文章整篇抓取 | 通（2026-12-12） | daemon 带账号会话抓 mp.weixin 不撞验证，全文 markdown+图片落盘；实测一篇 11498 字+32 图全下。绝不直连抓 mp.weixin（机房 IP 撞微信验证） |

### 假引用 bug（错误/根因/修复）

- 现象：群里回复没带引用，机主当场抓到「你是想给谁说呢？你引用那条信息呀」。
- 根因：`kk_cloud.py` 原引用查找只拉最近 30 条，查不到时静默降级成普通消息。
- 修复：窗口扩至 200 条；新增 `--quote-msg <messageId> <serverId>` 直传；引用查不到直接报 `quote_not_found` 且不发送，绝不静默降级。群回复每条必须引用被回的那条，kk_fast 预览路找不到原条重试后拒发；kk_cloud 发群不带 `--quote` 直接拒（主动公告才 `--no-quote`）。

### 视频号卡片取原片

- 现象：卡片数据只有作者、描述、时长，link 为空或微信升级占位页，取不到 sph 分享链接（4.6.0 也一样）。
- 解法：`kk_cloud.py wx messages download --from <chatId> --output /tmp/x.mp4 <messageId>` 直接把 Channels 卡片下成 mp4 原片，再经 SSH 拉回 VM。实测两条原片（12.4s 576×576 975KB、7.5s 1080×1920 356KB）成功下载。此后视频号卡片一律直接下原片，不再要机主复制 sph 链接。

## 选型复核（升级时同步巡查，不换底座只偷功能）

| 项目 | 结论 |
|---|---|
| thisnick/agent-wechat（现用） | 原生客户端+CLI+API，私聊/群聊、图/视频/文件/语音条、撤回、引用、@真提及、联系人权限、群管理、通话。继续用并升最新版 |
| lawrencewzen/wx-bot（现用 ClawBot 桥） | SQLite 先落盘再推进游标、webhook/pull、白名单只认本人。已在用，不重复装 |
| wangrongding/wechat-bot（11.6k 星，Wechaty 网页协议） | 可借白名单+群里必须@才回+消息 JSONL 审计；不装——网页协议封号风险明示，padlocal 已停维护 |
| mengyunqwq/wechat-bot（本地 Hook 群聊 agent） | 可借真人化四件：概率接话、打字延迟、作息休眠、防重复回复；不装——Hook 客户端、无鉴权接口、封号风险 |
| langbot-app/LangBot | 工作流/知识库强，但微信面是企业微信/公众号，个人号不适配，不装 |
| Gewechat / wxauto / WeChatFerry / ItChat / wxpy | 协议或桌面 UI 自动化，维护与封号风险均高于现底座，不装 |

## 遗留事项

- AWS 升内存 t3.micro→small 未落地（AWS CLI 会话过期，需机主重新登录）；原生版内存约 137MB，不升也能跑，升配延后合并下次维护。
- `favorites list` profile_unavailable 待复验。
- 技能文档 skills/wechat-bot/SKILL.md 未同步 4.6.0 全功能口径，后续改技能时补（记录时状态）。
