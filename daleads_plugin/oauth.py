"""Small OAuth authorization-code server with PKCE and durable token rotation.

Only opaque token digests and DA user/key IDs are persisted. Existing DA API
credentials stay in the provider's existing database and are never OAuth tokens.
"""
from dataclasses import dataclass
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qsl, urlunsplit
import base64
import hashlib
import hmac
import html
import json
import re
import secrets
import stat
import sqlite3
import time

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route
from .config import PluginConfig

SCOPE = "da:read"
NO_CACHE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


@dataclass(frozen=True)
class Identity:
    user_id: int
    key_id: int | None
    key_ids: tuple[int, ...] = ()


def digest(value: str):
    return hashlib.sha256(value.encode()).hexdigest()


class OAuthStore:
    """One transaction per operation; supports multiple workers on one host."""
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = path
        # Create with restrictive permissions before SQLite opens it.
        import os
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            fd = None
        if fd is not None:
            os.close(fd)
        if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
            raise ValueError("OAuth store must be a private regular file (0600)")
        with self.connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS artifacts (kind TEXT, digest TEXT PRIMARY KEY, expires INTEGER, payload TEXT, family TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS artifact_family ON artifacts(family)")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def put(self, db, kind, value, expires, payload, family=""):
        db.execute("INSERT INTO artifacts VALUES (?, ?, ?, ?, ?)",
                   (kind, digest(value), expires, json.dumps(payload), family))

    def get(self, db, kind, value, *, include_expired=False):
        row = db.execute("SELECT * FROM artifacts WHERE digest=? AND kind=?", (digest(value), kind)).fetchone()
        if not row or (not include_expired and row["expires"] <= int(time.time())):
            return None
        return dict(row, payload=json.loads(row["payload"]))

    def prune(self, db):
        db.execute("DELETE FROM artifacts WHERE expires<=?", (int(time.time()),))

    def access(self, value):
        with self.connection() as db:
            return self.get(db, "access", value)


class OAuthServer:
    def __init__(self, config: PluginConfig, store: OAuthStore, identity_resolver):
        self.config, self.store, self.identity_resolver = config, store, identity_resolver

    def metadata(self):
        issuer = self.config.issuer
        return {"issuer": issuer, "authorization_endpoint": issuer + "/authorize",
                "token_endpoint": issuer + "/token", "revocation_endpoint": issuer + "/revoke",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "token_endpoint_auth_methods_supported": ["none"],
                "code_challenge_methods_supported": ["S256"],
                "scopes_supported": [SCOPE], "authorization_response_iss_parameter_supported": True}

    def error(self, name, status=400):
        return JSONResponse({"error": name}, status_code=status, headers=NO_CACHE)

    async def form(self, request):
        if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
            raise ValueError("invalid form encoding")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 8192:
                raise ValueError("oversized form")
        pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, max_num_fields=16)
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("duplicate form parameters")
        return dict(pairs)

    def redirect(self, target, **values):
        parts = urlsplit(target)
        query = parse_qsl(parts.query) + list(values.items()) + [("iss", self.config.issuer)]
        return RedirectResponse(urlunsplit(parts._replace(query=urlencode(query))), status_code=303, headers=NO_CACHE)

    async def authorize(self, request: Request):
        params = request.query_params
        if len(set(params.keys())) != len(params.multi_items()):
            return self.error("invalid_request")
        client, callback = params.get("client_id", ""), params.get("redirect_uri", "")
        # Never redirect an invalid client to an attacker-supplied URL.
        if callback not in self.config.clients.get(client, ()):
            return self.error("invalid_client")
        challenge = params.get("code_challenge", "")
        if (params.get("response_type") != "code" or params.get("scope") != SCOPE
                or params.get("resource") != self.config.resource
                or params.get("code_challenge_method") != "S256"
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge)
                or not 1 <= len(params.get("state", "")) <= 1024):
            return self.error("invalid_request")
        identity = await self.identity_resolver(request)
        if identity is None:
            # Existing DA login and its signed session remain the identity authority.
            next_path = urlsplit(self.config.issuer).path + "/authorize?" + str(params)
            return RedirectResponse("/login?" + urlencode({"next": next_path}), status_code=303, headers=NO_CACHE)
        key_ids = identity.key_ids or ((identity.key_id,) if identity.key_id is not None else ())
        if not key_ids:
            return HTMLResponse("<h1>DA Leads connection unavailable</h1><p>Your account does not have an active DA Data API entitlement. No changes have been made.</p>", status_code=403, headers=NO_CACHE)
        ticket, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        payload = dict(params, user_id=identity.user_id, key_ids=list(key_ids), csrf=digest(csrf))
        with self.store.connection() as db:
            self.store.prune(db)
            self.store.put(db, "pending", ticket, int(time.time()) + 300, payload)
        # No email, raw API key, user ID or plan upsell is exposed in the page.
        choices = "".join(f'<option value="{key_id}">DA API connection {key_id}</option>' for key_id in key_ids)
        page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Connect DA Leads</title>
