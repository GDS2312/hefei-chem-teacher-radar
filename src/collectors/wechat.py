"""免 Docker 微信公众号与全网考情采集器：
1. zhihu-cli search global（零配置立即生效：全网合肥化学教师招聘、民办/编外校招、正说/知乎考情）
2. 纯 Python 免 Docker 微信读书公众号直拉（扫码一次生成 data/.wechat_session.json 后自动拉取指定公众号原生文章）
3. 自定义第三方 RSS 订阅（可选）
"""
from __future__ import annotations

import json
import re
import subprocess
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SESSION_PATH = ROOT_DIR / "data" / ".wechat_session.json"
ZHIHU_CLI = Path.home() / "Library/Application Support/zhihu-cli/current/zhihu-cli"

RELEVANT_KWS = [
    "合肥", "肥西", "肥东", "长丰", "巢湖", "庐江", "包河", "蜀山", "庐阳", "瑶海",
    "安徽", "教师", "考编", "招教", "化学", "编外", "校聘", "统考", "大纲",
]


def _collect_zhihu_global(queries: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """使用本机已认证的知乎开放平台 CLI 全网搜索最新合肥教师编/化学招考与考情。"""
    if not ZHIHU_CLI.exists():
        return [], {
            "source_id": "wx_zhihu_global",
            "source_name": "全网招考与考情雷达（zhihu-cli）",
            "source_tier": "T2_WECHAT",
            "status": "warn",
            "items_found": 0,
            "message": "本机未检测到 zhihu-cli",
        }

    items: List[Dict[str, Any]] = []
    seen_urls = set()
    ok_q = 0

    for q in queries[:4]:
        try:
            proc = subprocess.run(
                [str(ZHIHU_CLI), "search", "global", "--query", q, "--count", "6", "--timeout", "12s"],
                capture_output=True,
                text=True,
                timeout=16,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                continue
            data = json.loads(proc.stdout)
            rows = data.get("Data", {}).get("Items", [])
            ok_q += 1
            for r in rows:
                title = (r.get("Title") or "").strip()
                url = (r.get("Url") or r.get("Link") or "").strip()
                body = (r.get("ContentText") or "").strip()
                pub = (r.get("PublishTime") or r.get("UpdateTime") or "")[:10]
                if not title or not url or url in seen_urls:
                    continue
                if not any(k in (title + body[:400]) for k in ("合肥", "肥西", "肥东", "长丰", "巢湖", "庐江", "安徽")):
                    continue
                seen_urls.add(url)
                src_label = "知乎考情" if "zhihu.com" in url else ("微信公众号" if "mp.weixin.qq.com" in url else "全网招考雷达")
                items.append(
                    {
                        "title": title[:120],
                        "url": url,
                        "published_at": pub,
                        "source_id": "wx_zhihu_global",
                        "source_name": src_label,
                        "source_tier": "T2_WECHAT",
                        "region": "合肥全市",
                        "raw_text": body[:6000],
                        "attachments": [],
                        "chem_positions": [],
                    }
                )
        except Exception:
            continue

    return items, {
        "source_id": "wx_zhihu_global",
        "source_name": "全网招考与考情雷达（免Docker · zhihu-cli）",
        "source_tier": "T2_WECHAT",
        "status": "ok" if ok_q > 0 else "warn",
        "items_found": len(items),
        "message": f"全网检索命中 {len(items)} 条（含零散校招与考情解析）" if ok_q > 0 else "本次全网检索暂无返回",
    }


def _collect_weread_mp(book_ids: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """纯 Python 免 Docker 调用微信读书原生 API 拉取指定公众号文章（需先运行 src/wechat_login.py 扫一次码）。"""
    if not SESSION_PATH.exists():
        return [], {
            "source_id": "wx_weread_mp",
            "source_name": "微信读书公众号直拉（纯Python免Docker）",
            "source_tier": "T2_WECHAT",
            "status": "warn",
            "items_found": 0,
            "message": "可选增强：如需直拉指定公众号本体，运行 python3 src/wechat_login.py 微信扫3秒码即可（零Docker）",
        }

    try:
        sess = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
        cookies = sess.get("cookies", {})
        ids = book_ids or sess.get("mp_book_ids", [])
        if not cookies.get("wr_vid") or not cookies.get("wr_skey"):
            return [], {
                "source_id": "wx_weread_mp",
                "source_name": "微信读书公众号直拉（纯Python免Docker）",
                "source_tier": "T2_WECHAT",
                "status": "warn",
                "items_found": 0,
                "message": "登录凭证缺失，请重新运行 python3 src/wechat_login.py 扫码",
            }
        if not ids:
            return [], {
                "source_id": "wx_weread_mp",
                "source_name": "微信读书公众号直拉（纯Python免Docker）",
                "source_tier": "T2_WECHAT",
                "status": "ok",
                "items_found": 0,
                "message": "微信读书已登录；请在 config/sources.yaml 填入目标公众号 MP_WXS_xxx ID",
            }

        cookie_header = "; ".join(f"{k}={v}" for k, v in cookies.items())
        items: List[Dict[str, Any]] = []
        expired = False
        for bid in ids[:12]:
            url = f"https://i.weread.qq.com/web/mp/articles?bookId={urllib.parse.quote(bid)}&offset=0"
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
                    "Cookie": cookie_header,
                    "Referer": "https://weread.qq.com/",
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if data.get("errcode") in (-2012, -2010):
                    expired = True
                    break
                for art in data.get("articles", [])[:10]:
                    title = (art.get("title") or "").strip()
                    link = (art.get("url") or "").strip()
                    ts = art.get("createTime") or 0
                    pub = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""
                    if title and link and any(k in title for k in RELEVANT_KWS):
                        items.append(
                            {
                                "title": title[:120],
                                "url": link,
                                "published_at": pub,
                                "source_id": "wx_weread_mp",
                                "source_name": f"公众号·{art.get('mpName') or bid}",
                                "source_tier": "T2_WECHAT",
                                "region": "合肥全市",
                                "raw_text": (art.get("abstract") or "")[:3000],
                                "attachments": [],
                                "chem_positions": [],
                            }
                        )
            except Exception:
                continue

        if expired:
            return [], {
                "source_id": "wx_weread_mp",
                "source_name": "微信读书公众号直拉（纯Python免Docker）",
                "source_tier": "T2_WECHAT",
                "status": "error",
                "items_found": 0,
                "message": "微信读书登录态已过期，请运行 python3 src/wechat_login.py 扫3秒码续期",
            }
        return items, {
            "source_id": "wx_weread_mp",
            "source_name": "微信读书公众号直拉（纯Python免Docker）",
            "source_tier": "T2_WECHAT",
            "status": "ok",
            "items_found": len(items),
            "message": f"纯 Python 直连微信读书成功，命中 {len(items)} 篇公众号推文",
        }
    except Exception as e:
        return [], {
            "source_id": "wx_weread_mp",
            "source_name": "微信读书公众号直拉（纯Python免Docker）",
            "source_tier": "T2_WECHAT",
            "status": "warn",
            "items_found": 0,
            "message": f"读取凭证失败: {str(e)[:80]}",
        }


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


def collect_wechat_sources(wechat_cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    all_items: List[Dict[str, Any]] = []
    all_health: List[Dict[str, Any]] = []

    # 1. 全网招考与考情雷达（zhihu-cli，零配置立即生效）
    zq = wechat_cfg.get("zhihu_global_queries") or [
        "合肥 高中化学 教师招聘 2026 2027",
        "合肥 教师编 2027 公告 大纲",
        "肥西 肥东 长丰 教师招聘 2026 2027",
    ]
    it_z, hl_z = _collect_zhihu_global(zq)
    all_items.extend(it_z)
    all_health.append(hl_z)

    # 2. 纯 Python 免 Docker 微信读书指定公众号直拉
    it_w, hl_w = _collect_weread_mp(wechat_cfg.get("weread_book_ids") or [])
    all_items.extend(it_w)
    all_health.append(hl_w)

    # 3. 自定义免 Docker RSS
    rss_list = wechat_cfg.get("custom_rss_feeds") or []
    if rss_list:
        it_r, hl_r = _collect_custom_rss(rss_list)
        all_items.extend(it_r)
        all_health.extend(hl_r)

    return all_items, all_health
