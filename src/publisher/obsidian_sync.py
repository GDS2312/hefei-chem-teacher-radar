"""同步每日合肥化学考情简报到 Obsidian 个人生活系统。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

OBSIDIAN_DAILY_DIR = Path.home() / (
    "Library/Mobile Documents/iCloud~md~obsidian/Documents/手机同步仓库/个人生活系统/合肥教师考编/每日考情"
)


def sync_daily_report_to_obsidian(
    items: List[Dict[str, Any]],
    health: List[Dict[str, Any]],
    site_url: str,
) -> Path | None:
    if not OBSIDIAN_DAILY_DIR.parent.exists():
        return None
    OBSIDIAN_DAILY_DIR.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    out_path = OBSIDIAN_DAILY_DIR / f"{today}.md"

    red = [i for i in items if i["level"] == "red"]
    yellow = [i for i in items if i["level"] == "yellow"]
    ok_cnt = sum(1 for h in health if h["status"] == "ok")

    lines = [
        f"# 合肥高中化学教师考编日报（{today}）",
        "",
        f"> 更新时间：{now} ｜ 在线看板：{site_url} ｜ 信源正常：{ok_cnt}/{len(health)}",
        "",
        f"- 🔴 紧急/重点正式编公告：**{len(red)}** 条",
        f"- 🟡 关注动态（政策/D类/编外）：**{len(yellow)}** 条",
        "",
    ]

    if red:
        lines.append("## 🔴 紧急与重点行动")
        lines.append("")
        for it in red[:15]:
            stars = "⭐" * int(it.get("comfort_stars") or 0)
            lines.append(f"### [{it['region']}] {it['title']} {stars}")
            lines.append(f"- **来源**：{it['source_name']}（{it['published_at']}）")
            lines.append(f"- **资格核验**：{it.get('eligibility_reason', '')}")
            lines.append(f"- **白话结论**：{it.get('summary', '')}")
            if it.get("deadline"):
                lines.append(f"- **关键截止**：{it['deadline_label']} `{it['deadline']}`")
            lines.append(f"- **原文链接**：{it['url']}")
            lines.append("")

    if yellow:
        lines.append("## 🟡 重点关注动态")
        lines.append("")
        for it in yellow[:20]:
            lines.append(
                f"- **[{it['region']}]** [{it['title']}]({it['url']}) — {it.get('summary', '')}（{it['source_name']}，{it['published_at']}）"
            )
        lines.append("")

    lines.append("## 📡 今日信源健康状态")
    lines.append("")
    lines.append("| 信源 | 层级 | 状态 | 命中数 | 说明 |")
    lines.append("|---|---|---|---|---|")
    for h in health:
        icon = {"ok": "🟢", "warn": "🟡", "error": "🔴"}.get(h["status"], "⚪")
        lines.append(f"| {h['source_name']} | {h['source_tier']} | {icon} {h['status']} | {h['items_found']} | {h['message']} |")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
