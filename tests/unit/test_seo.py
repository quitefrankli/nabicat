import json

import pytest
from bs4 import BeautifulSoup
from web_app.data_interface import DataInterface as BaseDataInterface

from web_app.loft.data_interface import DataInterface


@pytest.fixture
def loft_posts(tmp_path, monkeypatch):
    projects_dir = tmp_path / "loft" / "projects"
    post_dir = projects_dir / "journal" / "first-post"
    post_dir.mkdir(parents=True)
    meta = {
        "projects": {
            "journal": {
                "posts": {
                    "first-post": {
                        "type": "gallery",
                        "title": "First Post",
                        "date": "2026-06-01",
                        "owner": "alice",
                    }
                }
            }
        }
    }
    (projects_dir.parent / "meta.json").write_text(json.dumps(meta))

    def patched_init(self):
        BaseDataInterface.__init__(self)
        self.data_root = tmp_path
        self.projects_dir = projects_dir
        self._content_dir = projects_dir.parent

    monkeypatch.setattr(DataInterface, "__init__", patched_init)


def test_sitemap_lists_public_pages_and_loft_posts(client, loft_posts):
    response = client.get("/sitemap.xml")

    assert response.status_code == 200
    assert response.mimetype == "application/xml"
    body = response.get_data(as_text=True)
    assert "<loc>https://nabicat.site/</loc>" in body
    assert "/apps</loc>" not in body
    assert "<loc>https://nabicat.site/loft/journal/</loc>" in body
    assert "<loc>https://nabicat.site/loft/journal/first-post/</loc>" in body
    assert "<loc>https://nabicat.site/loft/</loc>" not in body
    assert "<loc>https://nabicat.site/simulations/game-of-life</loc>" in body
    assert "/metrics/" not in body


def test_robots_txt_allows_crawlers_and_advertises_sitemap(client):
    response = client.get("/robots.txt")

    assert response.status_code == 200
    assert response.mimetype == "text/plain"
    assert response.get_data(as_text=True) == (
        "User-agent: *\n"
        "Allow: /\n"
        "Sitemap: https://nabicat.site/sitemap.xml\n"
    )


def test_front_page_introduces_the_site_to_search_engines(client, loft_posts):
    head = BeautifulSoup(client.get("/").data, "html.parser").head

    assert head.title.text == "NabiCat - My cat's website"
    description = head.find("meta", attrs={"name": "description"})["content"]
    assert "cat photos" in description
    # Search results cut longer descriptions off.
    assert len(description) <= 160
    assert head.find("meta", property="og:site_name")["content"] == "NabiCat"


def test_public_pages_render_seo_metadata(client):
    response = client.get("/simulations/")

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "<title>Simulations - NabiCat</title>" in body
    assert '<meta name="description" content="Explore interactive browser simulations and experiments on NabiCat.">' in body
    assert '<link rel="canonical" href="http://localhost/simulations/">' in body
    assert '<meta property="og:title" content="Simulations - NabiCat">' in body
