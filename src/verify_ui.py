"""真实视口截图验收脚本：按 PC(1470x790) 与 手机(390x844) 逐页截图检查。"""
from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
INDEX_URL = (ROOT / "docs" / "index.html").as_uri()
OUT_DIR = ROOT / "logs" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # 1. PC 真实视口 1470x790
        ctx_pc = browser.new_context(viewport={"width": 1470, "height": 790}, device_scale_factor=2)
        page = ctx_pc.new_page()
        page.goto(INDEX_URL, wait_until="load")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT_DIR / "pc_01_radar.png"))

        page.click('button[data-tab="advisor"]')
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT_DIR / "pc_02_advisor.png"))

        page.click('button[data-tab="health"]')
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT_DIR / "pc_03_health.png"))
        ctx_pc.close()

        # 2. 手机视口 390x844
        ctx_mb = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        page_m = ctx_mb.new_page()
        page_m.goto(INDEX_URL, wait_until="load")
        page_m.wait_for_timeout(800)
        page_m.screenshot(path=str(OUT_DIR / "mobile_01_radar.png"))
        ctx_mb.close()

        browser.close()
    print("SCREENSHOTS_SAVED:", OUT_DIR)


if __name__ == "__main__":
    main()
