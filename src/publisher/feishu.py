"""飞书群自定义机器人推送模块：仅在出现红灯重要公告或核心信源异常时推送交互卡片。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
PREVIEW_PATH = ROOT_DIR / "data" / "feishu_preview.json"


def _gen_sign(timestamp: str, secret: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def build_feishu_card(
    red_items: List[Dict[str, Any]],
    error_sources: List[Dict[str, Any]],
    site_url: str,
) -> Dict[str, Any]:
    elements: List[Dict[str, Any]] = []

    if red_items:
        lines = []
        for idx, it in enumerate(red_items[:8], 1):
            stars = "⭐" * int(it.get("comfort_stars") or 0)
            chem_badge = f"｜化学岗 {it['chem_count']} 条" if it.get("chem_count") else ""
            ddl = f"｜⏰ {it['deadline_label']} {it['deadline']}" if it.get("deadline") else ""
            lines.append(
                f"**{idx}. [{it['region']}] {it['title']}** {stars}{chem_badge}{ddl}\n"
                f"   - {it.get('summary', '')}\n"
                f"   - 资格核验：{it.get('eligibility_reason', '')} ｜ [查看原文]({it['url']})"
            )
        elements.append({"tag": "markdown", "content": "\n\n".join(lines)})

    if error_sources:
        err_lines = [f"- ⚠️ **{s['source_name']}**：{s['message']}" for s in error_sources[:6]]
        elements.append({"tag": "hr"})
        elements.append(
            {
                "tag": "markdown",
                "content": "**信源健康告警（防漏检提示）**\n" + "\n".join(err_lines),
            }
        )

    elements.append(
        {
            "tag": "action",
            "actions": [
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "打开合肥化学考编雷达网站"},
                    "type": "primary",
                    "url": site_url,
                }
            ],
        }
    )

    header_title = (
        f"🔴 合肥化学考编雷达：发现 {len(red_items)} 条重要公告"
        if red_items
        else f"⚠️ 合肥化学考编雷达：{len(error_sources)} 个信源需检查"
    )
    header_color = "red" if red_items else "orange"

    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": header_title},
                "template": header_color,
            },
            "elements": elements,
        },
    }


def send_feishu_alert(
    red_items: List[Dict[str, Any]],
    error_sources: List[Dict[str, Any]],
) -> bool:
    """推送飞书卡片；若尚未填写 FEISHU_WEBHOOK_URL，则保存预览 JSON 供查验。"""
    if not red_items and not error_sources:
        return False

    webhook = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()
    secret = os.environ.get("FEISHU_WEBHOOK_SECRET", "").strip()
    site_url = os.environ.get("PUBLIC_SITE_URL", "https://gds2312.github.io/hefei-chem-teacher-radar/")

    payload = build_feishu_card(red_items, error_sources, site_url)
    PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
    PREVIEW_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if not webhook:
        return False

    if secret:
        ts = str(int(time.time()))
        payload["timestamp"] = ts
        payload["sign"] = _gen_sign(ts, secret)

    req = urllib.request.Request(
        webhook,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="ignore"))
            return body.get("code", 0) == 0 or body.get("StatusCode", 0) == 0
    except Exception:
        return False
