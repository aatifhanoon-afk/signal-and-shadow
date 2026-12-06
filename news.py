"""Real, current stories from free RSS feeds, so news videos are never invented.

A free AI model doesn't know what happened this week. So for "news" and "science"
videos the bot reads RSS feeds, lets the AI pick the best fresh story, downloads the
article text, and the script may only use facts from that article.
"""
from __future__ import annotations

import calendar
import html
import re
import time

import feedparser
import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; SignalShadowBot/1.0; +https://github.com)"}


def _strip(text: str) -> str:
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def fetch_candidates(feed_urls: list[str], max_age_days: float, seen_links: set[str],
                     limit: int = 40) -> list[dict]:
    """Recent, unused stories from all feeds, newest first."""
    now = time.time()
    items, seen_titles = [], set()
    for url in feed_urls:
        try:
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            feed = feedparser.parse(r.content)
        except Exception as e:  # noqa: BLE001 - one dead feed must not stop the run
            print(f"[news] feed failed: {url} ({type(e).__name__})")
            continue
        source = _strip(feed.feed.get("title", "")) or url.split("/")[2]
        count = 0
        for e in feed.entries:
            t = e.get("published_parsed") or e.get("updated_parsed")
            if not t:
                continue
            ts = calendar.timegm(t)
            link = e.get("link", "")
            title = _strip(e.get("title", ""))
            key = title.lower()[:60]
            if not link or not title or link in seen_links or key in seen_titles:
                continue
            if now - ts > max_age_days * 86400 or ts > now + 86400:
                continue
            seen_titles.add(key)
            items.append({
                "title": title, "link": link, "source": source, "ts": ts,
                "summary": _strip(e.get("summary", ""))[:600],
            })
            count += 1
        print(f"[news] {source}: {count} fresh")
    items.sort(key=lambda x: x["ts"], reverse=True)
    return items[:limit]


def article_text(url: str, max_chars: int = 7000) -> str:
    """Best-effort plain text of an article (paragraphs only)."""
    try:
        r = requests.get(url, headers=UA, timeout=25)
        r.raise_for_status()
    except Exception:  # noqa: BLE001
        return ""
    paras = re.findall(r"<p[^>]*>(.*?)</p>", r.text, flags=re.S | re.I)
    text = " ".join(p for p in (_strip(x) for x in paras) if len(p) > 40)
    return text[:max_chars]
