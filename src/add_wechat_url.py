"""一键导入任意微信公众号文章链接（免 Docker）：抓正文 -> 自动排雷打分 -> 入库 -> 重建网站。"""
from __future__ import annotations

import re
import ssl
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.db import init_db, upsert_item
from src.processor.matcher import evaluate_item, load_profile
from src.publisher.build_site import build_static_site


def import_wechat_url(url: str) -> None:
    init_db()
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        },
    )
    html = urllib.request.urlopen(req, timeout=15, context=ctx).read().decode("utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")

    title_el = soup.select_one("#activity-name") or soup.select_one("meta[property='og:title']")
    title = (
        title_el.get_text(strip=True)
        if title_el and title_el.name != "meta"
        else (title_el.get("content", "").strip() if title_el else (soup.title.get_text(strip=True) if soup.title else "公众号文章"))
    )
    author_el = soup.select_one("#js_name")
    author = author_el.get_text(strip=True) if author_el else "微信公众号"
    body_el = soup.select_one("#js_content")
    body = re.sub(r"\s+", " ", body_el.get_text(" ", strip=True)) if body_el else re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    ev = evaluate_item(
        {
            "title": title[:120],
            "url": url,
            "published_at": datetime.now().strftime("%Y-%m-%d"),
            "source_id": "wx_manual",
            "source_name": f"公众号·{author}",
            "source_tier": "T2_WECHAT",
            "region": "合肥全市",
            "raw_text": body[:8000],
            "attachments": [],
            "chem_positions": [],
        },
        load_profile(),
    )
    upsert_item(ev)
    out = build_static_site("daily")
    print(f"已导入：[{ev['level']}] {ev['title']}（来源：{ev['source_name']}）")
    print(f"网站已更新：{out}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法：/opt/homebrew/bin/python3 src/add_wechat_url.py <公众号文章链接>")
        sys.exit(1)
    import_wechat_url(sys.argv[1])
