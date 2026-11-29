"""P2 报名季实时竞争比追踪器：解析官方报名情况表（每日11:00/17:00公布），计算全部化学岗精确报录比并留存每日快照。"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SNAP_DIR = ROOT_DIR / "data" / "reg_snapshots"
LATEST_REG_PATH = ROOT_DIR / "data" / "latest_registration_stats.json"


def fetch_registration_stats(page_url: str = "https://hfjszp.hfjyyun.net.cn/jszkw/iexam/txmanage/TxGgAction/toTxGg.do?selectOptionValue=43") -> Dict[str, Any]:
    """抓取官方报名情况页面，解析全部化学岗（含高中化学/高中化学实验员/初中化学）的实时报名与缴费竞争比。"""
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(k, None)

    from playwright.sync_api import sync_playwright

    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
        ctx = b.new_context(ignore_https_errors=True)
        pg = ctx.new_page()
        pg.goto(page_url, wait_until="load", timeout=18000)
        pg.wait_for_timeout(1500)
        body_text = pg.inner_text("body")
        m_title = re.search(r"(报名情况[^\n]+)", body_text)
        m_pub = re.search(r"发布时间[：:]\s*([0-9\-:\s]+)", body_text)
        raw_rows = pg.eval_on_selector_all(
            "tr",
            """trs => trs.map(tr => Array.from(tr.querySelectorAll('td,th')).map(c => c.innerText.trim())).filter(r => r.length >= 6 && r.some(x => x.includes('化学')))""",
        )
        b.close()

    parsed: List[Dict[str, Any]] = []
    for r in raw_rows:
        try:
            school, code, post = r[0], r[1], r[2]
            quota = int(re.sub(r"\D", "", r[3]) or "0")
            submitted = int(re.sub(r"\D", "", r[4]) or "0")
            passed = int(re.sub(r"\D", "", r[5]) or "0")
            paid = int(re.sub(r"\D", "", r[6]) or "0") if len(r) > 6 else passed
            ratio = round(paid / quota, 1) if quota > 0 else 0.0
            parsed.append(
                {
                    "school": school,
                    "code": code,
                    "post": post,
                    "quota": quota,
                    "submitted": submitted,
                    "passed": passed,
                    "paid": paid,
                    "ratio": ratio,
                    "ratio_label": f"{ratio:.1f}:1",
                }
            )
        except Exception:
            continue

    result = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "source_title": m_title.group(1).strip() if m_title else "官方报名情况统计",
        "published_at": m_pub.group(1).strip() if m_pub else "",
        "source_url": page_url,
        "total_chem_positions": len(parsed),
        "positions": parsed,
    }
    LATEST_REG_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    snap_file = SNAP_DIR / f"{datetime.now().strftime('%Y-%m-%d_%H%M')}.json"
    snap_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    data = fetch_registration_stats()
    print(f"已解析 {data['total_chem_positions']} 条官方化学岗报名数据（{data['source_title']}）")
