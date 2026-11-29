"""T2 微信公众号双路采集器：WeWe-RSS 精准盯号（主）+ opencli weixin 关键词搜索（兜底）。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple

RELEVANT_KWS = [
    "合肥", "肥西", "肥东", "长丰", "巢湖", "庐江", "包河", "蜀山", "庐阳", "瑶海",
    "安徽", "教师", "考编", "招教", "化学", "编外", "校聘", "统考", "大纲", "事业单位", "D类",
]


def _collect_wewe_rss(base_url: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """拉取本地 WeWe-RSS 的聚合 Feed（支持 JSON / Atom）。"""
    items: List[Dict[str, Any]] = []
    url = base_url.rstrip("/") + "/feeds/all.json"
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(url, headers={"User-Agent": "HefeiChemRadar/1.0"})
        with opener.open(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))

        entries = data.get("items", [])
        for e in entries[:80]:
            title = (e.get("title") or "").strip()
            link = (e.get("url") or e.get("id") or "").strip()
            author = (e.get("author", {}).get("name") if isinstance(e.get("author"), dict) else "") or "公众号"
            content = re.sub(r"<[^>]+>", " ", e.get("content_html") or e.get("summary") or "")
            content = re.sub(r"\s+", " ", content).strip()
            pub = (e.get("date_published") or "")[:10]
            if not title or not link:
                continue
            if not any(k in (title + " " + content[:400]) for k in RELEVANT_KWS):
                continue
            items.append(
                {
                    "title": title[:120],
                    "url": link,
                    "published_at": pub,
                    "source_id": "wx_wewe_rss",
                    "source_name": f"公众号·{author}",
                    "source_tier": "T2_WECHAT",
                    "region": "合肥全市",
                    "raw_text": content[:6000],
                    "attachments": [],
                    "chem_positions": [],
                }
            )
        health = {
            "source_id": "wx_wewe_rss",
            "source_name": "WeWe-RSS 精准订阅（10个核心公众号）",
            "source_tier": "T2_WECHAT",
            "status": "ok" if entries else "warn",
            "items_found": len(items),
            "message": f"已拉取 {len(entries)} 篇，命中招考相关 {len(items)} 篇"
            if entries
            else "WeWe-RSS 已连通，但暂未订阅公众号或微信读书需扫码续期",
        }
        return items, health
    except Exception as e:
        # 尝试 Atom 兜底
        try:
            atom_url = base_url.rstrip("/") + "/feeds/all.atom"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(atom_url, timeout=6) as resp:
                root = ET.fromstring(resp.read())
            ns = {"a": "http://www.w3.org/2005/Atom"}
            entries = root.findall("a:entry", ns)
            for en in entries[:80]:
                title = (en.findtext("a:title", default="", namespaces=ns) or "").strip()
                link_el = en.find("a:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                pub = (en.findtext("a:updated", default="", namespaces=ns) or "")[:10]
                summary = re.sub(r"<[^>]+>", " ", en.findtext("a:summary", default="", namespaces=ns) or "")
                if title and link and any(k in (title + summary) for k in RELEVANT_KWS):
                    items.append(
                        {
                            "title": title[:120],
                            "url": link,
                            "published_at": pub,
                            "source_id": "wx_wewe_rss",
                            "source_name": "公众号·WeWe-RSS",
                            "source_tier": "T2_WECHAT",
                            "region": "合肥全市",
                            "raw_text": summary[:4000],
                            "attachments": [],
                            "chem_positions": [],
                        }
                    )
            return items, {
                "source_id": "wx_wewe_rss",
                "source_name": "WeWe-RSS 精准订阅（10个核心公众号）",
                "source_tier": "T2_WECHAT",
                "status": "ok" if entries else "warn",
                "items_found": len(items),
                "message": f"Atom 拉取成功，命中 {len(items)} 篇",
            }
        except Exception:
            return [], {
                "source_id": "wx_wewe_rss",
                "source_name": "WeWe-RSS 精准订阅（10个核心公众号）",
                "source_tier": "T2_WECHAT",
                "status": "warn",
                "items_found": 0,
                "message": f"本地 WeWe-RSS 未启动（{base_url}），请运行 scripts/start_wewe_rss.sh 并扫码登录",
            }


def _collect_opencli_weixin(keywords: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """使用本机 opencli weixin search 做关键词兜底抓取。"""
    items: List[Dict[str, Any]] = []
    ok_calls = 0
    seen_titles = set()

    for kw in keywords[:2]:
        try:
            proc = subprocess.run(
                ["opencli", "weixin", "search", kw, "-f", "json"],
                capture_output=True,
                text=True,
                timeout=12,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                break  # 搜狗触发反爬时立即早停，避免白白等待后续关键词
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
            continue

    health = {
        "source_id": "wx_opencli",
        "source_name": "微信公众号关键词兜底（opencli）",
        "source_tier": "T2_WECHAT",
        "status": "ok" if ok_calls > 0 else "warn",
        "items_found": len(items),
        "message": f"命中 {len(items)} 篇公众号文章"
        if ok_calls > 0
        else "搜狗微信搜索暂时触发反爬或无结果（已由官网+WeWe-RSS兜底）",
    }
    return items, health


def collect_wechat_sources(wechat_cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    all_items: List[Dict[str, Any]] = []
    all_health: List[Dict[str, Any]] = []

    wewe_cfg = wechat_cfg.get("wewe_rss", {})
    if wewe_cfg.get("enabled", True):
        base_url = os.environ.get("WEWE_RSS_BASE_URL") or wewe_cfg.get("base_url", "http://127.0.0.1:4000")
        it, hl = _collect_wewe_rss(base_url)
        all_items.extend(it)
        all_health.append(hl)

    opencli_cfg = wechat_cfg.get("opencli_fallback", {})
    if opencli_cfg.get("enabled", True):
        it2, hl2 = _collect_opencli_weixin(opencli_cfg.get("keywords", []))
        all_items.extend(it2)
        all_health.append(hl2)

    return all_items, all_health
