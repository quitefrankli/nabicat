from io import BytesIO

import pytest
from bs4 import BeautifulSoup
from PIL import Image

from web_app.config import ConfigManager
from web_app.data_interface import DataInterface


@pytest.fixture(autouse=True)
def _unlocked(unlocked_keyholder):
    """Several apps' data is encrypted, so these tests run with the server unlocked."""


def _head(client, path):
    response = client.get(path)
    assert response.status_code == 200, path
    return BeautifulSoup(response.data, "html.parser").head


def _icon(client, url):
    response = client.get(url)
    assert response.status_code == 200, url
    return Image.open(BytesIO(response.data))


def test_each_app_installs_with_its_own_name_icon_and_start_page(app, client):
    di = DataInterface()
    user = di.generate_new_user("installer", "pw")
    with di.edit_users() as users:
        users.add(user)
    client.post("/account/login", data={"username": "installer", "password": "pw"})
    # Phones may fetch manifests and icons without the session cookie.
    anonymous = app.test_client()

    icon_urls = set()
    for home_screen_app in ConfigManager().home_screen_apps.values():
        head = _head(client, home_screen_app.start_url or "/apps")
        response = anonymous.get(head.find("link", rel="manifest")["href"])
        assert response.mimetype == "application/manifest+json"
        manifest = response.get_json()
        assert manifest["name"] == home_screen_app.name
        assert manifest.get("start_url") == home_screen_app.start_url
        assert manifest["scope"] == "/"

        icon_url = head.find("link", rel="apple-touch-icon")["href"]
        assert manifest["icons"][0]["src"] == icon_url
        icon = _icon(anonymous, icon_url)
        # iOS ignores icons that are not square and paints transparency black.
        assert f"{icon.width}x{icon.height}" == manifest["icons"][0]["sizes"]
        assert icon.width == icon.height and icon.mode == "RGB"
        icon_urls.add(icon_url)

    assert len(icon_urls) == len(ConfigManager().home_screen_apps)


def test_other_pages_use_the_nabicat_icon_and_open_where_they_were_added(client):
    head = _head(client, "/qread/")
    assert "home-screen/nabicat.png" in head.find("link", rel="apple-touch-icon")["href"]
    assert head.find("link", rel="manifest") is None
    assert client.get("/manifest/qread.webmanifest").status_code == 404
