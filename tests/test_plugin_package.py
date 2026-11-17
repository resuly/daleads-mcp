import hashlib
import json
import shutil
import struct
import zipfile
from pathlib import Path

import pytest

import scripts.build_chatgpt_plugin as builder
from scripts.build_chatgpt_plugin import (
    DEFAULT_ENDPOINT,
    OAUTH_ISSUER,
    build_plugin,
)


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
MANIFEST_PATH = PLUGIN / "plugin.json"
MCP_PATH = PLUGIN / "mcp.json"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_portable_manifest_declares_only_the_public_da_search_surface():
    manifest = _read_json(MANIFEST_PATH)
    assert manifest["$schema"].endswith("/plugin.schema.json")
    assert manifest["name"] == "daleads-da-search"
    assert manifest["author"]["name"] == "Limon Tech"
    interface = manifest["extensions"]["com.openai"]["interface"]
    assert interface["displayName"] == "DA Leads"
    assert len(interface["shortDescription"]) <= 30
    assert all(interface[field].startswith("https://") for field in (
        "websiteURL",
        "supportURL",
        "privacyPolicyURL",
        "termsOfServiceURL",
    ))
    openai = manifest["extensions"]["com.openai"]
    assert "apps" not in openai
    assert "hooks" not in openai
    assert openai["review"]["commerce"] is False

    mcp = _read_json(MCP_PATH)
    servers = mcp["mcpServers"]
    assert list(servers) == ["daleads-da-search"]
    assert servers["daleads-da-search"]["type"] == "streamable-http"
    assert servers["daleads-da-search"]["url"] == DEFAULT_ENDPOINT
    assert set(servers["daleads-da-search"]) == {"type", "url"}


def test_review_cases_are_five_positive_and_three_negative_english_cases():
    review = _read_json(MANIFEST_PATH)["extensions"]["com.openai"]["review"]
    positive = review["test_cases"]["positive"]
    negative = review["test_cases"]["negative"]
    assert len(positive) == 5
    assert len(negative) == 3
    assert {case["tools_triggered"] for case in positive} <= {
        "search_das",
        "get_da",
        "nearby_das",
        "search_das, get_da",
    }
    assert all(case["prompt"].isascii() for case in positive + negative)
    assert all(case["expected_behavior"].strip() for case in positive + negative)
    assert all("Do not" in case["expected_behavior"] for case in negative)

    prompts = "\n".join(case["prompt"] for case in positive + negative).casefold()
    assert "keyword" in prompts
    assert "applicant" in prompts
    assert "another customer" in prompts


def test_brand_assets_are_project_owned_square_raster_assets():
    assets = PLUGIN / "assets"
    for filename, expected_size in (
        ("pwa-icon-192.png", 192),
        ("pwa-icon-512.png", 512),
    ):
        path = assets / filename
        assert path.is_file()
        assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", path.read_bytes()[16:24])
        assert (width, height) == (expected_size, expected_size)
    assert (assets / "favicon.svg").read_text(encoding="utf-8").startswith("<svg")

    interface = _read_json(MANIFEST_PATH)["extensions"]["com.openai"]["interface"]
    assert interface["composerIcon"].endswith("pwa-icon-192.png")
    assert interface["logo"].endswith("pwa-icon-512.png")
    assert "favicon.svg" not in interface.values()


def test_build_creates_rooted_zip_checksum_and_not_ready_report(tmp_path):
    output_dir = tmp_path / "candidate"
    endpoint = "https://chatgpt.daleads.com.au/integrations/chatgpt/mcp"
    result = build_plugin(
        endpoint=endpoint,
        publisher_name="Release Account",
        output_dir=output_dir,
    )

    archive = output_dir / result["artifacts"]["candidate_zip"]
    checksum = output_dir / result["artifacts"]["sha256_file"]
    report_path = output_dir / result["artifacts"]["readiness_report"]
    assert archive.is_file()
    assert checksum.is_file()
    assert report_path.is_file()

    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert result["artifacts"]["sha256"] == digest
    assert checksum.read_text(encoding="utf-8") == f"{digest}  {archive.name}\n"
    report = _read_json(report_path)
    assert report["ready_to_submit"] is False
    assert report["endpoint_deployment"]["deployed"] is False
    assert report["oauth"]["issuer"] == "https://chatgpt.daleads.com.au/integrations/chatgpt"
    assert report["oauth"]["implemented_locally"] is True
    assert report["oauth"]["production_verified"] is False
    assert report["oauth"]["credentials_or_ids_included"] is False
    assert report["recording"]["complete"] is False
    assert report["checks"]["source_files_unchanged_by_build"] is True
    assert len(report["blocking_items"]) >= 3

    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
        assert "plugin.json" in names
        assert "mcp.json" in names
        assert "skills/daleads-da-search/SKILL.md" in names
        assert "assets/pwa-icon-192.png" in names
        assert "assets/pwa-icon-512.png" in names
        assert all(not name.startswith("plugin/") for name in names)
        packaged_manifest = json.loads(bundle.read("plugin.json"))
        packaged_mcp = json.loads(bundle.read("mcp.json"))

    assert packaged_manifest["author"]["name"] == "Release Account"
    assert packaged_manifest["extensions"]["com.openai"]["interface"]["developerName"] == "Release Account"
    assert packaged_mcp["mcpServers"]["daleads-da-search"]["url"] == endpoint
    assert _read_json(MANIFEST_PATH)["author"]["name"] == "Limon Tech"
    assert _read_json(MCP_PATH)["mcpServers"]["daleads-da-search"]["url"] == DEFAULT_ENDPOINT


def test_issuer_is_derived_from_the_endpoint_path(tmp_path):
    assert builder._derive_issuer(DEFAULT_ENDPOINT) == OAUTH_ISSUER
    with pytest.raises(ValueError, match="end with /mcp"):
        builder.build_plugin(
            endpoint="https://chatgpt.daleads.com.au/integrations/chatgpt",
            output_dir=tmp_path / "invalid-issuer",
        )


@pytest.mark.parametrize(
    ("relative", "content", "message"),
    (
        (".env", "DALEADS_API_KEY=not-a-real-secret\n", "unexpected top-level"),
        ("assets/secret.bin", b"not package data", "unexpected asset"),
    ),
)
def test_build_rejects_hidden_or_unknown_source_files(
    tmp_path, monkeypatch, relative, content, message
):
    source = tmp_path / "plugin-source"
    shutil.copytree(PLUGIN, source)
    injected = source / relative
    injected.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        injected.write_bytes(content)
    else:
        injected.write_text(content, encoding="utf-8")
    monkeypatch.setattr(builder, "PLUGIN_DIR", source)
    with pytest.raises(ValueError, match=message):
        builder.build_plugin(output_dir=tmp_path / "candidate")


def test_build_rejects_non_https_and_placeholder_endpoints(tmp_path):
    with pytest.raises(ValueError, match="HTTPS"):
        build_plugin(endpoint="http://daleads.com.au/mcp", output_dir=tmp_path / "http")
    with pytest.raises(ValueError, match="forbidden"):
        build_plugin(endpoint="https://example.com/mcp", output_dir=tmp_path / "example")
