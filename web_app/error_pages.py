"""Site-styled error pages for browser page loads.

Page navigations get a friendly, on-theme page; images, fetch/XHR and API
clients keep werkzeug's plain response so they can handle errors themselves.
"""

from dataclasses import dataclass

from flask import make_response, render_template, request
from werkzeug.exceptions import HTTPException

from web_app.config import ConfigManager


@dataclass(frozen=True)
class ErrorCopy:
    title: str
    message: str
    icon: str


_ERROR_COPY = {
    400: ErrorCopy("That request didn't work", "Something about the request was off. Go back and try again.", "bi-question-circle"),
    401: ErrorCopy("Please log in", "You need to be logged in to see this page.", "bi-person-lock"),
    403: ErrorCopy("No access", "You don't have permission to view this page.", "bi-shield-lock"),
    404: ErrorCopy("Page not found", "This page doesn't exist, or it has moved.", "bi-signpost-split"),
    405: ErrorCopy("That didn't work", "This page can't be used that way.", "bi-question-circle"),
    413: ErrorCopy("That's too large", "What you sent is bigger than NabiCat accepts.", "bi-box-seam"),
    429: ErrorCopy("Slow down a little", "That was a lot of requests in a short time. This page will reload by itself in a moment.", "bi-hourglass-split"),
    500: ErrorCopy("Something went wrong", "NabiCat hit an unexpected problem. Try again in a moment.", "bi-exclamation-triangle"),
    502: ErrorCopy("NabiCat is restarting", "The server is briefly unavailable. Try again in a moment.", "bi-arrow-repeat"),
    503: ErrorCopy("NabiCat is busy", "The server is briefly unavailable. Try again in a moment.", "bi-arrow-repeat"),
}


def _is_page_navigation() -> bool:
    # Browsers list text/html explicitly only for page loads.
    return (
        any(value == "text/html" for value, _ in request.accept_mimetypes)
        and request.headers.get("X-Requested-With") != "XMLHttpRequest"
        and not request.path.startswith("/api/")
    )


def http_error_response(error: HTTPException):
    if error.code is None or error.code < 400 or not _is_page_navigation():
        return error.get_response()
    copy = _ERROR_COPY.get(error.code) or ErrorCopy(
        error.name, "Something went wrong with this page.", "bi-exclamation-circle",
    )
    retry_after_s = ConfigManager().rate_limited_retry_after_s if error.code == 429 else None
    response = make_response(
        render_template("error.html", status=error.code, copy=copy, retry_after_s=retry_after_s),
        error.code,
    )
    # Keep headers such as Allow (405) and WWW-Authenticate (401).
    for name, value in error.get_response().headers.items():
        if name.lower() not in ("content-type", "content-length"):
            response.headers.setdefault(name, value)
    if retry_after_s is not None:
        response.headers["Retry-After"] = str(retry_after_s)
    return response
