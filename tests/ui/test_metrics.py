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
