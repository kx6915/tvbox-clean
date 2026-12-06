# tvbox-clean

公开源聚合整理，只出两个干净的源，每 2 小时自动更新一次。

| 文件 | 用途 | 地址 |
| --- | --- | --- |
| `output/vod.json` | 点播（TVBox 配置） | `https://raw.githubusercontent.com/kx6915/tvbox-clean/main/output/vod.json` |
| `output/live.m3u` | 直播（M3U） | `https://raw.githubusercontent.com/kx6915/tvbox-clean/main/output/live.m3u` |
| `output/live.txt` | 直播（TXT，同 M3U 内容） | `https://raw.githubusercontent.com/kx6915/tvbox-clean/main/output/live.txt` |

TVBox / 影视仓里填点播接口用 `vod.json`，直播源用 `live.m3u` 或 `live.txt`。

## 干净是什么意思

上游原样照抄是会带广告和跳转的，这里每轮都做过滤，规则写在 `aggregate.py` 里：

**点播 `vod.json`**
- `parses` 全部清空。第三方解析（jiexi）是广告和跳转的主要入口，一个不留。
- 只留两类站：MacCMS 采集（`api.php/provide/vod` 直连）和本地 jar 的 spider 站（`csp_*`）。所有加载远程 JS 的 drpy 站（api 是 http 链接）全部去掉，那是第三方代码执行。
- 去掉 18+、磁力、小说、直播、体育、MV 这类非点播站；站名里的 emoji 和“秒播 / 不卡”这类营销词去掉。
- spider jar 用绝对地址引用，不用相对路径，配置单文件就能用。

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
