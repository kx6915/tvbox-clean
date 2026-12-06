# tvbox-clean

**无广告、无危险跳转。** 公开源聚合整理，只出干净的源，每 2 小时自动更新一次。

所谓“干净”，就是三条硬规则，写在 `aggregate.py` 里，每轮都执行：

1. **无广告**：点播配置里的 `parses`（第三方解析）全部清空，一个不留；直播里频道名 / 分组含广告、购物、推广、棋牌、博彩、成人等词的整条去掉；站名里的“秒播 / 不卡”这类营销词也去掉。
2. **无危险跳转**：所有加载远程 JS 的 drpy 站全部去掉（那是第三方代码执行）；经过代理 / 跳转服务的链接（gh-proxy、ghp.ci、github.moeyy.xyz、agit.ai 等）全部去掉；带 `url=`、`redirect`、`jump` 参数的链接也去掉；只留 `http(s)` 直链。
3. **只留直连源**：点播只留 MacCMS 采集（`api.php/provide/vod` 直连）和本地 jar 的 spider 站（`csp_*`）；直播只留 `.m3u8/.flv/.ts/.mp4` 直播流；台标只留可信域名的 https 链接。

## 两个源（加一个合并配置）

> **地址用 jsDelivr，不用 raw.githubusercontent.com。** 2026-12-06 实测：很多家庭宽带（包括电视）连不上 `raw.githubusercontent.com:443`，FongMi 会报“配置取得失败 Failed to connect to raw.githubusercontent.com”。下面所有地址都是 jsDelivr 镜像，内容和 GitHub 仓库里的一模一样。raw 原地址见每行括号里，仅作备用。

| 文件 | 用途 | 地址 |
| --- | --- | --- |
| `output/vod.json` | 点播（TVBox 配置，点播专用） | `https://cdn.jsdelivr.net/gh/kx6915/tvbox-clean@main/output/vod.json` |
| `output/fongmi.json` | 合并配置：同一份点播站 + 直播 | `https://cdn.jsdelivr.net/gh/kx6915/tvbox-clean@main/output/fongmi.json` |
| `output/live.m3u` | 直播（M3U） | `https://cdn.jsdelivr.net/gh/kx6915/tvbox-clean@main/output/live.m3u` |
| `output/live.txt` | 直播（TXT，同 M3U 内容） | `https://cdn.jsdelivr.net/gh/kx6915/tvbox-clean@main/output/live.txt` |

raw 备用地址（把上面 `cdn.jsdelivr.net/gh/kx6915/tvbox-clean@main/` 换成 `raw.githubusercontent.com/kx6915/tvbox-clean/main/` 即可）。

## 能用在哪些播放器上

点播配置 `vod.json` / `fongmi.json` 是 TVBox / CatVod 通用 JSON 格式，**不是只给 TVBox 用的**，以下客户端都能直接填同一个地址：

| 客户端 | 填什么 |
| --- | --- |
| TVBox | 点播接口填 `vod.json`（或 `fongmi.json`，一个地址同时有直播），直播源填 `live.m3u` |
| FongMi 影视TV（Android TV / 手机 / 平板） | 配置地址填 `fongmi.json`，一个地址同时解决点播和直播；只想看直播也可以单独填 `live.m3u` |
| 影视仓、OK影视、海阔视界等 CatVod 系 | 同上，填 `vod.json` 或 `fongmi.json` |
| TVBox Desktop（Windows 桌面版） | 配置填 `vod.json` 或 `fongmi.json`，直播填 `live.m3u` |
| VLC、PotPlayer、TiviMate、IPTV Smarters 等通用播放器 | 只支持直播，填 `live.m3u`（点播配置它们读不了） |

手机上怎么填（以 FongMi / TVBox 为例）：打开 App → 设置 → 配置地址 → 粘贴上面 `fongmi.json` 的链接 → 确定 → 等它加载完，就能同时看到点播站和直播频道。直播节目单（EPG）已内置在配置里，不用另外填。

## 干净是什么意思（详细规则）

