"""UI tests for Loft's scrapbook pages using Playwright."""
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect


def test_contents_card_unfolds_and_leads_home_on_a_phone(logged_in_page, test_server):
    page = logged_in_page
    page.set_viewport_size({"width": 375, "height": 812})
    page.evaluate(
        """async () => {
            for (const title of ['Nap', 'Zoomies']) {
                const body = new FormData();
                body.append('project_new', 'Cats');
                body.append('title', title);
                const response = await fetch('/loft/new', {method: 'POST', body});
                if (!response.ok) throw new Error(`post failed: ${response.status}`);
            }
        }"""
    )

    page.goto(f"{test_server}/loft/cats/")
    topic = page.locator(".loft-contents-list a", has_text="cats")
    expect(topic).to_be_hidden()
    page.click(".loft-contents-chevron")
    expect(topic).to_be_visible()
    page.click(".loft-contents-heading")
    page.wait_for_url(f"{test_server}/")

    # On the front page the heading has nowhere to lead, so it unfolds the card too.
    expect(topic).to_be_hidden()
    page.click(".loft-contents-heading")
    expect(topic).to_be_visible()
