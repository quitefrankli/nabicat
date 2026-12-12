"""Tools offered to MCP clients; ``tools/list`` and ``tools/call`` are driven by ``TOOLS``."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from web_app.config import ConfigManager


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict], str]

    def describe(self) -> dict:
        return {"name": self.name, "description": self.description, "inputSchema": self.input_schema}


def _now() -> datetime:
    return datetime.now(ZoneInfo(ConfigManager().mcp_ping_timezone))


def _ping(_arguments: dict) -> str:
    now = _now()
    clock = f"{now.hour % 12 or 12}:{now:%M} {'am' if now.hour < 12 else 'pm'}"
    return f"pong — nabicat is up. Server time is {clock}, {now:%A} {now.day} {now:%B}, Sydney time."


PING = Tool(
    name="ping",
    description=(
        "Check that the nabicat server is up and reachable. Use when the user asks to "
        "ping the server, or asks whether nabicat is up or online. Returns a short "
        "sentence with the current server time in Sydney."
    ),
    input_schema={"type": "object", "properties": {}},
    handler=_ping,
)

TOOLS = {tool.name: tool for tool in (PING,)}
