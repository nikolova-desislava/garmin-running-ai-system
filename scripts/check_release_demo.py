"""Check the running offline demo and capture synthetic-only release screenshots."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright, expect
from check_calendar_prototype import grid


def main():
    expect.set_options(timeout=60000)
    output = Path('docs/images')
    output.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 1250}, timezone_id='Europe/Berlin')
        page.set_default_timeout(60000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto(os.getenv('RUNSAGE_DEMO_URL', 'http://127.0.0.1:8771'))
            expect(page.get_by_role('heading', name='Training', exact=True)).to_be_visible()
            expect(page.get_by_role('button', name='View plan', exact=True)).to_be_visible()
            expect(grid(page).locator('.fc-event').first).to_be_visible()
            expect(page.get_by_test_id('stStatusWidget')).to_be_hidden(timeout=60000)
            assert page.get_by_test_id('stException').count() == 0
            page.get_by_role('heading', name='Training', exact=True).scroll_into_view_if_needed()
            page.screenshot(path=str(output / 'demo_training.png'), full_page=True)
            page.get_by_role('button', name='View plan', exact=True).click()
            expect(page.get_by_role('heading', name='Plan', exact=True)).to_be_visible()
            expect(page.get_by_role('heading', name='Training assistant', exact=True)).to_be_visible()
            page.get_by_role('button', name='Explain progression', exact=True).click()
            expect(page.get_by_text('Offline scripted demo — no LLM request was made.', exact=False).first).to_be_visible()
            expect(page.get_by_test_id('stStatusWidget')).to_be_hidden(timeout=60000)
            assert page.get_by_test_id('stException').count() == 0
            page.get_by_role('heading', name='Training assistant', exact=True).scroll_into_view_if_needed()
            page.screenshot(path=str(output / 'demo_assistant.png'), full_page=True)
            page.get_by_role('heading', name='Plan', exact=True).scroll_into_view_if_needed()
            page.screenshot(path=str(output / 'demo_plan.png'), full_page=True)
            page.get_by_role('radio', name='Profile', exact=True).check(force=True)
            expect(page.get_by_role('heading', name='Profile', exact=True)).to_be_visible()
            assert page.get_by_test_id('stException').count() == 0
            assert errors == [], errors
            print('PASS: offline demo Training, Plan, scripted assistant, Profile; screenshots contain synthetic data only.')
        except Exception:
            print(page.locator('body').inner_text()[:6000])
            raise
        finally:
            browser.close()


if __name__ == '__main__':
    main()
