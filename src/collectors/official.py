"""T1 官网 + T3 垂直聚合网抓取器（HTTP 直连 + Stealth Playwright 双引擎，含详情页附件提取）。"""
from __future__ import annotations

import os
import re
import ssl
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Tuple

from bs4 import BeautifulSoup

from src.collectors.attachment_parser import extract_chem_positions_from_attachments

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

DATE_RE = re.compile(r"(202[4-9])[-./年](\d{1,2})[-./月](\d{1,2})")
MONTH_DAY_RE = re.compile(r"\b(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])\b")


def _no_proxy_opener() -> urllib.request.OpenerDirector:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ctx),
    )


def _fetch_http(url: str, encoding: str = "utf-8", timeout: int = 12) -> str:
    opener = _no_proxy_opener()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(2 * 1024 * 1024)
    try:
        return raw.decode(encoding, errors="ignore")
    except Exception:
        return raw.decode("utf-8", errors="ignore")


def _extract_links_from_html(html: str, base_url: str, filter_keywords: List[str]) -> List[Dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    results: List[Dict[str, str]] = []
    seen = set()

    for a in soup.find_all("a", href=True):
        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        href = a["href"].strip()
        if len(title) < 6 or not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        abs_url = urllib.parse.urljoin(base_url, href)
        if abs_url in seen:
            continue

        # 尝试从父节点抽日期
        parent_txt = a.parent.get_text(" ", strip=True) if a.parent else title
        pub_date = ""
        m = DATE_RE.search(parent_txt)
        if m:
            pub_date = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        else:
            m2 = MONTH_DAY_RE.search(parent_txt)
            if m2:
                # 补当年（若在 11-12 月看到 01-08 月也按当年处理，用于 2026 历史列表）
                pub_date = f"2026-{int(m2.group(1)):02d}-{int(m2.group(2)):02d}"

        if filter_keywords:
            if not any(k in title for k in filter_keywords):
                continue

        seen.add(abs_url)
        results.append({"title": title[:120], "url": abs_url, "published_at": pub_date})
        if len(results) >= 25:
            break
    return results


def _fetch_detail_and_attachments(url: str, mode: str, encoding: str, pw_page=None) -> Tuple[str, List[Dict[str, str]]]:
    """抓取详情页正文与附件链接（.xlsx / .docx / .pdf）。"""
    html = ""
    try:
        if mode == "playwright" and pw_page is not None:
            pw_page.goto(url, wait_until="domcontentloaded", timeout=15000)
            pw_page.wait_for_timeout(1500)
            html = pw_page.content()
        else:
            html = _fetch_http(url, encoding=encoding, timeout=10)
    except Exception:
        return "", []

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:8000]

    attachments: List[Dict[str, str]] = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        abs_url = urllib.parse.urljoin(url, href)
        low = abs_url.lower()
        name = re.sub(r"\s+", " ", a.get_text(" ", strip=True))[:80]
        if any(ext in low for ext in (".xlsx", ".xls", ".docx", ".doc", ".pdf")) and abs_url not in seen:
            seen.add(abs_url)
            attachments.append({"name": name or "附件", "url": abs_url})
    return text, attachments[:8]


