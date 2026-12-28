"""Render a self-contained page showing where the clients behind logged requests are."""

import ipaddress
from datetime import datetime
from pathlib import Path

import requests
from jinja2 import Environment, FileSystemLoader

from web_app.config import ConfigManager


def _collect_visitors(events) -> tuple[list[dict], list[str]]:
    """Group ``request.started`` events by public IP; hits refer to the returned paths by index."""
    visitors = {}
    paths = {}
    for event in events:
        fields = event["fields"]
        ip = fields.get("ip")
        if not ip or not ipaddress.ip_address(ip).is_global:
            continue
        visitor = visitors.setdefault(ip, {"ip": ip, "hits": [], "users": set(), "unknown": 0})
        # Apps with sensitive URLs log only the route.
        path = fields.get("path") or fields.get("route") or ""
        time = int(datetime.fromisoformat(event["timestamp"]).timestamp())
        visitor["hits"].append((time, paths.setdefault(path, len(paths))))
        visitor["unknown"] += fields.get("route") is None
        if fields.get("user"):
            visitor["users"].add(fields["user"])
    return list(visitors.values()), list(paths)


def _bot_signs(visitor: dict, paths: list[str]) -> list[str]:
    """Explain what in a visitor's requests looks automated."""
    config = ConfigManager().client_map
    visited = {paths[index] for _, index in visitor["hits"]}
    signs = []
    if "/robots.txt" in visited:
        signs.append("Read robots.txt")
    if (visitor["unknown"] >= config.prober_min_unknown
            and visitor["unknown"] >= config.prober_unknown_share * len(visitor["hits"])):
        signs.append("Mostly tried pages that don't exist")
    # Browsers load styles and scripts, or check the service worker when those are cached.
    if not any("/static/" in path or path == "/service-worker.js" for path in visited):
        signs.append("Never loaded styles or scripts")
    return signs


def _geolocate(ips: list[str]) -> dict[str, dict]:
    config = ConfigManager().client_map
    locations = {}
    for start in range(0, len(ips), config.geo_batch_size):
        response = requests.post(
            config.geo_url,
            params={"fields": "status,query,country,regionName,city,lat,lon,isp,proxy,hosting"},
            json=ips[start:start + config.geo_batch_size],
            timeout=config.geo_timeout_s,
        )
        response.raise_for_status()
        for item in response.json():
            if item["status"] == "success":
                locations[item["query"]] = {
                    "country": item["country"],
                    "region": item["regionName"],
                    "city": item["city"],
                    "lat": float(item["lat"]),
                    "lon": float(item["lon"]),
                    "isp": item["isp"],
                    "proxy": item["proxy"],
                    "hosting": item["hosting"],
                }
    return locations


def render_client_map(events) -> str:
    """Build the page from ``request.started`` events as returned by the logs API."""
    collected, paths = _collect_visitors(events)
    visitors = [
        {"ip": visitor["ip"], "hits": visitor["hits"], "users": sorted(visitor["users"]),
         "signs": _bot_signs(visitor, paths)}
        for visitor in collected
    ]
    # Locations are limited, so look up the likeliest people first.
    visitors.sort(key=lambda visitor: (not visitor["users"], len(visitor["signs"]), -len(visitor["hits"])))
    locations = _geolocate([visitor["ip"] for visitor in visitors[:ConfigManager().client_map.geo_max_ips]])
    for visitor in visitors:
        visitor["location"] = locations.get(visitor["ip"])
        if visitor["location"] and visitor["location"]["hosting"]:
            visitor["signs"].append("Comes from a hosting provider")
        # Signing in outweighs any sign: only people have accounts.
        visitor["bot"] = bool(visitor["signs"]) and not visitor["users"]

    folder = Path(__file__).parent
    return Environment(loader=FileSystemLoader(folder), autoescape=True).get_template("page.html").render(
        data={"visitors": visitors, "paths": paths},
        generated_at=datetime.now().astimezone(),
        css=(folder / "map.css").read_text(),
        js=(folder / "map.js").read_text(),
    )
