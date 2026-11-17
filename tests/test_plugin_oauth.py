"""Protocol and isolation checks; no production account or data is used."""
import base64
import hashlib
import json
import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from daleads_plugin.config import PluginConfig
from daleads_plugin.oauth import Identity
from daleads_plugin.service import mount_plugin

ISSUER = "https://daleads.test/integrations/chatgpt"
CALLBACK = "https://client.test/callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


@pytest.fixture
def setup(tmp_path):
    users = {1: (11, "fixture-user-a-api-key"), 2: (22, "fixture-user-b-api-key")}
    requests = []
    config = PluginConfig(issuer=ISSUER, store_path=tmp_path / "oauth.sqlite",
                          clients={"fixture-client": (CALLBACK,), "other-client": ("https://other.test/callback",)})
    async def identity(request):
        user_id = int(request.headers.get("x-test-user", "0"))
        if not user_id:
            return None
        return Identity(user_id, users[user_id][0] if user_id in users else None)
    async def key_resolver(user_id, key_id):
        current = users.get(user_id)
        return current[1] if current and current[0] == key_id else None
    def api(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"id": 123, "status": "approved", "source_attribution": "Fixture council"}]})
    app = Starlette()
    mount_plugin(app, config, identity, key_resolver, transport=httpx.MockTransport(api))
    with TestClient(app, base_url="https://daleads.test", follow_redirects=False) as client:
        yield client, config, users, requests


def auth_params(**changes):
    result = {"client_id": "fixture-client", "redirect_uri": CALLBACK,
              "response_type": "code", "scope": "da:read", "state": "opaque-client-state",
              "resource": ISSUER + "/mcp", "code_challenge": CHALLENGE,
              "code_challenge_method": "S256"}
    result.update(changes)
    return result


def pending(client, user=1):
    page = client.get("/integrations/chatgpt/authorize", params=auth_params(), headers={"x-test-user": str(user)})
    assert page.status_code == 200
    assert page.headers["referrer-policy"] == "same-origin"
    fields = dict(re.findall(r'name="(ticket|csrf)" value="([^"]+)"', page.text))
    return fields


def grant(client, user=1):
    fields = pending(client, user)
    response = client.post("/integrations/chatgpt/approve", data={**fields, "decision": "allow"},
                           headers={"x-test-user": str(user), "origin": "https://daleads.test"})
    assert response.status_code == 303
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["state"] == ["opaque-client-state"]
    assert query["iss"] == [ISSUER]
    return query["code"][0]


def exchange(client, code, **changes):
    payload = {"grant_type": "authorization_code", "client_id": "fixture-client",
               "redirect_uri": CALLBACK, "resource": ISSUER + "/mcp", "code": code,
               "code_verifier": VERIFIER}
    payload.update(changes)
    return client.post("/integrations/chatgpt/token", data=payload)


def rpc(client, token, method, params=None):
    return client.post("/integrations/chatgpt/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method,
                       **({"params": params} if params is not None else {})},
                       headers={"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"})


def test_discovery_and_unauthenticated_challenge(setup):
    client, config, _, calls = setup
    response = rpc(client, "not-a-token", "tools/list")
    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    metadata_url = re.search(r'resource_metadata="([^"]+)"', challenge).group(1)
    meta = client.get(urlsplit(metadata_url).path).json()
    assert meta["resource"] == config.resource
    assert meta["authorization_servers"] == [ISSUER]
    auth = client.get("/.well-known/oauth-authorization-server/integrations/chatgpt").json()
    assert auth["issuer"] == ISSUER
    assert auth["code_challenge_methods_supported"] == ["S256"]
    assert auth["authorization_response_iss_parameter_supported"] is True
    assert auth["token_endpoint_auth_methods_supported"] == ["none"]
    assert not calls


def test_login_redirect_keeps_only_internal_continuation(setup):
    client, _, _, _ = setup
    response = client.get("/integrations/chatgpt/authorize", params=auth_params())
    assert response.status_code == 303
    target = response.headers["location"]
    assert target.startswith("/login?")
    assert parse_qs(urlsplit(target).query)["next"][0].startswith("/integrations/chatgpt/authorize?")


@pytest.mark.parametrize("change", [
    {"redirect_uri": "https://evil.test/callback"}, {"client_id": "unknown"},
    {"resource": "https://evil.test/mcp"}, {"scope": "da:write"},
    {"code_challenge_method": "plain"}, {"code_challenge": "too-short"}, {"state": ""},
])
def test_authorize_rejects_invalid_contract_without_redirect(setup, change):
    client, _, _, calls = setup
    response = client.get("/integrations/chatgpt/authorize", params=auth_params(**change), headers={"x-test-user": "1"})
    assert response.status_code == 400
    assert "location" not in response.headers
    assert not calls


@pytest.mark.parametrize("kind", ["csrf", "user", "origin"])
def test_consent_cannot_be_forged_or_switched(setup, kind):
    client, _, _, _ = setup
    fields = pending(client)
    headers = {"x-test-user": "1", "origin": "https://daleads.test"}
    if kind == "csrf":
        fields["csrf"] = "wrong"
    elif kind == "user":
        headers["x-test-user"] = "2"
    else:
        headers["origin"] = "https://evil.test"
    response = client.post("/integrations/chatgpt/approve", data={**fields, "decision": "allow"}, headers=headers)
    assert response.status_code == 403


