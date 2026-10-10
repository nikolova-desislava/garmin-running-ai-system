"""Visual browser check for the guided planner against the synthetic fixture.

Start the fixture on loopback port 8766 before running this script. Screenshots
are ignored artifacts; no application database or model call is used.
"""
from pathlib import Path
import os

from playwright.sync_api import expect, sync_playwright


OUTPUT = Path("artifacts/plan_workflow")


def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    expect.set_options(timeout=45000)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(slow_mo=100)
        context = browser.new_context(
            timezone_id="Europe/Berlin", viewport={"width": 1500, "height": 1050}
        )
        page = context.new_page()
        page.set_default_timeout(45000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            page.goto(os.getenv("TRAINING_WORKSPACE_URL", "http://127.0.0.1:8766"))
            page.get_by_role("button", name="Reset synthetic test data", exact=True).click()
            expect(page.get_by_text("Test reset: 1", exact=True)).to_be_visible()
            page.get_by_role("button", name="Create plan", exact=True).click()
            expect(page.get_by_role("heading", name="Plan", exact=True)).to_be_visible()
            expect(page.get_by_text("Confirm your starting point", exact=True)).to_be_visible()
            page.get_by_role("button", name="Continue to weekly schedule", exact=True).click()
            expect(page.get_by_text("Set one rhythm for the whole plan", exact=True)).to_be_visible()
            page.get_by_role("button", name="Continue to commitments", exact=True).click()
            expect(page.get_by_text("Plan around real-life commitments", exact=True)).to_be_visible()
            page.get_by_role("textbox", name="Other activity name", exact=True).fill("Friday dance")
            page.get_by_role("button", name="Save commitment", exact=True).click()
            expect(page.get_by_text("Friday dance", exact=True).first).to_be_visible()
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(OUTPUT / "commitments.png"), full_page=True)
            page.get_by_role("button", name="Build plan preview", exact=True).click()
            expect(page.get_by_text("Review the complete four-week plan", exact=True)).to_be_visible()
            expect(page.get_by_text("Accept plan and add to calendar", exact=True)).to_be_visible()
            expect(page.get_by_text("PLANNED", exact=True).first).to_be_visible()
            expect(page.get_by_text("distance unknown", exact=False).first).to_be_visible()
            page.get_by_text("Workout assistant · Explain, ask or adjust", exact=True).click()
            page.get_by_role("button", name="Explain progression", exact=True).click()
            expect(page.get_by_text("Synthetic assistant explanation for this week. Context: preview.", exact=True)).to_be_visible()
            page.get_by_text("Workout assistant · Explain, ask or adjust", exact=True).click()
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(OUTPUT / "review.png"), full_page=True)
            page.get_by_role("button", name="Accept plan and add to calendar", exact=True).click()
            expect(page.get_by_text("ACTIVE PLAN", exact=True)).to_be_visible()
            expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
            expect(page.get_by_role("radio", name="Week 1", exact=True)).to_have_count(1)
            expect(page.get_by_role("radio", name="Week 1", exact=True)).to_be_visible()
            expect(page.get_by_role("radio", name="Week 4", exact=True)).to_be_visible()
            page.get_by_role("radiogroup", name="Plan week").get_by_role("radio", name="Week 4", exact=True).check(force=True)
            expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
            expect(page.get_by_role("heading", name="Week 4", exact=False)).to_be_visible()
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(OUTPUT / "accepted_plan.png"), full_page=True)
            page.get_by_role("button", name="Back to calendar", exact=True).click()
            expect(page.get_by_role("heading", name="Training", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="View plan", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Adjust week", exact=True)).to_be_visible()
            expect(page.get_by_text("ACTIVE PLAN", exact=True)).to_have_count(0)
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(OUTPUT / "training.png"), full_page=True)
            assert not errors, errors
            print("PASS guided planner: dedicated Plan workspace, selected-week review, acceptance, compact Training summary")
        except Exception:
            page.screenshot(path=str(OUTPUT / "failure.png"), full_page=True)
            print(page.locator("body").inner_text()[:6000])
            raise
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    run()