def collect_official_sources(
    sources: List[Dict[str, Any]],
    fetch_details: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """采集全部 T1/T3 官网源，返回 (items, health_records)。"""
    # 清除代理环境变量以免国内政务网报 502
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(k, None)

    items: List[Dict[str, Any]] = []
    health: List[Dict[str, Any]] = []

    pw_sources = [s for s in sources if s.get("mode") == "playwright"]
    http_sources = [s for s in sources if s.get("mode") != "playwright"]

    # 1. HTTP 直连源
    for src in http_sources:
        try:
            html = _fetch_http(src["url"], encoding=src.get("encoding", "utf-8"))
            links = _extract_links_from_html(html, src["url"], src.get("filter_keywords", []))
            for idx, lk in enumerate(links):
                raw_text = ""
                attachments: List[Dict[str, str]] = []
                chem_positions: List[Dict[str, Any]] = []
                # 只对前 6 条高相关公告进详情页抽附件，控制耗时
                if fetch_details and idx < 6 and any(k in lk["title"] for k in ("合肥", "肥西", "肥东", "巢湖", "长丰", "化学", "新任教师", "大纲", "招聘公告")):
                    raw_text, attachments = _fetch_detail_and_attachments(
                        lk["url"], "http", src.get("encoding", "utf-8")
                    )
                    if attachments:
                        chem_positions = extract_chem_positions_from_attachments(attachments)
                items.append(
                    {
                        "title": lk["title"],
                        "url": lk["url"],
                        "published_at": lk["published_at"],
                        "source_id": src["id"],
                        "source_name": src["name"],
                        "source_tier": src["tier"],
                        "region": src.get("region", "合肥全市"),
                        "raw_text": raw_text,
                        "attachments": attachments,
                        "chem_positions": chem_positions,
                    }
                )
            health.append(
                {
                    "source_id": src["id"],
                    "source_name": src["name"],
                    "source_tier": src["tier"],
                    "status": "ok" if links else "warn",
                    "items_found": len(links),
                    "message": f"HTTP 直连成功，匹配 {len(links)} 条" if links else "页面可达但本次未匹配到招考关键词",
                }
            )
        except Exception as e:
            health.append(
                {
                    "source_id": src["id"],
                    "source_name": src["name"],
                    "source_tier": src["tier"],
                    "status": "error",
                    "items_found": 0,
                    "message": f"{type(e).__name__}: {str(e)[:120]}",
                }
            )

    # 2. Stealth Playwright 源（绕过合肥政务云 521）
    if pw_sources:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                ctx = browser.new_context(
                    ignore_https_errors=True,
                    user_agent=UA,
                    viewport={"width": 1440, "height": 900},
                    locale="zh-CN",
                )
                ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
                page = ctx.new_page()

                for src in pw_sources:
                    try:
                        page.goto(src["url"], wait_until="load", timeout=18000)
                        page.wait_for_timeout(2200)
                        html = page.content()
                        links = _extract_links_from_html(html, src["url"], src.get("filter_keywords", []))
                        for idx, lk in enumerate(links):
                            raw_text = ""
                            attachments = []
                            chem_positions = []
                            if fetch_details and idx < 4 and (
                                src["id"] == "hf_jszp"
                                or any(k in lk["title"] for k in ("教师", "招聘", "化学", "公告", "岗位", "复审", "面试"))
                            ):
                                raw_text, attachments = _fetch_detail_and_attachments(
                                    lk["url"], "playwright", "utf-8", pw_page=page
                                )
                                if attachments:
                                    chem_positions = extract_chem_positions_from_attachments(attachments)
                            items.append(
                                {
                                    "title": lk["title"],
                                    "url": lk["url"],
                                    "published_at": lk["published_at"],
                                    "source_id": src["id"],
                                    "source_name": src["name"],
                                    "source_tier": src["tier"],
                                    "region": src.get("region", "合肥全市"),
                                    "raw_text": raw_text,
                                    "attachments": attachments,
                                    "chem_positions": chem_positions,
                                }
                            )
                        health.append(
                            {
                                "source_id": src["id"],
                                "source_name": src["name"],
                                "source_tier": src["tier"],
                                "status": "ok" if links else "warn",
                                "items_found": len(links),
                                "message": f"Playwright 抓取成功，匹配 {len(links)} 条" if links else "页面已加载，当前无新增招考条目",
                            }
                        )
                    except Exception as e:
                        health.append(
                            {
                                "source_id": src["id"],
                                "source_name": src["name"],
                                "source_tier": src["tier"],
                                "status": "error",
                                "items_found": 0,
                                "message": f"Playwright 失败: {str(e)[:120]}",
                            }
                        )
                browser.close()
        except Exception as e:
            for src in pw_sources:
                health.append(
                    {
                        "source_id": src["id"],
                        "source_name": src["name"],
                        "source_tier": src["tier"],
                        "status": "error",
                        "items_found": 0,
                        "message": f"Playwright 初始化失败: {str(e)[:120]}",
                    }
                )

    return items, health
