"""Browser page loads get site-styled error pages; other clients keep plain errors."""

from werkzeug.exceptions import TooManyRequests

from web_app.error_pages import http_error_response

HTML = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
IMAGE = {"Accept": "image/avif,image/webp,*/*;q=0.8"}


def test_missing_page_is_styled_for_browsers_only(client):
    page = client.get("/no-such-page", headers=HTML)
    assert page.status_code == 404
    body = page.get_data(as_text=True)
    assert "Page not found" in body and 'class="status-page' in body
    assert 'name="robots" content="noindex"' in body

    image = client.get("/loft/none/none/missing.webp", headers=IMAGE)
    assert image.status_code == 404
    assert "status-page" not in image.get_data(as_text=True)

    api = client.post("/api/no-such-endpoint", headers=HTML)
    assert "status-page" not in api.get_data(as_text=True)


def test_rate_limited_page_reloads_itself(app):
    with app.test_request_context("/loft/", headers=HTML):
        response = http_error_response(TooManyRequests())
    body = response.get_data(as_text=True)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "2"
    assert '<meta http-equiv="refresh" content="2">' in body
    assert "Slow down a little" in body

    with app.test_request_context("/loft/x/y/z.webp", headers=IMAGE):
        assert "Slow down" not in http_error_response(TooManyRequests()).get_data(as_text=True)
