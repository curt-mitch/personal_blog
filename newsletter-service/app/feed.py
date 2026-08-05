"""Fetch and parse the blog's RSS feed so an issue can be sent straight from it.

Reads ``<content:encoded>`` (full post HTML, added by the blog's rss.mjs) with a
fallback to ``<description>``. The blog feed is the bridge between the site and
this standalone service — see README.
"""

import re
from dataclasses import dataclass
from xml.etree import ElementTree as ET

import httpx

_CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}encoded"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\n\s*\n\s*\n+")


@dataclass
class FeedItem:
    title: str
    link: str
    content_html: str
    content_text: str


def _html_to_text(html: str) -> str:
    """Very small HTML-to-text fallback for the plain-text email part."""
    text = re.sub(r"(?i)<br\s*/?>", "\n", html)
    text = re.sub(r"(?i)</p>", "\n\n", text)
    text = _TAG_RE.sub("", text)
    text = (
        text.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&raquo;", "»")
    )
    return _WS_RE.sub("\n\n", text).strip()


def parse_feed(xml: str) -> list[FeedItem]:
    root = ET.fromstring(xml)
    items: list[FeedItem] = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        content = item.findtext(_CONTENT_NS)
        if not content:
            content = item.findtext("description") or ""
        content = content.strip()
        items.append(
            FeedItem(
                title=title,
                link=link,
                content_html=content,
                content_text=_html_to_text(content),
            )
        )
    return items


async def fetch_feed(url: str) -> list[FeedItem]:
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        resp = await client.get(url)
    resp.raise_for_status()
    return parse_feed(resp.text)
