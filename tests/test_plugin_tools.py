import contextvars
import json
import threading
import time

import anyio
import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

import mcp_server
from daleads_plugin.tools import register_tools


API_URL = "https://plugin-test.invalid/api"


def _server(key_for_request, handler):
    server = FastMCP("DA Leads plugin test")
    register_tools(
        server,
        key_for_request,
        API_URL,
        transport=httpx.MockTransport(handler),
    )
    return server


async def _call_async(server, name, arguments):
    return await server._tool_manager.call_tool(name, arguments)


def _call(server, name, arguments):
    return anyio.run(_call_async, server, name, arguments)


def test_registers_exactly_three_read_only_tools_and_preserves_schema():
    server = _server(lambda: "dk_schema", lambda request: httpx.Response(200, json={}))
    tools = {tool.name: tool for tool in server._tool_manager.list_tools()}

    assert set(tools) == {"search_das", "get_da", "nearby_das"}
    for tool in tools.values():
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert tool.annotations.idempotentHint is True

    assert "page" in tools["search_das"].parameters["properties"]
    assert tools["get_da"].parameters["required"] == ["da_id"]
    assert tools["nearby_das"].parameters["required"] == ["lat", "lng"]


def test_parameters_reach_the_existing_endpoint_mappings():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": []})

    server = _server(lambda: "dk_params", handler)
    _call(
        server,
        "search_das",
        {"postcode": "3000", "since": "2026-07-01", "page": 2, "limit": 7},
    )
    _call(server, "get_da", {"da_id": 42})
    _call(
        server,
        "nearby_das",
        {
            "lat": -37.8136,
            "lng": 144.9631,
            "radius_km": 3.5,
            "since": "2026-07-01",
            "page": 3,
            "limit": 8,
        },
    )

    assert requests[0].url.path == "/api/v1/das"
    assert dict(requests[0].url.params) == {
        "postcode": "3000",
        "since": "2026-07-01",
        "page": "2",
        "per_page": "7",
    }
    assert requests[1].url.path == "/api/v1/das/42"
    assert requests[2].url.path == "/api/v1/das/nearby"
    assert dict(requests[2].url.params) == {
        "lat": "-37.8136",
        "lng": "144.9631",
        "radius_km": "3.5",
        "since": "2026-07-01",
        "page": "3",
        "per_page": "8",
    }


def test_two_concurrent_users_keep_their_keys_isolated():
    current_key = contextvars.ContextVar("test_current_key")
    seen = []
    lock = threading.Lock()

    def handler(request):
        time.sleep(0.03)
        with lock:
            seen.append(request.headers["authorization"])
        return httpx.Response(200, json={"data": []})

    server = _server(lambda: current_key.get(), handler)

    async def run_both():
        async with anyio.create_task_group() as tasks:
            for key in ("dk_user_a", "dk_user_b"):
                tasks.start_soon(call_for_key, key)

    async def call_for_key(key):
        token = current_key.set(key)
        try:
            await _call_async(server, "get_da", {"da_id": 9})
        finally:
            current_key.reset(token)

    anyio.run(run_both)
    assert sorted(seen) == ["Bearer dk_user_a", "Bearer dk_user_b"]


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("search_das", {"page": 0}),
        ("search_das", {"limit": 101}),
        ("search_das", {"since": "July 1"}),
        ("get_da", {"da_id": 0}),
        ("nearby_das", {"lat": 91, "lng": 0}),
        ("nearby_das", {"lat": 0, "lng": 181}),
        ("nearby_das", {"lat": 0, "lng": 0, "radius_km": 50.1}),
        ("nearby_das", {"lat": 0, "lng": 0, "since": "2026-02-30"}),
    ],
)
def test_invalid_parameters_fail_before_request(name, arguments):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={})

    server = _server(lambda: "dk_invalid", handler)
    with pytest.raises(ToolError):
        _call(server, name, arguments)
    assert requests == []


def test_empty_key_fails_without_request():
    requests = []
    server = _server(lambda: "", lambda request: requests.append(request))

    with pytest.raises(ToolError, match="authenticated DA API key"):
        _call(server, "get_da", {"da_id": 1})
    assert requests == []


@pytest.mark.parametrize(
    ("status", "body", "expected_error"),
    [
        (
            403,
            {"error": "Subscribe at https://daleads.com.au/api#pricing"},
            "this ChatGPT connection is not entitled",
        ),
        (
            429,
            {
                "error": "Rate limit exceeded; upgrade at /subscribe",
                "reset": "2026-10-05T00:00:00Z",
                "used": 20,
            },
            "DA API quota is exhausted",
        ),
    ],
)
def test_http_errors_are_safe_but_keep_rate_limit_reset(status, body, expected_error):
    server = _server(
        lambda: "dk_secret",
        lambda request: httpx.Response(status, json=body),
    )
    result = json.loads(_call(server, "get_da", {"da_id": 1}))

    assert result["http_status"] == status
    assert result["error"] == expected_error
    assert "subscribe" not in json.dumps(result).lower()
    if status == 429:
        assert result["reset"] == "2026-10-05T00:00:00Z"
        assert set(result) == {"http_status", "error", "reset"}
    else:
        assert set(result) == {"http_status", "error"}


def test_html_error_and_stdio_client_scope_are_not_leaked(monkeypatch):
    secret = "dk_stdio_secret"
    server = _server(
        lambda: secret,
        lambda request: httpx.Response(
            500,
            text=f"<html>Bearer {secret}</html>",
            headers={"content-type": "text/html"},
        ),
    )
    result = _call(server, "get_da", {"da_id": 1})
    assert "<html>" not in result
    assert secret not in result

    sentinel = object()
    monkeypatch.setattr(mcp_server, "_client", sentinel)
    assert mcp_server._request_client.get() is None
    assert mcp_server._get_client() is sentinel