<style>body{{margin:0;background:#f8fafc;color:#0f172a;font:16px/1.6 system-ui,sans-serif}}main{{max-width:560px;margin:8vh auto;padding:40px;background:white;border:1px solid #cbd5e1;border-radius:12px}}h1{{font-size:30px;letter-spacing:-.02em;line-height:1.2}}p{{color:#475569}}label{{display:block;margin:24px 0 8px;font-weight:600}}select{{padding:10px;width:100%;font:inherit;border:1px solid #94a3b8;border-radius:6px}}button{{margin-top:24px;padding:12px 18px;border:1px solid #2563eb;border-radius:6px;font:inherit;cursor:pointer;background:#2563eb;color:white}}button[value=deny]{{margin-left:8px;color:#334155;background:white;border-color:#cbd5e1}}button:focus-visible,select:focus-visible{{outline:3px solid #93c5fd;outline-offset:3px}}.brand{{color:#2563eb;font-weight:700}}@media(max-width:640px){{main{{margin:24px 16px;padding:24px}}}}</style>
<body><main><div class="brand">DA Leads</div><h1>Connect DA Leads</h1><p>Allow this client to search development applications, find nearby applications and read application details using your existing account permissions and API allowance.</p>
<p>Client: {html.escape(client)}</p><p>This connection cannot change data, send messages or manage payments.</p>
<form action="{html.escape(self.config.issuer)}/approve" method="post"><input type="hidden" name="ticket" value="{ticket}"><input type="hidden" name="csrf" value="{csrf}"><label for="key">Account connection</label><select id="key" name="key_id">{choices}</select><button name="decision" value="allow">Allow read access</button><button name="decision" value="deny">Cancel</button></form></main></body></html>'''
        # Preserve the browser's same-origin POST Origin for CSRF verification;
        # suppress referrers when leaving this origin for the OAuth callback.
        return HTMLResponse(page, headers={**NO_CACHE, "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", "Referrer-Policy": "same-origin", "X-Content-Type-Options": "nosniff"})

    async def approve(self, request):
        if request.headers.get("origin") != self.config.origin:
            return self.error("invalid_request", 403)
        try:
            form = await self.form(request)
        except (ValueError, UnicodeDecodeError):
            return self.error("invalid_request")
        identity = await self.identity_resolver(request)
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            pending = self.store.get(db, "pending", form.get("ticket", ""))
            if not pending or not identity:
                return self.error("invalid_request", 403)
            p = pending["payload"]
            current_keys = identity.key_ids or ((identity.key_id,) if identity.key_id is not None else ())
            try:
                key_id = int(form.get("key_id", str(p["key_ids"][0]) if len(p["key_ids"]) == 1 else ""))
            except ValueError:
                return self.error("invalid_request", 403)
            if (identity.user_id != p["user_id"] or key_id not in p["key_ids"] or key_id not in current_keys
                    or not hmac.compare_digest(digest(form.get("csrf", "")), p["csrf"])
                    or form.get("decision") not in {"allow", "deny"}):
                return self.error("invalid_request", 403)
            db.execute("DELETE FROM artifacts WHERE digest=?", (pending["digest"],))
            if form["decision"] == "deny":
                return self.redirect(p["redirect_uri"], error="access_denied", state=p["state"])
            code = secrets.token_urlsafe(32)
            p.pop("csrf")
            p.pop("key_ids")
            p["key_id"] = key_id
            self.store.put(db, "code", code, int(time.time()) + 60, p)
        return self.redirect(p["redirect_uri"], code=code, state=p["state"])

    def issue(self, db, payload, family=None):
        family = family or secrets.token_urlsafe(24)
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = int(time.time())
        clean = {k: payload[k] for k in ("client_id", "user_id", "key_id", "scope", "resource")}
        self.store.put(db, "access", access, now + self.config.access_ttl, clean, family)
        self.store.put(db, "refresh", refresh, now + self.config.refresh_ttl, clean, family)
        return JSONResponse({"access_token": access, "refresh_token": refresh,
                             "token_type": "Bearer", "expires_in": self.config.access_ttl, "scope": SCOPE}, headers=NO_CACHE)

    async def token(self, request):
        try:
            f = await self.form(request)
        except (ValueError, UnicodeDecodeError):
            return self.error("invalid_request")
        if f.get("client_id") not in self.config.clients or f.get("resource") != self.config.resource:
            return self.error("invalid_client")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self.store.prune(db)
            if f.get("grant_type") == "authorization_code":
                row = self.store.get(db, "code", f.get("code", ""))
                if not row:
                    return self.error("invalid_grant")
                p = row["payload"]
                verifier = f.get("code_verifier", "")
                challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
                if (not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
                        or p["client_id"] != f["client_id"] or p["redirect_uri"] != f.get("redirect_uri")
                        or p["resource"] != f["resource"] or not hmac.compare_digest(challenge, p["code_challenge"])):
                    return self.error("invalid_grant")
                db.execute("DELETE FROM artifacts WHERE digest=?", (row["digest"],))
                return self.issue(db, p)
            if f.get("grant_type") == "refresh_token":
                row = self.store.get(db, "refresh", f.get("refresh_token", ""))
                if not row:
                    # Reused refresh token revokes its whole family.
                    used = self.store.get(db, "spent", f.get("refresh_token", ""))
                    if used and used["payload"]["client_id"] == f["client_id"]:
                        db.execute("DELETE FROM artifacts WHERE family=?", (used["family"],))
                    return self.error("invalid_grant")
                p = row["payload"]
                if p["client_id"] != f["client_id"] or p["resource"] != f["resource"] or f.get("scope", SCOPE) != SCOPE:
                    return self.error("invalid_grant")
                db.execute("DELETE FROM artifacts WHERE family=? AND kind='access'", (row["family"],))
                db.execute("UPDATE artifacts SET kind='spent' WHERE digest=?", (row["digest"],))
                return self.issue(db, p, row["family"])
        return self.error("unsupported_grant_type")

    async def revoke(self, request):
        try:
            f = await self.form(request)
        except (ValueError, UnicodeDecodeError):
            return self.error("invalid_request")
        if f.get("client_id") not in self.config.clients:
            return self.error("invalid_client")
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = next((row for kind in ("access", "refresh", "spent")
                        if (row := self.store.get(db, kind, f.get("token", "")))), None)
            if row and row["payload"]["client_id"] == f["client_id"]:
                db.execute("DELETE FROM artifacts WHERE family=?", (row["family"],))
        return JSONResponse({}, headers=NO_CACHE)

    def routes(self):
        async def metadata(request):
            return JSONResponse(self.metadata())
        return [Route("/.well-known/oauth-authorization-server", metadata),
                Route("/authorize", self.authorize), Route("/approve", self.approve, methods=["POST"]),
                Route("/token", self.token, methods=["POST"]), Route("/revoke", self.revoke, methods=["POST"])]
