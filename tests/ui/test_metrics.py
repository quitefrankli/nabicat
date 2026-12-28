"""
UI tests for Metrics using Playwright.
"""
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect


def test_metrics_page_loads(metrics_page):
    """Test that Metrics page loads correctly."""
    # Check page title
    expect(metrics_page).to_have_title("Metrics")


def test_new_metric_button_opens_dialog(metrics_page):
    """Test that the in-page New Metric action opens its dialog."""
    metrics_page.locator("button[data-bs-target='#newMetricModal']").first.click()
    expect(metrics_page.locator("#newMetricModal")).to_be_visible()


def test_long_descriptions_and_notes_are_fully_visible(metrics_page):
    text = "\n".join(f"Line {number}" for number in range(15))
    shows_all_text = "field => field.scrollHeight <= field.clientHeight"

    metrics_page.locator("button[data-bs-target='#newMetricModal']").first.click()
    modal = metrics_page.locator("#newMetricModal")
    expect(modal).to_have_css("opacity", "1")
    modal.get_by_label("Metric Name").fill("Weight")
    description = modal.get_by_label("Description")
    assert description.bounding_box()["height"] >= 150
    description.fill(text)
    assert description.evaluate(shows_all_text)
    with metrics_page.expect_response(lambda r: r.request.method == "POST"):
        modal.locator("button[type='submit']").click()

    metrics_page.locator(".metric-accordion-button").first.click()
    metrics_page.locator("[data-bs-target^='#modifyMetricModal']").first.click()
    description = metrics_page.locator(".modal.show").get_by_label("Description")
    expect(description).to_have_value(text)
    assert description.evaluate(shows_all_text)
    metrics_page.locator(".modal.show button[type='submit']").click()
    expect(metrics_page.locator(".modal.show")).to_have_count(0)

    metrics_page.locator("[data-bs-target^='#logMetricModal']").first.click()
    modal = metrics_page.locator(".modal.show")
    expect(modal).to_have_css("opacity", "1")
    modal.get_by_label("Value").fill("70")
    note = modal.get_by_label("Note")
    assert note.bounding_box()["height"] >= 80
    note.fill(text)
    assert note.evaluate(shows_all_text)
    modal.locator("button[type='submit']").click()
    expect(metrics_page.locator(".metric-data-note")).to_have_text(text)
