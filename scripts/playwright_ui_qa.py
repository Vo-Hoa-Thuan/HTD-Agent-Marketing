"""Standalone Playwright Chrome UI Acceptance Test for HTD AI Marketing Office (Task 08)."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    console_errors = []
    page_errors = []
    tabs_tested = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5173/", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(LOGS_DIR / "ui_overview_3d.png"))

        # Test Eco Mode & 2D Mode toggles
        page.get_by_role("button", name="Chuẩn: 30 FPS").click()
        page.wait_for_timeout(400)
        eco_active = page.get_by_role("button", name="Eco: 15 FPS").is_visible()

        page.get_by_role("button", name="Chế độ 3D: BẬT").click()
        page.wait_for_timeout(400)
        mode_2d_active = page.get_by_role("button", name="Chế độ 2D (Tiết kiệm)").is_visible()
        page.get_by_role("button", name="Chế độ 2D (Tiết kiệm)").click()
        page.wait_for_timeout(400)

        # Click through all 14 navigation tabs
        nav_buttons = page.locator("aside.sidebar button.nav-btn")
        count = nav_buttons.count()
        for i in range(count):
            btn = nav_buttons.nth(i)
            label = btn.inner_text().strip()
            btn.click()
            page.wait_for_timeout(350)
            tabs_tested.append(label)

            if "5. Kanban" in label:
                cb = page.locator("input[type='checkbox']")
                if cb.count() > 0:
                    cb.first.click()
                    page.wait_for_timeout(400)
                page.screenshot(path=str(LOGS_DIR / "ui_kanban_qa.png"))

            if "11. Trung tâm kết nối" in label:
                page.get_by_role("button", name="Xác thực Google OAuth").click()
                page.wait_for_timeout(500)
                page.screenshot(path=str(LOGS_DIR / "ui_connectors.png"))

        browser.close()

    print(
        json.dumps(
            {
                "status": "PASS" if not page_errors and count == 14 else "FAIL",
                "tabs_count": count,
                "tabs_tested": tabs_tested,
                "eco_mode_toggle": eco_active,
                "mode_2d_toggle": mode_2d_active,
                "console_errors": console_errors,
                "page_errors": page_errors,
                "screenshots": [
                    str(LOGS_DIR / "ui_overview_3d.png"),
                    str(LOGS_DIR / "ui_kanban_qa.png"),
                    str(LOGS_DIR / "ui_connectors.png"),
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
