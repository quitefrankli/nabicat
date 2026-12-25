import pytest

from web_app.data_interface import DataInterface


@pytest.fixture
def browsers(app):
    """Two browsers signed in to the same account."""
    di = DataInterface()
    with di.edit_users() as users:
        users.add(di.generate_new_user("friend", "old-pw"))
    clients = app.test_client(), app.test_client()
    for client in clients:
        assert _login(client, "old-pw") == "/apps"
    return clients


def _login(client, password: str) -> str:
    return client.post("/account/login", data={"username": "friend", "password": password}).headers["Location"]


def _change(client, current: str, new: str):
    return client.post("/account/password", data={"current_password": current, "new_password": new})


def _signed_in(client) -> bool:
    return client.get("/accounts").status_code == 200


def test_password_change_signs_out_other_browsers_only(app, browsers):
    here, elsewhere = browsers
    for number in range(2):
        current, new = ("old-pw", "new-pw") if number == 0 else ("new-pw", "newer-pw")
        changed = _change(here, current, new)
        assert changed.headers["Location"] == "/accounts"
        assert _signed_in(here) and not _signed_in(elsewhere)
        assert _login(elsewhere, current) == "/account/login"
        assert _login(elsewhere, new) == "/apps" and _signed_in(elsewhere)

    # The long-lived cookie alone also restores the new session.
    with here.session_transaction() as session:
        session.clear()
    assert _signed_in(here)


@pytest.mark.parametrize("current,new,message", [
    ("wrong", "new-pw", "Current password is incorrect"),
    ("old-pw", "", "can&#39;t be empty"),
    ("old-pw", "new pw", "can&#39;t be empty"),
    ("old-pw", "pässword", "can&#39;t be empty"),
])
def test_rejected_password_change_changes_nothing(browsers, current, new, message):
    here, elsewhere = browsers
    rejected = _change(here, current, new)
    assert rejected.status_code == 400 and message in rejected.get_data(as_text=True)
    assert _signed_in(here) and _signed_in(elsewhere)
    assert _login(elsewhere, "old-pw") == "/apps"
