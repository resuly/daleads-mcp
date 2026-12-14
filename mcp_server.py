"""
DA Leads MCP Server
Exposes DA Leads API as MCP tools for AI agents (Claude, Cursor, etc.)

Usage:
    # Run directly
    python mcp_server.py

    # Claude Code project config (keyless samples work without an API key):
    claude mcp add --scope project da-leads -- uvx daleads-mcp

    # Paid tools read DALEADS_API_KEY from the Claude Code process environment.
"""

import json
import math
import os
import re
from urllib.parse import quote

import httpx
from mcp.server.fastmcp import FastMCP

# Configuration
API_KEY = os.environ.get("DALEADS_API_KEY", "")
API_URL = "https://daleads.com.au/api"

mcp = FastMCP(
    "DA Leads",
    instructions=(
        "Search and analyze Australian development applications (DAs) across 330+ "
        "councils, plus address-level Property Intelligence (planning, hazards, "
        "environment, transport and scored risk components), and canonical Project "
        "Intelligence for linked applications, rights-gated lifecycle polling and "
        "durable callback watches. Use search_das for "
        "filtered listing, nearby_das for spatial queries, sql_query for custom "
        "analytics, search_projects for real projects, property_intelligence "
        "for a provider-entitlement-filtered address profile, "
        "full_property_intelligence for the closed public Full Property "
        "Self-Serve contract, and noise_screening and flood_screening for "
        "the Ready focused modules, bushfire_screening for its focused "
        "commercial screening contract, "
        "property_core for score-free public-record context, suburb_signals "
        "for SAL development activity, sa2_population_forecast for code-keyed "
        "regional scenarios, or walkability_screening for the straight-line "
        "amenity contract. No API key yet? property_sample, "
        "property_core_sample, suburb_signals_sample, "
        "sa2_population_forecast_sample, property_walkability_sample, "
        "property_flood_sample and property_bushfire_sample work keylessly, "
        "as does aircraft_activity for observed low overflight counts at a "
        "point (not a noise level or ANEF). "
        "Use neighbourhood_context for Neighbourhood Heat plus Landscape "
        "Openness, and solar_resource for regional open-horizon solar context. "
        "property_context_sample demonstrates the coordinated heat, landscape "
        "and solar contract, and "
        "property_sandbox_addresses lists real addresses that never count "
        "toward a key's quota. property_sample is a generic schema preview, "
        "not proof that every displayed field belongs to Full Self-Serve."
    ),
)

_client = None

_FULL_PROPERTY_COMPONENTS = (
    "das",
    "poi",
    "planning",
    "hazards.bushfire",
    "hazards.flood",
    "hazards.flood_history",
    "hazards.coastal",
    "hazards.landslide",
    "hazards.fire_history",
    "hazards.contaminated",
    "hazards.landfill",
    "hazards.groundwater_restricted",
    "hazards.groundwater_vulnerability",
    "hazards.acid_sulfate",
    "environment.contaminated_nearby",
    "environment.historical_business_nearby",
    "environment.landfill_nearby",
    "environment.licensed_activity",
    "environment.licensed_activity_nearby",
    "environment.petroleum_storage",
    "environment.petroleum_storage_nearby",
    "environment.soil_regional",
    "environment.protected",
    "environment.aboriginal_heritage",
    "environment.soil",
    "environment.world_heritage",
    "environment.threatened_species",
    "environment.ramsar",
    "environment.national_heritage",
    "environment.koala_habitat",
    "environment.key_ecological",
    "environment.indigenous_protected",
    "environment.cultural_heritage",
    "environment.epbc_referral",
    "environment.bioregion",
    "environment.bv_map",
    "environment.bio_important",
    "environment.commonwealth_heritage",
    "transport",
    "utilities",
    "administrative",
    "public_housing",
    "scores.noise",
    "scores.aircraft_noise",
    "scores.flood",
    "scores.bushfire",
)


