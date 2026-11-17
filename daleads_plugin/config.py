"""Deployment inputs; no publisher account identifiers or credentials in code."""
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
import json
import os


@dataclass(frozen=True)
class PluginConfig:
    issuer: str
    store_path: Path
    clients: dict[str, tuple[str, ...]]
    api_url: str = "https://daleads.com.au/api"
    access_ttl: int = 900
    refresh_ttl: int = 30 * 86400
    allow_loopback: bool = False

    def __post_init__(self):
        issuer = urlsplit(self.issuer)
        local = self.allow_loopback and issuer.hostname in {"127.0.0.1", "localhost"}
        if (issuer.scheme != "https" and not (local and issuer.scheme == "http")) or not issuer.hostname:
            raise ValueError("issuer must be HTTPS (loopback HTTP only for local tests)")
        if issuer.query or issuer.fragment or issuer.username or issuer.password or self.issuer.endswith("/"):
            raise ValueError("issuer must be a canonical URL without trailing slash or credentials")
        if not self.clients:
            raise ValueError("configure the exact OAuth client IDs and callback URLs before starting")
        for client, callbacks in self.clients.items():
            if not client or not callbacks or not isinstance(callbacks, tuple):
                raise ValueError("each OAuth client needs an explicit callback allowlist")
            for callback in callbacks:
                parsed = urlsplit(callback)
                local_callback = self.allow_loopback and parsed.hostname in {"127.0.0.1", "localhost"}
                if (parsed.scheme != "https" and not (local_callback and parsed.scheme == "http")) or not parsed.hostname:
                    raise ValueError("OAuth callbacks must be HTTPS; no wildcard callbacks")
                if parsed.fragment or parsed.username or parsed.password or "*" in callback:
                    raise ValueError("invalid OAuth callback")
        upstream = urlsplit(self.api_url)
        if upstream.scheme != "https" or not upstream.hostname or upstream.username or upstream.password or upstream.query or upstream.fragment:
            raise ValueError("upstream API URL must be HTTPS without credentials")
        if not 60 <= self.access_ttl <= 3600 or not self.access_ttl < self.refresh_ttl <= 30 * 86400:
            raise ValueError("invalid token lifetime")

    @property
    def resource(self):
        return self.issuer + "/mcp"

    @property
    def origin(self):
        parsed = urlsplit(self.issuer)
        return f"{parsed.scheme}://{parsed.netloc}"

    @classmethod
    def from_environment(cls):
        raw = json.loads(os.environ["DALEADS_PLUGIN_CLIENTS_JSON"])
        if not isinstance(raw, dict) or any(not isinstance(v, list) or any(not isinstance(u, str) for u in v) for v in raw.values()):
            raise ValueError("DALEADS_PLUGIN_CLIENTS_JSON must map client IDs to callback lists")
        return cls(
            issuer=os.environ["DALEADS_PLUGIN_ISSUER"],
            store_path=Path(os.environ["DALEADS_PLUGIN_STORE"]),
            clients={key: tuple(value) for key, value in raw.items()},
        )
