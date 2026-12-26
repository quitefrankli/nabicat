"""
UI tests for Todoist using Playwright.
"""
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect


def test_todoist_page_loads(todoist_page):
    """Test that Todoist page loads correctly."""
    expect(todoist_page).to_have_title("Todoist")


def test_goals_navigation(todoist_page):
    """Test that Goals nav item is present and active."""
    expect(todoist_page.locator("a", has_text="Goals")).to_be_visible()


def test_completed_goals_link(todoist_page, test_server):
    """Test navigation to completed goals page."""
    todoist_page.goto(f"{test_server}/todoist/completed_goals")
    todoist_page.wait_for_load_state("networkidle")
    expect(todoist_page).to_have_title("Todoist")
    expect(todoist_page.locator("a", has_text="Completed")).to_be_visible()


def test_new_goal_button_present(todoist_page):
    """Test that the New Goal button is on the page."""
    expect(todoist_page.locator("button", has_text="New Goal")).to_be_visible()


def test_load_more_works_after_async_goal_mutation(todoist_page):
    """Load More must keep working after a goal mutation re-renders the page."""
    from web_app.config import ConfigManager

    goals = todoist_page.locator("#goals-container .goal-tree")
    for index in range(ConfigManager().todoist.default_page_size + 1):
        todoist_page.click("button:has-text('New Goal')")
        todoist_page.fill("#newGoalModal input[name='name']", f"Paginated goal {index}")
        with todoist_page.expect_response(lambda r: r.request.method == "POST"):
            todoist_page.click("#newGoalModal button[type='submit']")
        expect(todoist_page.locator("#newGoalModal")).to_be_hidden()

    shown = goals.count()
    todoist_page.click("#load-more-btn")
    expect(goals).not_to_have_count(shown)
    expect(todoist_page.locator("[data-goal-group='Today']")).to_have_count(1)


def test_velocity_range_buttons_change_the_dates_shown(todoist_page, test_server):
    todoist_page.click("button:has-text('New Goal')")
    todoist_page.fill("#newGoalModal input[name='name']", "Finished goal")
    todoist_page.click("#newGoalModal button[type='submit']")
    with todoist_page.expect_response("**/toggle_state"):
        todoist_page.locator(".goal-tree", has_text="Finished goal").first.locator(".goal-check-target").click()
    todoist_page.goto(f"{test_server}/todoist/visualise/goal_velocity")

    def days_shown():
        return todoist_page.evaluate("""() => {
            const [start, end] = document.querySelector('.js-plotly-plot')._fullLayout.xaxis.range;
            return (new Date(end) - new Date(start)) / 86400000;
        }""")

    assert 85 < days_shown() < 95
    todoist_page.click("button:has-text('1M')")
    todoist_page.wait_for_function(
        "document.querySelector('[data-chart-months=\"1\"]').getAttribute('aria-pressed') === 'true'")
    assert 27 < days_shown() < 32


def test_ticking_a_goal_does_not_expand_it(todoist_page):
    todoist_page.click("button:has-text('New Goal')")
    todoist_page.fill("#newGoalModal input[name='name']", "Tick me")
    todoist_page.click("#newGoalModal button[type='submit']")
    goal = todoist_page.locator(".goal-tree", has_text="Tick me").first
    with todoist_page.expect_response("**/toggle_state") as response:
        goal.locator(".goal-check-target").click()
    assert response.value.ok
    expect(goal.locator(".is-completed")).to_be_visible()
    expect(goal.locator(".goal-accordion-button")).to_have_attribute("aria-expanded", "false")


def test_progress_is_added_edited_and_deleted_in_place(todoist_page):
    todoist_page.click("button:has-text('New Goal')")
    todoist_page.fill("#newGoalModal input[name='name']", "Track me")
    todoist_page.click("#newGoalModal button[type='submit']")
    goal = todoist_page.locator(".goal-tree", has_text="Track me").first
    goal.locator(".goal-accordion-button").click()
    expect(goal.locator(".accordion-collapse.show")).to_be_visible()  # opening animation finished
    goal.locator(".goal-log-form textarea").fill("First step")
    goal.locator(".goal-log-form button").click()
    expect(goal.locator(".goal-log-text")).to_have_text("First step")

    modal = todoist_page.locator("#editGoalLogModal")
    goal.locator(".goal-log-edit").click()
    expect(modal.locator("textarea")).to_have_value("First step")
    modal.locator("textarea").fill("First step, done")
    modal.locator("button:has-text('Save')").click()
    expect(goal.locator(".goal-log-text")).to_have_text("First step, done")

    todoist_page.once("dialog", lambda dialog: dialog.accept())
    goal.locator(".goal-log-edit").click()
    modal.locator("button:has-text('Delete')").click()
    expect(goal.locator(".goal-log")).to_have_count(0)
    expect(goal.locator(".goal-log-form")).to_be_visible()