def _get_client() -> httpx.Client:
    global _client
    if _client is None:
        headers = {"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}
        _client = httpx.Client(
            base_url=API_URL,
            headers=headers,
            timeout=30,
        )
    return _client


def _shape_response(resp: httpx.Response) -> dict:
    # Surface the API's structured 4xx guidance (quota resets_at, plan gates,
    # address-resolution hints) to the agent instead of a bare status exception.
    if resp.status_code >= 400:
        try:
            detail = resp.json()
        except ValueError:
            detail = {"error": resp.text[:500]}
        if not isinstance(detail, dict):
            detail = {"error": detail}
        return {"http_status": resp.status_code, **detail}
    return resp.json()


def _api_get(path: str, params: dict | None = None) -> dict:
    return _shape_response(_get_client().get(path, params=params))


def _api_post(path: str, body: dict) -> dict:
    return _shape_response(_get_client().post(path, json=body))


def _api_delete(path: str) -> dict:
    return _shape_response(_get_client().delete(path))


def _project_path(project_uid: str, suffix: str = "") -> str:
    """Build a canonical-project path without allowing path injection."""
    project_uid = project_uid.strip()
    if not project_uid:
        raise ValueError("project_uid must not be empty")
    if project_uid in {".", ".."}:
        raise ValueError("project_uid must not be a dot path segment")
    return f"/v1/projects/{quote(project_uid, safe='')}{suffix}"


def _watch_path(watch_uid: str) -> str:
    watch_uid = watch_uid.strip()
    if not watch_uid:
        raise ValueError("watch_uid must not be empty")
    if watch_uid in {".", ".."}:
        raise ValueError("watch_uid must not be a dot path segment")
    return f"/v1/project-watches/{quote(watch_uid, safe='')}"


@mcp.tool()
def search_das(
    state: str | None = None,
    council: str | None = None,
    category: str | None = None,
    suburb: str | None = None,
    postcode: str | None = None,
    since: str | None = None,
    status_group: str | None = None,
    is_residential: bool | None = None,
    page: int = 1,
    limit: int = 20,
) -> str:
    """Search development applications with filters.

    Args:
        state: Filter by state (NSW, VIC, QLD, SA, WA, TAS, NT, ACT)
        council: Filter by council name (e.g. "City of Melbourne")
        category: Filter by trade category (e.g. "Renovation / Extension", "Swimming Pool / Spa")
        suburb: Filter by suburb name
        postcode: Filter by exact postcode
        since: Only show DAs lodged on or after this ISO date (YYYY-MM-DD)
        status_group: Normalized status: pending, advertised, approved, rejected, or other
        is_residential: Filter residential (true) or commercial (false)
        page: Page number (default 1)
        limit: Results per page (max 100)
    """
    params = {"page": page, "per_page": min(limit, 100)}
    if state:
        params["state"] = state
    if council:
        params["council"] = council
    if category:
        params["category"] = category
    if suburb:
        params["suburb"] = suburb
    if postcode:
        params["postcode"] = postcode
    if since:
        params["since"] = since
    if status_group:
        params["status_group"] = status_group
    if is_residential is not None:
        params["is_residential"] = is_residential
    data = _api_get("/v1/das", params)
    return json.dumps(data, indent=2)


@mcp.tool()
def get_da(da_id: int) -> str:
    """Get full details of a specific development application by ID.

    Args:
        da_id: The DA record ID
    """
    data = _api_get(f"/v1/das/{da_id}")
    return json.dumps(data, indent=2)


@mcp.tool()
def nearby_das(
    lat: float,
    lng: float,
    radius_km: float = 5.0,
    category: str | None = None,
    since: str | None = None,
    status_group: str | None = None,
    page: int = 1,
    limit: int = 20,
) -> str:
    """Find development applications near a location.

    Args:
        lat: Latitude
        lng: Longitude
        radius_km: Search radius in km (default 5, max 50)
        category: Filter by trade category
        since: Only show DAs lodged on or after this ISO date (YYYY-MM-DD)
        status_group: Normalized status: pending, advertised, approved, rejected, or other
        page: Page number (default 1)
        limit: Results per page (max 100)
    """
    params = {
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "page": page,
        "per_page": min(limit, 100),
    }
    if category:
        params["category"] = category
    if since:
        params["since"] = since
    if status_group:
        params["status_group"] = status_group
    data = _api_get("/v1/das/nearby", params)
    return json.dumps(data, indent=2)


@mcp.tool()
def search_projects(
    q: str | None = None,
    state: str | None = None,
    stage: str | None = None,
    project_type: str | None = None,
    changed_since: str | None = None,
    page: int = 1,
    limit: int = 20,
) -> str:
    """Search canonical development projects and their current lifecycle state.

    Project Intelligence joins related applications and changes into one project.
    The API only returns rights-cleared evidence and fields. Availability is
    determined by the API key's server-side Project Intelligence entitlement.

    Args:
        q: Project name search, or an exact project_uid
        state: Australian state or territory code
        stage: Normalized lifecycle stage exposed by the Project API
        project_type: Normalized project type exposed by the Project API
        changed_since: Only projects changed since this ISO-8601 timestamp
        page: Page number (default 1)
        limit: Results per page (default 20, max 100)
    """
    params: dict = {"page": page, "per_page": min(limit, 100)}
    for key, value in (
        ("q", q),
        ("state", state),
        ("stage", stage),
        ("project_type", project_type),
        ("changed_since", changed_since),
    ):
        if value:
            params[key] = value
    return json.dumps(_api_get("/v1/projects", params), indent=2)


@mcp.tool()
def get_project(project_uid: str) -> str:
    """Get one rights-cleared canonical project and its linked applications.

    Args:
        project_uid: Stable canonical project identifier from search_projects
    """
    return json.dumps(_api_get(_project_path(project_uid)), indent=2)


@mcp.tool()
def get_project_changes(
    project_uid: str,
    since: str | None = None,
    cursor: int | None = None,
    limit: int = 50,
) -> str:
    """Read redacted, rights-cleared event notifications for one project.

    Persist ``meta.cursor`` after every response. ``meta.next_cursor`` is only
    the immediate continuation when the current response has another page.

    Args:
        project_uid: Stable canonical project identifier
        since: Optional ISO-8601 lower bound for the first request
        cursor: Non-negative continuation cursor returned by the API
        limit: Results per response (default 50, max 100)
    """
    params: dict = {"per_page": min(limit, 100)}
    if since:
        params["since"] = since
    if cursor:
        params["cursor"] = cursor
    return json.dumps(
        _api_get(_project_path(project_uid, "/changes"), params), indent=2
    )


@mcp.tool()
def nearby_projects(
    lat: float,
    lng: float,
    radius_km: float = 5.0,
    stage: str | None = None,
    project_type: str | None = None,
    page: int = 1,
    limit: int = 20,
) -> str:
    """Find canonical development projects near a WGS84 point.

    Args:
        lat: Latitude in WGS84 decimal degrees
        lng: Longitude in WGS84 decimal degrees
        radius_km: Search radius in kilometres (default 5, max 200)
        stage: Optional normalized lifecycle stage
        project_type: Optional normalized project type
        page: Page number (default 1)
        limit: Results per page (default 20, max 100)
    """
    params: dict = {
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "page": page,
        "per_page": min(limit, 100),
    }
    if stage:
        params["stage"] = stage
    if project_type:
        params["project_type"] = project_type
    return json.dumps(_api_get("/v1/projects/nearby", params), indent=2)


@mcp.tool()
def create_project_watch(
    project_uid: str,
    callback_url: str,
    idempotency_key: str,
) -> str:
    """Create or replay a durable callback watch for future Project events.

    This is a persistent external side effect. The callback must be a public
    HTTPS URL. Reuse the same idempotency_key for a retry of the same request.
    Save the returned signing secret; list_project_watches never exposes it.

    Args:
        project_uid: Stable canonical project identifier
        callback_url: Public HTTPS endpoint that accepts signed POST requests
        idempotency_key: Stable 8-128 character retry key using letters, digits, . _ : -
    """
    body = {"callback_url": callback_url, "idempotency_key": idempotency_key}
    return json.dumps(
        _api_post(_project_path(project_uid, "/watch"), body), indent=2
    )


@mcp.tool()
def list_project_watches() -> str:
    """List this API key's active and inactive Project watches without secrets."""
    return json.dumps(_api_get("/v1/project-watches"), indent=2)


@mcp.tool()
def deactivate_project_watch(watch_uid: str) -> str:
    """Deactivate one Project watch owned by this API key.

    Args:
        watch_uid: Stable watch identifier returned by create_project_watch
    """
    return json.dumps(_api_delete(_watch_path(watch_uid)), indent=2)


@mcp.tool()
def list_categories() -> str:
    """List all trade categories with record counts.

    Returns categories like: Renovation / Extension, Swimming Pool / Spa,
    Granny Flat / Secondary Dwelling, Demolition, etc.
    """
    data = _api_get("/v1/categories")
    return json.dumps(data, indent=2)


@mcp.tool()
def list_councils(limit: int = 50) -> str:
    """List councils with state, DA count, and last activity date.

    Args:
        limit: Max councils to return
    """
    data = _api_get("/v1/councils")
    if isinstance(data.get("data"), list):
        data["data"] = data["data"][:max(0, limit)]
        data.setdefault("meta", {})["returned"] = len(data["data"])
    return json.dumps(data, indent=2)


@mcp.tool()
def get_stats() -> str:
    """Get overall DA statistics: total records, by state, by category, date range."""
    data = _api_get("/v1/stats")
    return json.dumps(data, indent=2)


@mcp.tool()
def sql_query(query: str, params: list[str] | None = None) -> str:
    """Run a read-only SQL query against DA records. Pro plan only.

    Query the 'das' table with columns: id, address, address_suburb,
    address_postcode, council_name, council_reference, state, trade_category,
    sub_category, application_type, is_residential, lodgement_date, status,
    cost_of_development, decision_date, decision_status, on_notice_from,
    on_notice_to, number_of_dwellings, lot_count, land_use, building_type,
    storeys, latitude, longitude, data_source, date_fetched, documents,
    info_url. Description and summary are deliberately unavailable because
    council free text may contain personal contact details.

    Max 1000 rows. 10 second timeout. SELECT only.

    Args:
        query: SQL SELECT query using table name 'das'
        params: Optional parameters for %s placeholders
    """
    body = {"query": query}
    if params:
        body["params"] = params
    data = _api_post("/v1/sql", body)
    return json.dumps(data, indent=2)


@mcp.tool()
def property_intelligence(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    components: str | None = None,
) -> str:
    """Generic entitlement-filtered property profile for an Australian subject.

    Returns planning (zones, overlays, heritage), hazards (flood, bushfire),
    environment, transport, nearby DAs, points of interest and scored risk
    components allowed by the API key. Supplying a component name never grants
    that component: the provider intersects every request with the key's
    server-side entitlement and rights policy. New public Full Self-Serve
    workflows should use full_property_intelligence, whose request is closed.
    Each lookup counts toward the key's quota except the sandbox addresses from
    property_sandbox_addresses. property_sample is a generic schema preview,
    not evidence that every sample field belongs to a particular plan.

    Args:
        address: Free-text address, e.g. "34 Mary St Clayton VIC"
        lat: Latitude (alternative to address)
        lng: Longitude (alternative to address)
        components: Optional comma-separated subset to return, e.g.
            "scores.noise,hazards,das". Blocks: das, poi, planning, hazards,
            environment, transport, utilities, administrative, public_housing,
            scores, aircraft_activity. aircraft_activity (observed low
            overflights, not a noise level or ANEF; credit "Flight tracks:
            adsb.lol (ODbL 1.0)") rides with another component and is
            returned unchanged when the key's licence reaches it.
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {}
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    if components:
        params["components"] = components
    data = _api_get("/v1/property", params)
    return json.dumps(data, indent=2)


@mcp.tool()
def full_property_intelligence(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Closed Full Property Intelligence Self-Serve lookup for one subject.

    Requests only the approved factual blocks and named hazard/environment
    leaves, plus the four approved Noise, Aircraft Noise, Flood and Bushfire
    score leaves. It never requests top-level ``hazards``, ``environment`` or
    ``scores`` wildcards, so later fields cannot enter Full by inheritance.
    Rights-gated factual register context can return, but that does not grant
    the standalone Contamination score or product. Solar, Neighbourhood Heat,
    Landscape Openness and the Walkability Pilot are excluded. The plan
    separately carries Property Core and Suburb Intelligence capabilities;
    those do not expand this response. The provider still applies field-level
    rights and source gates. For older Full schedules, mcp_omitted_components
    names excluded checks. An omitted check says nothing about site risk.

    The top-level ``aircraft_activity`` block (observed low overflights) is
    not in this closed request, so this tool does not return it; nothing in
    the response is dropped by the client. Use the keyless aircraft_activity
    tool for those counts, next to ``scores.aircraft_noise`` here.

    ``property_sample`` is the available keyless schema preview. Because that
    generic provider sample can display Preview fields outside this public Full
    contract, use it to learn shape only and never as entitlement evidence.

    Args:
        address: Free-text property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {"components": ",".join(_FULL_PROPERTY_COMPONENTS)}
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    result = _api_get("/v1/property", params)
    # The November schedules added flood history, then acid sulfate soils.
    # Only retry an exact earlier schedule, rejected before lookup and metering.
    denied = result.get("components")
    if (result.get("http_status") == 403
            and result.get("error") == "components_not_entitled"
            and denied in (["hazards.acid_sulfate"],
                           ["hazards.acid_sulfate", "hazards.flood_history"])):
        legacy = ",".join(c for c in _FULL_PROPERTY_COMPONENTS if c not in denied)
        result = _api_get("/v1/property", {**params, "components": legacy})
        if "error" not in result and "http_status" not in result:
            result = {**result, "mcp_omitted_components": denied,
                      "mcp_coverage_note": "These checks are outside this key's "
                      "source schedule. Their absence does not mean no hazard."}
    return json.dumps(result, indent=2)


@mcp.tool()
def property_core(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Score-free Property Core context for one Australian property.

    Returns resolved address/parcel identity, DA context, POI, planning,
    hazards, environment, transport, utilities, administrative and public
    housing facts through a closed v1 contract. It never returns modelled
    scores or surfaces. The response carries coverage and a response-specific
    source/licence inventory. Requires a complete Property Core entitlement.

    Args:
        address: Free-text property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {}
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    return json.dumps(_api_get("/v1/property/core", params), indent=2)


@mcp.tool()
def find_suburbs(
    query: str,
    state: str | None = None,
    limit: int = 20,
) -> str:
    """Resolve a suburb name to explicit ABS SAL codes.

    Args:
        query: Suburb-name prefix, e.g. "Carlton"
        state: Optional state code to narrow repeated names
        limit: Maximum matches, up to 100
    """
    params: dict = {"q": query, "per_page": min(max(limit, 1), 100)}
    if state:
        params["state"] = state
    return json.dumps(_api_get("/v1/suburbs", params), indent=2)


@mcp.tool()
def find_sa2_regions(
    query: str,
    state: str | None = None,
    limit: int = 20,
) -> str:
    """Resolve a regional name to explicit ASGS 2021 SA2 codes.

    Args:
        query: Exact or partial SA2 name
        state: Optional state code
        limit: Maximum matches, up to 50
    """
    params: dict = {"name": query, "limit": min(max(limit, 1), 50)}
    if state:
        params["state"] = state
    return json.dumps(_api_get("/v1/regions/sa2", params), indent=2)


@mcp.tool()
def suburb_signals(sal_code: str) -> str:
    """Development activity signals for one ABS SAL suburb.

    Returns Census context and privacy-slim aggregate DA-record activity. The
    result is not a canonical project count and never attaches an SA2 absolute
    population forecast to the SAL by name.

    Args:
        sal_code: ABS SAL code such as SAL20495 for Carlton VIC
    """
    sal_code = sal_code.strip() if isinstance(sal_code, str) else ""
    if re.fullmatch(r"SAL[0-9]{5}", sal_code) is None:
        return json.dumps({
            "error": "invalid sal_code: expected SAL followed by five digits",
        })
    return json.dumps(_api_get(f"/v1/suburb-signals/{sal_code}"), indent=2)


@mcp.tool()
def sa2_population_forecast(sa2_code: str) -> str:
    """Quality-gated population scenarios for one ASGS 2021 SA2.

    Returns code-keyed historical ERP, model metadata and rolling-origin error
    metrics. Established-region scenarios are Beta. High-growth and greenfield
    future values remain withheld while the artifact has no DA dwelling
    constraint; their history and validation evidence still return.

    Args:
        sa2_code: Nine-digit ASGS 2021 SA2 code
    """
    sa2_code = sa2_code.strip() if isinstance(sa2_code, str) else ""
    if re.fullmatch(r"[0-9]{9}", sa2_code) is None:
        return json.dumps({
            "error": "invalid sa2_code: expected exactly nine digits",
        })
    return json.dumps(
        _api_get(f"/v1/regions/sa2/{sa2_code}/forecast"), indent=2)


@mcp.tool()
def walkability_screening(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Amenity & Walkability Screening Pilot for one Australian property.

    Requests exactly ``scores.walkability``. The method uses straight-line
    metres to 24 amenity scenarios plus disclosed motorway, major-water and
    regional slope adjustments. It is not a walking route, isochrone or travel
    time. Read ``coverage`` before interpreting the score.

    Args:
        address: Free-text property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {"components": "scores.walkability"}
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    return json.dumps(_api_get("/v1/property", params), indent=2)


@mcp.tool()
def noise_screening(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Focused road, rail and aircraft Noise Intelligence screening.

    Requests exactly ``scores.noise`` and ``scores.aircraft_noise``. The result
    is a modelled property-screening estimate with source context, facade
    sectors, confidence range and state-specific measured validation where
    available. It is not an acoustic compliance assessment or site measurement.

    Args:
        address: Free-text property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {
        "components": "scores.noise,scores.aircraft_noise",
    }
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    return json.dumps(_api_get("/v1/property", params), indent=2)


# Observed low overflights (keyless). The provider route is
# GET /api/aircraft-activity/lookup, a pass-through to the aircraft activity
# service; the fields kept below are the same stable subset the paid Property
# API delivers as its top-level ``aircraft_activity`` block.
_AIRCRAFT_LOOKUP_PATH = "/aircraft-activity/lookup"
_AIRCRAFT_MAP_URL = "https://daleads.com.au/map?aircraft&at={lat:.5f},{lng:.5f}"
_AIRCRAFT_SOURCE = "adsb.lol"
_AIRCRAFT_SOURCE_URL = "https://adsb.lol"
_AIRCRAFT_LICENCE = "ODbL-1.0"
_AIRCRAFT_LICENCE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"
_AIRCRAFT_ATTRIBUTION = "Flight tracks: adsb.lol (ODbL 1.0)"
_AIRCRAFT_SITE_NAME_ATTRIBUTION = (
    "Landing site names: OurAirports; © OpenStreetMap contributors (ODbL 1.0)")
_AIRCRAFT_NOTE = (
    "Observed counts of aircraft passing low over this point, counted by DA "
    "Leads from public ADS-B flight tracks over the period stated. It is not "
    "a noise level, not an ANEF value and does not replace the official "
    "contour answer in scores.aircraft_noise.")
# Verbatim from da_leads web/property_aircraft_activity.py COUNTING, the
# definition the paid aircraft_activity block carries.
_AIRCRAFT_COUNTING = (
    "An aircraft counts once per 10 minutes when it passes within radius_m "
    "of the point sideways and at or below ceiling_ft_agl above the ground.")
_AIRCRAFT_UNDERCOUNT_NOTE = (
    "Receivers miss some low flights, so counts can be lower than real "
    "traffic; see coverage_note.")
_AIRCRAFT_MESSAGES = {
    "ok": None,
    "large_aircraft_only": (
        "Receivers here only see larger aircraft reliably: jet counts are "
        "given, light aircraft and helicopters are undercounted and are left "
        "out."),
    "insufficient": (
        "Receiver coverage here is not good enough to count low aircraft "
        "overflights, so no numbers are given."),
    "not_covered": (
        "This location is outside the city regions covered by the overflight "
        "data, so no numbers are given."),
    "unavailable": (
        "The overflight data could not be retrieved for this request; retry "
        "later."),
}
# Mainland Australia and Tasmania, generously padded. Points inside the box
# but outside a covered city still come back as not_covered from the API.
_AU_LAT = (-44.0, -9.0)
_AU_LNG = (112.0, 154.0)
_AIRCRAFT_MAX_SITES = 10
_AIRCRAFT_UNNAMED_SITE = "Unidentified landing site"


def _aa_num(value, nd: int = 2):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or value < 0:
        return None
    return round(value, nd)


def _aa_int(value):
    number = _aa_num(value, 6)
    return None if number is None else int(round(number))


def _aa_coordinate(value) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value))


def _aa_text(value, limit: int = 600):
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:limit]


def _aa_period(city: dict):
    start, end = city.get("date_start"), city.get("date_end")
    pattern = r"\d{4}-\d{2}-\d{2}"
    if not (isinstance(start, str) and re.fullmatch(pattern, start)
            and isinstance(end, str) and re.fullmatch(pattern, end)):
        return None
    return {
        "date_start": start,
        "date_end": end,
        "valid_days": _aa_int(city.get("n_days")),
        "missing_days": _aa_int(city.get("missing_days_count")),
    }


def _aa_definition(city: dict | None) -> dict:
    city = city if isinstance(city, dict) else {}
    return {
        "radius_m": _aa_int(city.get("radius_m")) or 1000,
        "ceiling_ft_agl": _aa_int(city.get("ceiling_ft_agl")) or 3000,
        "night_hours_local": "22:00-06:00",
        "dedupe_minutes": 10,
        "counting": _AIRCRAFT_COUNTING,
    }


def _aa_quarters(quarters, key: str, basis: str):
    row = quarters.get(key) if isinstance(quarters, dict) else None
    if not isinstance(row, dict):
        return None
    low, high = _aa_num(row.get("min")), _aa_num(row.get("max"))
    count = _aa_int(row.get("n_quarters"))
    if low is None or high is None or not count:
        return None
    return {"basis": basis, "min": low, "max": high, "quarters": count}


def _aa_hourly(values):
    if not isinstance(values, list) or len(values) != 24:
        return None
    out = [_aa_num(value) for value in values]
    return None if any(value is None for value in out) else out


def _aa_landing_sites(rows) -> list[dict]:
    """Named landing sites only, nearest first; unnamed clusters are left out."""
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        name = _aa_text(row.get("name"), 200)
        if not name or name == _AIRCRAFT_UNNAMED_SITE:
            continue
        lat, lng = row.get("lat"), row.get("lon", row.get("lng"))
        distance = _aa_num(row.get("distance_km"))
        if (not _aa_coordinate(lat) or not _aa_coordinate(lng)
                or distance is None):
            continue
        arrivals = _aa_int(row.get("arrivals")) or 0
        departures = _aa_int(row.get("departures")) or 0
        kind = _aa_text(row.get("kind"), 40)
        out.append({
            "name": name,
            "kind": kind,
            "is_hospital": kind == "hospital",
            "lat": round(float(lat), 5),
            "lng": round(float(lng), 5),
            "distance_km": distance,
            "movements": arrivals + departures,
            "arrivals": arrivals,
            "departures": departures,
            "night_movements": _aa_int(row.get("night_movements")) or 0,
        })
    out.sort(key=lambda site: site["distance_km"])
    return out[:_AIRCRAFT_MAX_SITES]


def _aa_block(status: str, lat: float, lng: float) -> dict:
    """Same keys in every state; numbers stay null when none are given."""
    return {
        "status": status,
        "summary": None,
        "message": _AIRCRAFT_MESSAGES.get(status),
        "retryable": status == "unavailable",
        "query": {"lat": round(lat, 5), "lng": round(lng, 5)},
        "map_url": _AIRCRAFT_MAP_URL.format(lat=lat, lng=lng),
        "city": None,
        "period": None,
        "definition": _aa_definition(None),
        "flights_per_day": None,
        "flights_per_night": None,
        "by_type_per_day": {"jet": None, "light": None, "helicopter": None},
        "quarterly_flights_per_day": None,
        "hourly_flights_per_day": None,
        "undercounted": None,
        "coverage_note": None,
        "landing_sites": None,
        "landing_site_radius_km": None,
        "note": _AIRCRAFT_NOTE,
        "source": _AIRCRAFT_SOURCE,
        "source_url": _AIRCRAFT_SOURCE_URL,
        "licence": _AIRCRAFT_LICENCE,
        "licence_url": _AIRCRAFT_LICENCE_URL,
        "attribution": _AIRCRAFT_ATTRIBUTION,
    }


def _aa_unavailable(lat: float, lng: float, reason: str,
                    http_status: int | None = None,
                    retryable: bool = True) -> dict:
    block = _aa_block("unavailable", lat, lng)
    block["retryable"] = retryable
    block["error"] = reason
    if http_status is not None:
        block["http_status"] = http_status
    return block


def _aa_shape(body, lat: float, lng: float) -> dict:
    """Shape one lookup answer. The API's own coverage label decides what is
    given: ``ok`` every count, ``large_aircraft_only`` jets only,
    ``insufficient`` and ``not_covered`` no number. An ``ok`` or
    ``large_aircraft_only`` answer missing a count it must carry becomes
    ``unavailable``: silently dropping a number would read as a smaller one."""
    if not isinstance(body, dict):
        return _aa_unavailable(lat, lng, "unreadable response")
    http_status = body.get("http_status")
    if isinstance(http_status, int):
        error = _aa_text(body.get("error"), 200) or f"HTTP {http_status}"
        if http_status == 429:
            return _aa_unavailable(lat, lng, "rate limited: " + error,
                                   http_status)
        if http_status >= 500:
            return _aa_unavailable(lat, lng, error, http_status)
        block = _aa_unavailable(lat, lng, error, http_status, retryable=False)
        block["status"] = "error"
        block["message"] = "The API refused this request: " + error
        return block

    status = body.get("status")
    if status == "not_covered":
        block = _aa_block("not_covered", lat, lng)
        cities = body.get("cities")
        block["covered_cities"] = sorted(
            {c.get("key") for c in cities if isinstance(c, dict)
             and isinstance(c.get("key"), str)}) if isinstance(
                 cities, list) else None
        return block
    if status not in ("ok", "large_aircraft_only", "insufficient"):
        return _aa_unavailable(lat, lng, "unexpected status")
    city = body.get("city")
    if not isinstance(city, dict):
        return _aa_unavailable(lat, lng, "response has no city")
    city_key = city.get("city") or city.get("key")
    period = _aa_period(city)
    if not (isinstance(city_key, str)
            and re.fullmatch(r"[a-z][a-z0-9_]{1,40}", city_key)) or not period:
        return _aa_unavailable(lat, lng, "response has no city period")

    block = _aa_block(status, lat, lng)
    block.update({
        "city": city_key,
        "period": period,
        "definition": _aa_definition(city),
        "coverage_note": _aa_text(city.get("coverage_note")),
    })
    if status == "insufficient":
        return block

    metrics = body.get("metrics")
    if not isinstance(metrics, dict):
        return _aa_unavailable(lat, lng, "response has no counts")
    quarters = body.get("quarters")
    if status == "ok":
        counts = {
            "all": _aa_num(metrics.get("passes_per_day")),
            "night": _aa_num(metrics.get("night_per_night")),
            "jet": _aa_num(metrics.get("jet_per_day")),
            "light": _aa_num(metrics.get("light_per_day")),
            "helicopter": _aa_num(metrics.get("heli_per_day")),
        }
        if any(value is None for value in counts.values()):
            return _aa_unavailable(
                lat, lng, "response is missing or has an invalid count")
        raw_hourly = body.get("hourly")
        hourly = _aa_hourly(raw_hourly)
        if raw_hourly is not None and hourly is None:
            return _aa_unavailable(
                lat, lng, "response has an invalid hourly profile")
        sites = _aa_landing_sites(body.get("helipads"))
        block.update({
            "flights_per_day": counts["all"],
            "flights_per_night": counts["night"],
            "by_type_per_day": {"jet": counts["jet"], "light": counts["light"],
                                "helicopter": counts["helicopter"]},
            "quarterly_flights_per_day": _aa_quarters(
                quarters, "passes_per_day", "all"),
            "hourly_flights_per_day": hourly,
            "undercounted": [],
            "landing_sites": sites,
            "landing_site_radius_km": _aa_num(body.get("helipad_radius_km")),
        })
        if sites:
            block["landing_site_name_attribution"] = \
                _AIRCRAFT_SITE_NAME_ATTRIBUTION
        return block

    jet = _aa_num(metrics.get("jet_per_day"))
    if jet is None:
        return _aa_unavailable(lat, lng, "response is missing the jet count")
    block.update({
        "by_type_per_day": {"jet": jet, "light": None, "helicopter": None},
        "quarterly_flights_per_day": _aa_quarters(
            quarters, "jet_per_day", "jet"),
        "undercounted": ["light", "helicopter"],
    })
    return block


def _aa_summary(block: dict) -> str:
    """A short plain-English reading of the block for the model."""
    status = block["status"]
    where = f"{block['query']['lat']:.5f},{block['query']['lng']:.5f}"
    tail = (f" Observed counts, not a noise level or ANEF. "
            f"{_AIRCRAFT_ATTRIBUTION}. Map: {block['map_url']}")
    if status in ("ok", "large_aircraft_only"):
        period = block["period"]
        definition = block["definition"]
        head = (f"Aircraft observed passing within {definition['radius_m']} m "
                f"of {where} at or below {definition['ceiling_ft_agl']} ft "
                f"above ground ({block['city']}, {period['date_start']} to "
                f"{period['date_end']}): ")
        types = block["by_type_per_day"]
        quarters = block["quarterly_flights_per_day"]
        if status == "ok":
            text = (f"{block['flights_per_day']:g} per day and "
                    f"{block['flights_per_night']:g} per night (22:00-06:00); "
                    f"jets {types['jet']:g}, light aircraft {types['light']:g}, "
                    f"helicopters {types['helicopter']:g} per day.")
            if quarters:
                text += (f" Quarterly range {quarters['min']:g}-"
                         f"{quarters['max']:g} per day.")
            sites = block["landing_sites"]
            if sites:
                site = sites[0]
                text += (f" Nearest named landing site: {site['name']} "
                         f"({site['distance_km']:g} km, {site['movements']} "
                         f"movements in the period). "
                         f"{_AIRCRAFT_SITE_NAME_ATTRIBUTION}.")
            text += " " + _AIRCRAFT_UNDERCOUNT_NOTE
        else:
            text = (f"jets {types['jet']:g} per day. Light aircraft and "
                    f"helicopters are undercounted here and not given; that "
                    f"is not zero.")
            if quarters:
                text += (f" Quarterly jet range {quarters['min']:g}-"
                         f"{quarters['max']:g} per day.")
        return head + text + tail
    if status == "insufficient":
        return (f"Receiver coverage in {block['city']} is not good enough to "
                f"count low overflights at {where}, so no numbers are given. "
                f"A withheld count is not a zero count." + tail)
    if status == "not_covered":
        return (f"{where} is outside the city regions covered by the "
                f"overflight data, so no numbers are given. A withheld count "
                f"is not a zero count." + tail)
    if status == "error":
        return f"The API refused the lookup for {where}: {block['error']}."
    return (f"Overflight data could not be retrieved for {where} "
            f"({block.get('error')}); retry later. This is not a zero count.")


@mcp.tool()
def aircraft_activity(lat: float, lng: float) -> str:
    """Observed low aircraft overflights at one Australian point, no API key required.

    Counts aircraft observed passing within 1 km sideways of the point and at
    or below 3,000 ft above the ground over a fixed 12-month period, from
    public ADS-B flight tracks (adsb.lol). Returns flights per day and per
    night (22:00-06:00 local), jets / light aircraft / helicopters per day,
    24 hourly averages, the quarterly range, named helicopter landing sites
    within 5 km, the period, the city's receiver-coverage note, a short
    ``summary`` and a ``map_url`` that opens the point on the DA Leads map
    (https://daleads.com.au/map?aircraft&at=<lat>,<lng>).

    These are observed overflight counts. They are NOT a noise level, NOT an
    ANEF value and do not replace the official contour answer in
    ``scores.aircraft_noise`` (noise_screening). Receivers miss some low
    flights, so counts can be lower than the real traffic, most of all for
    light aircraft and helicopters.

    Counting: one aircraft counts at most once per 10 minutes while it is
    inside the 1 km / 3,000 ft window, so a circling or hovering aircraft can
    count more than once. "Flights per day" is therefore observed passes, not
    a number of scheduled flights; ``definition.counting`` carries the
    provider's wording.

    Read ``status`` before any number:
    - ``ok``: every count is given.
    - ``large_aircraft_only``: only jet counts are given; light aircraft and
      helicopters are undercounted there and left null (``undercounted``).
    - ``insufficient``: receiver coverage in this city is too poor to count
      low flights, so no number is given.
    - ``not_covered``: the point is outside the covered city regions.
    - ``unavailable``: the data could not be retrieved (client timeout or
      connection failure, 429 or 5xx); ``retryable`` is true.
    - ``error``: the API refused the request (``http_status`` 4xx).
    A null count is withheld honestly; it never means zero aircraft.

    Show the credit "Flight tracks: adsb.lol (ODbL 1.0)" wherever these
    numbers appear (and ``landing_site_name_attribution`` when landing sites
    are shown). Coordinates outside Australia's bounding box are rejected
    before any request; a point inside the box but outside the covered city
    regions returns ``not_covered``.

    Args:
        lat: Latitude in WGS84 decimal degrees (Australia: -44 to -9)
        lng: Longitude in WGS84 decimal degrees (Australia: 112 to 154)
    """
    for name, value in (("lat", lat), ("lng", lng)):
        if not _aa_coordinate(value):
            return json.dumps({"error": f"{name} must be a finite number"})
    if not (_AU_LAT[0] <= lat <= _AU_LAT[1]
            and _AU_LNG[0] <= lng <= _AU_LNG[1]):
        return json.dumps({
            "error": (
                "lat/lng is outside Australia: lat must be between -44 and -9 "
                "and lng between 112 and 154 (WGS84 decimal degrees; check "
                "that lat and lng are not swapped)"),
        })
    lat, lng = float(lat), float(lng)
    try:
        body = _api_get(_AIRCRAFT_LOOKUP_PATH,
                        {"lat": f"{lat:.5f}", "lng": f"{lng:.5f}"})
        block = _aa_shape(body, lat, lng)
    except httpx.TimeoutException:
        # Only this tool turns transport failures into a structured answer:
        # an exception would leave the model free to read silence as zero.
        block = _aa_unavailable(lat, lng, "request timed out")
    except httpx.TransportError:
        block = _aa_unavailable(lat, lng, "could not connect to the API")
    except ValueError:
        block = _aa_unavailable(lat, lng, "unreadable response")  # non-JSON 200
    block["summary"] = _aa_summary(block)
    return json.dumps(block, indent=2, ensure_ascii=False)


@mcp.tool()
def flood_screening(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Focused national Flood Intelligence screening for one property.

    Requests exactly ``scores.flood`` and ``hazards.flood``. Keep the modelled
    screening score, official mapped evidence and study-specific depth separate.
    Missing official depth means the current study library does not cover the
    point; it is not zero depth or proof of no flood risk. Screening is
    national; official modelled depth currently comes from 55 production
    rasters (48 Brisbane and 7 NSW).

    Args:
        address: Free-text property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {
        "components": "scores.flood,hazards.flood",
    }
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    return json.dumps(_api_get("/v1/property", params), indent=2)


@mcp.tool()
def bushfire_screening(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Focused property-level bushfire pre-screen for an Australian subject.

    Returns the official bushfire overlay status and any licensed hazard hits,
    plus modelled fuel, terrain, fire-history coverage, score and
    source metadata. Where available, it also returns an indicative BAL band
    with range and confidence plus the mandatory preliminary-screen disclaimer.
    It is not a certified BAL assessment and cannot be used for building
    approval. Prefer an address: the response then states
    whether it resolved onto a cadastral parcel. Coordinates are accepted for
    portfolio triage but are labelled coordinate-only/on-parcel and must not be
    treated as a building location.

    Args:
        address: Free-text property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {"components": "scores.bushfire,hazards.bushfire"}
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    data = _api_get("/v1/property", params)
    return json.dumps(data, indent=2)


@mcp.tool()
def neighbourhood_context(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Focused Neighbourhood Heat and Landscape Openness context.

    Returns exactly ``scores.heat_island`` and the compatible legacy key
    ``scores.view_quality``. Heat separates approximately 1 km temperature
    from 10 m land-cover context and reports mosaic vintage or borrowed-pixel
    status. Landscape Openness reports six location factors, missing/partial
    inputs and explicit line-of-sight exclusions. It is not parcel temperature,
    live weather, indoor comfort, building energy use or a guaranteed view.

    Args:
        address: Free-text Australian property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {
        "components": "scores.heat_island,scores.view_quality",
    }
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    return json.dumps(_api_get("/v1/property", params), indent=2)


@mcp.tool()
def solar_resource(
    address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Focused regional, open-horizon Solar Resource Developer Preview.

    Returns exactly ``scores.solar`` with GHI/DNI/GTI, PVOUT, optimum tilt,
    field-level resolution, source vintage, licence and attribution. It has no
    roof-plane, usable-area, building/tree shading, obstruction, tariff,
    self-consumption or battery model and must not be presented as rooftop
    qualification or design.

    Args:
        address: Free-text Australian property address (recommended)
        lat: Latitude, supplied together with lng instead of address
        lng: Longitude, supplied together with lat instead of address
    """
    address = address.strip() if isinstance(address, str) else address
    if (lat is None) != (lng is None):
        return json.dumps({"error": "pass both lat and lng, or use address"})
    if address and lat is not None:
        return json.dumps({
            "error": "pass either address or both lat and lng, not both",
        })
    if not address and lat is None:
        return json.dumps({"error": "pass an address or both lat and lng"})
    params: dict = {"components": "scores.solar"}
    if address:
        params["address"] = address
    if lat is not None and lng is not None:
        params["lat"] = lat
        params["lng"] = lng
    return json.dumps(_api_get("/v1/property", params), indent=2)


@mcp.tool()
def property_sample() -> str:
    """Generic real Property Intelligence schema preview, no key required.

    Returns the canned production payload for 163 Grattan St, Carlton VIC
    (heritage terrace with DA activity) so you can inspect the response envelope
    before requesting a key. It can show Preview fields outside the Noise and
    public Full products and therefore is not entitlement evidence.
    """
    data = _api_get("/v1/property/sample")
    return json.dumps(data, indent=2)


@mcp.tool()
def property_core_sample() -> str:
    """Real score-free Property Core v1 example, no API key required."""
    return json.dumps(_api_get("/v1/property/sample/core"), indent=2)


@mcp.tool()
def suburb_signals_sample() -> str:
    """Real Carlton SAL development-signals example, no API key required."""
    return json.dumps(_api_get("/v1/suburb-signals/sample"), indent=2)


@mcp.tool()
def sa2_population_forecast_sample() -> str:
    """Real Carlton SA2 forecast Beta example, no API key required."""
    return json.dumps(_api_get("/v1/regions/sa2/forecast/sample"), indent=2)


@mcp.tool()
def property_walkability_sample() -> str:
    """Real focused Walkability Screening v1 example, no API key required."""
    return json.dumps(
        _api_get("/v1/property/sample/walkability"), indent=2)


@mcp.tool()
def property_flood_sample() -> str:
    """Real flood score component example, no API key required.

    Returns the production scores.flood block for a study-covered Rocklea QLD
    point: official 1% AEP modelled depth, overlay status, terrain context
    and provenance.
    """
    data = _api_get("/v1/property/sample/flood")
    return json.dumps(data, indent=2)


@mcp.tool()
def property_bushfire_sample() -> str:
    """Real Bushfire Screening example, no API key required.

    Returns the focused production contract for a bushfire-fringe address in
    Katoomba NSW. It demonstrates subject identity, official/modelled status,
    input coverage and the response-specific indicative BAL state. A delivered
    band is preliminary, not a certified assessment, and cannot be used for
    building approval.
    """
    data = _api_get("/v1/property/sample/bushfire")
    return json.dumps(data, indent=2)


@mcp.tool()
def property_context_sample() -> str:
    """Real Heat, Landscape and Solar context example, no API key required.

    Returns one focused Carlton response containing Neighbourhood Heat,
    Landscape Openness and Solar Resource, their legacy v1 keys, measurement
    levels, sources, caveats and not-modelled boundaries.
    """
    return json.dumps(_api_get("/v1/property/sample/context"), indent=2)


@mcp.tool()
def property_sandbox_addresses() -> str:
    """List sandbox addresses whose lookups never count toward your quota.

    Twelve real addresses covering all eight states; use them with
    property_intelligence to evaluate live responses for free on any
    Property Intelligence key.
    """
    data = _api_get("/v1/property/sandbox")
    return json.dumps(data, indent=2)


def main() -> None:
    """Run the DA Leads MCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
