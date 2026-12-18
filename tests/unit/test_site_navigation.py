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
