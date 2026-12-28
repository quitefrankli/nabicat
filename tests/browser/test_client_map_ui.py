"""Filters on the generated client map page."""

import pytest
from playwright.sync_api import expect

from scripts import client_map

# Stands in for the map library, which the page loads from a CDN: every call returns the same object.
MAP_LIBRARY_STUB = "window.L = new Proxy(function () {}, { get: () => window.L, apply: () => window.L });"


@pytest.fixture
def map_page(page, tmp_path, monkeypatch):
    countries = {"1.1.1.1": "Australia", "1.145.63.44": "Australia", "81.139.56.100": "United Kingdom"}
    monkeypatch.setattr(client_map, "_geolocate", lambda ips: {
        ip: {"country": countries[ip], "region": "", "city": "", "lat": 0.0, "lon": 0.0,
             "isp": "", "proxy": False, "hosting": False}
        for ip in ips if ip in countries
    })
    visits = {
        "1.1.1.1": ["/static/style.css", "/loft/cats", "/loft/cats/edit"],
        "1.145.63.44": ["/static/style.css", "/tubio/"],
        "81.139.56.100": ["/static/style.css"],
        "9.9.9.9": ["/robots.txt", "/loft/cats"],
    }
    output = tmp_path / "map.html"
    output.write_text(client_map.render_client_map([
        {"timestamp": "2026-05-12T10:00:00+00:00", "fields": {"ip": ip, "path": path, "route": "/known"}}
        for ip, paths in visits.items() for path in paths
    ]))
    page.route("https://**", lambda route: route.abort())
    page.add_init_script(MAP_LIBRARY_STUB)
    page.goto(output.as_uri())
    return page


def test_filters_choose_visitors(map_page):
    ips = map_page.locator("[data-ip] strong")
    path, excluded = map_page.get_by_label("Visited path"), map_page.get_by_label("Exclude IPs")

    expect(ips).to_have_text(["1.1.1.1", "1.145.63.44", "81.139.56.100"])
    expect(map_page.locator("#map-bots-hidden")).to_have_text("1")

    path.fill("/loft")
    expect(ips).to_have_text(["1.1.1.1"])
    expect(map_page.locator("#map-requests")).to_have_text("2")
    path.fill("/loft/*/edit")
    expect(map_page.locator("#map-requests")).to_have_text("1")
    path.fill("/loft")
    map_page.get_by_label("Show").select_option("Everyone")
    expect(ips).to_have_text(["1.1.1.1", "9.9.9.9"])
    map_page.get_by_label("Show").select_option("Likely bots")
    expect(ips).to_have_text(["9.9.9.9"])

    path.fill("")
    map_page.get_by_label("Show").select_option("Likely people")
    map_page.get_by_label("Minimum requests").fill("2")
    expect(ips).to_have_text(["1.1.1.1", "1.145.63.44"])
    excluded.fill("8.8.8.8, 1.145.*")
    expect(ips).to_have_text(["1.1.1.1"])


def test_choosing_a_country_narrows_the_visitors_until_chosen_again(map_page):
    ips = map_page.locator("[data-ip] strong")
    country = map_page.locator("[data-country='Australia']")
    expect(country.locator(".map-list-count")).to_have_text("2")

    country.click()
    expect(ips).to_have_text(["1.1.1.1", "1.145.63.44"])
    expect(map_page.locator("#map-visitors")).to_have_text("2")
    country.click()
    expect(ips).to_have_count(3)
