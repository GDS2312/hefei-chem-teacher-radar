"""主采集与发布管线：一键完成 官网抓取 -> 微信双路抓取 -> 排雷打分 -> 入库 -> 构建静态站 -> Obsidian日报 -> 飞书红灯推送。"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.collectors.official import _fetch_detail_and_attachments, collect_official_sources
from src.collectors.attachment_parser import extract_chem_positions_from_attachments
from src.collectors.wechat import collect_wechat_sources
from src.db import (
    get_all_items,
    get_consecutive_error_sources,
    get_latest_health,
    get_unpushed_red_items,
    init_db,
    mark_pushed_feishu,
    record_health,
    record_run,
    upsert_item,
)
from src.processor.matcher import evaluate_item, load_profile
from src.publisher.build_site import build_static_site
from src.publisher.feishu import send_feishu_alert
from src.publisher.obsidian_sync import sync_daily_report_to_obsidian


def load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def run_pipeline(mode: str = "daily", skip_wechat: bool = False, skip_push: bool = False) -> None:
    load_dotenv(ROOT_DIR / ".env")
    init_db()
    run_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    sources_cfg = yaml.safe_load((ROOT_DIR / "config" / "sources.yaml").read_text(encoding="utf-8"))
    profile = load_profile()

    print(f"[{run_at}] 开始巡检（mode={mode}）...", flush=True)

    # 1. T1 官网 + T3 汇总网
    official_items, official_health = collect_official_sources(
        sources_cfg.get("official_sources", []),
        fetch_details=True,
    )
    print(f"  官网/聚合网采集完成：{len(official_items)} 条原始记录", flush=True)

    # 2. T2 公众号（WeWe-RSS + opencli）
    wechat_items, wechat_health = ([], [])
    if not skip_wechat:
        wechat_items, wechat_health = collect_wechat_sources(sources_cfg.get("wechat_sources", {}))
        print(f"  公众号双路采集完成：{len(wechat_items)} 条原始记录", flush=True)

    # 3. 写入健康表
    all_health = official_health + wechat_health
    for h in all_health:
        record_health(
            run_at=run_at,
            source_id=h["source_id"],
            source_name=h["source_name"],
            source_tier=h["source_tier"],
            status=h["status"],
            items_found=h["items_found"],
            message=h["message"],
        )

    # 4. 排雷评估 + 强制对首页 urgent/notice 空正文条目补抓详情页（确保 6 要素白话卡片精准）+ 去重入库
    raw_items = official_items + wechat_items
    new_count = 0
    red_new = 0
    yellow_new = 0
    for raw in raw_items:
        evaluated = evaluate_item(raw, profile)
        if evaluated["level"] in ("urgent", "notice") and not evaluated.get("raw_text"):
            enc = "gb18030" if any(d in raw["url"] for d in ("huatu.com", "ahteacher.com", "hfpta.com")) else "utf-8"
            body, atts, d_date = _fetch_detail_and_attachments(raw["url"], "http", enc)
            if body:
                raw["raw_text"] = body
                if d_date and not raw.get("published_at"):
                    raw["published_at"] = d_date
                if atts:
                    raw["attachments"] = atts
                    raw["chem_positions"] = extract_chem_positions_from_attachments(atts, referer=raw["url"])
                evaluated = evaluate_item(raw, profile)
        is_new = upsert_item(evaluated)
        if is_new:
            new_count += 1
            if evaluated["level"] == "urgent":
                red_new += 1
            elif evaluated["level"] == "notice":
                yellow_new += 1

    record_run(
        run_at=run_at,
        mode=mode,
        total_fetched=len(raw_items),
        new_items=new_count,
        red_count=red_new,
        yellow_count=yellow_new,
    )
    print(f"  入库完成：新增 {new_count} 条（紧急 {red_new} / 重点通知 {yellow_new}）", flush=True)

    # 5. 构建静态站
    out_html = build_static_site(mode=mode)
    print(f"  静态站已构建：{out_html}")

    # 6. 同步每日简报到 Obsidian
    site_url = os.environ.get("PUBLIC_SITE_URL", "https://gds2312.github.io/hefei-chem-teacher-radar/")
    obs_path = sync_daily_report_to_obsidian(get_all_items(200), get_latest_health(), site_url)
    if obs_path:
        print(f"  Obsidian 日报已同步：{obs_path}")

    # 7. 飞书红灯推送（P3 告警防抖：同一信源连续 2 次失败才告警）
    if not skip_push:
        unpushed_red = get_unpushed_red_items()
        err_sources = get_consecutive_error_sources(min_streak=2)
        sent = send_feishu_alert(unpushed_red, err_sources)
        if sent:
            mark_pushed_feishu([i["id"] for i in unpushed_red])
            print(f"  飞书已推送：{len(unpushed_red)} 条红灯 / {len(err_sources)} 条信源告警")
        else:
            print("  飞书未发送（未配置 Webhook 或无新红灯；卡片预览见 data/feishu_preview.json）")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="合肥高中化学教师考编每日情报雷达")
    parser.add_argument("--mode", default=os.environ.get("RADAR_MODE", "daily"), choices=["daily", "sprint"])
    parser.add_argument("--skip-wechat", action="store_true")
    parser.add_argument("--skip-push", action="store_true")
    args = parser.parse_args()
    run_pipeline(mode=args.mode, skip_wechat=args.skip_wechat, skip_push=args.skip_push)
