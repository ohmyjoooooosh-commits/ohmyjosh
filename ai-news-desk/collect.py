#!/usr/bin/env python3
"""资讯工作台硬编码采集器：零 LLM。

RSS / 公开 API 直抓 -> 规范化 -> 跨源去重聚类 -> 硬编码打分 -> 候选池。
AI 每小时只读取 data/candidates_top.json，从中精选最多 5 条并做中文总结。
"""
import gzip
import hashlib
import html as html_lib
import json
import math
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path

BASE = Path(__file__).parent
OUT = BASE / "data"
OUT.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; ai-news-desk/1.0)", "Accept": "application/json,application/rss+xml,application/atom+xml,*/*"}
NOW = time.time()

# 类别时间窗：学术与官方博客更新慢，窗口放宽；热点源保持短窗。
MAX_AGE_H = {"AI": 72, "外媒": 48, "学术": 168, "社区": 36, "吃瓜": 36}

GITHUB_Q = urllib.parse.urlencode({
    "q": "ai agent created:>" + datetime.fromtimestamp(NOW - 7 * 86400, timezone.utc).strftime("%Y-%m-%d"),
    "sort": "stars", "order": "desc", "per_page": 15,
})

# (名称, 类型, URL, 类别, 权重) —— 全部为 2026-12-19 实测可达的 RSS / 公开 API。
# X 走 RSSHub 公共实例的 twitter 路由（不登录、不碰主账号）；微博/知乎/抖音/头条
# 热榜走本地自托管 DailyHotApi（vendor/DailyHotApi，MIT）；Reddit/TechCrunch 仍 403 不硬凑。
RSSHUB = "https://rsshub.woodland.cafe"
X_ACCOUNTS = [  # 雷达+行动核心账号：官方模型号权重高，个人号次之
    ("OpenAI", 9), ("AnthropicAI", 9), ("GoogleDeepMind", 9), ("xai", 8),
    ("karpathy", 7), ("sama", 7), ("elonmusk", 6), ("dotey", 7),
    ("op7418", 7), ("xiaohu", 6), ("Khazix0918", 6), ("ThePeterMick", 6),
    ("levelsio", 6), ("vista8", 6),
]
SOURCES = [
    ("OpenAI", "rss", "https://openai.com/news/rss.xml", "AI", 10),
    ("Google AI", "rss", "https://blog.google/technology/ai/rss/", "AI", 9),
    ("Google DeepMind", "rss", "https://deepmind.google/blog/rss.xml", "AI", 9),
    ("量子位", "rss", "https://www.qbitai.com/feed", "AI", 7),
    ("The Verge AI", "rss", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "外媒", 7),
    ("WIRED AI", "rss", "https://www.wired.com/feed/tag/ai/latest/rss", "外媒", 7),
    ("MIT Tech Review", "rss", "https://www.technologyreview.com/feed/", "外媒", 7),
    ("Ars Technica", "rss", "https://feeds.arstechnica.com/arstechnica/technology-lab", "外媒", 6),
    ("BBC Technology", "rss", "https://feeds.bbci.co.uk/news/technology/rss.xml", "外媒", 6),
    ("The Guardian Tech", "rss", "https://www.theguardian.com/technology/rss", "外媒", 5),
    ("Hacker News", "hn", "https://hn.algolia.com/api/v1/search_by_date?query=AI&tags=story&hitsPerPage=30", "社区", 6),
    ("GitHub 新星", "github", "https://api.github.com/search/repositories?" + GITHUB_Q, "社区", 5),
    ("Product Hunt", "rss", "https://www.producthunt.com/feed", "社区", 4),
    ("Mastodon 热门", "mastodon", "https://mastodon.social/api/v1/trends/statuses?limit=20", "吃瓜", 2),
    ("V2EX 热门", "v2ex", "https://www.v2ex.com/api/topics/hot.json", "吃瓜", 4),
    ("B站热门", "bili", "https://api.bilibili.com/x/web-interface/popular?ps=20&pn=1", "吃瓜", 3),
    ("HF Daily Papers", "hf", "https://huggingface.co/api/daily_papers?limit=15", "学术", 8),
    ("arXiv cs.AI", "arxiv", "http://export.arxiv.org/api/query?search_query=cat:cs.AI&sortBy=submittedDate&sortOrder=descending&max_results=20", "学术", 5),
    ("arXiv cs.CL", "arxiv", "http://export.arxiv.org/api/query?search_query=cat:cs.CL&sortBy=submittedDate&sortOrder=descending&max_results=15", "学术", 5),
    ("arXiv cs.CV", "arxiv", "http://export.arxiv.org/api/query?search_query=cat:cs.CV&sortBy=submittedDate&sortOrder=descending&max_results=15", "学术", 5),
    # 大模型 / AI 视频 / AI 图片模型线
    ("Anthropic News", "sitemap", "https://www.anthropic.com/sitemap.xml", "AI", 10),
    ("Qwen Blog", "rss", "https://qwenlm.github.io/blog/index.xml", "AI", 8),
    ("HF Models Trending", "hf_models", "https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=25", "AI", 7),
    ("HF Spaces Trending", "hf_spaces", "https://huggingface.co/api/spaces?sort=trendingScore&direction=-1&limit=15", "社区", 5),
    # GitHub star 增速
    ("GitHub Trending", "gh_trending", "https://github.com/trending?since=daily", "社区", 4),
    # 主流社交热点
    ("Bluesky 热门", "bluesky", "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts?q=AI&sort=top&limit=25", "吃瓜", 4),
    ("微博热搜", "dailyhot", "weibo", "吃瓜", 5),
    ("知乎热榜", "dailyhot", "zhihu", "吃瓜", 5),
    ("抖音热点", "dailyhot", "douyin", "吃瓜", 4),
    ("头条热榜", "dailyhot", "toutiao", "吃瓜", 4),
    ("YouTube OpenAI", "rss", RSSHUB + "/youtube/user/@OpenAI", "AI", 7),
] + [(f"X @{a}", "x_rss", f"{RSSHUB}/twitter/user/{a}", "社区", w) for a, w in X_ACCOUNTS]

AI_KEYWORDS = ["ai", "gpt", "claude", "gemini", "llm", "agent", "openai", "anthropic",
               "模型", "大模型", "智能体", "机器人", "英伟达", "nvidia", "芯片", "算力", "视频生成"]
SOURCE_AGE_H = {"GitHub 新星": 168, "GitHub Trending": 48, "HF Models Trending": 72, "HF Spaces Trending": 72}
# 社交热榜噪声大：只收 AI/科技相关，纯娱乐热帖不进池。
SOCIAL_FILTER = {"Mastodon 热门", "B站热门", "Bluesky 热门", "微博热搜", "知乎热榜", "抖音热点", "头条热榜"}
SOCIAL_KEYWORDS = AI_KEYWORDS + ["科技", "手机", "游戏", "开源", "程序", "互联网", "musk", "马斯克",
                                 "特斯拉", "苹果", "微软", "谷歌", "meta", "抖音", "小红书", "翻车", "争议", "tech"]


def fetch(url, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read()
                if data[:2] == b"\x1f\x8b":  # 个别源未协商就回 gzip
                    data = gzip.decompress(data)
                return data
        except Exception as e:  # 单源失败不拖垮整轮
            last = e
            time.sleep(0.6 * (i + 1))
    raise last


def parse_date(s):
    if not s:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).strip()
    try:
        dt = parsedate_to_datetime(s)
        if dt:
            return dt.timestamp()
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def strip_html(s):
    s = html_lib.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def norm_title(t):
    t = re.sub(r"[^\w\u4e00-\u9fff]+", " ", (t or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def title_tokens(norm):
    toks = set(norm.split())
    zh = "".join(re.findall(r"[\u4e00-\u9fff]", norm))
    toks |= {zh[i:i + 2] for i in range(len(zh) - 1)}
    return {t for t in toks if len(t) > 1 or re.match(r"[\u4e00-\u9fff]", t)}


def similar(a_norm, a_toks, b_norm, b_toks):
    if not a_norm or not b_norm:
        return False
    if SequenceMatcher(None, a_norm, b_norm).ratio() > 0.72:
        return True
    if a_toks and b_toks:
        j = len(a_toks & b_toks) / len(a_toks | b_toks)
        return j > 0.55
    return False


def item(title, url, source, cat, weight, ts, summary="", heat=0):
    if ts and ts > NOW + 3600:
        ts = NOW  # 个别热榜源 timestamp 是 id 型数字，钳制防年龄爆炸
    return dict(title=strip_html(title)[:220], url=url, source=source, category=cat,
                weight=weight, ts=ts, summary=strip_html(summary)[:320], heat=int(heat or 0))


def collect_rss(name, url, cat, weight, limit=25):
    root = ET.fromstring(fetch(url))
    ns = {"atom": "http://www.w3.org/2005/Atom", "dc": "http://purl.org/dc/elements/1.1/"}
    entries = root.findall(".//item") or root.findall(".//atom:entry", ns)
    items = []
    for e in entries[:limit]:
        def txt(tag):
            el = e.find(tag)
            if el is None:
                el = e.find(f"atom:{tag}", ns)
            if el is None and tag == "pubDate":
                el = e.find("dc:date", ns)
            return el.text.strip() if el is not None and el.text else ""

        link = txt("link")
        if not link:
            el = e.find("atom:link", ns)
            link = el.get("href", "") if el is not None else ""
        ts = parse_date(txt("pubDate") or txt("published") or txt("updated"))
        items.append(item(txt("title"), link, name, cat, weight, ts,
                          txt("description") or txt("summary")))
    return items


def collect_json(name, kind, url, cat, weight):
    data = json.loads(fetch(url))
    items = []
    if kind == "hn":
        for h in data.get("hits", []):
            items.append(item(h.get("title", ""), h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                              name, cat, weight, h.get("created_at_i"), "",
                              h.get("points", 0) + h.get("num_comments", 0)))
    elif kind == "hf":
        for p in data:
            paper = p.get("paper", {})
            items.append(item(p.get("title") or paper.get("title", ""),
                              f"https://huggingface.co/papers/{paper.get('id', '')}",
                              name, cat, weight, parse_date(p.get("publishedAt")),
                              p.get("summary") or paper.get("summary") or "",
                              paper.get("upvotes", 0) + p.get("numComments", 0)))
    elif kind == "v2ex":
        for t in data:
            items.append(item(t.get("title", ""), t.get("url", ""), name, cat, weight,
                              t.get("created"), t.get("content", ""), t.get("replies", 0)))
    elif kind == "bili":
        for v in data.get("data", {}).get("list", []):
            items.append(item(v.get("title", ""), f"https://www.bilibili.com/video/{v.get('bvid', '')}",
                              name, cat, weight, v.get("pubdate"), v.get("desc", ""),
                              v.get("stat", {}).get("view", 0) // 10000))
    elif kind == "github":
        for r in data.get("items", []):
            items.append(item(f"{r['full_name']} — {r.get('description') or ''}",
                              r["html_url"], name, cat, weight,
                              parse_date(r.get("created_at")), r.get("description") or "",
                              r.get("stargazers_count", 0)))
    elif kind == "hf_models":
        for m in data:
            items.append(item(f"HF 模型 {m['id']}（{m.get('pipeline_tag') or 'model'}）",
                              f"https://huggingface.co/{m['id']}", name, cat, weight,
                              parse_date(m.get("createdAt") or m.get("lastModified")),
                              f"trending {m.get('trendingScore')}，likes {m.get('likes')}，downloads {m.get('downloads')}",
                              m.get("trendingScore", 0)))
    elif kind == "hf_spaces":
        for m in data:
            items.append(item(f"HF Space {m['id']}", f"https://huggingface.co/spaces/{m['id']}",
                              name, cat, weight, NOW,
                              f"trending {m.get('trendingScore')}，likes {m.get('likes')}",
                              m.get("trendingScore", 0)))
    elif kind == "bluesky":
        for p in data.get("posts", []):
            rec = p.get("record", {})
            handle = p.get("author", {}).get("handle", "")
            rkey = p.get("uri", "").rsplit("/", 1)[-1]
            items.append(item(rec.get("text", "")[:180],
                              f"https://bsky.app/profile/{handle}/post/{rkey}",
                              name, cat, weight, parse_date(rec.get("createdAt")),
                              rec.get("text", ""), p.get("likeCount", 0)))
    elif kind == "mastodon":
        for s in data:
            text = strip_html(s.get("content", ""))
            if len(text) < 25:
                continue
            items.append(item(text[:160], s.get("url", ""), name, cat, weight,
                              parse_date(s.get("created_at")), text,
                              s.get("favourites_count", 0) + s.get("reblogs_count", 0) * 2))
    return items


def collect_arxiv(name, url, cat, weight):
    root = ET.fromstring(fetch(url))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = []
    for e in root.findall("a:entry", ns):
        items.append(item(e.findtext("a:title", "", ns), e.findtext("a:id", "", ns),
                          name, cat, weight, parse_date(e.findtext("a:published", "", ns)),
                          e.findtext("a:summary", "", ns)))
    return items


def collect_sitemap(name, url, cat, weight):
    text = fetch(url).decode("utf-8", "ignore")
    items = []
    for loc, lastmod in re.findall(r"<loc>(https://www\.anthropic\.com/news/[^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", text):
        slug = loc.rstrip("/").split("/")[-1].replace("-", " ")
        items.append(item(f"Anthropic: {slug}", loc, name, cat, weight, parse_date(lastmod)))
    items.sort(key=lambda i: -(i["ts"] or 0))
    return items[:10]


def collect_gh_trending(name, url, cat, weight):
    text = fetch(url).decode("utf-8", "ignore")
    items = []
    for block in re.findall(r'<article class="Box-row">(.*?)</article>', text, re.S):
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="/([^"]+)"', block)
        if not m:
            continue
        repo = m.group(1).strip()
        desc = re.sub(r"^(Sponsor )?Star [\w.-]+ / [\w.-]+ ", "", strip_html((re.search(r'<p[^>]*>(.*?)</p>', block, re.S) or [None, ""])[1]))
        stars_today = int((re.search(r"([\d,]+) stars today", block) or [None, "0"])[1].replace(",", ""))
        total = (re.search(r'href="/[^"]+/stargazers"[^>]*>\s*([\d,]+)', block) or [None, ""])[1]
        items.append(item(f"{repo} — {desc}", f"https://github.com/{repo}", name, cat, weight,
                          NOW, f"今日 +{stars_today} stars，总 {total}。{desc}", stars_today))
    return items


DAILYHOT_PROC = None


def ensure_dailyhot():
    """本地自托管 DailyHotApi：需要时拉起，用完由 main 结束。"""
    global DAILYHOT_PROC
    import os, subprocess, urllib.request as u
    try:
        u.urlopen("http://127.0.0.1:6688/", timeout=2)
        return
    except Exception:
        pass
    env = dict(os.environ, NODE_ENV="development", PORT="6688",
               ALLOWED_HOST="*", DISALLOW_ROBOT="false")
    DAILYHOT_PROC = subprocess.Popen(
        ["node", "dist/index.js"], cwd=BASE / "vendor" / "DailyHotApi",
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        time.sleep(0.5)
        try:
            u.urlopen("http://127.0.0.1:6688/", timeout=2)
            return
        except Exception:
            continue
    raise RuntimeError("DailyHotApi 启动失败")


def collect_dailyhot(name, route, cat, weight):
    ensure_dailyhot()
    req = urllib.request.Request(f"http://127.0.0.1:6688/{route}", headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    items = []
    for d in data.get("data", [])[:30]:
        ts = d.get("timestamp")
        items.append(item(d.get("title", ""), d.get("url") or d.get("mobileUrl") or data.get("link", ""),
                          name, cat, weight, (ts / 1000 if ts > 1e11 else ts) if ts and ts > 1e9 else NOW,
                          d.get("desc", ""), int(d.get("hot") or 0) // 1000))
    return items


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def atomic_write(path, obj):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(path)


def main():
    def run_source(src):
        name, kind, url, cat, weight = src
        try:
            if kind == "rss":
                items = collect_rss(name, url, cat, weight)
            elif kind == "x_rss":
                items = collect_rss(name, url, cat, weight, limit=15)
            elif kind == "sitemap":
                items = collect_sitemap(name, url, cat, weight)
            elif kind == "gh_trending":
                items = collect_gh_trending(name, url, cat, weight)
            elif kind == "dailyhot":
                items = collect_dailyhot(name, url, cat, weight)
            elif kind == "arxiv":
                items = collect_arxiv(name, url, cat, weight)
            else:
                items = collect_json(name, kind, url, cat, weight)
            window = SOURCE_AGE_H.get(name, MAX_AGE_H.get(cat, 36)) * 3600
            fresh = [i for i in items if i["title"] and i["url"]
                     and (i["ts"] is None or NOW - i["ts"] < window)]
            if name in SOCIAL_FILTER:
                fresh = [i for i in fresh
                         if any(k in norm_title(i["title"] + " " + i["summary"]) for k in SOCIAL_KEYWORDS)]
            return fresh, {"source": name, "ok": True, "kept": len(fresh), "fetched": len(items)}
        except Exception as e:
            return [], {"source": name, "ok": False, "error": str(e)[:160]}

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(run_source, SOURCES))
    all_items = [i for fresh, _ in results for i in fresh]
    report = [r for _, r in results]

    # 跨轮去重：已推送过的不再进候选池。只按 id 挡不住同事件换源重报
    #（2026-12-19 12:00 推 OpenAI 官方 Codex 监督、13:00 又推 mlq.ai 同事件），
    # 故把已推送条目的规范化标题持久化，标题相似的跨轮一并排除；标题改写到
    # 不相似的同事件，靠 candidates_top.json 里的 recent_pushed 给 AI 精选层核对。
    pushed = set(load_json(OUT / "pushed.json", []))
    pushed_titles = load_json(OUT / "pushed_titles.json", {})
    seen = load_json(OUT / "seen.json", {})
    for it in all_items:
        it["norm"] = norm_title(it["title"])
        it["toks"] = title_tokens(it["norm"])
        it["url_key"] = re.sub(r"[?#].*$", "", it["url"].lower().rstrip("/"))
        it["id"] = hashlib.sha1((it["url_key"] or it["norm"]).encode()).hexdigest()[:12]
        if it["id"] in pushed:
            pushed_titles[it["id"]] = {"norm": it["norm"], "ts": NOW}
    pushed_titles = {k: v for k, v in pushed_titles.items()
                     if NOW - v.get("ts", 0) < 3 * 86400}
    atomic_write(OUT / "pushed_titles.json", pushed_titles)
    pushed_norms = [(v["norm"], title_tokens(v["norm"])) for v in pushed_titles.values()]

    # 本轮聚类去重：URL 规范化 + 标题相似度；跨源报道合并并计数（多源=更重要）。
    clusters = []
    for it in all_items:
        if it["id"] in pushed:
            continue
        if any(similar(it["norm"], it["toks"], pn, pt) for pn, pt in pushed_norms):
            continue
        hit = None
        for c in clusters:
            if it["url_key"] == c["url_key"] or similar(it["norm"], it["toks"], c["norm"], c["toks"]):
                hit = c
                break
        if hit:
            hit["sources"] = sorted(set(hit["sources"] + [it["source"]]))
            hit["heat"] = max(hit["heat"], it["heat"])
            if it["weight"] > hit["weight"]:  # 保留更高权重源的标题/链接/类别
                for k in ("title", "url", "source", "category", "weight", "summary"):
                    hit[k] = it[k]
            if it["ts"] and (hit["ts"] is None or it["ts"] > hit["ts"]):
                hit["ts"] = it["ts"]
        else:
            it["sources"] = [it["source"]]
            clusters.append(it)

    for c in clusters:
        age_h = (NOW - c["ts"]) / 3600 if c["ts"] else 24
        kw = sum(1 for k in AI_KEYWORDS if k in c["norm"])
        c["score"] = round(c["weight"] * 2 + (len(c["sources"]) - 1) * 8
                           + min(math.log10(c["heat"] + 1) * 4, 10)
                           + max(0, 12 - age_h * 0.35) + min(kw, 3) * 2, 1)
        c["age_h"] = round(age_h, 1)
        c["first_seen"] = seen.get(c["id"], datetime.fromtimestamp(NOW, timezone.utc).isoformat())
        seen[c["id"]] = c["first_seen"]
        for k in ("norm", "toks", "url_key"):
            c.pop(k, None)
    clusters.sort(key=lambda x: -x["score"])

    # 候选池选拔：单源封顶防刷屏，并保底各类别席位，避免只剩 HN。
    selected, per_source = [], {}
    def take(c):
        if c in selected or per_source.get(c["source"], 0) >= 6:
            return False
        selected.append(c)
        per_source[c["source"]] = per_source.get(c["source"], 0) + 1
        return True
    # 先保底各类别席位，再按总分填满，避免学术被高分社区条目挤出。
    for cat, quota in (("学术", 4), ("AI", 4), ("外媒", 4), ("吃瓜", 3), ("社区", 3)):
        have = 0
        for c in clusters:
            if have >= quota:
                break
            if c["category"] == cat and take(c):
                have += 1
    for c in clusters:
        if len(selected) >= 50:
            break
        take(c)
    selected.sort(key=lambda x: -x["score"])
    selected = selected[:50]

    # seen 只保留近 14 天，防无限膨胀。
    cutoff = NOW - 14 * 86400
    seen = {k: v for k, v in seen.items()
            if (parse_date(v) or NOW) > cutoff}
    atomic_write(OUT / "seen.json", seen)

    out = {"collected_at": datetime.fromtimestamp(NOW, timezone.utc).isoformat(),
           "report": report, "total_raw": len(all_items), "after_dedup": len(clusters),
           "candidates": selected}
    atomic_write(OUT / "candidates.json", out)

    # 给 AI 的精简版：只读这一份做每小时 Top5，省 token。
    # recent_pushed：近 24 小时已推送清单（硬编码读 digest 文件），精选时同事件
    # 换源/改标题的重报一律落选，理由写「同事件已推」，不重复推送。
    recent_pushed, rp_ids = [], set()
    digest_dir = Path(__import__("os").environ.get("NEWS_DESK_DIGEST_DIR", BASE / "digests"))
    for f in sorted(digest_dir.glob("digest-*.json")) if digest_dir.exists() else []:
        d = load_json(f, {})
        ts = parse_date(d.get("selected_at") or "") or f.stat().st_mtime
        if NOW - ts > 24 * 3600:
            continue
        for i in d.get("items", []):
            if i.get("id") and i["id"] not in rp_ids:
                rp_ids.add(i["id"])
                recent_pushed.append({"title_zh": i.get("title_zh", ""), "url": i.get("url", "")})
    top = [{k: c[k] for k in ("id", "title", "url", "category", "sources", "score", "age_h", "heat")}
           | {"summary": c["summary"][:120]} for c in selected[:20]]
    atomic_write(OUT / "candidates_top.json",
                 {"collected_at": out["collected_at"],
                  "recent_pushed_note": "近24小时已推送；候选与其中同事件（哪怕换源/改标题）必须落选，理由写同事件已推",
                  "recent_pushed": recent_pushed[-20:], "candidates": top})

    if DAILYHOT_PROC:
        DAILYHOT_PROC.terminate()
    # 数据清理：digest 只留 30 天；DailyHotApi 日志超 5MB 清空。
    digest_dir = Path(__import__("os").environ.get("NEWS_DESK_DIGEST_DIR", BASE / "digests"))
    if digest_dir.exists():
        for f in digest_dir.glob("digest-*.json"):
            if NOW - f.stat().st_mtime > 30 * 86400:
                f.unlink()
    log_dir = BASE / "vendor" / "DailyHotApi" / "logs"
    if log_dir.exists():
        for f in log_dir.glob("*.log"):
            if f.stat().st_size > 5 * 1024 * 1024:
                f.write_text("")
    ok = sum(1 for r in report if r["ok"])
    print(f"sources ok {ok}/{len(report)} raw={len(all_items)} dedup={len(clusters)} pool={len(selected)}")
    for r in report:
        print(f"  {r['source']}: " + (f"{r['kept']}/{r['fetched']}" if r["ok"] else f"FAIL {r['error']}"))
    for c in selected[:10]:
        print(f"[{c['score']}] [{c['category']}] {c['title'][:70]} | {','.join(c['sources'])} | {c['age_h']}h")


if __name__ == "__main__":
    main()
