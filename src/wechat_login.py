"""免 Docker 微信读书一键扫码登录工具：运行一次，扫 3 秒码，永久保存本地 Cookie 供每日定时拉取指定公众号文章。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SESSION_PATH = ROOT_DIR / "data" / ".wechat_session.json"


def main() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("请使用 /opt/homebrew/bin/python3 运行本脚本")
        sys.exit(1)

    print("正在打开微信读书登录窗口（免 Docker，仅需微信扫一次码）...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        ctx = browser.new_context(viewport={"width": 1100, "height": 760})
        page = ctx.new_page()
        page.goto("https://weread.qq.com/", wait_until="domcontentloaded")
        print("👉 请在弹出的窗口中点击右上角「登录」，用微信扫码确认登录。")
        print("👉 顺便可在微信读书里关注：合肥市教育局发布、合肥本地宝、正说教师、师出教育、合肥华图教师 等公众号。")
        print("👉 登录成功后，脚本会自动检测并保存凭证（最长等待 180 秒）...")

        saved = False
        for _ in range(90):
            page.wait_for_timeout(2000)
            cookies = ctx.cookies("https://weread.qq.com")
            cmap = {c["name"]: c["value"] for c in cookies}
            if cmap.get("wr_vid") and cmap.get("wr_skey"):
                SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
                SESSION_PATH.write_text(
                    json.dumps(
                        {
                            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "cookies": cmap,
                            "mp_book_ids": [],
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                print(f"✅ 登录成功！凭证已保存至：{SESSION_PATH}")
                saved = True
                break

        browser.close()
        if not saved:
            print("⚠️ 等待超时未检测到登录态，请重试。")
            sys.exit(1)


if __name__ == "__main__":
    main()