def test_deny_and_consent_replay(setup):
    client, _, _, _ = setup
    fields = pending(client)
    headers = {"x-test-user": "1", "origin": "https://daleads.test"}
    response = client.post("/integrations/chatgpt/approve", data={**fields, "decision": "deny"}, headers=headers)
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["error"] == ["access_denied"] and query["iss"] == [ISSUER]
    assert "code" not in query
    assert client.post("/integrations/chatgpt/approve", data={**fields, "decision": "allow"}, headers=headers).status_code == 403


@pytest.mark.parametrize("change", [{"code_verifier": "x" * 64}, {"redirect_uri": "https://evil.test"},
                                    {"resource": "https://evil.test/mcp"}, {"client_id": "other-client"}])
def test_code_bound_to_pkce_client_redirect_and_resource(setup, change):
    client, _, _, _ = setup
    code = grant(client)
    assert exchange(client, code, **change).status_code == 400
    assert exchange(client, code).status_code == 200


def test_end_to_end_protocol_and_user_key_isolation(setup):
    client, config, _, requests = setup
    a = exchange(client, grant(client)).json()
    b = exchange(client, grant(client, 2)).json()
    assert a["access_token"] != b["access_token"]
    assert rpc(client, a["access_token"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "fixture", "version": "1"}}).status_code == 200
    tools = rpc(client, a["access_token"], "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"search_das", "nearby_das", "get_da"}
    for token in [a["access_token"], b["access_token"]]:
        result = rpc(client, token, "tools/call", {"name": "get_da", "arguments": {"da_id": 123}})
        assert result.status_code == 200
        assert "Fixture council" in result.text
    assert [r.headers["authorization"] for r in requests] == ["Bearer fixture-user-a-api-key", "Bearer fixture-user-b-api-key"]
    # OAuth credentials and original provider API credentials never reach disk.
    raw = config.store_path.read_bytes()
    for value in (a["access_token"], a["refresh_token"], "fixture-user-a-api-key"):
        assert value.encode() not in raw


def test_code_one_use_revocation_and_expiry(setup):
    client, _, _, calls = setup
    code = grant(client)
    response = exchange(client, code)
    assert response.status_code == 200
    tokens = response.json()
    assert exchange(client, code).json()["error"] == "invalid_grant"
    revoked = client.post("/integrations/chatgpt/revoke", data={"client_id": "fixture-client", "token": tokens["access_token"]})
    assert revoked.status_code == 200
    assert rpc(client, tokens["access_token"], "tools/list").status_code == 401
    assert not calls


def test_refresh_rotation_reuse_revokes_family(setup):
    client, _, _, _ = setup
    old = exchange(client, grant(client)).json()
    payload = {"grant_type": "refresh_token", "client_id": "fixture-client",
               "resource": ISSUER + "/mcp", "refresh_token": old["refresh_token"]}
    response = client.post("/integrations/chatgpt/token", data=payload)
    assert response.status_code == 200
    new = response.json()
    assert rpc(client, old["access_token"], "tools/list").status_code == 401
    assert rpc(client, new["access_token"], "tools/list").status_code == 200
    assert client.post("/integrations/chatgpt/token", data=payload).json()["error"] == "invalid_grant"
    assert rpc(client, new["access_token"], "tools/list").status_code == 401


def test_existing_key_revocation_blocks_next_request(setup):
    client, _, users, calls = setup
    access = exchange(client, grant(client)).json()["access_token"]
    del users[1]
    assert rpc(client, access, "tools/list").status_code == 401
    assert not calls


def test_user_without_api_entitlement_cannot_connect(setup):
    client, _, _, calls = setup
    response = client.get("/integrations/chatgpt/authorize", params=auth_params(), headers={"x-test-user": "3"})
    assert response.status_code == 403
    assert "subscribe" not in response.text.lower()
    assert not calls


def test_config_blocks_insecure_or_unconfigured_deployment(tmp_path):
    with pytest.raises(ValueError):
        PluginConfig("http://public.test/plugin", tmp_path / "oauth", {"a": (CALLBACK,)})
    with pytest.raises(ValueError):
        PluginConfig(ISSUER, tmp_path / "oauth", {})
    with pytest.raises(ValueError):
        PluginConfig(ISSUER, tmp_path / "oauth", {"a": (CALLBACK,)}, api_url="https:///api")


def test_expired_code_and_token_are_rejected(setup):
    client, _, _, calls = setup
    store = client.app.state.daleads_plugin["store"]
    code = grant(client)
    with store.connection() as db:
        db.execute("UPDATE artifacts SET expires=0 WHERE kind='code'")
    assert exchange(client, code).json()["error"] == "invalid_grant"
    tokens = exchange(client, grant(client)).json()
    with store.connection() as db:
        db.execute("UPDATE artifacts SET expires=0 WHERE kind='access'")
    assert rpc(client, tokens["access_token"], "tools/list").status_code == 401
    assert not calls


def test_selected_key_must_belong_to_current_user(setup):
    client, _, _, _ = setup
    fields = pending(client)
    response = client.post("/integrations/chatgpt/approve", data={**fields, "decision": "allow", "key_id": "22"},
                           headers={"x-test-user": "1", "origin": "https://daleads.test"})
    assert response.status_code == 403


def test_unsupported_filter_is_rejected_before_upstream_request(setup):
    client, _, _, calls = setup
    token = exchange(client, grant(client)).json()["access_token"]
    tools = rpc(client, token, "tools/list").json()["result"]["tools"]
    assert all(t["inputSchema"]["additionalProperties"] is False for t in tools)
    response = rpc(client, token, "tools/call", {"name": "search_das", "arguments": {"keyword": "renovation"}})
    assert response.status_code == 200
    assert response.json()["result"]["isError"] is True
    assert not calls
