"""静态站构建器：读取 SQLite + 历史参谋库 + 配置文件，生成可直接部署到 GitHub Pages 的 docs/index.html。"""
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


def build_static_site(mode: str = "daily") -> Path:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    profile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
    sources = yaml.safe_load(SOURCES_PATH.read_text(encoding="utf-8"))
    historical = json.loads(HIST_PATH.read_text(encoding="utf-8")) if HIST_PATH.exists() else {}

    payload: Dict[str, Any] = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "mode": mode,
        "milestones": profile.get("milestones_2027", []),
        "items": get_all_items(limit=300),
        "health": get_latest_health(),
        "historical": historical,
        "wechat_accounts": sources.get("wechat_sources", {}).get("wewe_rss", {}).get("target_accounts", []),
    }

    (DOCS_DIR / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    # 防止 </script> 破坏内联 JSON
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = tpl.replace("__INLINE_DATA_PLACEHOLDER__", safe_json)

    out_html = DOCS_DIR / "index.html"
    out_html.write_text(html, encoding="utf-8")
    # GitHub Pages 禁用 Jekyll 处理
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")
    return out_html
