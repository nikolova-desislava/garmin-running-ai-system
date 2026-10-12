"""Check the real workspace UI against the synthetic fixture on loopback port 8766.

Start: streamlit run tests/fixtures/training_workspace_app.py --server.port 8766
Run: python scripts/check_training_workspace.py
No application database or LLM calls. Screenshots are ignored artifacts.
"""

from pathlib import Path
import os

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect, sync_playwright

from check_calendar_prototype import click_day, drag, grid


OUTPUT = Path("artifacts/training_workspace")
BASE_URL = os.getenv("TRAINING_WORKSPACE_URL", "http://127.0.0.1:8766")


def open_workout(page, title):
    """Open a calendar card, tolerating one stale iframe event after a drag rerender."""
    for attempt in range(2):
        grid(page).get_by_text(title, exact=True).click()
        try:
            expect(page.get_by_role("heading", name="Selected workout", exact=True)).to_be_visible(timeout=5000)
            return
        except PlaywrightTimeoutError:
            if attempt:
                raise


def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    expect.set_options(timeout=20000)
    with sync_playwright() as playwright:
        # Streamlit replaces forms/components during reruns. Pace interactions
        # like a user, alongside assertions that wait for the resulting state.
        browser = playwright.chromium.launch(slow_mo=200)
        for zone in ("Europe/Berlin", "America/Los_Angeles", "Asia/Tokyo"):
            context = browser.new_context(timezone_id=zone, viewport={"width": 1600, "height": 1050})
            page = context.new_page()
            page.set_default_timeout(20000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                page.goto(BASE_URL)
                page.get_by_role("button", name="Reset synthetic test data", exact=True).click()
                expect(page.get_by_text("Test reset: 1", exact=True)).to_be_visible()
                # A Streamlit rerun can preserve one queued calendar callback;
                # clear any selected-workout panel before starting CRUD steps.
                close = page.get_by_role("button", name="Close", exact=True)
                if close.is_visible():
                    close.click()
                expect(page.get_by_role("radiogroup")).to_have_count(1)
                expect(page.get_by_role("radio")).to_have_count(4)
                expect(grid(page).locator(".fc-daygrid-day")).to_have_count(7)
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-24"] .fc-event')).to_have_count(2)
                # Add by date, switch activity without submitting, save null details.
                click_day(page, "2026-09-23")
                workout_type = page.get_by_role("combobox", name="Workout type", exact=True)
                workout_type.click()
                workout_type.press("ArrowDown")
                workout_type.press("Enter")
                expect(page.get_by_role("spinbutton", name="Duration in minutes (optional)")).to_be_visible()
                expect(page.get_by_role("spinbutton", name="Distance in km (optional)")).to_have_count(0)
                expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                page.get_by_role("combobox", name="Workout style (optional)", exact=True).click()
                page.get_by_role("combobox", name="Workout style (optional)", exact=True).press("ArrowDown")
                page.get_by_role("combobox", name="Workout style (optional)", exact=True).press("Enter")
                page.get_by_role("button", name="Save workout", exact=True).click()
                title = "Upper Body Strength"
                completed_title = "Completed · " + title
                expect(grid(page).get_by_text(completed_title, exact=True)).to_be_visible()
                grid(page).get_by_text("Easy Run · 6 km", exact=True).click()
                page.get_by_role("spinbutton", name="Distance in km (optional)").fill("7")
                page.get_by_role("button", name="Save workout", exact=True).click()
                run_title = "Easy Run · 7 km"
                expect(grid(page).get_by_text(run_title, exact=True)).to_be_visible()
                drag(page, run_title, "2026-09-25")
                expect(page.get_by_text("Moved workout to 2026-09-25.", exact=True)).to_be_visible()
                # Failure after service flush must restore the committed date.
                page.get_by_role("checkbox", name="Simulate failed request move").check(force=True)
                expect(page.get_by_text("Test ready: fail_move=True", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                drag(page, run_title, "2026-09-26")
                expect(page.get_by_text("Could not apply calendar action: Synthetic move failure", exact=True)).to_be_visible()
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-25"] .fc-event')).to_have_count(1)
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-26"] .fc-event')).to_have_count(0)
                page.get_by_role("checkbox", name="Simulate failed request move").uncheck(force=True)
                expect(page.get_by_text("Test ready: fail_move=False", exact=True)).to_be_visible()
                page.get_by_role("button", name="Next week", exact=True).click()
                expect(grid(page).locator(".fc-event")).to_have_count(0)
                page.get_by_role("button", name="Previous week", exact=True).click()
                expect(grid(page).get_by_text(run_title, exact=True)).to_be_visible()
                headings = {"Plan": "Plan", "Profile": "Profile", "Insights": "Performance Report"}
                for tab in ("Plan", "Profile", "Insights"):
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    page.get_by_role("radio", name=tab, exact=True).check(force=True)
                    expect(page.get_by_role("heading", name=headings[tab], exact=True)).to_be_visible()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                    page.get_by_role("radio", name="Training", exact=True).check(force=True)
                    expect(grid(page).get_by_text(run_title, exact=True)).to_be_visible()
                    expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                # Reload keeps saved requests, even though the browser session resets.
                page.reload()
                expect(grid(page).get_by_text(run_title, exact=True)).to_be_visible()
                # Accepted card opens feedback; no new outcome is saved by clicking.
                # Monday has passed. Reschedule by dragging; preserve the old version.
                drag(page, "Easy run", "2026-09-25")
                expect(page.get_by_text("Workout rescheduled. Original date kept in history; targets and spacing are not automatically rebalanced.", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-25"]').get_by_text("Easy run", exact=True)).to_be_visible()
                open_workout(page, "Easy run")
                expect(page.get_by_role("heading", name="Selected workout", exact=True)).to_be_visible()
                expect(page.get_by_role("heading", name="Easy run", exact=True)).to_be_visible()
                expect(page.get_by_role("heading", name="Training assistant", exact=True)).to_be_visible()
                page.get_by_role("button", name="Explain workout", exact=True).click()
                expect(page.get_by_text("Synthetic assistant explanation for Easy run. Context: accepted.", exact=True)).to_be_visible()
                expect(page.get_by_role("heading", name="Prescription", exact=True)).to_be_visible()
                page.get_by_role("button", name="Complete or update result", exact=True).click()
                expect(page.get_by_role("button", name="Save feedback", exact=True)).to_be_visible()
                page.keyboard.press("Escape")
                expect(grid(page).locator(".fc-daygrid-day")).to_have_count(7)
                page.screenshot(path=str(OUTPUT / f"{zone.replace('/', '_')}.png"), full_page=True)
                page.get_by_text("More actions", exact=True).click()
                expect(page.get_by_text("Edit workout manually", exact=True)).to_be_visible()
                page.get_by_role("textbox", name="Workout name", exact=True).fill("Short run")
                page.get_by_role("spinbutton", name="Planned duration (minutes)", exact=True).fill("20.5")
                page.get_by_role("spinbutton", name="Total distance (km)", exact=True).fill("4")
                page.get_by_role("button", name="Save workout", exact=True).click()
                expect(grid(page).get_by_text("Short run", exact=True)).to_be_visible()
                page.reload()
                grid(page).get_by_text("Short run", exact=True).click()
                expect(page.get_by_text("4 km", exact=True)).to_be_visible()
                page.get_by_role("button", name="Delete workout", exact=True).click()
                expect(grid(page).get_by_text("Short run", exact=True)).to_have_count(0)
                page.get_by_text("Advanced weekly planning", exact=True).click()
                expect(page.get_by_role("heading", name="Current plan · v4", exact=True)).to_be_visible()
                grid(page).get_by_text(run_title, exact=True).click()
                expect(page.get_by_role("heading", name="Selected workout", exact=True)).to_be_visible()
                page.get_by_role("button", name="Close", exact=True).click()
                expect(page.get_by_role("heading", name="Selected workout", exact=True)).to_have_count(0)
                # Delete a request; the next timezone starts from reset test data.
                grid(page).get_by_text(completed_title, exact=True).click()
                expect(page.get_by_role("heading", name="Completed workout", exact=True)).to_be_visible()
                page.get_by_role("button", name="Undo completion", exact=True).click()
                expect(page.get_by_role("heading", name="Edit workout", exact=True)).to_be_visible()
                expect(grid(page).get_by_text(title, exact=True)).to_be_visible()
                page.get_by_role("button", name="Mark completed", exact=True).click()
                expect(grid(page).get_by_text("Completed · " + title, exact=True)).to_be_visible()
                page.get_by_role("button", name="Close", exact=True).click()
                page.reload()
                grid(page).get_by_text("Completed · " + title, exact=True).click()
                expect(page.get_by_role("heading", name="Completed workout", exact=True)).to_be_visible()
                page.get_by_role("button", name="Undo completion", exact=True).click()
                expect(page.get_by_role("heading", name="Edit workout", exact=True)).to_be_visible()
                page.get_by_role("button", name="Delete workout", exact=True).click()
                expect(grid(page).get_by_text(title, exact=True)).to_have_count(0)
                # Rest uses the same date-click editor and persists as a rest day.
                page.get_by_role("button", name="Next week", exact=True).click()
                expect(page.get_by_role("heading", name="28 Sep – 04 Oct 2026", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                expect(page.locator('iframe[title="streamlit_calendar.calendar"]')).to_have_count(1)
                click_day(page, "2026-10-04")
                workout_type = page.get_by_role("combobox", name="Workout type", exact=True)
                workout_type.click()
                for _ in range(3):
                    workout_type.press("ArrowDown")
                workout_type.press("Enter")
                expect(page.get_by_text("Counts as a Rest/Recovery day. Gentle walking or mobility is optional and does not count as another workout.", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                expect(page.get_by_role("combobox", name="Intensity (optional)", exact=True)).to_have_count(0)
                expect(page.get_by_role("spinbutton", name="Duration in minutes (optional)", exact=True)).to_have_count(0)
                page.get_by_role("button", name="Save workout", exact=True).click()
                expect(grid(page).get_by_text("Rest/Recovery", exact=True)).to_be_visible()
                drag(page, "Rest/Recovery", "2026-10-03")
                expect(page.get_by_text("Moved workout to 2026-10-03.", exact=True)).to_be_visible()
                page.reload()
                page.get_by_role("button", name="Next week", exact=True).click()
                expect(page.get_by_role("heading", name="28 Sep – 04 Oct 2026", exact=True)).to_be_visible()
                expect(page.get_by_test_id("stStatusWidget")).to_be_hidden()
                expect(page.locator('iframe[title="streamlit_calendar.calendar"]')).to_have_count(1)
                grid(page).get_by_text("Rest/Recovery", exact=True).click()
                expect(page.get_by_role("button", name="Mark completed", exact=True)).to_be_disabled()
                page.get_by_role("button", name="Delete workout", exact=True).click()
                expect(grid(page).get_by_text("Rest/Recovery", exact=True)).to_have_count(0)
                assert not errors, errors
                print(f"PASS {zone}: calendar CRUD, rollback, navigation, reload, feedback, plan edit/delete, completion/undo", flush=True)
            except Exception:
                page.screenshot(path=str(OUTPUT / "failure.png"), full_page=True)
                print(page.locator("body").inner_text()[:4500], flush=True)
                raise
            finally:
                context.close()
        browser.close()


if __name__ == "__main__":
    run()
