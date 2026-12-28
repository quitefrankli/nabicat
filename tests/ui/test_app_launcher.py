"""
UI tests for the app launcher using Playwright.
"""
import time
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect


def test_launcher_loads(logged_in_page, test_server):
    """Test that the app launcher loads successfully."""
    expect(logged_in_page).to_have_title("Apps - NabiCat")
    expect(logged_in_page.locator("img.home-logo[alt='Nabicat']")).to_be_visible()


def test_app_grid_visible(logged_in_page, test_server):
    """Test that the app grid is displayed with all expected apps for admin."""
    expected_apps = [
        "Loft",
        "Todoist",
        "Metrics",
        "Tubio",
        "File Store",
        "Proxy",
    ]
    
    for app_name in expected_apps:
        app_card = logged_in_page.locator("main").locator("text=" + app_name)
        expect(app_card).to_be_visible()


def test_all_app_cards_clickable(logged_in_page, test_server):
    """Test that all app cards are clickable links for admin."""
    apps = [
        ("Loft", "/"),
        ("Todoist", "/todoist"),
        ("Metrics", "/metrics"),
        ("Tubio", "/tubio"),
        ("File Store", "/file_store"),
    ]
    
    for app_name, path in apps:
        # Check that each app is wrapped in a link
        link = logged_in_page.locator(f"main a:has-text('{app_name}')")
        expect(link).to_be_visible()
        expect(link).to_have_attribute("href", path)


def test_loft_uses_custom_icon(logged_in_page, test_server):
    expect(logged_in_page.locator(".app-icon-loft img.app-icon-image")).to_be_visible()


def test_version_badge_displayed(logged_in_page):
    """Test that the version/build badge is displayed."""
    expect(logged_in_page.locator("code")).to_be_visible()


def test_cache_controls_display_after_service_worker_ready(logged_in_page):
    """Test that cache usage and clear controls appear on the launcher."""
    expect(logged_in_page.locator("#cacheInfoCard")).to_be_visible(timeout=10000)
    expect(logged_in_page.locator("#cacheUsageText")).not_to_have_text("—")
    expect(logged_in_page.locator("#clearCacheBtn")).to_be_visible()


def test_navbar_present(logged_in_page):
    """Test that the navigation bar is present with key elements."""
    expect(logged_in_page.locator("nav")).to_be_visible()
    expect(logged_in_page.locator("a[href='/']", has_text="NabiCat")).to_be_visible()
    expect(logged_in_page.locator("nav .navbar-toggler")).to_have_count(0)
    expect(logged_in_page.locator("nav button:has-text('Logout')")).to_have_count(0)


def test_launcher_leads_to_the_account_page(logged_in_page):
    """Logout and the other account actions live on the account page."""
    logged_in_page.click("nav a[href='/accounts']")
    expect(logged_in_page.locator("h1")).to_have_text("admin")
    expect(logged_in_page.locator("button", has_text="Logout")).to_be_visible()
    expect(logged_in_page.locator("a", has_text="Delete account")).to_be_visible()


def test_apps_menu_switches_apps_on_a_phone(logged_in_page, test_server):
    """From inside one app, the navbar reaches another without scrolling sideways."""
    logged_in_page.set_viewport_size({"width": 375, "height": 812})
    logged_in_page.goto(f"{test_server}/file_store")
    logged_in_page.click("nav button[aria-label='Apps']")
    todoist = logged_in_page.locator("nav .dropdown-menu a", has_text="Todoist")
    expect(todoist).to_be_in_viewport(ratio=1)
    assert logged_in_page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    todoist.click()
    logged_in_page.wait_for_url(f"{test_server}/todoist/")


def test_hamburger_only_on_pages_with_nav_items(logged_in_page, test_server):
    """Pages with their own nav items keep the hamburger; pages without have none."""
    logged_in_page.set_viewport_size({"width": 390, "height": 844})
    logged_in_page.goto(f"{test_server}/metrics")
    expect(logged_in_page.locator("nav .navbar-toggler")).to_have_count(0)
    logged_in_page.goto(f"{test_server}/todoist")
    expect(logged_in_page.locator("nav .navbar-toggler")).to_be_visible()


def test_admin_only_apps_hidden_for_non_admin(page, test_server):
    """Test that admin-only apps are not rendered for non-admin users."""
    # Register and log in as a fresh non-admin user (self-contained test)
    username = f"ui_non_admin_{int(time.time() * 1000)}"
    password = "testpass123"

    page.goto(f"{test_server}/account/register")
    page.wait_for_load_state("networkidle")
    page.fill("input#username", username)
    page.fill("input#password", password)
    page.click("button:has-text('Create account')")
    page.wait_for_url(f"{test_server}/apps", timeout=10000)
    page.wait_for_load_state("networkidle")
    
    # Verify non-admin apps are visible
    expect(page.locator("main").locator("text=Metrics")).to_be_visible()
    expect(page.locator("main").locator("text=Tubio")).to_be_visible()
    expect(page.locator("main").locator("text=File Store")).to_be_visible()
    
    # Verify public/private apps are still available.
    expect(page.locator("main").locator("text=Todoist")).to_be_visible()

    # Verify admin-only apps are not disclosed on the launcher.
    for app_name in ["Proxy"]:
        expect(page.locator(f".home-app-card:has-text('{app_name}')")).to_have_count(0)
