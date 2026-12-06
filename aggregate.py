#!/usr/bin/env python3
"""
tvbox-clean aggregator — stdlib only, no third-party deps.

Outputs (two public sources, plus one combined config built from them):
  output/vod.json     TVBox 点播配置 (JSON, lives 为空, 点播专用)
  output/fongmi.json  合并配置: 同一份点播站 + lives 指向本仓库的 live.m3u
                      (TVBox / FongMi 影视TV / 影视仓 / OK影视等 CatVod 系
                      客户端通用, 一个地址同时解决点播和直播)
  output/live.m3u     直播播放列表 (M3U, + output/live.txt 同内容 TXT 版)
  output/report.json  本次聚合报告 (counts, dropped reasons, per-source stats)

Safety / cleanliness rules — the whole point of this repo:
  * VOD: drop ALL `parses` (第三方解析 / jiexi, the #1 ad + redirect vector).
    Drop every drpy / external-JS site (api is an http(s) URL loading remote
    JS). Keep only MacCMS 采集 (type 0/1, api.php/provide/vod) and local-jar
    spider sites (api == csp_*). Drop 18+/磁力/小说/直播/体育/MV sites.
    Spider jar is referenced by absolute raw.githubusercontent URL, never a
    relative path, so the config works standalone.
  * LIVE: drop any channel whose name/group/URL matches the ad / gambling /
    shopping / adult blocklists. Drop any URL that is not http(s), that goes
    through a proxy / redirect service (gh-proxy, ghp.ci, github.moeyy.xyz,
    agit.ai, ...), or that redirects (HEAD) to a different host. Drop
    duplicates (same normalised name + same URL), keep the first https one.
  * Logos: keep only https logos from the allowlisted EPG/logo hosts.
  * No upstream website URLs are copied into either output — only direct
    stream / API endpoints. Nothing in the outputs links out to a web page.
  * Upstream failures never poison the outputs: a dead source is logged and
    skipped, the previous good output is kept if a run produces 0 channels.

Run:  python3 aggregate.py [--no-check] [--out output]
  --no-check skips per-URL HEAD validation (fast local test; CI runs with it).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
import urllib.error

ROOT = Path(__file__).resolve().parent
UA = {"User-Agent": "tvbox-clean/1.0 (+https://github.com/kx6915/tvbox-clean)"}
TIMEOUT = 25

# ---------------------------------------------------------------- live inputs
LIVE_SOURCES = [
    # name, url, format(m3u|txt)
    # Deliberately NOT included (verified 2026-12-06, see README):
    #  YanG tv.iill.top/m3u/Gather — connection closed, unreachable
    #  vbskycn live.zbds.org/tv/iptv*.m3u — returns an HTML error page, not M3U
    #  YueChan/Live IPTV.m3u — all 96 entries are rtp:// multicast, unplayable
    #    over the internet without udpxy; TVBox cannot play them directly
    #  fanmingming ipv4 — 404, only ipv6 exists
    ("fanmingming-ipv6", "https://live.fanmingming.com/tv/m3u/ipv6.m3u", "m3u"),
    ("fanmingming-cn-ipv6", "https://live.fanmingming.cn/tv/m3u/ipv6.m3u", "m3u"),
    ("zwc-alive",        "https://raw.githubusercontent.com/zwc456baby/iptv_alive/master/live.m3u", "m3u"),
    ("ibert-fmml-ipv6",  "https://m3u.ibert.me/fmml_ipv6.m3u", "m3u"),
    ("iptv-org-cn",      "https://iptv-org.github.io/iptv/countries/cn.m3u", "m3u"),
]

# NOTE (2026-12-06, verified on the user's TV): raw.githubusercontent.com
# is unreachable from many home networks in China — FongMi reported
# "Failed to connect to raw.githubusercontent.com/...:443" on config load.
# All URLs the client itself has to fetch (config, spider jar, lives) go
# through the jsDelivr CDN mirror instead (same bytes, verified md5).
# The aggregator itself still fetches the upstream config via raw (the VM
# can reach it); only the URLs embedded in the outputs use jsDelivr.
VOD_SOURCE = "https://raw.githubusercontent.com/qist/tvbox/master/0821.json"
VOD_SPIDER = (
    "https://cdn.jsdelivr.net/gh/qist/tvbox@master/jar/fan.txt"
    ";md5;8432d174d72d5b608ae1bcd16d966847"
)
JSD_LIVE_M3U = "https://cdn.jsdelivr.net/gh/kx6915/tvbox-clean@main/output/live.m3u"
EPG_URL = "https://live.fanmingming.com/e.xml"

# ---------------------------------------------------------------- blocklists
BLOCKED_NAME = re.compile(
    r"广告|购物|推广|棋牌|赌场|博彩|彩票|六合|时时彩|成人|情色|色情|"
    r"18\+|福利|美女|荷官|真人|激情|av|AV|porn|casino|bet|lottery|"
    r"澳门|太阳城|威尼斯人|金沙|开元|CQ9|AG真人",
    re.I,
)
BLOCKED_GROUP = re.compile(r"广告|购物|推广|棋牌|赌|成人|付费|购物", re.I)
# Proxy / redirect / short-link services: any stream through these is a
# third-party jump, not a direct source. Drop outright.
BLOCKED_HOST = re.compile(
    r"gh-proxy|ghp\.ci|github\.moeyy|moeyy\.xyz|agit\.ai|ghproxy|"
    r"proxy|jiexi|jx\.|parse|redirect|jump|go\.php|short|tinyurl|bit\.ly|"
    r"url\.cn|t\.cn",
    re.I,
)
BLOCKED_URL_SUBSTR = ("url=", "redirect", "jump", "go.php", "proxy", "jiexi")
LOGO_ALLOW_HOSTS = ("live.fanmingming.com", "live.fanmingming.cn", "logo.wyfc.qzz.io")

# VOD: drop these kinds of sites from the config entirely.
VOD_DROP_NAME = re.compile(
    r"18\+|磁力|小说|直播|体育|足球|篮球|MV|音乐|漫画|有声|电台|"
    r"球迷|虎牙|斗鱼|酷奇",
    re.I,
)
# Marketing fluff stripped from site display names (┃xxx suffix, emoji).
EMOJI_RE = re.compile(
    r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]+"
)
FLUFF_RE = re.compile(r"[┃|].*$")

GROUP_ORDER = ["央视频道", "卫视频道", "地方频道", "新闻", "体育", "少儿",
               "电影", "综艺", "综合", "其他"]


def fetch_text(url: str) -> str:
    req = Request(url, headers=UA)
    with urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read()
    return raw.decode("utf-8", errors="ignore")


def norm_name(name: str) -> str:
    n = unicodedata.normalize("NFKC", name or "")
    n = re.sub(r"[\s\-_·•]+", "", n).lower()
    n = n.replace("cctv", "cctv").replace("高清", "").replace("标清", "")
    return n


def clean_site_name(name: str) -> str:
    n = EMOJI_RE.sub("", name or "")
    # Strip any remaining symbol / pictograph characters (e.g. ⏮ U+23EE).
    n = "".join(ch for ch in n if unicodedata.category(ch) not in ("So", "Sk", "Sc"))
    n = FLUFF_RE.sub("", n).strip()
    n = re.sub(r"(秒播|不卡|多线|秒播|高清|4K|弹幕|预告片|搜搜|不卡)$", "", n).strip()
    return n or name


# ---------------------------------------------------------------- VOD
def build_vod() -> tuple[dict, dict]:
    stats = {"source": VOD_SOURCE, "in_sites": 0, "out_sites": 0, "dropped": {}}

    def drop(reason: str):
        stats["dropped"][reason] = stats["dropped"].get(reason, 0) + 1

    src = json.loads(fetch_text(VOD_SOURCE))
    sites = src.get("sites", [])
    stats["in_sites"] = len(sites)
    kept = []
    seen_keys = set()
    for s in sites:
        key = str(s.get("key", "")).strip()
        name = str(s.get("name", "")).strip()
        typ = s.get("type")
        api = str(s.get("api", ""))
        if not key or not name or key in seen_keys:
            drop("empty_or_duplicate_key")
            continue
        if BLOCKED_NAME.search(name) or VOD_DROP_NAME.search(name):
            drop("blocked_name_category")
            continue
        if typ in (0, 1):
            # MacCMS 采集: api must be a direct vod API, https preferred.
            if not re.match(r"https?://[^/]+/api\.php/provide/vod", api):
                drop("cms_api_not_direct_vod")
                continue
            if BLOCKED_HOST.search(api):
                drop("cms_api_blocked_host")
                continue
        elif typ == 3 or str(typ) == "3":
            # Spider: keep ONLY local-jar csp_* classes. Any http(s) api is
            # remote JS (drpy) — third-party code execution, dropped.
            if not api.startswith("csp_"):
                drop("spider_remote_js")
                continue
            # drpy ext files are remote JS too
            ext = str(s.get("ext", ""))
            if ext.startswith("http"):
                drop("spider_remote_ext_js")
                continue
        else:
            drop("unknown_site_type")
            continue
        # Searchable VOD only; live-only spider entries (searchable=0 and
        # no categories) are not VOD.
        if (typ == 3 or str(typ) == "3") and s.get("searchable") == 0 \
                and not s.get("categories"):
            drop("not_searchable_vod")
            continue
        seen_keys.add(key)
        entry = {
            "key": key,
            "name": clean_site_name(name),
            "type": 1 if typ in (0, 1) else 3,
            "api": api,
        }
        if isinstance(s.get("ext"), str) and not str(s["ext"]).startswith("http"):
            entry["ext"] = s["ext"]
        if s.get("searchable"):
            entry["searchable"] = 1
        if s.get("changeable"):
            entry["changeable"] = 1
        if s.get("categories"):
            entry["categories"] = s["categories"]
        kept.append(entry)
    stats["out_sites"] = len(kept)
    # parses: ALWAYS empty — third-party jiexi is the ad/redirect vector.
    vod = {
        "spider": VOD_SPIDER,
        "lives": [],
        "sites": kept,
        "parses": [],
        "flags": src.get("flags", []),
        "rules": src.get("rules", []),
        "doh": src.get("doh", []),
    }
    return vod, stats


# ---------------------------------------------------------------- LIVE
def parse_m3u(text: str, source: str):
    """Yield (name, url, group, logo) from an M3U playlist."""
    lines = text.splitlines()
    meta = {}
    for line in lines:
        line = line.strip()
        if line.startswith("#EXTINF"):
            m_name = re.search(r",([^,]*)$", line)
            meta = {
                "name": (m_name.group(1).strip() if m_name else ""),
                "group": (re.search(r'group-title="([^"]*)"', line) or [None, "综合"])[1],
                "logo": (re.search(r'tvg-logo="([^"]*)"', line) or [None, ""])[1],
            }
        elif line and not line.startswith("#"):
            if meta.get("name"):
                yield meta["name"], line, meta.get("group", "综合"), meta.get("logo", "")
            meta = {}


def parse_txt(text: str, source: str):
    group = "综合"
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.endswith(",#genre#"):
            group = line.split(",")[0].strip() or "综合"
            continue
        if "," in line:
            name, url = line.rsplit(",", 1)
            yield name.strip(), url.strip(), group, ""


def check_url(url: str) -> str:
    """HEAD-check a stream URL. Returns 'ok' / 'unchecked' / 'dead' / 'redirect'.

    Deliberately conservative: only a definitive HTTP 404/410 counts as
    dead. A connection error / timeout from the checker does NOT — many
    streams are IPv6 literals or operator-restricted (e.g. fanmingming's
    [2409:...]:6610 URLs), unreachable from a CI runner but playable on a
    home network. Likewise 403/405 only means HEAD is rejected, not that
    the player cannot play it.
    """
    # IPv6-literal hosts cannot be judged from a runner without IPv6.
    if urlparse(url).hostname and ":" in (urlparse(url).hostname or ""):
        return "unchecked"
    try:
        req = Request(url, headers={**UA, "Range": "bytes=0-0"}, method="HEAD")
        with urlopen(req, timeout=6) as r:
            final_host = urlparse(r.geturl()).netloc
            if final_host != urlparse(url).netloc:
                return "redirect"
            return "ok" if r.status in (200, 206, 301, 302) else "unchecked"
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "dead"
        return "unchecked"  # 403/405/401: HEAD rejected; player may still work
    except Exception:
        return "unchecked"


def build_live(do_check: bool) -> tuple[str, str, dict]:
    stats = {"sources": {}, "in_channels": 0, "out_channels": 0, "dropped": {}}
    seen: dict[str, dict] = {}  # norm name -> channel (first https wins)

    def drop(reason: str):
        stats["dropped"][reason] = stats["dropped"].get(reason, 0) + 1

    raw_channels: list[dict] = []
    for name, url, fmt in LIVE_SOURCES:
        try:
            text = fetch_text(url)
        except Exception as e:
            stats["sources"][name] = {"url": url, "status": f"fetch_failed: {e}", "in": 0}
            continue
        parser = parse_m3u if fmt == "m3u" else parse_txt
        items = list(parser(text, name))
        stats["sources"][name] = {"url": url, "status": "ok", "in": len(items)}
        for ch_name, ch_url, group, logo in items:
            raw_channels.append({"name": ch_name, "url": ch_url, "group": group,
                                 "logo": logo, "source": name})
    stats["in_channels"] = len(raw_channels)

    for ch in raw_channels:
        name, url = ch["name"].strip(), ch["url"].strip()
        if not name or not url:
            drop("empty_name_or_url"); continue
        if BLOCKED_NAME.search(name) or BLOCKED_GROUP.search(ch["group"] or ""):
            drop("blocked_name_or_group"); continue
        p = urlparse(url)
        if p.scheme not in ("http", "https"):
            drop("non_http_scheme"); continue
        if BLOCKED_HOST.search(p.netloc) or BLOCKED_HOST.search(url):
            drop("blocked_proxy_host"); continue
        if any(s in url.lower() for s in BLOCKED_URL_SUBSTR):
            drop("blocked_redirect_param"); continue
        if not re.search(r"\.(m3u8|flv|ts|mp4)(\?|$)", url, re.I):
            drop("not_a_stream_url"); continue
        key = norm_name(name)
        if key in seen:
            # Prefer https over http for the same channel name.
            if url.startswith("https://") and not seen[key]["url"].startswith("https://"):
                seen[key] = ch
            drop("duplicate_channel"); continue
        seen[key] = ch

    channels = list(seen.values())
    if do_check and channels:
        verdicts = {}
        with ThreadPoolExecutor(max_workers=32) as ex:
            futs = {ex.submit(check_url, c["url"]): c for c in channels}
            for f in as_completed(futs):
                verdicts[futs[f]["url"]] = f.result()
        kept = []
        for c in channels:
            v = verdicts.get(c["url"], "unchecked")
            if v == "dead":
                drop("url_dead_head_check"); continue
            if v == "redirect":
                drop("url_redirects_to_other_host"); continue
            kept.append(c)
        channels = kept
    stats["out_channels"] = len(channels)

    def group_rank(g: str) -> int:
        g = g or "其他"
        for i, prefix in enumerate(GROUP_ORDER):
            if g.startswith(prefix) or prefix.startswith(g[:2]):
                return i
        if "央视" in g or g.startswith("CCTV"):
            return 0
        if "卫视" in g:
            return 1
        return len(GROUP_ORDER) - 1

    channels.sort(key=lambda c: (group_rank(c["group"]), norm_name(c["name"])))

    m3u_lines = ['#EXTM3U x-tvg-url="%s"' % EPG_URL]
    txt_lines: list[str] = []
    cur_group = None
    for c in channels:
        group = c["group"] or "综合"
        if BLOCKED_GROUP.search(group):
            group = "综合"
        logo = c["logo"] if c["logo"].startswith("https://") and \
            urlparse(c["logo"]).netloc in LOGO_ALLOW_HOSTS else ""
        logo_attr = f' tvg-logo="{logo}"' if logo else ""
        m3u_lines.append(
            f'#EXTINF:-1 tvg-name="{c["name"]}"{logo_attr} group-title="{group}",{c["name"]}')
        m3u_lines.append(c["url"])
        if group != cur_group:
            txt_lines.append(f"{group},#genre#")
            cur_group = group
        txt_lines.append(f'{c["name"]},{c["url"]}')
    return "\n".join(m3u_lines) + "\n", "\n".join(txt_lines) + "\n", stats


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-check", action="store_true", help="skip HEAD validation")
    ap.add_argument("--out", default=str(ROOT / "output"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    vod, vod_stats = build_vod()
    live_m3u, live_txt, live_stats = build_live(do_check=not args.no_check)

    if live_stats["out_channels"] == 0:
        print("ERROR: live output is empty, refusing to overwrite previous outputs",
              file=sys.stderr)
        return 1
    if vod_stats["out_sites"] == 0:
        print("ERROR: vod output is empty, refusing to overwrite previous outputs",
              file=sys.stderr)
        return 1

    (out / "vod.json").write_text(
        json.dumps(vod, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Combined config for FongMi / TVBox / 影视仓 / OK影视 etc. (all read
    # the same CatVod JSON format): same VOD sites, same spider, parses
    # still empty, plus lives pointing at this repo's own live.m3u + EPG,
    # so one URL covers both VOD and live. Built from the same data, no
    # extra upstream source is introduced.
    fongmi = dict(vod)
    fongmi["lives"] = [{
        "name": "tvbox-clean 直播",
        "type": 0,
        "url": JSD_LIVE_M3U,
        "epg": EPG_URL,
        "logo": "",
    }]
    (out / "fongmi.json").write_text(
        json.dumps(fongmi, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "live.m3u").write_text(live_m3u, encoding="utf-8")
    (out / "live.txt").write_text(live_txt, encoding="utf-8")
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "vod": vod_stats,
        "live": live_stats,
        "rules": ("parses removed entirely; drpy/remote-JS sites removed; "
                  "proxy/redirect hosts removed; ad/gambling/shopping/adult "
                  "channels removed; duplicates removed; URLs HEAD-checked "
                  "unless --no-check"),
    }
    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
