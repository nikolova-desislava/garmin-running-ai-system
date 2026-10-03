"""Recurring-class browser checks against the synthetic fixture on :8766."""
from playwright.sync_api import expect, sync_playwright


def run():
    expect.set_options(timeout=20000)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(slow_mo=100)
        try:
            for zone in ('Europe/Berlin', 'America/Los_Angeles', 'Asia/Tokyo'):
                context = browser.new_context(timezone_id=zone, viewport={'width': 1400, 'height': 1000})
                try:
                    page = context.new_page()
                    page.set_default_timeout(20000)
                    page.goto('http://127.0.0.1:8766')
                    expect(page.get_by_text('Synthetic browser test only', exact=True)).to_be_visible()
                    page.get_by_role('button', name='Reset synthetic test data', exact=True).click()
                    expect(page.get_by_text('Test reset: 1', exact=True)).to_be_visible()
                    expect(page.get_by_test_id('stStatusWidget')).to_be_hidden()
                    page.get_by_role('tab', name='Training setup', exact=True).click()
                    page.get_by_text('Training profile and context', exact=True).click()
                    page.get_by_role('button', name='Edit training profile', exact=True).click()
                    page.get_by_role('textbox', name='Commitment name', exact=True).fill('Synthetic Friday class')
                    weekday = page.get_by_role('combobox', name='Every', exact=True)
                    weekday.click()
                    for _ in range(4):
                        weekday.press('ArrowDown')
                    weekday.press('Enter')
                    page.get_by_role('spinbutton', name='Duration in minutes (dance, strength or other only)', exact=True).fill('60')
                    page.get_by_role('button', name='Save training profile', exact=True).click()
                    expect(page.get_by_text('Saved profile · revision 1', exact=False)).to_be_visible()
                    page.get_by_role('tab', name='Training', exact=True).click()
                    grid = page.frame_locator('iframe[title="streamlit_calendar.calendar"]')
                    event = grid.locator('.fc-event').filter(has_text='Synthetic Friday class')
                    expect(event).to_have_count(1)
                    expect(grid.locator('.fc-daygrid-day[data-date="2026-09-25"] .fc-event').filter(has_text='Synthetic Friday class')).to_have_count(1)
                    page.reload()
                    expect(event).to_have_count(1)
                    event.click()
                    page.get_by_role('button', name='Delete workout', exact=True).press('Enter')
                    expect(event).to_have_count(0)
                    page.reload()
                    expect(grid.locator('.fc-daygrid-day')).to_have_count(7)
                    expect(event).to_have_count(0)
                    page.get_by_role('button', name='Next week', exact=True).click()
                    expect(event).to_have_count(1)
                    page.get_by_role('tab', name='Training setup', exact=True).click()
                    page.get_by_text('Training profile and context', exact=True).click()
                    page.get_by_role('button', name='Edit training profile', exact=True).click()
                    page.get_by_role('checkbox', name='Remove this template', exact=True).press('Space')
                    page.get_by_role('button', name='Save training profile', exact=True).click()
                    expect(page.get_by_text('Saved profile · revision 2', exact=False)).to_be_visible()
                    page.get_by_role('tab', name='Training', exact=True).click()
                    expect(grid.locator('.fc-daygrid-day')).to_have_count(7)
                    expect(event).to_have_count(0)
                    page.get_by_role('button', name='Next week', exact=True).click()
                    expect(grid.locator('.fc-daygrid-day[data-date="2026-10-05"]')).to_have_count(1)
                    expect(event).to_have_count(0)
                    expect(page.get_by_test_id('stException')).to_have_count(0)
                    expect(page.get_by_test_id('stAlert').filter(has_text='Could not')).to_have_count(0)
                    print(f'Recurring save/count/reload/skip/next-week/remove passed: {zone}', flush=True)
                except Exception:
                    print(page.locator('body').inner_text()[:6000], flush=True)
                    raise
                finally:
                    context.close()
        finally:
            browser.close()


if __name__ == '__main__':
    run()
