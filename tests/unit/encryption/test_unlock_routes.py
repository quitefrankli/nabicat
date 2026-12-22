import logging

import pytest

from web_app.encryption import client as keyholder_client
from web_app.users import User


def _login(client_, auth_loader, *, is_admin):
    user = auth_loader(User("admin" if is_admin else "alice", "pw", "folder", is_admin=is_admin))
    with client_.session_transaction() as session:
        session["_user_id"] = user.get_id()
        session["_fresh"] = True


@pytest.fixture
def admin(client, auth_loader, caplog):
    caplog.set_level(logging.INFO)
    _login(client, auth_loader, is_admin=True)


def test_correct_passphrase_unlocks(client, admin, keyholder, caplog):
    assert "Encrypted data is locked" in client.get("/encryption/unlock").get_data(as_text=True)

    client.post("/encryption/unlock", data={"passphrase": keyholder.passphrase})

    assert keyholder_client.status().unlocked
    assert "encryption.unlocked" in caplog.text
    assert keyholder.passphrase not in caplog.text


def test_wrong_passphrase_stays_locked_and_is_logged(client, admin, keyholder, caplog):
    client.post("/encryption/unlock", data={"passphrase": "not it"})

    assert not keyholder_client.status().unlocked
    assert "encryption.unlock_rejected" in caplog.text
    assert "wrong_passphrase" in caplog.text


def test_admin_can_lock(client, admin, unlocked_keyholder, caplog):
    client.post("/encryption/lock")

    assert not keyholder_client.status().unlocked
    assert "encryption.locked" in caplog.text


def test_non_admin_is_refused(client, auth_loader, keyholder):
    _login(client, auth_loader, is_admin=False)

    assert client.get("/encryption/unlock").status_code == 302
    assert client.post("/encryption/unlock", data={"passphrase": keyholder.passphrase}).status_code == 403
    assert not keyholder_client.status().unlocked
