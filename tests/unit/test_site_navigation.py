from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from web_app.data_interface import DataInterface


def _add_user(username: str, password: str, is_admin: bool = False) -> None:
    di = DataInterface()
    user = di.generate_new_user(username, password)
    user.is_admin = is_admin
    with di.edit_users() as users:
        users.add(user)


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


def test_navbar_leads_to_the_account_page_and_links_only_admins_to_apps(client):
    _add_user("friend", "pw")
    _add_user("boss", "pw", is_admin=True)

    def soup(path):
        return BeautifulSoup(client.get(path).text, "html.parser")

    visitor = soup("/").select_one("nav.navbar")
    assert visitor.select_one('a[href="/account/login"]')
    assert not visitor.select('a[href="/apps"], a[href="/accounts"]')

    login_url = client.get("/accounts").headers["Location"]
    assert parse_qs(urlparse(login_url).query)["next"] == ["/accounts"]

    for username, role, sees_apps in (("friend", "Member", False), ("boss", "Admin", True)):
        login = client.post("/account/login", data={"username": username, "password": "pw", "next": "/accounts"})
        assert login.headers["Location"] == "/accounts"
        nav = soup("/").select_one("nav.navbar")
        assert username in nav.select_one('a[href="/accounts"]').text
        assert not nav.select('form, a[href="/account/login"]')
        assert bool(nav.select('a[href="/apps"]')) is sees_apps
        assert soup("/apps").select_one('a[href="/accounts"]')

        account = soup("/accounts").main
        assert account.h1.text == username and role in account.header.text
        assert account.select_one('a[href="/account/delete"]')
        logout, revoke = (form["action"] for form in account.select("form"))
        assert client.post(revoke).headers["Location"] == "/accounts"
        assert client.post(logout).headers["Location"] == "/?clear_cache=1"
        assert soup("/").select_one('nav a[href="/account/login"]')