**点播 `vod.json` / `fongmi.json`**
- `parses` 全部清空。第三方解析（jiexi）是广告和跳转的主要入口，一个不留。
- 只留两类站：MacCMS 采集（`api.php/provide/vod` 直连）和本地 jar 的 spider 站（`csp_*`）。所有加载远程 JS 的 drpy 站（api 是 http 链接）全部去掉，那是第三方代码执行。
- 去掉 18+、磁力、小说、直播、体育、MV 这类非点播站；站名里的 emoji 和“秒播 / 不卡”这类营销词去掉。
- spider jar 用绝对地址引用，不用相对路径，配置单文件就能用。
- `fongmi.json` 是在 `vod.json` 基础上加了一条 `lives`，指向本仓库自己的 `live.m3u` 和 EPG，没有引入任何新的上游来源。

**直播 `live.m3u` / `live.txt`**
- 频道名 / 分组含广告、购物、推广、棋牌、博彩、成人等词的，整条去掉。
- 只留 `http(s)` 直链流（`.m3u8/.flv/.ts/.mp4`）。经过代理 / 跳转服务的链接（gh-proxy、ghp.ci、github.moeyy.xyz、agit.ai 等）全部去掉；带 `url=`、`redirect`、`jump` 参数的也去掉。
- 每条流做 HEAD 校验：只有明确返回 404 / 410 的去掉，跳到另一个域名的去掉；403 / 405 / 连接超时 / IPv6 直连地址一律保留——很多流是 IPv6 或运营商内网地址，校验机测不通不等于你家播不了，误杀比漏杀更糟。
- 同名频道去重，优先留 https；台标只留可信域名的 https 链接，其余不写台标。
- EPG 只留一个：`https://live.fanmingming.com/e.xml`。

**不保证什么**：过滤是按名字、域名、跳转和状态码做的静态 + 轻量校验，不能保证上游某条流里插播的广告、以及某天新冒出来的擦边站名都被拦住。发现漏网的请提 Issue，附频道名和链接，我会加进黑名单。

## 上游来源（只用这些公开仓库 / 列表，不自己爬站）

- 点播配置：[qist/tvbox](https://github.com/qist/tvbox) 的 `0821.json`（86 个站，本轮留 36 个，见 `output/report.json`）
- 直播列表：[fanmingming/live](https://github.com/fanmingming/live)（ipv6）、[zwc456baby/iptv_alive](https://github.com/zwc456baby/iptv_alive)、[HerbertHe/iptv-sources](https://github.com/HerbertHe/iptv-sources)（m3u.ibert.me）、[iptv-org/iptv](https://github.com/iptv-org/iptv)（中国区）

没进聚合的，都有实测原因（2026-12-06 核实）：
- [Guovin/iptv-api](https://github.com/Guovin/iptv-api)：旧 `raw/.../output/result.m3u` 已不再更新，README 明确说要自己跑工具生成，没法直接拉。
- [laoma528/awesome-zhuiju-free](https://github.com/laoma528/awesome-zhuiju-free)：是网站索引不是接口，没法直接聚合。
- [ngo5/IPTV](https://github.com/ngo5/IPTV)：最近提交 2026-08-31，已停更 3 个月。
- YanG（tv.iill.top/m3u/Gather）：连接直接被关，拉不到。
- vbskycn（live.zbds.org/tv/iptv*.m3u）：返回的是 HTML 报错页，不是 M3U。
- [YueChan/Live](https://github.com/YueChan/Live)：96 条全是 `rtp://` 组播，互联网直连播不了，得配 udpxy。
- fanmingming ipv4：404，只有 ipv6 存在。

## 本地跑

```bash
python3 aggregate.py --no-check   # 跳过 HEAD 校验，快速测试
python3 aggregate.py              # 完整跑，含 HEAD 校验
```

只用 Python 标准库，不用装任何依赖。输出和报告在 `output/`，`output/report.json` 里有每轮各源拉到多少、过滤掉多少、为什么过滤。

## 声明

所有源均来自公开仓库的公开列表，仅做聚合、去重和过滤，不托管任何视频内容，不保证任何一条源的合法性、准确性、完整性和有效性，仅供测试和学习研究，24 小时内删除。如有侵权请提 Issue 联系删除。
