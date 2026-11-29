"""静态站构建器：打包四层聚焦数据、当前备考阶段、长期原则与 2026 官方核准参谋库。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import yaml

from src.db import get_all_items, get_latest_health

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
TEMPLATE_PATH = ROOT_DIR / "web" / "template.html"
PROFILE_PATH = ROOT_DIR / "config" / "profile.yaml"
SOURCES_PATH = ROOT_DIR / "config" / "sources.yaml"
HIST_PATH = ROOT_DIR / "data" / "historical_2026.json"
DOCS_DIR = ROOT_DIR / "docs"


def _detect_current_phase(profile: Dict[str, Any]) -> Dict[str, str]:
    month = datetime.now().month
    for ph in profile.get("prep_phases", []):
        if month in (ph.get("months") or []):
            return {"name": ph.get("name", ""), "action": ph.get("action", "")}
    return {"name": "常规备考期", "action": "按计划推进学科专业知识与教综复习。"}


def build_static_site(mode: str = "daily") -> Path:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    profile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
    sources = yaml.safe_load(SOURCES_PATH.read_text(encoding="utf-8"))
    historical = json.loads(HIST_PATH.read_text(encoding="utf-8")) if HIST_PATH.exists() else {}

    payload: Dict[str, Any] = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "mode": mode,
        "candidate": profile.get("candidate", {}),
        "current_phase": _detect_current_phase(profile),
        "long_term_principles": profile.get("long_term_principles", []),
        "milestones": profile.get("milestones_2027", []),
        "items": get_all_items(limit=400),
        "health": get_latest_health(),
        "historical": historical,
        "wechat_accounts": sources.get("wechat_sources", {}).get("target_accounts", []),
    }

    (DOCS_DIR / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = tpl.replace("__INLINE_DATA_PLACEHOLDER__", safe_json)

    out_html = DOCS_DIR / "index.html"
    out_html.write_text(html, encoding="utf-8")
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")
    return out_html
