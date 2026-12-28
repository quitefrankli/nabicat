"""Front-page collage, contents card and topic pages."""

import re

from bs4 import BeautifulSoup

from web_app.loft.data_interface import (
    DataInterface,
    GalleryItem,
    PostVisibility,
)
from web_app.users import User

OWNER = User(username="owner", password="pw", folder="owner")


def _gallery(project: str, title: str, items: list[GalleryItem], *,
             visibility: PostVisibility = PostVisibility.PUBLIC, date: str = "") -> str:
    di = DataInterface()
    project_slug, post_slug = di.create_gallery_post(OWNER, project, title, "")
    with di.edit_meta() as store:
        meta = store.projects[project_slug].posts[post_slug]
        meta.template_data.items = items
        meta.visibility = visibility
        if date:
            meta.date = date
    return post_slug


def _image(name: str) -> GalleryItem:
    return GalleryItem(type="image", filename=name, thumb=f"thumbs/{name}.webp")


def test_home_collage_takes_public_images_from_distinct_posts(projects_dir):
    for index in range(4):
        _gallery("cats", f"Public {index}", [_image(f"p{index}a.webp"), _image(f"p{index}b.webp")])
    _gallery("cats", "Hidden", [_image("hidden.webp")], visibility=PostVisibility.UNLISTED)
    _gallery("cats", "Secret", [_image("secret.webp")], visibility=PostVisibility.RESTRICTED)
    _gallery("cats", "Clips", [GalleryItem(type="video", filename="clip.mp4", thumb="thumbs/clip.mp4.webp")])
    _gallery("cats", "Legacy", [GalleryItem(type="image", filename="legacy.webp")])

    pieces = DataInterface().get_home_collage(5)

    assert len(pieces) == 5
    assert len({piece.post for piece in pieces}) == 5
    images = {piece.image for piece in pieces}
    assert not images & {"thumbs/hidden.webp.webp", "thumbs/secret.webp.webp", "thumbs/clip.mp4.webp"}
    assert "legacy.webp" in images

    every_image = DataInterface().get_home_collage(100)
    assert len(every_image) == 9
    assert len({piece.image for piece in every_image}) == 9


def _contents_entry(name: str, count: int) -> str:
    return f'<span>{name}</span><span class="loft-contents-leader" aria-hidden="true"></span><span>{count}</span>'


def _link_targets(page: str) -> list[str]:
    return re.findall(r'<a\s[^>]*href="([^"]+)"', page)


def test_front_page_shows_public_pictures_and_only_loft_links(client, projects_dir, auth_loader):
    _gallery("cats", "Nap", [_image("nap.webp")], date="2026-01-01T00:00:00")
    _gallery("cats", "Zoomies", [_image("zoom.webp")], date="2026-02-01T00:00:00")
    _gallery("cats", "Draft", [_image("draft.webp")], visibility=PostVisibility.UNLISTED)
    _gallery("secrets", "Hidden", [_image("hidden.webp")], visibility=PostVisibility.RESTRICTED)
    _gallery("secrets", "Buried", [], visibility=PostVisibility.RESTRICTED)

    visitor_page = client.get("/").get_data(as_text=True)
    assert 'data-gallery-src="/loft/cats/nap/thumbs/nap.webp.webp"' in visitor_page
    assert "draft.webp" not in visitor_page and "hidden.webp" not in visitor_page
    assert _contents_entry("cats", 2) in visitor_page
    assert "secrets" not in visitor_page
    # Besides Loft pages, visitors get the navbar's account icon and the invitation to post.
    invitation = "/account/register?next=/loft/new"
    assert [href for href in _link_targets(visitor_page) if href != "/" and not href.startswith("/loft/")] == [
        "/account/login?next=/", invitation,
    ]
    assert client.get("/loft/secrets/").status_code == 404

    admin = auth_loader(User(username="admin", password="pw", folder="admin", is_admin=True))
    with client.session_transaction() as session:
        session["_user_id"] = admin.get_id()
    admin_page = client.get("/").get_data(as_text=True)
    assert "draft.webp" not in admin_page and "hidden.webp" not in admin_page
    assert _contents_entry("cats", 3) in admin_page
    assert _contents_entry("secrets", 2) in admin_page
    assert 'href="/loft/new"' in admin_page
    assert invitation not in admin_page
    # Apps are linked from the navbar only, never from the page itself.
    admin_content = str(BeautifulSoup(admin_page, "html.parser").main)
    assert [href for href in _link_targets(admin_content) if href != "/" and not href.startswith("/loft/")] == []

    topic_page = client.get("/loft/secrets/").get_data(as_text=True)
    assert 'href="/loft/secrets/" aria-current="page"' in topic_page
    assert '<a class="loft-contents-heading" href="/"' in topic_page
    assert client.get("/loft/").headers["Location"] == "/"


def test_contents_lists_topics_by_newest_visible_post(client, projects_dir, auth_loader):
    _gallery("ants", "Old", [], date="2026-01-01T00:00:00")
    _gallery("bees", "Older", [], date="2025-01-01T00:00:00")
    _gallery("bees", "Newest", [], date="2026-03-01T00:00:00")
    _gallery("cats", "Middle", [], date="2026-02-01T00:00:00")
    _gallery("ants", "Hidden", [], visibility=PostVisibility.RESTRICTED, date="2026-04-01T00:00:00")

    def topics():
        links = _link_targets(client.get("/").get_data(as_text=True))
        return [href for href in links if re.fullmatch(r"/loft/(ants|bees|cats)/", href)]

    assert topics() == ["/loft/bees/", "/loft/cats/", "/loft/ants/"]

    admin = auth_loader(User(username="admin", password="pw", folder="admin", is_admin=True))
    with client.session_transaction() as session:
        session["_user_id"] = admin.get_id()
    assert topics() == ["/loft/ants/", "/loft/bees/", "/loft/cats/"]


def test_topic_with_one_visible_post_opens_that_post(client, projects_dir, auth_loader):
    post = _gallery("cats", "Nap", [])
    _gallery("cats", "Hidden", [], visibility=PostVisibility.RESTRICTED)

    response = client.get("/loft/cats/")
    assert (response.status_code, response.location) == (302, f"/loft/cats/{post}/")

    admin = auth_loader(User(username="admin", password="pw", folder="admin", is_admin=True))
    with client.session_transaction() as session:
        session["_user_id"] = admin.get_id()
    assert client.get("/loft/cats/").status_code == 200
