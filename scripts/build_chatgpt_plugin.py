#!/usr/bin/env python3
"""Build a portable DA Leads Agent Plugins candidate package.

The source package is intentionally kept separate from the generated archive.
The endpoint and publisher can be changed at build time for a release account,
while the readiness report always keeps deployment and reviewer evidence
explicitly unverified until the hosted integration is complete.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse, urlunparse


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = ROOT / "plugin"
DEFAULT_ENDPOINT = "https://daleads.com.au/integrations/chatgpt/mcp"
OAUTH_ISSUER = "https://daleads.com.au/integrations/chatgpt"
PACKAGE_NAME = "daleads-da-search"
DEFAULT_OUTPUT_DIR = ROOT / "dist" / "chatgpt-plugin"
PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
OFFICIAL_REFERENCES = (
    "https://developers.openai.com/plugins/build/plugins",
    "https://developers.openai.com/plugins/deploy/submission",
)
TEXT_SUFFIXES = {".json", ".md", ".txt", ".yaml", ".yml", ".xml", ".toml", ".svg"}
FORBIDDEN_MARKERS = (
    "example.com",
    "changeme",
    "todo",
    "begin private key",
    "client_secret",
    "client-secret",
    "dk_live_",
    "ghp_",
    "sk-",
)
ALLOWED_TOOLS = {"search_das", "get_da", "nearby_das"}
ALLOWED_TOP_LEVEL = {"plugin.json", "mcp.json", "assets", "skills"}
ALLOWED_ASSET_NAMES = {"pwa-icon-192.png", "pwa-icon-512.png", "favicon.svg"}
ALLOWED_ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".svg"}


def _json_dump(path: Path, document: dict) -> None:
    path.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _https_url(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty HTTPS URL")
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError(f"{field} must use HTTPS and include a host")
    if parsed.username or parsed.password:
        raise ValueError(f"{field} must not contain embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError(f"{field} must not contain a query or fragment")
    return value.strip()


def _derive_issuer(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    path = parsed.path.rstrip("/")
    if not path or path.rsplit("/", 1)[-1] != "mcp":
        raise ValueError("endpoint path must end with /mcp so the OAuth issuer can be derived")
    issuer_path = path[: -len("/mcp")].rstrip("/")
    return urlunparse((parsed.scheme, parsed.netloc, issuer_path, "", "", ""))


def _validate_publisher_name(value: str) -> str:
    value = value.strip()
    if not value or len(value) > 80 or "\n" in value or "\r" in value:
        raise ValueError("publisher name must be one non-empty line of at most 80 characters")
    return value


def _load_json(path: Path) -> dict:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"required package file is missing: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError(f"package JSON must contain an object: {path}")
    return document


def _relative_asset(stage: Path, manifest_path: str, field: str) -> Path:
    if not isinstance(manifest_path, str) or not manifest_path.startswith("./"):
        raise ValueError(f"{field} must be a ./ relative path")
    target = (stage / manifest_path[2:]).resolve()
    if stage.resolve() not in target.parents:
        raise ValueError(f"{field} escapes the package root")
    if not target.is_file():
        raise ValueError(f"{field} points to a missing file: {manifest_path}")
    return target


def _validate_manifest(manifest: dict, stage: Path) -> dict:
    if manifest.get("$schema") != PLUGIN_SCHEMA:
        raise ValueError("plugin.json must declare the Agent Plugins schema")
    if manifest.get("name") != PACKAGE_NAME:
        raise ValueError(f"plugin name must be {PACKAGE_NAME}")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", manifest.get("name", "")):
        raise ValueError("plugin name must be lowercase kebab-case")
    if not isinstance(manifest.get("version"), str) or not manifest["version"]:
        raise ValueError("plugin version is required")
    if not isinstance(manifest.get("description"), str) or not manifest["description"].strip():
        raise ValueError("plugin description is required")

    author = manifest.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str):
        raise ValueError("plugin author.name is required")
    for key in ("homepage", "repository"):
        if key in manifest:
            _https_url(manifest[key], f"plugin {key}")
    author_url = author.get("url")
    if author_url is not None:
        _https_url(author_url, "plugin author.url")

    openai = manifest.get("extensions", {}).get("com.openai")
    if not isinstance(openai, dict):
        raise ValueError("plugin extensions.com.openai is required")
    if "apps" in openai or "hooks" in openai:
        raise ValueError("portable candidate must not declare apps or hooks")

    interface = openai.get("interface")
    if not isinstance(interface, dict):
        raise ValueError("OpenAI listing interface is required")
    required_text = ("displayName", "shortDescription", "longDescription", "developerName", "category")
    for field in required_text:
        if not isinstance(interface.get(field), str) or not interface[field].strip():
            raise ValueError(f"OpenAI interface.{field} is required")
    if len(interface["shortDescription"]) > 30:
        raise ValueError("OpenAI shortDescription must be at most 30 characters")
    for field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        _https_url(interface.get(field), f"OpenAI interface.{field}")
    capabilities = interface.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities:
        raise ValueError("OpenAI interface.capabilities must be a non-empty list")
    prompts = interface.get("defaultPrompt")
    if not isinstance(prompts, list) or not 1 <= len(prompts) <= 3:
        raise ValueError("OpenAI interface.defaultPrompt must contain one to three prompts")
    if any(not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 128 for prompt in prompts):
        raise ValueError("each defaultPrompt must be non-empty and at most 128 characters")
    for field in ("composerIcon", "logo"):
        _relative_asset(stage, interface.get(field), f"OpenAI interface.{field}")
    for field in ("composerIconDark", "logoDark"):
        if field in interface:
            _relative_asset(stage, interface[field], f"OpenAI interface.{field}")
    for screenshot in interface.get("screenshots", []):
        _relative_asset(stage, screenshot, "OpenAI interface.screenshots")

    skill_path = openai.get("onboardingSkill")
    _relative_asset(stage, skill_path, "OpenAI onboardingSkill")
    review = openai.get("review")
    if not isinstance(review, dict):
        raise ValueError("OpenAI review metadata is required for this candidate")
    cases = review.get("test_cases")
    if not isinstance(cases, dict):
        raise ValueError("OpenAI review.test_cases is required")
    positive = cases.get("positive")
    negative = cases.get("negative")
    if not isinstance(positive, list) or len(positive) != 5:
        raise ValueError("OpenAI review.test_cases.positive must contain exactly five cases")
    if not isinstance(negative, list) or len(negative) != 3:
        raise ValueError("OpenAI review.test_cases.negative must contain exactly three cases")
    for case in positive:
        if not all(isinstance(case.get(field), str) and case[field].strip() for field in (
            "description", "prompt", "tools_triggered", "expected_behavior"
        )):
            raise ValueError("each positive review case needs description, prompt, tools_triggered, and expected_behavior")
        tools = {name.strip() for name in case["tools_triggered"].split(",")}
        if not tools or not tools <= ALLOWED_TOOLS:
            raise ValueError("positive review cases may only name the three DA search tools")
    for case in negative:
        if not all(isinstance(case.get(field), str) and case[field].strip() for field in (
            "description", "prompt", "expected_behavior"
        )):
            raise ValueError("each negative review case needs description, prompt, and expected_behavior")
    if review.get("commerce") is not False:
        raise ValueError("this read-only candidate must declare commerce false")

    return {
        "name": manifest["name"],
        "version": manifest["version"],
        "positive_cases": len(positive),
        "negative_cases": len(negative),
    }


def _validate_mcp(mcp: dict, stage: Path, expected_endpoint: str) -> None:
    if mcp.get("$schema") != MCP_SCHEMA:
        raise ValueError("mcp.json must declare the Agent Plugins MCP schema")
    servers = mcp.get("mcpServers")
    if not isinstance(servers, dict) or len(servers) != 1:
        raise ValueError("mcp.json must contain exactly one MCP server")
    server = next(iter(servers.values()))
    if not isinstance(server, dict) or server.get("type") != "streamable-http":
        raise ValueError("MCP server must use type streamable-http")
    if _https_url(server.get("url"), "MCP server url") != expected_endpoint:
        raise ValueError("MCP server url does not match the requested endpoint")
    if any(key in server for key in ("command", "args", "env")):
        raise ValueError("remote MCP server must not include stdio command, args, or env")


def _check_forbidden_content(stage: Path) -> None:
    for path in sorted(stage.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8")
        lowered = text.casefold()
        for marker in FORBIDDEN_MARKERS:
            if marker.casefold() in lowered:
                raise ValueError(f"forbidden placeholder or secret marker {marker!r} in {path.relative_to(stage)}")
        if re.search(r"(?i)-----begin [^-]+-----", text):
            raise ValueError(f"private-key material is not allowed in {path.relative_to(stage)}")
        if re.search(r"(?i)(?:client[_-]?secret|password)\s*[:=]\s*['\"][^'\"]+['\"]", text):
            raise ValueError(f"credential assignment is not allowed in {path.relative_to(stage)}")


def _validate_source_tree() -> None:
    if not PLUGIN_DIR.is_dir():
        raise ValueError(f"plugin source directory is missing: {PLUGIN_DIR}")
    entries = {entry.name for entry in PLUGIN_DIR.iterdir()}
    unexpected = sorted(entries - ALLOWED_TOP_LEVEL)
    if unexpected:
        raise ValueError(f"unexpected top-level package entries: {', '.join(unexpected)}")
    for required in ("plugin.json", "mcp.json", "assets", "skills"):
        if not (PLUGIN_DIR / required).exists():
            raise ValueError(f"required package entry is missing: {required}")

    for entry in PLUGIN_DIR.iterdir():
        if entry.name.startswith(".") or entry.is_symlink():
            raise ValueError(f"hidden files and symlinks are not allowed: {entry.name}")
        if entry.name in {"plugin.json", "mcp.json"}:
            if not entry.is_file():
                raise ValueError(f"package manifest must be a regular file: {entry.name}")
            continue
        if not entry.is_dir():
            raise ValueError(f"unexpected top-level package entry: {entry.name}")

    assets = PLUGIN_DIR / "assets"
    for path in assets.rglob("*"):
        relative = path.relative_to(PLUGIN_DIR)
        if path.name.startswith(".") or path.is_symlink():
            raise ValueError(f"hidden files and symlinks are not allowed: {relative}")
        if path.is_dir():
            continue
        if path.name not in ALLOWED_ASSET_NAMES or path.suffix.lower() not in ALLOWED_ASSET_SUFFIXES:
            raise ValueError(f"unexpected asset file: {relative}")

    skills = PLUGIN_DIR / "skills"
    for path in skills.rglob("*"):
        relative = path.relative_to(PLUGIN_DIR)
        if path.name.startswith(".") or path.is_symlink():
            raise ValueError(f"hidden files and symlinks are not allowed: {relative}")
        if path.is_dir():
            continue
        if path.suffix.lower() != ".md":
            raise ValueError(f"skill files must be Markdown: {relative}")


def _copy_source_package(stage: Path) -> None:
    _validate_source_tree()
    for source in PLUGIN_DIR.iterdir():
        target = stage / source.name
        if source.is_dir():
            shutil.copytree(
                source,
                target,
                ignore=shutil.ignore_patterns("__pycache__", "*.py[cod]"),
            )
        else:
            shutil.copy2(source, target)


def _zip_directory(stage: Path, archive: Path) -> None:
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(stage).as_posix())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_plugin(
    endpoint: str = DEFAULT_ENDPOINT,
    publisher_name: str = "Limon Tech",
    output_dir: Path | str = DEFAULT_OUTPUT_DIR,
) -> dict:
    endpoint = _https_url(endpoint, "endpoint")
    issuer = _derive_issuer(endpoint)
    publisher_name = _validate_publisher_name(publisher_name)
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".daleads-plugin-", dir=output_dir) as name:
        stage = Path(name)
        _copy_source_package(stage)
        manifest_path = stage / "plugin.json"
        mcp_path = stage / "mcp.json"
        manifest = _load_json(manifest_path)
        mcp = _load_json(mcp_path)
        manifest["author"]["name"] = publisher_name
        manifest["extensions"]["com.openai"]["interface"]["developerName"] = publisher_name
        servers = mcp["mcpServers"]
        next(iter(servers.values()))["url"] = endpoint
        _json_dump(manifest_path, manifest)
        _json_dump(mcp_path, mcp)

        manifest_summary = _validate_manifest(manifest, stage)
        _validate_mcp(mcp, stage, endpoint)
        _check_forbidden_content(stage)

        archive = output_dir / f"{manifest_summary['name']}-{manifest_summary['version']}-candidate.zip"
        _zip_directory(stage, archive)

    digest = _sha256(archive)
    checksum = archive.with_name(archive.name + ".sha256")
    checksum.write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    report = {
        "package": manifest_summary,
        "publisher_name": publisher_name,
        "endpoint": endpoint,
        "endpoint_deployment": {
            "status": "not_deployed",
            "deployed": False,
            "verified_by_build": False,
        },
        "oauth": {
            "issuer": issuer,
            "status": "local_technical_preparation_not_deployed",
            "implemented_locally": True,
            "production_verified": False,
            "credentials_or_ids_included": False,
        },
        "artifacts": {
            "candidate_zip": archive.name,
            "sha256_file": checksum.name,
            "sha256": digest,
        },
        "checks": {
            "manifest_buildable": True,
            "mcp_schema_and_transport": True,
            "review_cases": "5 positive / 3 negative",
            "assets_present": True,
            "forbidden_content_scan": True,
            "source_files_unchanged_by_build": True,
        },
        "recording": {
            "status": "not_provided",
            "complete": False,
        },
        "credentials_included": False,
        "submission_state": "candidate_only",
        "ready_to_submit": False,
        "blocking_items": [
            "Deploy and verify the remote Streamable HTTP MCP endpoint.",
            "Deploy and verify the OAuth 2.1 authorization service and DA account-session bridge.",
            "Record and publish an accessible reviewer walkthrough for all eight test cases.",
            "Complete developer identity, domain verification, reviewer details, and account checks in the OpenAI dashboard.",
        ],
        "official_references": list(OFFICIAL_REFERENCES),
    }
    report_path = output_dir / f"{manifest_summary['name']}-{manifest_summary['version']}-readiness.json"
    _json_dump(report_path, report)
    result = dict(report)
    result["artifacts"] = {
        **report["artifacts"],
        "readiness_report": report_path.name,
    }
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    parser.add_argument("--publisher-name", default="Limon Tech")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    try:
        result = build_plugin(
            endpoint=args.endpoint,
            publisher_name=args.publisher_name,
            output_dir=args.output_dir,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
