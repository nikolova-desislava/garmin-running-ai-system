"""Browser profile smoke test against the synthetic workspace fixture on :8766.

Start: streamlit run tests/fixtures/training_workspace_app.py --server.port 8766
No personal data, application DB connections or paid calls; the fixture blocks them.
"""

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
                    page.get_by_role("button", name="Recovery check-in", exact=True).click()
                    page.get_by_text("Low", exact=True).click()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    if not page.get_by_role("dialog", name="Recovery check-in", exact=True).is_visible():
                        page.get_by_role("button", name="Recovery check-in", exact=True).click()
                    page.get_by_text("Poor sleep", exact=True).click()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    if not page.get_by_role("dialog", name="Recovery check-in", exact=True).is_visible():
                        page.get_by_role("button", name="Recovery check-in", exact=True).click()
                    page.get_by_role("checkbox", name="Pain / injury concern", exact=True).press("Space")
                    page.get_by_role("button", name="Save recovery check-in", exact=True).press("Enter")
                    expect(page.get_by_text("Recovery saved. It informs the next AI proposal; your current plan is unchanged.", exact=True)).to_be_visible()
                    page.keyboard.press("Escape")
                    page.get_by_role("tab", name="Training setup", exact=True).click()
                    page.get_by_text("Training profile and context", exact=True).click()
                    page.get_by_role("button", name="Edit training profile", exact=True).click()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    mileage = page.get_by_role("spinbutton", name="Average weekly running distance over the last four weeks (km/week)", exact=True)
                    expect(mileage).to_have_value("")
                    mileage.fill("18.5")
                    page.get_by_role("spinbutton", name="Usual recent runs per week (optional)", exact=True).fill("3")
                    page.get_by_role("spinbutton", name="Longest recent run in km (optional)", exact=True).fill("8")
                    benchmark = page.get_by_role("combobox", name="Current performance benchmark (optional)", exact=True)
                    benchmark.click()
                    benchmark.press("ArrowDown")
                    benchmark.press("Enter")
                    page.get_by_role("textbox", name="Benchmark finish time (MM:SS or HH:MM:SS)", exact=True).fill("25:30")
                    page.get_by_role("textbox", name="Additional preferences and constraints (optional)", exact=True).fill("Synthetic outdoor preference")
                    page.get_by_text("Review legacy preferences before switching sources", exact=True).click()
                    page.get_by_role("checkbox", name="Use saved profile only — I have preserved the relevant legacy preferences", exact=True).press("Space")
                    gym = page.get_by_role("combobox", name="Equipment access", exact=True)
                    gym.click()
                    gym.press("ArrowDown")
                    gym.press("Enter")
                    page.get_by_role("textbox", name="Commitment name", exact=True).fill("Synthetic class")
                    page.get_by_role("button", name="Save training profile", exact=True).click()
                    expect(page.get_by_text("Equipment: HYROX-equipped gym", exact=True)).to_be_visible()
                    page.reload()
                    page.get_by_role("tab", name="Training setup", exact=True).click()
                    page.get_by_text("Training profile and context", exact=True).click()
                    expect(page.get_by_text("Equipment: HYROX-equipped gym", exact=True)).to_be_visible()
                    page.get_by_role("button", name="Edit training profile", exact=True).click()
                    expect(mileage).to_have_value("18.50")
                    expect(page.get_by_role("spinbutton", name="Usual recent runs per week (optional)", exact=True)).to_have_value("3")
                    expect(page.get_by_role("textbox", name="Benchmark finish time (MM:SS or HH:MM:SS)", exact=True)).to_have_value("0:25:30")
                    for label in ("Clear saved running frequency", "Clear saved longest run", "Clear saved performance benchmark"):
                        page.get_by_role("checkbox", name=label, exact=True).press("Space")
                    clear = page.get_by_role("checkbox", name="Not sure / clear saved running estimate", exact=True)
                    clear.press("Space")
                    expect(clear).to_be_checked()
                    page.get_by_role("button", name="Save training profile", exact=True).click()
                    expect(page.get_by_text("Average weekly running distance: not sure / not supplied.", exact=True)).to_be_visible()
                    page.get_by_role("button", name="Show saved planning context", exact=True).click()
                    expect(page.get_by_text("Imported activity history is not connected to this preview yet.", exact=True)).to_be_visible()
                    expect(page.get_by_text("2026-09-24: self-reported recovery Low")).to_be_visible()
                    expect(page.get_by_test_id("stException")).to_have_count(0)
                    print(f"Profile baseline/benchmark/review save/reload/clear/context and recovery passed: {zone}", flush=True)
                finally:
                    context.close()
        finally:
            browser.close()


if __name__ == "__main__":
    run()
