"""The narrow, read-only MCP surface used by the ChatGPT plugin.

The public plugin wrappers deliberately call the existing synchronous MCP
functions.  The existing functions remain the source of truth for endpoint
paths, parameter names, privacy filtering, quota metering, and response shape.
"""

from __future__ import annotations

import inspect
import json
import math
import re
from datetime import date
from functools import partial, wraps
from typing import Any, Callable

import anyio
import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

import mcp_server


_READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
_RESET_FIELDS = ("reset", "resets_at", "reset_at")


def _validate_page_limit(arguments: dict[str, Any]) -> None:
    page = arguments["page"]
    limit = arguments["limit"]
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("page must be an integer greater than or equal to 1")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")


def _validate_iso_date(value: Any, field: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{field} must be an ISO date in YYYY-MM-DD form")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date in YYYY-MM-DD form") from exc


def _validate_get_da(arguments: dict[str, Any]) -> None:
    da_id = arguments["da_id"]
    if isinstance(da_id, bool) or not isinstance(da_id, int) or da_id <= 0:
        raise ValueError("da_id must be an integer greater than 0")


def _validate_search_das(arguments: dict[str, Any]) -> None:
    _validate_page_limit(arguments)
    _validate_iso_date(arguments["since"], "since")


def _validate_nearby_das(arguments: dict[str, Any]) -> None:
    _validate_page_limit(arguments)
    _validate_iso_date(arguments["since"], "since")

    for name, lower, upper in (
        ("lat", -90.0, 90.0),
        ("lng", -180.0, 180.0),
        ("radius_km", 0.0, 50.0),
    ):
        value = arguments[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a finite number between {lower:g} and {upper:g}")
        if not math.isfinite(value) or not lower <= value <= upper:
            raise ValueError(f"{name} must be between {lower:g} and {upper:g}")


def _validated_key(key_for_request: Callable[[], str]) -> str:
    key = key_for_request()
    if not isinstance(key, str) or not key.strip():
        raise ValueError("an authenticated DA API key is required")
    return key.strip()


def _safe_http_error(payload: Any, key: str) -> str:
    """Return the small, safe error contract exposed by the plugin.

    The regular MCP server preserves the API's complete structured error for
    existing clients.  The plugin has a narrower boundary: plan and checkout
    prompts, raw HTML, and any echoed credential are never forwarded.
    """
    status = payload.get("http_status") if isinstance(payload, dict) else None
    if not isinstance(status, int) or status < 400:
        return json.dumps({"error": "DA Leads API returned an invalid response"}, indent=2)

    if status == 401:
        message = "authentication is required; reconnect this ChatGPT connection"
    elif status == 403:
        message = "this ChatGPT connection is not entitled"
    elif status == 429:
        message = "DA API quota is exhausted"
    else:
        message = "DA Leads API request failed"

    result: dict[str, Any] = {"http_status": status, "error": message}
    if status == 429 and isinstance(payload, dict):
        for field in _RESET_FIELDS:
            value = payload.get(field)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                result[field] = value.replace(key, "[redacted]") if isinstance(value, str) else value
    return json.dumps(result, indent=2)


def _safe_result(result: Any, key: str) -> str:
    if not isinstance(result, str):
        return json.dumps({"error": "DA Leads API returned an invalid response"}, indent=2)

    # This also covers an accidental credential in an upstream error body
    # before any value is parsed or returned to the MCP client.
    redacted = result.replace(key, "[redacted]") if key else result
    try:
        payload = json.loads(redacted)
    except (TypeError, ValueError):
        return json.dumps({"error": "DA Leads API returned an invalid response"}, indent=2)

    if isinstance(payload, dict) and isinstance(payload.get("http_status"), int):
        if payload["http_status"] >= 400:
            return _safe_http_error(payload, key)
    return json.dumps(payload, indent=2)


def _make_wrapper(
    sync_function: Callable[..., str],
    validator: Callable[[dict[str, Any]], None],
    key_for_request: Callable[[], str],
    api_url: str,
    transport: httpx.BaseTransport | None,
) -> Callable[..., Any]:
    signature = inspect.signature(sync_function)

    @wraps(sync_function)
    async def wrapper(*args: Any, **kwargs: Any) -> str:
        key = _validated_key(key_for_request)
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        validator(bound.arguments)

        client_kwargs: dict[str, Any] = {
            "base_url": api_url,
            "headers": {"Authorization": f"Bearer {key}"},
            "timeout": 30,
        }
        if transport is not None:
            client_kwargs["transport"] = transport

        client = httpx.Client(**client_kwargs)
        try:
            with mcp_server.client_override(client):
                try:
                    result = await anyio.to_thread.run_sync(
                        partial(sync_function, *args, **kwargs)
                    )
                except (httpx.HTTPError, ValueError):
                    return json.dumps(
                        {"error": "DA Leads API request failed"}, indent=2
                    )
            return _safe_result(result, key)
        finally:
            client.close()

    return wrapper


def register_tools(
    server: FastMCP,
    key_for_request: Callable[[], str],
    api_url: str,
    transport: httpx.BaseTransport | None = None,
) -> None:
    """Register the three read-only DA tools on a remote MCP server."""
    for sync_function, validator in (
        (mcp_server.search_das, _validate_search_das),
        (mcp_server.get_da, _validate_get_da),
        (mcp_server.nearby_das, _validate_nearby_das),
    ):
        server.add_tool(
            _make_wrapper(
                sync_function,
                validator,
                key_for_request,
                api_url,
                transport,
            ),
            name=sync_function.__name__,
            annotations=_READ_ONLY,
            structured_output=False,
        )
