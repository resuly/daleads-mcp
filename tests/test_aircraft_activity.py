"""aircraft_activity: keyless observed low overflights.

Fixtures under tests/fixtures/aircraft_activity are the unmodified bytes of
live GET https://daleads.com.au/api/aircraft-activity/lookup responses
captured on 2026-11-29 (no key was sent; the bodies hold no personal data).
"""

import json
import math
import re
from pathlib import Path
from unittest.mock import patch

import httpx
import mcp_server
import pytest


FIXTURES = Path(__file__).parent / "fixtures" / "aircraft_activity"
# frontend/map/utils/aircraftActivity.js parseAircraftParams, da_leads main.
MAP_AT = re.compile(
    r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
ATTRIBUTION = "Flight tracks: adsb.lol (ODbL 1.0)"
MELBOURNE = (-37.8455, 144.982)
BRISBANE = (-27.4698, 153.0251)
CAIRNS = (-16.9203, 145.771)
ALICE_SPRINGS = (-23.698, 133.8807)


def _install(monkeypatch, handler):
    requests = []

    def record(request):
        requests.append(request)
        return handler(request)

    client = httpx.Client(base_url=mcp_server.API_URL,
                          transport=httpx.MockTransport(record))
    monkeypatch.setattr(mcp_server, "_client", client)
    return requests


def _serve(monkeypatch, body: bytes, status: int = 200,
           content_type: str = "application/json"):
    return _install(monkeypatch, lambda request: httpx.Response(
        status, content=body, headers={"content-type": content_type}))


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _call(point):
    return json.loads(mcp_server.aircraft_activity(*point))


def _assert_no_counts(result):
    assert result["flights_per_day"] is None
    assert result["flights_per_night"] is None
    assert result["by_type_per_day"] == {
        "jet": None, "light": None, "helicopter": None}
    assert result["hourly_flights_per_day"] is None
    assert result["quarterly_flights_per_day"] is None
    assert result["landing_sites"] is None


def test_ok_point_returns_every_count_from_the_live_response(monkeypatch):
    requests = _serve(monkeypatch, _fixture("lookup_ok_melbourne.json"))
    result = _call(MELBOURNE)

    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert requests[0].url.path == "/api/aircraft-activity/lookup"
    assert dict(requests[0].url.params) == {
        "lat": "-37.84550", "lng": "144.98200"}

    assert result["status"] == "ok"
    assert result["retryable"] is False
    assert result["city"] == "melbourne"
    assert result["period"] == {
        "date_start": "2025-11-27", "date_end": "2026-11-26",
        "valid_days": 359, "missing_days": 6}
    assert result["definition"]["radius_m"] == 1000
    assert result["definition"]["ceiling_ft_agl"] == 3000
    assert result["flights_per_day"] == 18.83
    assert result["flights_per_night"] == 1.0
    assert result["by_type_per_day"] == {
        "jet": 0.03, "light": 8.02, "helicopter": 10.78}
    assert result["quarterly_flights_per_day"] == {
        "basis": "all", "min": 14.8, "max": 22.09, "quarters": 4}
    hourly = result["hourly_flights_per_day"]
    assert len(hourly) == 24 and hourly[10] == 2.1
    assert result["undercounted"] == []
    assert "Essendon" in result["coverage_note"]

    # Named landing sites only, nearest first; the three unnamed clusters in
    # the live body are left out, as the paid aircraft_activity block does.
    sites = result["landing_sites"]
    assert [site["name"] for site in sites] == [
        "Alfred Hospital Helipad", "Melbourne Heliport, Batman Park"]
    assert sites[0]["is_hospital"] is True
    assert sites[0]["movements"] == 1028
    assert sites[0]["night_movements"] == 218
    assert "hourly" not in sites[0]
    assert result["landing_site_radius_km"] == 5.0
    assert "OurAirports" in result["landing_site_name_attribution"]

    assert result["attribution"] == ATTRIBUTION
    assert result["licence"] == "ODbL-1.0"
    assert "not a noise level" in result["note"]
    summary = result["summary"]
    assert "18.83 per day" in summary
    assert "helicopters 10.78" in summary
    assert "Alfred Hospital Helipad" in summary
    assert "not a noise level or ANEF" in summary
    assert ATTRIBUTION in summary
    assert result["map_url"] in summary


def test_map_url_matches_the_map_deep_link_parser(monkeypatch):
    _serve(monkeypatch, _fixture("lookup_ok_melbourne.json"))
    result = _call(MELBOURNE)
    prefix = "https://daleads.com.au/map?aircraft&at="
    assert result["map_url"].startswith(prefix)
    match = MAP_AT.match(result["map_url"].removeprefix(prefix))
    assert match
    assert math.isclose(float(match.group(1)), MELBOURNE[0])
    assert math.isclose(float(match.group(2)), MELBOURNE[1])


def test_large_aircraft_only_gives_jets_and_withholds_the_rest(monkeypatch):
    _serve(monkeypatch,
           _fixture("lookup_large_aircraft_only_brisbane.json"))
    result = _call(BRISBANE)

    assert result["status"] == "large_aircraft_only"
    assert result["city"] == "brisbane"
    assert result["by_type_per_day"] == {
        "jet": 4.21, "light": None, "helicopter": None}
    assert result["flights_per_day"] is None
    assert result["flights_per_night"] is None
    assert result["hourly_flights_per_day"] is None
    assert result["undercounted"] == ["light", "helicopter"]
    assert result["quarterly_flights_per_day"] == {
        "basis": "jet", "min": 1.92, "max": 6.24, "quarters": 4}
    assert "undercounted" in result["message"]
    assert "jets 4.21 per day" in result["summary"]
    assert "not zero" in result["summary"]
    assert result["attribution"] == ATTRIBUTION


def test_insufficient_gives_no_number_and_says_it_is_not_zero(monkeypatch):
    _serve(monkeypatch, _fixture("lookup_insufficient_cairns.json"))
    result = _call(CAIRNS)

    assert result["status"] == "insufficient"
    assert result["city"] == "cairns"
    assert result["period"]["date_end"] == "2026-11-26"
    assert "YBCS" in result["coverage_note"]
    _assert_no_counts(result)
    assert result["undercounted"] is None
    assert "not a zero count" in result["summary"]
    assert result["retryable"] is False


def test_not_covered_lists_the_covered_cities(monkeypatch):
    _serve(monkeypatch, _fixture("lookup_not_covered_alice_springs.json"))
    result = _call(ALICE_SPRINGS)

    assert result["status"] == "not_covered"
    _assert_no_counts(result)
    assert result["city"] is None
    assert {"melbourne", "sydney", "cairns"} <= set(result["covered_cities"])
    assert "not a zero count" in result["summary"]


def test_ok_answer_missing_a_count_is_unavailable_not_partial(monkeypatch):
    body = json.loads(_fixture("lookup_ok_melbourne.json"))
    del body["metrics"]["light_per_day"]
    _serve(monkeypatch, json.dumps(body).encode())
    result = _call(MELBOURNE)
    assert result["status"] == "unavailable"
    _assert_no_counts(result)


def test_provider_400_is_a_non_retryable_error(monkeypatch):
    _serve(monkeypatch, _fixture("lookup_400_bad_lat.json"), status=400)
    result = _call(MELBOURNE)
    assert result["status"] == "error"
    assert result["http_status"] == 400
    assert result["retryable"] is False
    assert result["error"] == "'lat' must be a number"
    _assert_no_counts(result)


@pytest.mark.parametrize("status,body,content_type", [
    (429, b'{"error": "rate_limited"}', "application/json"),
    (429, b"<html>Too Many Requests</html>", "text/html"),
    (500, b"Internal Server Error", "text/plain"),
    (502, b'{"status": "unavailable", "error": "Aircraft activity data is '
          b'unavailable"}', "application/json"),
    (503, b'{"status": "unavailable", "error": "Aircraft activity data '
          b'timed out"}', "application/json"),
])
def test_rate_limit_and_server_errors_are_retryable_unavailable(
        monkeypatch, status, body, content_type):
    _serve(monkeypatch, body, status=status, content_type=content_type)
    result = _call(MELBOURNE)
    assert result["status"] == "unavailable"
    assert result["http_status"] == status
    assert result["retryable"] is True
    _assert_no_counts(result)
    assert "retry later" in result["summary"]
    assert "not a zero count" in result["summary"]


def test_200_with_a_non_json_body_is_unavailable(monkeypatch):
    _serve(monkeypatch, b"<html>maintenance</html>", content_type="text/html")
    result = _call(MELBOURNE)
    assert result["status"] == "unavailable"
    assert result["retryable"] is True
    _assert_no_counts(result)


@pytest.mark.parametrize("failure", [
    httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError,
    httpx.RemoteProtocolError,
])
def test_client_timeout_and_connection_failure_are_retryable_unavailable(
        monkeypatch, failure):
    def fail(request):
        raise failure("boom", request=request)

    _install(monkeypatch, fail)
    result = _call(MELBOURNE)
    assert result["status"] == "unavailable"
    assert result["retryable"] is True
    assert "http_status" not in result
    _assert_no_counts(result)
    assert "not a zero count" in result["summary"]


def test_other_tools_still_raise_on_client_timeout(monkeypatch):
    def timeout(request):
        raise httpx.ReadTimeout("timed out", request=request)

    _install(monkeypatch, timeout)
    with pytest.raises(httpx.TimeoutException):
        mcp_server.noise_screening(address="163 Grattan St Carlton VIC")


def _ok_body() -> dict:
    return json.loads(_fixture("lookup_ok_melbourne.json"))


def _serve_json(monkeypatch, body: dict):
    _serve(monkeypatch, json.dumps(body).encode())


@pytest.mark.parametrize("metric", [
    "passes_per_day", "night_per_night", "jet_per_day", "light_per_day",
    "heli_per_day",
])
@pytest.mark.parametrize("bad", ["missing", -1.0, None, "12", True,
                                 float("nan")])
def test_ok_with_a_missing_or_invalid_count_is_unavailable(
        monkeypatch, metric, bad):
    body = _ok_body()
    if bad == "missing":
        del body["metrics"][metric]
    else:
        body["metrics"][metric] = bad
    # json.dumps writes NaN as a bare token, which httpx's json() accepts.
    _serve_json(monkeypatch, body)
    result = _call(MELBOURNE)
    assert result["status"] == "unavailable"
    assert result["retryable"] is True
    assert result["error"] == "response is missing or has an invalid count"
    _assert_no_counts(result)


@pytest.mark.parametrize("bad", ["missing", -0.5, None])
def test_large_aircraft_only_with_a_bad_jet_count_is_unavailable(
        monkeypatch, bad):
    body = json.loads(_fixture("lookup_large_aircraft_only_brisbane.json"))
    if bad == "missing":
        del body["metrics"]["jet_per_day"]
    else:
        body["metrics"]["jet_per_day"] = bad
    _serve_json(monkeypatch, body)
    result = _call(BRISBANE)
    assert result["status"] == "unavailable"
    _assert_no_counts(result)


@pytest.mark.parametrize("hourly", [
    [0.1] * 23, [0.1] * 25, [0.1] * 23 + [-0.1], [0.1] * 23 + ["x"], "0.1",
])
def test_ok_with_a_malformed_hourly_profile_is_unavailable(
        monkeypatch, hourly):
    body = _ok_body()
    body["hourly"] = hourly
    _serve_json(monkeypatch, body)
    result = _call(MELBOURNE)
    assert result["status"] == "unavailable"
    assert result["error"] == "response has an invalid hourly profile"
    _assert_no_counts(result)


def test_ok_without_an_hourly_profile_keeps_counts(monkeypatch):
    body = _ok_body()
    body["hourly"] = None
    _serve_json(monkeypatch, body)
    result = _call(MELBOURNE)
    assert result["status"] == "ok"
    assert result["hourly_flights_per_day"] is None
    assert result["flights_per_day"] == 18.83


def test_landing_sites_are_sorted_by_distance_and_capped_at_ten(monkeypatch):
    body = _ok_body()
    distances = [4.9, 0.3, 2.2, 3.1, 0.9, 4.1, 1.5, 2.8, 0.1, 3.7, 1.1, 4.4,
                 0.6]
    body["helipads"] = [
        {"name": f"Site {d}", "kind": "other", "lat": -37.8, "lon": 144.9,
         "arrivals": 1, "departures": 2, "night_movements": 0,
         "distance_km": d}
        for d in distances
    ] + [
        {"name": "Unidentified landing site", "kind": "other", "lat": -37.8,
         "lon": 144.9, "arrivals": 9, "departures": 9, "distance_km": 0.05},
        {"name": "No distance", "kind": "other", "lat": -37.8, "lon": 144.9},
        {"name": "Bad lat", "kind": "other", "lat": "x", "lon": 144.9,
         "distance_km": 0.01},
    ]
    _serve_json(monkeypatch, body)
    sites = _call(MELBOURNE)["landing_sites"]
    assert [site["distance_km"] for site in sites] == sorted(distances)[:10]
    assert len(sites) == 10
    assert sites[0]["movements"] == 3


def test_ok_summary_warns_about_undercounting_and_credits_site_names(
        monkeypatch):
    _serve(monkeypatch, _fixture("lookup_ok_melbourne.json"))
    result = _call(MELBOURNE)
    summary = result["summary"]
    assert ("Receivers miss some low flights, so counts can be lower than "
            "real traffic; see coverage_note.") in summary
    assert result["landing_site_name_attribution"] in summary


def test_ok_summary_without_sites_omits_the_site_credit(monkeypatch):
    body = _ok_body()
    body["helipads"] = []
    _serve_json(monkeypatch, body)
    result = _call(MELBOURNE)
    assert result["landing_sites"] == []
    assert "OurAirports" not in result["summary"]
    assert "landing_site_name_attribution" not in result
    assert "Receivers miss some low flights" in result["summary"]


def test_definition_carries_the_provider_counting_rule(monkeypatch):
    _serve(monkeypatch, _fixture("lookup_insufficient_cairns.json"))
    definition = _call(CAIRNS)["definition"]
    assert definition["counting"] == (
        "An aircraft counts once per 10 minutes when it passes within "
        "radius_m of the point sideways and at or below ceiling_ft_agl above "
        "the ground.")
    assert definition["dedupe_minutes"] == 10


@pytest.mark.parametrize("lat,lng", [
    (0.0, 0.0),
    (51.5072, -0.1276),           # London
    (144.982, -37.8455),          # Melbourne with lat/lng swapped
    (-37.8455, 200.0),
    (-45.5, 147.0),               # south of Tasmania
    (-8.5, 147.0),                # Papua New Guinea
    (-37.8455, 154.5),            # Tasman Sea, east of the box
    (float("nan"), 144.982),
    (-37.8455, float("inf")),
    (True, 144.982),
])
def test_out_of_range_coordinates_are_rejected_before_network(lat, lng):
    with patch.object(mcp_server, "_api_get") as get:
        result = json.loads(mcp_server.aircraft_activity(lat, lng))
    assert "error" in result
    assert "status" not in result
    get.assert_not_called()


def test_outside_australia_error_says_what_the_range_is():
    with patch.object(mcp_server, "_api_get") as get:
        result = json.loads(mcp_server.aircraft_activity(51.5072, -0.1276))
    assert "outside Australia" in result["error"]
    assert "swapped" in result["error"]
    get.assert_not_called()


def test_box_edges_are_accepted(monkeypatch):
    _serve(monkeypatch, _fixture("lookup_not_covered_alice_springs.json"))
    for point in ((-44.0, 112.0), (-9.0, 154.0)):
        assert _call(point)["status"] == "not_covered"


def test_description_states_the_boundaries_an_agent_must_keep():
    text = " ".join((mcp_server.aircraft_activity.__doc__ or "").split())
    for phrase in (
        "no API key required",
        "NOT a noise level",
        "NOT an ANEF value",
        "scores.aircraft_noise",
        "Flight tracks: adsb.lol (ODbL 1.0)",
        "https://daleads.com.au/map?aircraft&at=<lat>,<lng>",
        "``ok``", "``large_aircraft_only``", "``insufficient``",
        "``not_covered``", "``unavailable``",
        "never means zero",
        "1 km", "3,000 ft", "12-month",
        "at most once per 10 minutes",
        "not a number of scheduled flights",
        "``definition.counting``",
        "client timeout or connection failure",
        "outside Australia's bounding box",
        "inside the box but outside the covered city regions returns "
        "``not_covered``",
    ):
        assert phrase in text, phrase
    registered = mcp_server.mcp._tool_manager._tools["aircraft_activity"]
    assert "NOT an ANEF value" in " ".join(registered.description.split())


def test_full_property_intelligence_says_it_does_not_carry_the_block():
    text = " ".join((mcp_server.full_property_intelligence.__doc__ or "")
                    .split())
    assert "``aircraft_activity`` block" in text
    assert "not in this closed request" in text


def test_generic_property_intelligence_passes_the_block_through_unchanged():
    block = {"status": "large_aircraft_only",
             "by_type_per_day": {"jet": 4.21, "light": None,
                                 "helicopter": None},
             "attribution": ATTRIBUTION}
    payload = {"scores": {}, "aircraft_activity": block,
               "meta": {"aircraft_activity_sources": {"licence": "ODbL-1.0"}}}
    with patch.object(mcp_server, "_api_get", return_value=payload):
        result = json.loads(mcp_server.property_intelligence(
            address="163 Grattan St Carlton VIC",
            components="aircraft_activity,scores.aircraft_noise"))
    assert result["aircraft_activity"] == block
    assert result["meta"]["aircraft_activity_sources"] == {
        "licence": "ODbL-1.0"}
