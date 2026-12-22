"""Public, stateless MCP endpoint (Streamable HTTP with JSON responses only)."""

import json
import logging

from flask import Blueprint, jsonify, request

from web_app.config import ConfigManager
from web_app.extensions import csrf
from web_app.logging_utils import log_event
from web_app.mcp.tools import TOOLS

mcp_api = Blueprint("mcp_api", __name__, url_prefix=ConfigManager().mcp_url_prefix)
csrf.exempt(mcp_api)

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


class _InvalidParams(Exception):
    pass


def _initialize(params: dict) -> dict:
    config = ConfigManager()
    requested = params.get("protocolVersion")
    supported = config.mcp_protocol_versions
    return {
        "protocolVersion": requested if requested in supported else supported[0],
        "capabilities": {"tools": {}},
        "serverInfo": {"name": config.mcp_server_name, "version": config.mcp_server_version},
    }


def _ping(_params: dict) -> dict:
    return {}


def _list_tools(_params: dict) -> dict:
    return {"tools": [tool.describe() for tool in TOOLS.values()]}


def _call_tool(params: dict) -> dict:
    name = params.get("name")
    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        raise _InvalidParams("Unknown tool")
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise _InvalidParams("Tool arguments must be an object")
    text = tool.handler(arguments)
    log_event("mcp", "mcp.tool.called", tool=tool.name, outcome="ok")
    return {"content": [{"type": "text", "text": text}], "isError": False}


_METHODS = {
    "initialize": _initialize,
    "ping": _ping,
    "tools/list": _list_tools,
    "tools/call": _call_tool,
}


def _error(request_id, code: int, message: str, status: int = 200):
    log_event("mcp", "mcp.request.rejected", level=logging.WARNING, code=code)
    response = jsonify(jsonrpc="2.0", id=request_id, error={"code": code, "message": message})
    response.status_code = status
    return response


@mcp_api.post("")
def endpoint():
    try:
        message = json.loads(request.get_data())
    except (ValueError, RecursionError):
        return _error(None, PARSE_ERROR, "Parse error", 400)
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
    ):
        return _error(None, INVALID_REQUEST, "Invalid request", 400)
    if "id" not in message:
        return "", 202

    request_id = message["id"]
    handler = _METHODS.get(message["method"])
    if handler is None:
        return _error(request_id, METHOD_NOT_FOUND, "Method not found")
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(request_id, INVALID_PARAMS, "Params must be an object")
    try:
        result = handler(params)
    except _InvalidParams as exc:
        return _error(request_id, INVALID_PARAMS, str(exc))
    return jsonify(jsonrpc="2.0", id=request_id, result=result)
