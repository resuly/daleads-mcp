"""Optional DA website mount. Importing this module does not query a database."""
from datetime import datetime, timezone
import os
import anyio

from .config import PluginConfig
from .oauth import Identity


def _eligible(key, user_id):
    # Product grants, ownership, active flag and expiry are fail-closed.
    if (key.get("user_id") != user_id or not key.get("is_active")
            or key.get("usage_scope") not in {"internal_analysis", "commercial_integration"}):
        return False
    from web.product_entitlements import DA_LIST_API, key_has_product
    if not key_has_product(key, DA_LIST_API):
        return False
    expires = key.get("expires_at")
    if expires:
        try:
            expires = expires if isinstance(expires, datetime) else datetime.fromisoformat(str(expires))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires <= datetime.now(timezone.utc):
                return False
        except (ValueError, TypeError):
            return False
    return True


async def identity(request):
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        return None
    def lookup():
        from web.db import get_user_by_id
        from web.api_keys_db import list_api_keys
        if not get_user_by_id(user_id):
            return None
        # This intentionally avoids /account/api, whose checkout recovery can
        # provision keys. Connecting the plugin never creates or upgrades keys.
        candidates = [k for k in list_api_keys(user_id=user_id) if _eligible(k, user_id)]
        # Multiple keys may have different licensed restrictions; consent lets
        # the user choose a key that remains bound to this grant.
        return Identity(user_id, candidates[0]["id"] if len(candidates) == 1 else None,
                        tuple(key["id"] for key in candidates))
    return await anyio.to_thread.run_sync(lookup)


async def api_key(user_id, key_id):
    def lookup():
        from web.db import get_user_by_id
        from web.api_keys_db import list_api_keys
        if not get_user_by_id(user_id):
            return None
        return next((key["key"] for key in list_api_keys(user_id=user_id)
                     if key["id"] == key_id and _eligible(key, user_id)), None)
    return await anyio.to_thread.run_sync(lookup)


def install(app):
    """Call from DA app.py after session setup; disabled unless explicitly set."""
    if os.environ.get("DALEADS_CHATGPT_PLUGIN_ENABLED") != "1":
        return None
    from .service import mount_plugin
    config = PluginConfig.from_environment()
    from config import APP_URL
    if config.origin != APP_URL.rstrip("/"):
        raise ValueError("cohosted plugin issuer must use the DA website's existing origin")
    return mount_plugin(app, config, identity, api_key)
