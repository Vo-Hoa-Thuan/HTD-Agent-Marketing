"""Playwright UI Verification for A6API 10-Key Management Panel (V2.1)."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    page_errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        page.goto("http://127.0.0.1:5173/", wait_until="networkidle", timeout=30000)
        page.get_by_role("button", name="11. Trung tâm kết nối").click()
        page.wait_for_timeout(1200)

        body_text = page.locator("body").inner_text()
        has_all_10_slots = all(f"A6-{i:02d}" in body_text for i in range(1, 11))
        has_metering_note = "Ước tính theo lượt dùng trong HTD Office" in body_text
        has_local_badge = "Đang dùng Local" in body_text

        # Test batch modal open/cancel
        page.get_by_role("button", name="Nhập nhiều khóa").click()
        page.wait_for_timeout(400)
        batch_open = page.get_by_role("button", name="Lưu hàng loạt").is_visible()
        page.get_by_role("button", name="Hủy").click()
        page.wait_for_timeout(300)

        # Scroll to A6API panel and screenshot desktop
        page.locator("text=A6API — Quản lý 10 khóa dùng chung").scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        page.screenshot(path=str(LOGS_DIR / "ui_a6api_10_slots.png"), full_page=True)

        # Narrow viewport check (768x900)
        page.set_viewport_size({"width": 768, "height": 900})
        page.wait_for_timeout(400)
        page.screenshot(path=str(LOGS_DIR / "ui_a6api_narrow.png"), full_page=True)

        # UI-08: Verify no secrets in localStorage or sessionStorage
        ls = page.evaluate("() => JSON.stringify(localStorage)")
        ss = page.evaluate("() => JSON.stringify(sessionStorage)")
        assert "sk-" not in ls and "sk-" not in ss

        browser.close()

    print(
        json.dumps(
            {
                "status": "PASS" if (has_all_10_slots and has_metering_note and has_local_badge and batch_open and not page_errors) else "FAIL",
                "has_all_10_slots": has_all_10_slots,
                "has_metering_note": has_metering_note,
                "has_local_badge": has_local_badge,
                "batch_modal_open": batch_open,
                "page_errors": page_errors,
                "screenshots": [
                    str(LOGS_DIR / "ui_a6api_10_slots.png"),
                    str(LOGS_DIR / "ui_a6api_narrow.png"),
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
