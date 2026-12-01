#!/usr/bin/env python3
"""Turn the Apollo Research blog into an RSS 2.0 feed.

Scrapes https://www.apolloresearch.ai/blog, extracts every post (date, title,
summary and full article HTML) and writes a standards-compliant RSS 2.0 feed.

Usage:
    python apollo_blog_rss.py                 # writes apollo_blog.xml
    python apollo_blog_rss.py -o feed.xml
    python apollo_blog_rss.py --no-content    # listing metadata only (fast)
    python apollo_blog_rss.py --limit 5       # only the 5 newest posts
"""

from __future__ import annotations

import argparse
import html
import sys
from datetime import datetime, timezone
from email.utils import format_datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.apolloresearch.ai"
BLOG_URL = f"{BASE_URL}/blog"
FEED_TITLE = "Apollo Research Blog"
FEED_DESC = (
    "Posts from Apollo Research (apolloresearch.ai/blog). "
    "Unofficial feed generated from the public blog listing."
)
USER_AGENT = (
    "apollo-blog-rss/1.0 (+https://www.apolloresearch.ai/blog; RSS generator)"
)
# Date format used on the blog cards, e.g. "29 May 2023".
CARD_DATE_FORMATS = ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y")


def fetch(url: str, session: requests.Session) -> str:
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    return resp.text


def parse_card_date(text: str) -> datetime | None:
    text = text.strip()
    for fmt in CARD_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def absolutize(soup: BeautifulSoup, base: str) -> None:
    """Rewrite relative href/src attributes in-place to absolute URLs."""
    for tag, attr in (("a", "href"), ("img", "src")):
        for el in soup.find_all(tag):
            val = el.get(attr)
            if val and not val.startswith(("http://", "https://", "mailto:", "#", "data:")):
                el[attr] = urljoin(base, val)


def parse_listing(page_html: str) -> list[dict]:
    """Return the list of posts found on the blog landing page."""
    soup = BeautifulSoup(page_html, "lxml")
    posts: list[dict] = []

    for card in soup.select("div.fidings_card"):
        link = card.select_one("a.press_link-full")
        if not link or not link.get("href"):
            continue
        url = urljoin(BASE_URL, link["href"])

        title_el = card.select_one('[fs-cmsfilter-field="name"]')
        title = title_el.get_text(strip=True) if title_el else ""

        date_el = card.select_one("div.research_row-left p.text-size-small")
        date = parse_card_date(date_el.get_text()) if date_el else None

        summary_el = card.select_one('[fs-cmsfilter-field="summary"]')
        summary = summary_el.get_text(strip=True) if summary_el else ""

        posts.append(
            {"url": url, "title": title, "date": date, "summary": summary}
        )

    # Newest first; posts without a parseable date sink to the bottom.
    posts.sort(key=lambda p: p["date"] or datetime.min.replace(tzinfo=timezone.utc),
               reverse=True)
    return posts


def enrich_post(post: dict, session: requests.Session) -> None:
    """Fetch the article page and add full content HTML + image."""
    page = fetch(post["url"], session)
    soup = BeautifulSoup(page, "lxml")

    if not post.get("title"):
        h1 = soup.select_one("h1")
        if h1:
            post["title"] = h1.get_text(strip=True)

    og_img = soup.find("meta", property="og:image")
    post["image"] = og_img["content"] if og_img and og_img.get("content") else None

    body = soup.select_one(".blog-rich-text") or soup.select_one(".blog-content_content")
    if body:
        absolutize(body, post["url"])
        post["content_html"] = body.decode_contents().strip()
    else:
        post["content_html"] = ""


def rfc822(dt: datetime | None) -> str | None:
    return format_datetime(dt) if dt else None


def build_feed(posts: list[dict]) -> str:
    now = format_datetime(datetime.now(timezone.utc))
    out: list[str] = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append('<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
               'xmlns:content="http://purl.org/rss/1.0/modules/content/">')
    out.append("  <channel>")
    out.append(f"    <title>{html.escape(FEED_TITLE)}</title>")
    out.append(f"    <link>{BLOG_URL}</link>")
    out.append(f"    <description>{html.escape(FEED_DESC)}</description>")
    out.append("    <language>en</language>")
    out.append(f"    <lastBuildDate>{now}</lastBuildDate>")
    out.append(f'    <atom:link href="{BLOG_URL}" rel="self" type="application/rss+xml"/>')
    out.append("    <generator>apollo_blog_rss.py</generator>")

    for p in posts:
        desc = p.get("summary") or ""
        content = p.get("content_html") or ""
        out.append("    <item>")
        out.append(f"      <title>{html.escape(p['title'])}</title>")
        out.append(f"      <link>{html.escape(p['url'])}</link>")
        out.append(f'      <guid isPermaLink="true">{html.escape(p["url"])}</guid>')
        pub = rfc822(p.get("date"))
        if pub:
            out.append(f"      <pubDate>{pub}</pubDate>")
        if p.get("image"):
            out.append(f'      <enclosure url="{html.escape(p["image"])}" '
                       'type="image/png"/>')
        if desc:
            out.append(f"      <description>{html.escape(desc)}</description>")
        if content:
            out.append(f"      <content:encoded><![CDATA[{content}]]></content:encoded>")
        out.append("    </item>")

    out.append("  </channel>")
    out.append("</rss>")
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--output", default="apollo_blog.xml",
                    help="output feed path (default: apollo_blog.xml)")
    ap.add_argument("--limit", type=int, default=0,
                    help="only include the N newest posts (0 = all)")
    ap.add_argument("--no-content", action="store_true",
                    help="skip fetching each post; use listing metadata only")
    args = ap.parse_args()

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    print(f"Fetching listing: {BLOG_URL}", file=sys.stderr)
    posts = parse_listing(fetch(BLOG_URL, session))
    if not posts:
        print("ERROR: no posts found on the listing page.", file=sys.stderr)
        return 1
    if args.limit:
        posts = posts[:args.limit]
    print(f"Parsed {len(posts)} post(s).", file=sys.stderr)

    if not args.no_content:
        for i, p in enumerate(posts, 1):
            try:
                enrich_post(p, session)
                print(f"  [{i}/{len(posts)}] {p['title'][:60]}", file=sys.stderr)
            except requests.RequestException as exc:
                print(f"  [{i}/{len(posts)}] WARN: {p['url']}: {exc}", file=sys.stderr)

    feed = build_feed(posts)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(feed)
    print(f"Wrote {len(posts)} item(s) -> {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
