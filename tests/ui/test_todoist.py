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


def test_new_goal_description_grows_and_resizes_without_lag(todoist_page):
    todoist_page.set_viewport_size({"width": 1280, "height": 1000})
    todoist_page.click("button:has-text('New Goal')")
    expect(todoist_page.locator("#newGoalModal")).to_have_css("opacity", "1")
    description = todoist_page.locator("#newGoalModal textarea[name='description']")
    empty_height = description.bounding_box()["height"]
    assert empty_height >= 150

    description.fill("\n".join(f"Step {number}" for number in range(15)))
    assert description.evaluate("field => field.scrollHeight <= field.clientHeight")

    box = description.bounding_box()
    assert box["height"] > empty_height
    x, y = box["x"] + box["width"] - 6, box["y"] + box["height"] - 6
    todoist_page.mouse.move(x, y)
    todoist_page.mouse.down()
    todoist_page.mouse.move(x, y + 10)  # CSS never animates this first change, from an automatic height
    todoist_page.mouse.move(x, y + 80)
    # Measured in the next frame, so an animated height would fall short.
    height = description.evaluate(
        "field => new Promise(done => requestAnimationFrame(() => done(field.getBoundingClientRect().height)))")
    todoist_page.mouse.up()
    assert height == pytest.approx(box["height"] + 80, abs=3)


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


PASTE = """async (field, { image, text }) => {
    const data = new DataTransfer();
    if (text) data.setData('text/plain', text);
    const canvas = Object.assign(document.createElement('canvas'), { width: 1200, height: 600 });
    canvas.getContext('2d').fillRect(0, 0, 600, 600);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, image));
    data.items.add(new File([blob], 'image.png', { type: image }));
    // Firefox hides the files of a scripted ClipboardEvent, so attach the data to a plain event.
    const event = new Event('paste', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'clipboardData', { value: data });
    field.dispatchEvent(event);
    return event.defaultPrevented;
}"""


def _paste_image(field, *, image="image/png", text=None):
    """Paste a picture into a field; returns whether the page took it over from the browser."""
    return field.evaluate(PASTE, {"image": image, "text": text})


def _open_goal(page, name):
    goal = page.locator(".goal-tree", has_text=name).first
    goal.locator(".goal-accordion-button").click()
    expect(goal.locator(".accordion-collapse.show")).to_be_visible()  # opening animation finished
    return goal


def _loaded(image):
    expect(image).to_have_js_property("complete", True)
    expect(image).not_to_have_js_property("naturalWidth", 1)  # no longer the placeholder
    assert image.evaluate("image => image.naturalWidth") == 1200


def test_pasted_images_are_previewed_saved_viewed_and_removed(todoist_page, test_server):
    todoist_page.click("button:has-text('New Goal')")
    modal = todoist_page.locator("#newGoalModal")
    modal.locator("input[name='name']").fill("Illustrated")
    assert _paste_image(modal.locator("textarea"))
    expect(modal.locator(".goal-image-preview")).to_have_count(1)
    modal.locator("button[type='submit']").click()
    expect(modal).to_be_hidden()
    goal = _open_goal(todoist_page, "Illustrated")
    _loaded(goal.locator(".goal-image img").first)

    # An entry can be images only, minus the ones removed before submitting.
    form = goal.locator(".goal-log-form")
    assert not _paste_image(form.locator("textarea"), text="copied cells")
    expect(form.locator(".goal-image-preview")).to_have_count(0)
    _paste_image(form.locator("textarea"))
    _paste_image(form.locator("textarea"))
    form.locator(".goal-image-preview button").first.click()
    expect(form.locator(".goal-image-preview")).to_have_count(1)
    form.locator("button[type='submit']").click()
    entry = goal.locator(".goal-log")
    expect(entry.locator(".goal-image")).to_have_count(1)

    viewer = todoist_page.locator("#goalImageModal")
    entry.locator(".goal-image").focus()
    todoist_page.keyboard.press("Enter")
    expect(viewer).to_be_visible()
    _loaded(viewer.locator("img"))
    todoist_page.wait_for_timeout(400)  # Bootstrap ignores Escape while the modal fades in
    todoist_page.keyboard.press("Escape")
    expect(viewer).to_be_hidden()
    expect(entry.locator(".goal-image")).to_be_focused()

    # Swapping the only image for text in the shared edit form.
    entry.locator(".goal-log-edit").click()
    edit = todoist_page.locator("#editGoalLogModal")
    edit.locator(".goal-image-preview button").click()
    assert edit.locator("textarea").evaluate("field => field.required")
    edit.locator("textarea").fill("In words")
    edit.locator("button:has-text('Save')").click()
    expect(goal.locator(".goal-log-text")).to_have_text("In words")
    expect(goal.locator(".goal-log .goal-image")).to_have_count(0)

    # Closed goals keep showing theirs, and collapsed ones do not load them.
    with todoist_page.expect_response("**/toggle_state"):
        goal.locator(".goal-check-target").first.click()
    requested = []
    todoist_page.on("request", lambda request: requested.append(request.url))
    todoist_page.goto(f"{test_server}/todoist/completed_goals")
    todoist_page.wait_for_load_state("networkidle")
    assert not any("/todoist/images/" in url for url in requested)
    closed = todoist_page.locator(".goal-accordion-item", has_text="Illustrated")
    closed.locator(".goal-accordion-button").click()
    _loaded(closed.locator(".goal-image img").first)


def test_rejected_images_leave_the_form_as_it_was(todoist_page):
    todoist_page.click("button:has-text('New Goal')")
    todoist_page.fill("#newGoalModal input[name='name']", "Picky")
    todoist_page.click("#newGoalModal button[type='submit']")
    goal = _open_goal(todoist_page, "Picky")
    form = goal.locator(".goal-log-form")
    form.locator("textarea").fill("Do not lose this")
    chooser = form.locator("input[type='file']")

    # Refused by the page: the images already attached stay.
    _paste_image(form.locator("textarea"))
    chooser.set_input_files({"name": "huge.png", "mimeType": "image/png", "buffer": b"x" * (11 * 1024 * 1024)})
    expect(form.locator("[role='alert']")).to_contain_text("at most 10 MB")
    expect(form.locator(".goal-image-preview")).to_have_count(1)

    # Refused by the server, which looks at the contents.
    chooser.set_input_files({"name": "fake.png", "mimeType": "image/png", "buffer": b"<html></html>"})
    expect(form.locator(".goal-image-preview")).to_have_count(2)
    form.locator("button[type='submit']").click()
    expect(form.locator("[role='alert']")).to_contain_text("PNG, JPEG or WebP")
    expect(form.locator("textarea")).to_have_value("Do not lose this")
    expect(form.locator(".goal-image-preview")).to_have_count(2)
    expect(goal.locator(".goal-log")).to_have_count(0)
