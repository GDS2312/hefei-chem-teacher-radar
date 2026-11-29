"""免 Docker 微信公众号采集器：支持第三方免 Docker RSS 订阅 + 本机 opencli 微信检索（可选，无告警骚扰）。"""
from __future__ import annotations

import json
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple

RELEVANT_KWS = [
    "合肥", "肥西", "肥东", "长丰", "巢湖", "庐江", "包河", "蜀山", "庐阳", "瑶海",
    "安徽", "教师", "考编", "招教", "化学", "编外", "校聘", "统考", "大纲",
]


def _collect_custom_rss(feed_urls: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    items: List[Dict[str, Any]] = []
    health: List[Dict[str, Any]] = []
    for idx, url in enumerate(feed_urls):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "HefeiChemRadar/1.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read(2 * 1024 * 1024)
            root = ET.fromstring(raw)
            found = 0
            # 兼容 RSS 2.0 与 Atom
            for node in root.findall(".//item") + root.findall(".//{http://www.w3.org/2005/Atom}entry"):
                title = (node.findtext("title") or node.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
                link = (node.findtext("link") or "").strip()
                if not link:
                    lk_el = node.find("{http://www.w3.org/2005/Atom}link")
                    link = lk_el.attrib.get("href", "") if lk_el is not None else ""
                desc = re.sub(r"<[^>]+>", " ", node.findtext("description") or node.findtext("{http://www.w3.org/2005/Atom}summary") or "")
                pub = (node.findtext("pubDate") or node.findtext("{http://www.w3.org/2005/Atom}updated") or "")[:10]
                if title and link and any(k in (title + desc[:300]) for k in RELEVANT_KWS):
                    found += 1
                    items.append(
                        {
                            "title": title[:120],
                            "url": link,
                            "published_at": pub,
                            "source_id": f"wx_rss_{idx}",
                            "source_name": "公众号RSS订阅",
                            "source_tier": "T2_WECHAT",
                            "region": "合肥全市",
                            "raw_text": desc[:4000],
                            "attachments": [],
                            "chem_positions": [],
                        }
                    )
            health.append(
                {
                    "source_id": f"wx_rss_{idx}",
                    "source_name": f"自定义公众号RSS #{idx+1}",
                    "source_tier": "T2_WECHAT",
                    "status": "ok",
                    "items_found": found,
                    "message": f"免Docker RSS 拉取成功，命中 {found} 篇",
                }
            )
        except Exception as e:
            health.append(
                {
                    "source_id": f"wx_rss_{idx}",
                    "source_name": f"自定义公众号RSS #{idx+1}",
                    "source_tier": "T2_WECHAT",
                    "status": "warn",
                    "items_found": 0,
                    "message": f"RSS 暂不可用: {str(e)[:80]}",
                }
            )
    return items, health


def _collect_opencli_weixin(keywords: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    ok_calls = 0
    seen_titles = set()

    for kw in keywords[:2]:
        try:
            proc = subprocess.run(
                ["opencli", "weixin", "search", kw, "-f", "json"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                break
            data = json.loads(proc.stdout)
            rows = data if isinstance(data, list) else data.get("data", data.get("items", []))
            if isinstance(rows, list):
                ok_calls += 1
                for r in rows[:8]:
                    title = (r.get("title") or "").strip()
                    url = (r.get("url") or "").strip()
                    summary = (r.get("summary") or "").strip()
                    pub = (r.get("publish_time") or "")[:10]
                    author = (r.get("author") or r.get("account") or "微信搜索").strip()
                    if not title or title in seen_titles or not url:
                        continue
                    seen_titles.add(title)
                    items.append(
                        {
                            "title": title[:120],
                            "url": url,
                            "published_at": pub,
                            "source_id": "wx_opencli",
                            "source_name": f"公众号·{author}",
                            "source_tier": "T2_WECHAT",
                            "region": "合肥全市",
                            "raw_text": summary,
                            "attachments": [],
                            "chem_positions": [],
                        }
                    )
        except Exception:
            break

    return items, {
        "source_id": "wx_opencli",
        "source_name": "微信检索补充（免Docker · opencli）",
        "source_tier": "T2_WECHAT",
        "status": "ok" if ok_calls > 0 else "warn",
        "items_found": len(items),
        "message": f"命中 {len(items)} 篇公众号文章"
        if ok_calls > 0
        else "未连接 Chrome OpenCLI 扩展（已由5大公众号同源官网直抓保底，无需Docker）",
    }


def collect_wechat_sources(wechat_cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    all_items: List[Dict[str, Any]] = []
    all_health: List[Dict[str, Any]] = []

    rss_list = wechat_cfg.get("custom_rss_feeds") or []
    if rss_list:
        it, hl = _collect_custom_rss(rss_list)
        all_items.extend(it)
        all_health.extend(hl)

    opencli_cfg = wechat_cfg.get("opencli_fallback", {})
    if opencli_cfg.get("enabled", True):
        it2, hl2 = _collect_opencli_weixin(opencli_cfg.get("keywords", []))
        all_items.extend(it2)
        all_health.append(hl2)

    return all_items, all_health
