"""Loopback-only consent preview with fixtures and no production API traffic."""
from pathlib import Path
from urllib.parse import urlencode
import argparse
import base64
import hashlib
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, RedirectResponse
from starlette.routing import Route
from daleads_plugin.config import PluginConfig
from daleads_plugin.oauth import Identity
from daleads_plugin.service import mount_plugin


def make_preview(port, directory):
    base = f"http://127.0.0.1:{port}"
    issuer = base + "/integrations/chatgpt"
    callback = base + "/_fixture_callback"
    config = PluginConfig(issuer, Path(directory) / "oauth.sqlite", {"Local preview": (callback,)}, allow_loopback=True)
    async def identity(request):
        return Identity(1, 11)
    async def key(user_id, key_id):
        return "fixture-only-never-sent-to-production"
    async def start(request):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(("v" * 64).encode()).digest()).decode().rstrip("=")
        params = {"client_id": "Local preview", "redirect_uri": callback, "response_type": "code",
                  "scope": "da:read", "state": "fixture-state", "resource": config.resource,
                  "code_challenge_method": "S256", "code_challenge": challenge}
        return RedirectResponse(issuer + "/authorize?" + urlencode(params))
    async def completed(request):
        denied = "error" in request.query_params
        return HTMLResponse("<h1>" + ("Connection cancelled" if denied else "Read access approved") + "</h1><p>This local preview uses fixtures only. No production account or API was accessed.</p>")
    app = Starlette(routes=[Route("/", start), Route("/_fixture_callback", completed)])
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"data": []}))
    mount_plugin(app, config, identity, key, transport=transport)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8151)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="daleads-plugin-preview-") as directory:
        print(f"Fixture consent preview: http://127.0.0.1:{args.port}", flush=True)
        uvicorn.run(make_preview(args.port, directory), host="127.0.0.1", port=args.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
