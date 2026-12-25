"""
UI tests for File Store using Playwright.
"""
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect


def test_file_store_page_loads(file_store_page):
    """Test that File Store page loads correctly."""
    expect(file_store_page).to_have_title("File Store")


def test_upload_action_present(file_store_page):
    """Test that the toolbar's upload action opens the upload dialog."""
    file_store_page.click("button[aria-label='Upload file']")
    expect(file_store_page.locator("#uploadModal")).to_be_visible()


def test_files_card_present(file_store_page):
    """Test that the files card is present."""
    expect(file_store_page.locator("h5", has_text="Your Files")).to_be_visible()


def test_file_list_or_empty_state(file_store_page):
    """Test that either file list or empty state is shown."""
    # Check if we have a list group (files exist) or empty state message
    has_list = file_store_page.locator("ul.list-group, div.list-group").count() > 0
    has_empty = file_store_page.locator("text=No files").count() > 0
    
    assert has_list or has_empty, "Should show either file list or empty state"


def test_markdown_preview_is_formatted_and_resolves_neighbouring_files(file_store_page, test_server):
    """A Markdown file opens as formatted text, with relative addresses pointing at files beside it."""
    page = file_store_page
    source = (
        "# Trip\n\n- [x] tickets\n- [ ] socks\n\n| Day | Place |\n| --- | --- |\n| 1 | Kyoto |\n\n"
        "> Pack light\n\n```python\nprint('hi')\n```\n\n[budget](money/budget.csv) ![map](map.png)\n\n"
        "<img src=x onerror=\"document.title='unsafe'\">\n"
    )
    page.set_input_files("#fileInput", {"name": "trip.md", "mimeType": "text/markdown", "buffer": source.encode()})
    page.click("button[aria-label='Upload file']")
    page.click("#uploadBtn")
    page.get_by_role("link", name="Preview trip.md").click()

    preview = page.locator("#filePreviewContent")
    expect(preview.locator("h1")).to_have_text("Trip")
    expect(preview.locator("input[type=checkbox]")).to_have_count(2)
    expect(preview.locator("a")).to_have_attribute("href", f"{test_server}/file_store/preview/money/budget.csv")
    expect(preview.locator("img")).to_have_count(1)
    expect(preview.locator("img")).to_have_attribute("src", f"{test_server}/file_store/preview/map.png")
    expect(page).to_have_title("File Store")
