"""SQLite 存储层：管理公告条目、解析出的化学岗位、信源健康日志和每日简报。"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = ROOT_DIR / "data" / "radar.db"


def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dedup_key TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_name TEXT NOT NULL,
                source_tier TEXT NOT NULL,
                region TEXT DEFAULT '合肥全市',
                published_at TEXT DEFAULT '',
                fetched_at TEXT NOT NULL,
                raw_text TEXT DEFAULT '',
                summary TEXT DEFAULT '',
                level TEXT DEFAULT 'green',          -- red | yellow | green | folded
                category TEXT DEFAULT 'formal',      -- formal | d_class | contract | policy | info
                eligibility TEXT DEFAULT 'check',    -- eligible | excluded | check
                eligibility_reason TEXT DEFAULT '',
                comfort_tier TEXT DEFAULT 'normal',  -- tier1 | tier2 | tier3 | warning | normal
                comfort_stars INTEGER DEFAULT 0,
                comfort_note TEXT DEFAULT '',
                deadline TEXT DEFAULT '',            -- YYYY-MM-DD
                deadline_label TEXT DEFAULT '',
                chem_count INTEGER DEFAULT 0,
                chem_positions_json TEXT DEFAULT '[]',
                attachments_json TEXT DEFAULT '[]',
                score INTEGER DEFAULT 0,
                pushed_feishu INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS source_health (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_name TEXT NOT NULL,
                source_tier TEXT NOT NULL,
                status TEXT NOT NULL,                -- ok | warn | error
                items_found INTEGER DEFAULT 0,
                message TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                total_fetched INTEGER DEFAULT 0,
                new_items INTEGER DEFAULT 0,
                red_count INTEGER DEFAULT 0,
                yellow_count INTEGER DEFAULT 0,
                notes TEXT DEFAULT ''
            );
            """
        )


def upsert_item(item: Dict[str, Any], db_path: Path = DB_PATH) -> bool:
    """插入新条目；若已存在则更新摘要/化学岗位等增量字段。返回是否为本次新增。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT id, pushed_feishu FROM items WHERE dedup_key = ?",
            (item["dedup_key"],),
        ).fetchone()
        chem_json = json.dumps(item.get("chem_positions", []), ensure_ascii=False)
        att_json = json.dumps(item.get("attachments", []), ensure_ascii=False)

        if row is None:
            conn.execute(
                """
                INSERT INTO items (
                    dedup_key, title, url, source_id, source_name, source_tier, region,
                    published_at, fetched_at, raw_text, summary, level, category,
                    eligibility, eligibility_reason, comfort_tier, comfort_stars, comfort_note,
                    deadline, deadline_label, chem_count, chem_positions_json, attachments_json,
                    score, pushed_feishu
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    item["dedup_key"],
                    item["title"],
                    item["url"],
                    item["source_id"],
                    item["source_name"],
                    item["source_tier"],
                    item.get("region", "合肥全市"),
                    item.get("published_at", ""),
                    now,
                    item.get("raw_text", "")[:12000],
                    item.get("summary", ""),
                    item.get("level", "green"),
                    item.get("category", "info"),
                    item.get("eligibility", "check"),
                    item.get("eligibility_reason", ""),
                    item.get("comfort_tier", "normal"),
                    item.get("comfort_stars", 0),
                    item.get("comfort_note", ""),
                    item.get("deadline", ""),
                    item.get("deadline_label", ""),
                    item.get("chem_count", 0),
                    chem_json,
                    att_json,
                    item.get("score", 0),
                ),
            )
            return True

        # 已存在则只刷新解析更丰富的字段
        conn.execute(
            """
            UPDATE items
            SET summary = CASE WHEN length(?) > length(summary) THEN ? ELSE summary END,
                level = ?,
                category = ?,
                eligibility = ?,
                eligibility_reason = ?,
                comfort_tier = ?,
                comfort_stars = ?,
                comfort_note = ?,
                deadline = CASE WHEN ? != '' THEN ? ELSE deadline END,
                deadline_label = CASE WHEN ? != '' THEN ? ELSE deadline_label END,
                chem_count = CASE WHEN ? > chem_count THEN ? ELSE chem_count END,
                chem_positions_json = CASE WHEN length(?) > length(chem_positions_json) THEN ? ELSE chem_positions_json END,
                score = ?
            WHERE id = ?
            """,
            (
                item.get("summary", ""),
                item.get("summary", ""),
                item.get("level", "green"),
                item.get("category", "info"),
                item.get("eligibility", "check"),
                item.get("eligibility_reason", ""),
                item.get("comfort_tier", "normal"),
                item.get("comfort_stars", 0),
                item.get("comfort_note", ""),
                item.get("deadline", ""),
                item.get("deadline", ""),
                item.get("deadline_label", ""),
                item.get("deadline_label", ""),
                item.get("chem_count", 0),
                item.get("chem_count", 0),
                chem_json,
                chem_json,
                item.get("score", 0),
                row["id"],
            ),
        )
        return False


