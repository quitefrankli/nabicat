"""Focused Loft tests."""

from io import BytesIO
from web_app.config import ConfigManager
from web_app.loft.data_interface import DataInterface
from web_app.users import User
from werkzeug.test import EnvironBuilder
import base64
import gzip
import json
import os
import web_app.auth as helpers
import web_app.loft as loft_module
from PIL import Image
import pytest

from .helpers import _make_post, _png_file_storage, _post_meta, _raw_post_archive


class TestGalleryEditRoute:
    def test_new_gallery_rejects_request_over_configured_size_before_parsing(
        self,
        client,
        projects_dir,
        monkeypatch,
    ):
        alice = User("alice", "x", "fa", is_admin=False)
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: alice if username == alice.get_id() else None,
        )
        monkeypatch.setattr(
            ConfigManager().loft,
            "gallery_request_max_bytes",
            1,
        )
        with client.session_transaction() as session:
            session["_user_id"] = alice.get_id()
            session["_fresh"] = True

        response = client.post(
            "/loft/new",
            data={
                "project_new": "Album",
                "title": "Too large",
                "files": (BytesIO(b"image bytes"), "photo.jpg"),
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )

        assert response.status_code == 413
        assert "size limit" in response.get_json()["error"]
        assert list(projects_dir.iterdir()) == []

    def test_new_gallery_limits_unknown_length_request_stream(
        self,
        client,
        projects_dir,
        monkeypatch,
    ):
        alice = User("alice", "x", "fa", is_admin=False)
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: alice if username == alice.get_id() else None,
        )
        monkeypatch.setattr(
            ConfigManager().loft,
            "gallery_request_max_bytes",
            1,
        )
        monkeypatch.setitem(
            client.application.config,
            "WTF_CSRF_ENABLED",
            True,
        )
        with client.session_transaction() as session:
            session["_user_id"] = alice.get_id()
            session["_fresh"] = True

        builder = EnvironBuilder(
            path="/loft/new",
            method="POST",
            data={
                "project_new": "Album",
                "title": "Unknown length",
                "files": (BytesIO(b"image bytes"), "photo.jpg"),
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        environ = builder.get_environ()
        environ.pop("CONTENT_LENGTH", None)
        environ["wsgi.input_terminated"] = True

        response = client.open(environ)

        assert response.status_code == 413
        assert "size limit" in response.get_json()["error"]
        assert list(projects_dir.iterdir()) == []

    def test_new_gallery_post_upload_uses_ajax_progress_contract(self, client, projects_dir, monkeypatch):
        alice = User("alice", "x", "fa", is_admin=False)
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: alice if username == alice.get_id() else None,
        )

        with client.session_transaction() as sess:
            sess["_user_id"] = alice.get_id()
            sess["_fresh"] = True

        new_response = client.get("/loft/new")
        assert b"data-gallery-upload-form" in new_response.data
        assert b"data-gallery-upload-progress" in new_response.data
        assert "5 videos of 5 minutes each" in " ".join(new_response.text.split())
        assert b"Choose an existing topic" in new_response.data
        assert b"New topic" in new_response.data
        assert b"Projects" not in new_response.data

        response = client.post(
            "/loft/new",
            data={
                "project_new": "Album",
                "title": "Trip",
                "description": "desc",
                "files": (BytesIO(_png_file_storage("photo.png").read()), "photo.png"),
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        assert response.get_json()["redirect_url"] == "/loft/album/trip/"
        post_dir = projects_dir / "album" / "trip"
        assert not (post_dir / "photo.png").exists()
        assert (post_dir / "photo.webp").exists()
        assert (post_dir / "thumbs" / "photo.webp.webp").exists()

    def test_update_post_uploads_selected_images(self, client, projects_dir, monkeypatch):
        di = DataInterface()
        alice = User("alice", "x", "fa", is_admin=False)
        proj, post = di.create_gallery_post(alice, "Album", "Trip", "desc")
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: alice if username == alice.get_id() else None,
        )

        with client.session_transaction() as sess:
            sess["_user_id"] = alice.get_id()
            sess["_fresh"] = True

        edit_response = client.get(f"/loft/{proj}/{post}/edit")
        assert b">Upload<" not in edit_response.data

        response = client.post(
            f"/loft/{proj}/{post}/edit",
            data={
                "title": "Updated Trip",
                "description": "new desc",
                "files": (BytesIO(_png_file_storage("photo.png").read()), "photo.png"),
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
            content_type="multipart/form-data",
        )

        assert response.status_code == 200
        assert response.get_json()["redirect_url"] == f"/loft/{proj}/{post}/"
        post_dir = projects_dir / proj / post
        assert not (post_dir / "photo.png").exists()
        assert (post_dir / "photo.webp").exists()
        assert _post_meta(projects_dir, proj, post)["template-data"]["items"] == [
            {"type": "image", "filename": "photo.webp", "thumb": "thumbs/photo.webp.webp"}
        ]

    def test_edit_gallery_exposes_audio_controls_and_saves_media_order(
        self, client, projects_dir, monkeypatch
    ):
        di = DataInterface()
        alice = User("alice", "x", "fa", is_admin=False)
        proj, post = di.create_gallery_post(alice, "Album", "Reorder", "")
        di.add_gallery_media(
            alice, proj, post, [_png_file_storage("one.png"), _png_file_storage("two.png")]
        )
        with di.edit_meta() as store:
            td = store.projects[proj].posts[post].template_data
            td.items.append(type(td.items[0])(type="video", filename="sound.mp4", has_audio=True))
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: alice if username == alice.get_id() else None,
        )
        with client.session_transaction() as sess:
            sess["_user_id"] = alice.get_id()
            sess["_fresh"] = True

        edit_response = client.get(f"/loft/{proj}/{post}/edit")
        assert b"data-reorder-grid" in edit_response.data
        assert b"data-reorder-handle" not in edit_response.data
        assert b"data-reorder-previous" in edit_response.data
        assert b"data-reorder-next" in edit_response.data
        assert b"data-video-sound" in edit_response.data

        response = client.post(
            f"/loft/{proj}/{post}/edit",
            data={
                "title": "Reorder",
                "description": "",
                "media_order": '["sound.mp4","two.webp","one.webp"]',
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
        )

        assert response.status_code == 200
        assert [
            item["filename"]
            for item in _post_meta(projects_dir, proj, post)["template-data"]["items"]
        ] == ["sound.mp4", "two.webp", "one.webp"]

    def test_edit_gallery_rejects_stale_media_order(self, client, projects_dir, monkeypatch):
        di = DataInterface()
        alice = User("alice", "x", "fa", is_admin=False)
        proj, post = di.create_gallery_post(alice, "Album", "Reorder", "")
        di.add_gallery_media(alice, proj, post, [_png_file_storage("one.png")])
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: alice if username == alice.get_id() else None,
        )
        with client.session_transaction() as sess:
            sess["_user_id"] = alice.get_id()
            sess["_fresh"] = True

        response = client.post(
            f"/loft/{proj}/{post}/edit",
            data={"title": "Reorder", "description": "", "media_order": '["missing.webp"]'},
            headers={"X-Requested-With": "XMLHttpRequest"},
        )

        assert response.status_code == 400
        assert "Media order" in response.get_json()["error"]
        assert _post_meta(projects_dir, proj, post)["title"] == "Reorder"


class TestGalleryAssetDelivery:
    def test_video_asset_supports_byte_ranges_and_correct_mime_type(
        self,
        client,
        projects_dir,
    ):
        data_interface = DataInterface()
        owner = User("alice", "x", "fa", is_admin=False)
        project, post = data_interface.create_gallery_post(
            owner,
            "Album",
            "Range request",
            "",
        )
        video = projects_dir / project / post / "clip.mp4"
        video.write_bytes(b"0123456789")

        response = client.get(
            f"/loft/{project}/{post}/clip.mp4",
            headers={"Range": "bytes=2-5"},
        )

        assert response.status_code == 206
        assert response.data == b"2345"
        assert response.content_type == "video/mp4"
        assert response.headers["Accept-Ranges"] == "bytes"


class TestRestrictedPostRoute:
    def test_restricted_post_direct_url_requires_elevated_user(self, client, projects_dir, monkeypatch):
        _make_post(projects_dir, "ideas", "private")
        meta = json.loads((projects_dir.parent / "meta.json").read_text())
        meta["projects"]["ideas"]["posts"]["private"]["visibility"] = "restricted"
        (projects_dir.parent / "meta.json").write_text(json.dumps(meta))

        assert client.get("/loft/ideas/private/").status_code == 404

        elevated = User("eve", "x", "fe", is_elevated=True)
        monkeypatch.setattr(
            helpers.login_manager,
            "_user_callback",
            lambda username: elevated if username == elevated.get_id() else None,
        )
        with client.session_transaction() as sess:
            sess["_user_id"] = elevated.get_id()
            sess["_fresh"] = True

        response = client.get("/loft/ideas/private/")

        assert response.status_code == 200
        assert b"<h1>test</h1>" in response.data


    @pytest.mark.parametrize("escape", ["%2e%2e/private", "%2e%2e/%2e%2e/ideas/private"])
    def test_public_post_asset_path_cannot_reach_restricted_post(self, client, projects_dir, escape):
        _make_post(projects_dir, "ideas", "public")
        _make_post(projects_dir, "ideas", "private")
        meta = json.loads((projects_dir.parent / "meta.json").read_text())
        meta["projects"]["ideas"]["posts"]["private"]["visibility"] = "restricted"
        (projects_dir.parent / "meta.json").write_text(json.dumps(meta))

        assert client.get("/loft/ideas/public/index.html").status_code == 200
        assert client.get(f"/loft/ideas/public/{escape}/index.html").status_code == 404

    def test_dot_segments_cannot_hide_a_post_from_its_visibility(self, client, projects_dir):
        _make_post(projects_dir, "ideas", "private")
        with DataInterface().edit_meta() as store:
            store.projects["ideas"].posts["private"].visibility = loft_module.PostVisibility.RESTRICTED

        for path in (
            "/loft/./ideas/private/index.html", "/loft/%2e/ideas/private/index.html",
            "/loft/ideas/./private/index.html", "/loft/ideas/%2e/private/index.html",
            "/loft/ideas/%2e%2e/ideas/private/index.html",
            "/loft/%2e/ideas/", "/loft/%2e/", "/loft/%2e%2e/",
        ):
            assert client.get(path).status_code == 404, path


class TestRawPostRoutes:
    def test_upload_persists_unlisted_visibility(
        self,
        client,
        projects_dir,
        monkeypatch,
    ):
        archive = gzip.decompress(base64.b64decode(_raw_post_archive()))
        monkeypatch.setattr(
            loft_module, "parse_upload_request",
            lambda: ({"project": "quitefrankli", "post_name": "quitefrankli",
                      "visibility": "unlisted"}, BytesIO(archive)),
        )

        response = client.post("/loft/api/upload_post")

        assert response.status_code == 200
        assert _post_meta(
            projects_dir,
            "quitefrankli",
            "quitefrankli",
        )["visibility"] == "unlisted"

    def test_replacement_keeps_visibility_unless_one_is_given(self, client, projects_dir, monkeypatch):
        archive = gzip.decompress(base64.b64decode(_raw_post_archive()))

        def visibility_after_upload(**options):
            monkeypatch.setattr(
                loft_module, "parse_upload_request",
                lambda: ({"project": "demos", "post_name": "lights", **options}, BytesIO(archive)),
            )
            assert client.post("/loft/api/upload_post").status_code == 200
            return _post_meta(projects_dir, "demos", "lights")["visibility"]

        assert visibility_after_upload() == "public"
        assert visibility_after_upload(visibility="restricted") == "restricted"
        assert visibility_after_upload() == "restricted"
        assert client.get("/loft/demos/lights/").status_code == 404
        assert visibility_after_upload(visibility="public") == "public"

    def test_optional_cover_is_thumbnailed_and_used_on_topic_page(
        self,
        client,
        projects_dir,
        monkeypatch,
    ):
        cover = _png_file_storage("cover.png", size=(1600, 800)).read()
        archive = gzip.decompress(base64.b64decode(_raw_post_archive({"cover.png": cover})))
        monkeypatch.setattr(
            loft_module, "parse_upload_request",
            lambda: ({"project": "demos", "post_name": "lights"}, BytesIO(archive)),
        )

        assert client.post("/loft/api/upload_post").status_code == 200

        assert _post_meta(projects_dir, "demos", "lights")["cover"] == "thumbs/cover.png.webp"
        with Image.open(projects_dir / "demos" / "lights" / "thumbs" / "cover.png.webp") as thumb:
            assert thumb.format == "WEBP"
            assert thumb.size == (640, 320)
        _make_post(projects_dir, "demos", "other")
        topic_page = client.get("/loft/demos/").get_data(as_text=True)
        assert 'data-gallery-src="/loft/demos/lights/thumbs/cover.png.webp"' in topic_page

    @pytest.mark.parametrize("extra_files,error", [
        ({"cover.jpg": b"not an image"}, "cover.jpg"),
        ({"../escape.html": b"outside"}, "path traversal"),
    ])
    def test_rejected_upload_changes_nothing(self, client, projects_dir, monkeypatch, extra_files, error):
        def upload(post_name):
            archive = gzip.decompress(base64.b64decode(_raw_post_archive(extra_files)))
            monkeypatch.setattr(
                loft_module, "parse_upload_request",
                lambda: ({"project": "demos", "post_name": post_name,
                          "visibility": "restricted"}, BytesIO(archive)),
            )
            return client.post("/loft/api/upload_post")

        rejected = upload("lights")

        assert rejected.status_code == 400
        assert error in rejected.get_json()["error"]
        assert client.get("/loft/demos/lights/").status_code == 404
        assert client.get("/loft/demos/lights/index.html").status_code == 404
        assert client.get("/loft/demos/").status_code == 404
        assert not list(projects_dir.iterdir())
        assert not list((projects_dir.parent / ".raw-post-staging").iterdir())

        # Rejected replacements leave the published post alone.
        _make_post(projects_dir, "demos", "lights")
        assert upload("lights").status_code == 400
        assert b"<h1>test</h1>" in client.get("/loft/demos/lights/").data

    def test_replacing_a_post_swaps_files_and_never_shows_them_under_the_old_visibility(
        self, client, projects_dir, monkeypatch,
    ):
        _make_post(projects_dir, "demos", "lights")
        (projects_dir / "demos" / "lights" / "old.txt").write_text("old")
        archive = gzip.decompress(base64.b64decode(_raw_post_archive({"new.txt": b"new"})))
        monkeypatch.setattr(
            loft_module, "parse_upload_request",
            lambda: ({"project": "demos", "post_name": "lights",
                      "visibility": visibility}, BytesIO(archive)),
        )
        during_swap = []
        real_replace = os.replace

        def replace_and_look(source, destination):
            real_replace(source, destination)
            if destination == projects_dir / "demos" / "lights":
                during_swap.append(client.get("/loft/demos/lights/new.txt").status_code)
        monkeypatch.setattr("web_app.loft.data_interface.os.replace", replace_and_look)

        visibility = "restricted"
        assert client.post("/loft/api/upload_post").status_code == 200
        assert client.get("/loft/demos/lights/new.txt").status_code == 404
        visibility = "public"
        assert client.post("/loft/api/upload_post").status_code == 200
        assert client.get("/loft/demos/lights/new.txt").data == b"new"
        assert client.get("/loft/demos/lights/old.txt").status_code == 404
        assert during_swap == [404, 404]

    def test_upload_rejects_unknown_visibility(
        self,
        client,
        projects_dir,
        monkeypatch,
    ):
        monkeypatch.setattr(
            loft_module, "parse_upload_request",
            lambda: ({"project": "quitefrankli", "post_name": "quitefrankli",
                      "visibility": "secret"}, BytesIO(b"")),
        )

        response = client.post("/loft/api/upload_post")

        assert response.status_code == 400
        assert not (projects_dir / "quitefrankli").exists()

    def test_project_short_url_falls_back_to_same_named_unlisted_post(
        self,
        client,
        projects_dir,
    ):
        _make_post(projects_dir, "profile", "profile")
        meta = json.loads((projects_dir.parent / "meta.json").read_text())
        meta["projects"]["profile"]["posts"]["profile"]["visibility"] = "unlisted"
        (projects_dir.parent / "meta.json").write_text(json.dumps(meta))

        response = client.get("/loft/profile/")

        assert response.status_code == 302
        assert response.location.endswith(
            "/loft/profile/profile/"
        )

    def test_unlisted_post_emits_noindex_and_visibility_notice(self, client, projects_dir):
        _make_post(projects_dir, "profile", "profile")
        meta = json.loads((projects_dir.parent / "meta.json").read_text())
        meta["projects"]["profile"]["posts"]["profile"]["visibility"] = "unlisted"
        (projects_dir.parent / "meta.json").write_text(json.dumps(meta))

        response = client.get("/loft/profile/profile/")

        assert response.status_code == 200
        assert b'<meta name="robots" content="noindex">' in response.data
        assert b"This post is unlisted" in response.data
        assert b"can only be accessed with its direct link" in response.data
        assert b"isn't listed in the Loft contents" in response.data




class TestLoftBrowsing:
    def test_topic_pages_contents_card_and_post_navigation(self, client, projects_dir):
        di = DataInterface()
        alice = User("alice", "x", "fa", is_admin=False)
        proj, older = di.create_gallery_post(alice, "Cats", "Sunny Nap", "")
        di.add_gallery_media(alice, proj, older, [_png_file_storage("nap.png")])
        _, newer = di.create_gallery_post(alice, "Cats", "Zoomies", "")
        _make_post(projects_dir, "experiments", "raw-demo", date="2020-01-01")
        _make_post(projects_dir, "experiments", "raw-sketch", date="2020-01-02")
        with di.edit_meta() as store:
            store.projects[proj].posts[older].date = "2026-01-01T00:00:00"
            store.projects[proj].posts[newer].date = "2026-02-01T00:00:00"

        topic_page = client.get(f"/loft/{proj}/").get_data(as_text=True)
        # Newest first, with titles (not slugs) and lazily-loaded covers; posts
        # without any picture are pinned as handwritten notes.
        assert topic_page.index("Zoomies") < topic_page.index("Sunny Nap")
        assert f'data-gallery-src="/loft/{proj}/{older}/thumbs/nap.webp.webp"' in topic_page
        assert '<span class="loft-piece-note">Zoomies</span>' in topic_page
        assert "raw-demo" not in topic_page
        raw_topic = client.get("/loft/experiments/").get_data(as_text=True)
        assert '<span class="loft-piece-note">raw-demo</span>' in raw_topic

        older_page = client.get(f"/loft/{proj}/{older}/").get_data(as_text=True)
        # Post pages keep the contents card, with the post's topic marked.
        assert f'href="/loft/{proj}/" aria-current="true"' in older_page
        assert f'href="/loft/{proj}/{newer}/"' in older_page
        assert "Newer" in older_page and "Older" not in older_page
