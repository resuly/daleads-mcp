"""DA login bridge must only read existing, owned product grants."""
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest
from starlette.requests import Request

from daleads_plugin.daleads_bridge import identity, api_key, install


@pytest.fixture
def provider(monkeypatch):
    rows = [{"id": 11, "user_id": 1, "key": "fixture-key", "is_active": True,
             "usage_scope": "internal_analysis", "product_codes": ["da_list_api"], "expires_at": None}]
    db = types.ModuleType("web.db")
    db.get_user_by_id = lambda user_id: {"id": user_id} if user_id == 1 else None
    keys = types.ModuleType("web.api_keys_db")
    keys.list_api_keys = lambda user_id: rows
    products = types.ModuleType("web.product_entitlements")
    products.DA_LIST_API = "da_list_api"
    products.key_has_product = lambda key, code: code in key.get("product_codes", ())
    monkeypatch.setitem(sys.modules, "web", types.ModuleType("web"))
    monkeypatch.setitem(sys.modules, "web.db", db)
    monkeypatch.setitem(sys.modules, "web.api_keys_db", keys)
    monkeypatch.setitem(sys.modules, "web.product_entitlements", products)
    return rows


def request(user=1):
    return Request({"type": "http", "session": {"user_id": user}})


@pytest.mark.anyio
async def test_bridge_reads_existing_owned_key_and_never_provisions(provider):
    current = await identity(request())
    assert current.user_id == 1 and current.key_id == 11
    assert await api_key(1, 11) == "fixture-key"
    assert await api_key(2, 11) is None
    assert await api_key(1, 99) is None
    assert await identity(request(None)) is None


@pytest.mark.anyio
@pytest.mark.parametrize("change", [{"user_id": 2}, {"is_active": False},
    {"product_codes": ["property_intelligence"]}, {"usage_scope": "intel_admin"},
    {"expires_at": "invalid"}, {"expires_at": datetime.now(timezone.utc) - timedelta(days=1)}])
async def test_bridge_fails_closed_for_ownership_entitlement_and_expiry(provider, change):
    provider[0].update(change)
    assert (await identity(request())).key_id is None
    assert await api_key(1, 11) is None


@pytest.mark.anyio
async def test_multiple_keys_are_explicit_choices(provider):
    provider.append({**provider[0], "id": 12, "key": "fixture-second-key"})
    current = await identity(request())
    assert current.key_id is None
    assert current.key_ids == (11, 12)


def test_disabled_install_does_not_import_or_start_host(monkeypatch):
    monkeypatch.delenv("DALEADS_CHATGPT_PLUGIN_ENABLED", raising=False)
    assert install(object()) is None
