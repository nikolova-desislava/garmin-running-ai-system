"""Browser profile smoke test against the synthetic workspace fixture on :8766.

Start: streamlit run tests/fixtures/training_workspace_app.py --server.port 8766
No personal data, application DB connections or paid calls; the fixture blocks them.
"""

import re

from playwright.sync_api import expect, sync_playwright


def run():
    expect.set_options(timeout=20000)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(slow_mo=150)
        try:
            for zone in ("Europe/Berlin", "America/Los_Angeles", "Asia/Tokyo"):
                context = browser.new_context(timezone_id=zone, viewport={"width": 1400, "height": 1000})
                try:
                    page = context.new_page()
                    page.set_default_timeout(20000)
                    page.goto("http://127.0.0.1:8766")
                    expect(page.get_by_text("Synthetic browser test only", exact=True)).to_be_visible()
                    page.get_by_role("button", name="Reset synthetic test data", exact=True).click()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    expect(page.get_by_text(re.compile(r"Test reset: \d+"))).to_be_visible()
                    profile_radio = page.get_by_role("radio", name="Profile", exact=True)
                    profile_radio.click()
                    expect(page.get_by_role("heading", name="Profile", exact=True)).to_be_visible()
                    page.get_by_text("Edit baseline and commitments", exact=True).click()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    mileage = page.get_by_role("spinbutton", name="Average weekly mileage · last 3 weeks", exact=True)
                    expect(mileage).to_have_value("")
                    mileage.fill("18.5")
                    page.get_by_role("spinbutton", name="Longest run · last 4 weeks (km)", exact=True).fill("8")
                    benchmark = page.get_by_role("combobox", name="Distance", exact=True)
                    benchmark.click()
                    benchmark.press("ArrowDown")
                    benchmark.press("Enter")
                    page.get_by_role("textbox", name="Finish time", exact=True).fill("25:30")
                    page.get_by_role("textbox", name="Name", exact=True).fill("Synthetic class")
                    page.get_by_role("button", name="Save profile", exact=True).click()
                    page.get_by_role("radio", name="Profile", exact=True).click()
                    expect(page.get_by_text("18.5 km", exact=False)).to_be_visible()
                    page.reload()
                    page.get_by_role("radio", name="Profile", exact=True).click()
                    expect(page.get_by_text("18.5 km", exact=False)).to_be_visible()
                    page.get_by_role("button", name="Edit baseline and commitments", exact=True).click()
                    expect(mileage).to_have_value("18.50")
                    expect(page.get_by_role("spinbutton", name="Longest run · last 4 weeks (km)", exact=True)).to_have_value("8.00")
                    expect(page.get_by_role("textbox", name="Finish time", exact=True)).to_have_value("0:25:30")
                    distance = page.get_by_role("combobox", name="Distance", exact=True)
                    distance.click()
                    distance.press("Home")
                    distance.press("Enter")
                    page.get_by_role("button", name="Save profile", exact=True).click()
                    page.get_by_role("radio", name="Profile", exact=True).click()
                    expect(page.get_by_text("18.5 km", exact=False)).to_be_visible()
                    expect(page.get_by_test_id("stException")).to_have_count(0)
                    print(f"Profile baseline/PR/commitment save and reload passed: {zone}", flush=True)
                finally:
                    context.close()
        finally:
            browser.close()


if __name__ == "__main__":
    run()
