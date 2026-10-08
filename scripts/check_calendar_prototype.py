"""Opt-in browser check of the synthetic prototype; no live app/database access.

Start calendar_prototype.py on port 8765 first. Install the optional prototype
requirements and Chromium, then run this script. Screenshots go to artifacts/.
"""

from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


OUTPUT = Path("artifacts/calendar_prototype")
URL = "http://127.0.0.1:8765"


def grid(page):
    # Streamlit can leave a zero-height iframe mounted briefly during a rerun;
    # the last calendar iframe is the visible component.
    return page.locator('iframe[title="streamlit_calendar.calendar"]').last.content_frame


def open_calendar(page):
    page.get_by_role("tab", name="Calendar", exact=True).click()
    expect(grid(page).locator(".fc-daygrid-day")).to_have_count(7)


def click_day(page, day):
    grid(page).locator(f'.fc-daygrid-day[data-date="{day}"] .fc-daygrid-day-frame').click(position={"x": 30, "y": 180})
    expect(page.get_by_text(f"Selected date: {day}", exact=True)).to_be_visible()


def drag(page, title, destination):
    source = grid(page).locator(".fc-event").filter(has_text=re.compile('^' + re.escape(title) + '$'))
    source.scroll_into_view_if_needed()
    source_box = source.bounding_box()
    target_box = grid(page).locator(f'.fc-daygrid-day[data-date="{destination}"]').bounding_box()
    page.mouse.move(source_box["x"] + source_box["width"] / 2, source_box["y"] + source_box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(250)
    page.mouse.move(target_box["x"] + target_box["width"] / 2, source_box["y"] + source_box["height"] / 2, steps=20)
    page.wait_for_timeout(250)
    page.mouse.up()


def choose_scenario(page, label):
    page.get_by_role("tab", name="Overview", exact=True).click()
    page.get_by_role("combobox").click()
    page.get_by_role("option", name=label, exact=True).click()
    page.get_by_role("button", name="Load example week", exact=True).click()
    open_calendar(page)


def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        print(f"Browser: Chromium {browser.version}", flush=True)
        for zone in ("Europe/Berlin", "America/Los_Angeles", "Asia/Tokyo"):
            context = browser.new_context(timezone_id=zone, viewport={"width": 1500, "height": 1000})
            page = context.new_page()
            page.set_default_timeout(15000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                page.goto(URL)
                open_calendar(page)
                expect(grid(page).locator(".fc-event")).to_have_count(4)
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-24"] .fc-event')).to_have_count(2)
                page.screenshot(path=str(OUTPUT / f"{zone.replace('/', '_')}_week.png"), full_page=True)
                click_day(page, "2026-09-23")
                page.get_by_role("button", name="Save workout", exact=True).click()
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-23"] .fc-event')).to_have_count(1)
                # Edit a pre-existing card and verify the frontend reflects saved details.
                grid(page).get_by_text("Easy Run · 6 km", exact=True).click()
                expect(page.get_by_role("heading", name="Edit workout")).to_be_visible()
                page.get_by_role("spinbutton", name="Distance in km (optional)").fill("7")
                page.get_by_role("button", name="Save workout", exact=True).click()
                expect(grid(page).get_by_text("Easy Run · 7 km", exact=True)).to_be_visible()
                drag(page, "Easy Run · 7 km", "2026-09-25")
                expect(page.get_by_text("Moved workout to 2026-09-25.", exact=True)).to_be_visible()
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-25"] .fc-event').filter(has_text="Easy Run · 7 km")).to_be_visible()
                # Ordinary reruns and week/tab switching must not replay the drag.
                page.get_by_role("button", name="Next week", exact=True).click()
                expect(grid(page).locator(".fc-event")).to_have_count(0)
                page.get_by_role("button", name="Previous week", exact=True).click()
                expect(grid(page).locator(".fc-event")).to_have_count(5)
                page.get_by_role("tab", name="Overview", exact=True).click()
                open_calendar(page)
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-25"] .fc-event')).to_have_count(1)
                # Failure must restore the saved location, not retain an optimistic drag.
                page.get_by_role("tab", name="Diagnostics", exact=True).click()
                expect(page.get_by_text("Processed calendar actions: 3", exact=True)).to_be_visible()
                page.get_by_role("checkbox", name="Simulate move failure").check(force=True)
                open_calendar(page)
                drag(page, "Easy Run · 7 km", "2026-09-26")
                expect(page.get_by_text("Simulated save failure: move rolled back.", exact=True)).to_be_visible()
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-25"] .fc-event')).to_have_count(1)
                expect(grid(page).locator('.fc-daygrid-day[data-date="2026-09-26"] .fc-event')).to_have_count(0)
                for label, day in (("Spring clock change", "2026-03-29"),
                                   ("Autumn clock change", "2026-10-25"),
                                   ("Year boundary", "2027-01-03")):
                    choose_scenario(page, label)
                    click_day(page, day)
                    page.get_by_role("button", name="Cancel", exact=True).click()
                # A reload intentionally creates fresh synthetic state.
                page.reload()
                open_calendar(page)
                expect(grid(page).get_by_text("Easy Run · 6 km", exact=True)).to_be_visible()
                assert not errors, errors
                print(f"PASS {zone}: render, add, edit, drag, week/tab switching, failed-save rollback, DST/year dates, reset", flush=True)
            except Exception:
                page.screenshot(path=str(OUTPUT / "failure.png"), full_page=True)
                print(page.locator("body").inner_text()[:5000], flush=True)
                raise
            finally:
                context.close()
        browser.close()


if __name__ == "__main__":
    run()
