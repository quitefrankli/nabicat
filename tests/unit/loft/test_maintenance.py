"""Maintenance API end-to-end with the Loft thumbnail backfill job."""

import pytest

from web_app.api_auth import issue_api_token
from web_app.data_interface import DataInterface as BaseDataInterface
from web_app.loft.data_interface import DataInterface
from web_app.users import User

from .helpers import _png_file_storage, _post_meta


@pytest.fixture
def maintenance_api(client, projects_dir):
    users = [User.create(username=name, password="pass", folder=name, is_admin=admin)
             for name, admin in [("admin", True), ("reader", False)]]
    with BaseDataInterface().edit_users() as model:
        model.root = users

    def call(payload, username="admin"):
        with client.application.app_context():
            token = issue_api_token(next(user for user in users if user.id == username))
        return client.post("/api/maintenance", json=payload,
                           headers={"Authorization": f"Bearer {token}"})

    return call


def test_backfill_is_dry_run_by_default_then_applies_once(maintenance_api, projects_dir):
    di = DataInterface()
    alice = User("alice", "x", "fa", is_admin=False)
    proj, post = di.create_gallery_post(alice, "Cats", "Legacy", "")
    di.add_gallery_media(alice, proj, post, [_png_file_storage("nap.png", size=(1600, 800))])
    # Simulate an item uploaded before thumbnails existed.
    thumb_path = projects_dir / proj / post / "thumbs" / "nap.webp.webp"
    thumb_path.unlink()
    with di.edit_meta() as store:
        store.projects[proj].posts[post].template_data.items[0].thumb = None

    listing = maintenance_api({}).get_json()
    assert "loft-backfill-thumbnails" in [job["name"] for job in listing["jobs"]]

    dry = maintenance_api({"job": "loft-backfill-thumbnails"}).get_json()
    assert dry["dry_run"] is True
    assert dry["summary"] == "1 gallery item(s) without a thumbnail"
    assert not thumb_path.exists()

    applied = maintenance_api({"job": "loft-backfill-thumbnails", "dry_run": False}).get_json()
    assert applied["summary"] == "1 processed, 0 failed"
    assert thumb_path.exists()
    assert _post_meta(projects_dir, proj, post)["template-data"]["items"][0]["thumb"] == "thumbs/nap.webp.webp"

    again = maintenance_api({"job": "loft-backfill-thumbnails", "dry_run": False}).get_json()
    assert again["summary"] == "0 processed, 0 failed"


def test_rejects_non_admins_and_unknown_jobs(maintenance_api, projects_dir):
    assert maintenance_api({"job": "loft-backfill-thumbnails"}, username="reader").status_code in (401, 403)
    unknown = maintenance_api({"job": "rm-everything"})
    assert unknown.status_code == 400
    assert "Unknown maintenance job" in unknown.get_json()["error"]
    assert maintenance_api({"job": "loft-backfill-thumbnails", "dry_run": "no"}).status_code == 400
