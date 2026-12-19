from urllib.parse import parse_qs, urlparse

from web_app.data_interface import DataInterface


def _add_user(username: str, password: str) -> None:
    di = DataInterface()
    with di.edit_users() as users:
        users.add(di.generate_new_user(username, password))


def test_shared_app_link_survives_login_and_account_actions_land_on_the_right_page(client):
    _add_user("friend", "pw")

    launcher = client.get("/apps").get_data(as_text=True)
    assert 'href="/account/login"' in launcher

    shared = client.get("/tubio/")
    assert shared.status_code == 302
    login_url = urlparse(shared.headers["Location"])
    assert login_url.path == "/account/login"
    next_url = parse_qs(login_url.query)["next"][0]

    login = client.post("/account/login", data={"username": "friend", "password": "pw", "next": next_url})
    assert login.headers["Location"] == "/tubio/"

    logout = client.post("/account/logout")
    assert logout.headers["Location"] == "/?clear_cache=1"

    plain_login = client.post("/account/login", data={"username": "friend", "password": "pw"})
    assert plain_login.headers["Location"] == "/apps"


def test_visitor_pinning_their_own_post_signs_up_and_reaches_the_new_post_page(client):
    _add_user("taken", "pw")
    keeps_address = '<input type="hidden" name="next" value="/loft/new">'
    sign_up_page = client.get("/account/register?next=/loft/new").get_data(as_text=True)
    assert "Pin your own" in sign_up_page and keeps_address in sign_up_page
    assert 'href="/account/login?next=/loft/new"' in sign_up_page

    # A mistake stays on the page with the username and return address, never the password.
    for username, password, error in (
        ("taken", "s3cret", "That username is taken"),
        ("José", "s3cret", "Username can&#39;t contain"),
        ("newcomer", "s3cret word", "Password can&#39;t contain"),
    ):
        failed = client.post("/account/register", data={"username": username, "password": password, "next": "/loft/new"})
        failed_page = failed.get_data(as_text=True)
        assert failed.status_code == 400
        assert error in failed_page and f'value="{username}"' in failed_page and keeps_address in failed_page
        assert "s3cret" not in failed_page

    failed_login = client.post("/account/login", data={"username": "taken", "password": "wrong", "next": "/loft/new"})
    assert failed_login.headers["Location"] == "/account/login?next=/loft/new"
    assert 'href="/account/register?next=/loft/new"' in client.get(failed_login.headers["Location"]).get_data(as_text=True)

    signed_up = client.post("/account/register", data={"username": "newcomer", "password": "pw", "next": "/loft/new"})
    assert signed_up.headers["Location"] == "/loft/new"
    assert client.get("/loft/new").status_code == 200

    off_site = client.post("/account/register", data={"username": "other", "password": "pw", "next": "//evil.com"})
    assert off_site.headers["Location"] == "/apps"
