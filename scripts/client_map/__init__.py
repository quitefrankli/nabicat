"""Render a self-contained map page of the clients behind logged requests."""

import fnmatch
import ipaddress
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import requests
from jinja2 import Environment, FileSystemLoader

from web_app.config import ConfigManager

_BUCKETS = {"hour": timedelta(hours=1), "day": timedelta(days=1)}


def _matching_hits(events, path_filter, excluded_ips) -> list[tuple[datetime, str]]:
    """Return (local time, IP) of the request events that pass the filters."""
    hits = []
    for event in events:
        fields = event["fields"]
        ip = fields.get("ip")
        if not ip or any(fnmatch.fnmatchcase(ip, pattern) for pattern in excluded_ips):
            continue
        # Some apps' paths are redacted from the logs, so they never match a filter.
        if path_filter and not fnmatch.fnmatchcase(fields.get("path") or "", path_filter):
            continue
        # Naive local times keep day buckets aligned across daylight saving changes.
        hits.append((datetime.fromisoformat(event["timestamp"]).astimezone().replace(tzinfo=None), ip))
    return hits


def _floor_time(value: datetime, bucket: str) -> datetime:
    value = value.replace(minute=0, second=0, microsecond=0)
    return value.replace(hour=0) if bucket == "day" else value


def _build_series(hits, interval: str | None) -> dict:
    if not hits:
        return {"bucket": interval or "hour", "points": []}
    first, last = min(hits)[0], max(hits)[0]
    bucket = interval or ("day" if last - first > timedelta(days=4) else "hour")
    ips_by_time: dict[datetime, Counter] = {}
    for time, ip in hits:
        ips_by_time.setdefault(_floor_time(time, bucket), Counter())[ip] += 1

    points = []
    cursor = _floor_time(first, bucket)
    while cursor <= last:
        ips = ips_by_time.get(cursor, Counter())
        points.append({
            "time": cursor.isoformat(),
            "count": ips.total(),
            "ips": [{"ip": ip, "count": count}
                    for ip, count in ips.most_common(ConfigManager().client_map.tooltip_max_ips)],
        })
        cursor += _BUCKETS[bucket]
    return {"bucket": bucket, "points": points}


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


def render_client_map(events, *, path_filter=None, excluded_ips=(), interval=None) -> str:
    """Build the page from ``request.started`` events as returned by the logs API."""
    hits = _matching_hits(events, path_filter, excluded_ips)
    counts = Counter(ip for _, ip in hits)
    shown = counts.most_common(ConfigManager().client_map.max_ips)
    locations = _geolocate([ip for ip, _ in shown if ipaddress.ip_address(ip).is_global])
    data = {
        "points": [{"ip": ip, "count": count, **locations[ip]} for ip, count in shown if ip in locations],
        "series": _build_series(hits, interval),
        "limited": len(counts) > len(shown),
    }
    folder = Path(__file__).parent
    return Environment(loader=FileSystemLoader(folder), autoescape=True).get_template("page.html").render(
        data=data,
        unique_ips=len(counts),
        request_count=len(hits),
        path_filter=path_filter,
        excluded_ips=excluded_ips,
        generated_at=datetime.now().astimezone(),
        css=(folder / "map.css").read_text(),
        js=(folder / "map.js").read_text(),
    )