def record_health(
    run_at: str,
    source_id: str,
    source_name: str,
    source_tier: str,
    status: str,
    items_found: int,
    message: str = "",
    db_path: Path = DB_PATH,
) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO source_health (run_at, source_id, source_name, source_tier, status, items_found, message)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (run_at, source_id, source_name, source_tier, status, items_found, message[:300]),
        )


def record_run(
    run_at: str,
    mode: str,
    total_fetched: int,
    new_items: int,
    red_count: int,
    yellow_count: int,
    notes: str = "",
    db_path: Path = DB_PATH,
) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO runs (run_at, mode, total_fetched, new_items, red_count, yellow_count, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (run_at, mode, total_fetched, new_items, red_count, yellow_count, notes),
        )


def get_all_items(limit: int = 300, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM items
            ORDER BY
                CASE level
                    WHEN 'urgent' THEN 1
                    WHEN 'notice' THEN 2
                    WHEN 'reference' THEN 3
                    WHEN 'history' THEN 4
                    WHEN 'other' THEN 5
                    ELSE 6
                END,
                published_at DESC,
                score DESC,
                id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["chem_positions"] = json.loads(d.pop("chem_positions_json") or "[]")
        d["attachments"] = json.loads(d.pop("attachments_json") or "[]")
        result.append(d)
    return result


def get_latest_health(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        last = conn.execute("SELECT MAX(run_at) AS t FROM source_health").fetchone()
        if not last or not last["t"]:
            return []
        rows = conn.execute(
            "SELECT * FROM source_health WHERE run_at = ? ORDER BY source_tier, source_name",
            (last["t"],),
        ).fetchall()
    return [dict(r) for r in rows]


def get_consecutive_error_sources(min_streak: int = 2, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    """P3 告警防抖：仅返回最近连续 min_streak 次巡检均为 error 的信源，避免偶发抖动误报。"""
    with get_conn(db_path) as conn:
        runs = [r["run_at"] for r in conn.execute("SELECT DISTINCT run_at FROM source_health ORDER BY run_at DESC LIMIT ?", (min_streak,)).fetchall()]
        if len(runs) < min_streak:
            return []
        q = ",".join("?" for _ in runs)
        rows = conn.execute(
            f"""
            SELECT source_id, source_name, source_tier, MAX(message) AS message, COUNT(*) AS err_cnt
            FROM source_health
            WHERE run_at IN ({q}) AND status = 'error'
            GROUP BY source_id, source_name, source_tier
            HAVING COUNT(*) >= ?
            """,
            (*runs, min_streak),
        ).fetchall()
    return [dict(r) for r in rows]


def get_unpushed_red_items(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE level = 'urgent' AND pushed_feishu = 0 ORDER BY score DESC"
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["chem_positions"] = json.loads(d.pop("chem_positions_json") or "[]")
        d["attachments"] = json.loads(d.pop("attachments_json") or "[]")
        result.append(d)
    return result


def mark_pushed_feishu(item_ids: List[int], db_path: Path = DB_PATH) -> None:
    if not item_ids:
        return
    with get_conn(db_path) as conn:
        q = ",".join("?" for _ in item_ids)
        conn.execute(f"UPDATE items SET pushed_feishu = 1 WHERE id IN ({q})", item_ids)
