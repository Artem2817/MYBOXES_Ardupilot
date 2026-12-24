#!/usr/bin/env python3
"""Build the static MYBOXES firmware download catalog from GitHub Releases."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote


RELEASE_TAG = re.compile(
    r"^myboxh743-(mini-v2-vib|mini-v2|mini|pro)-([0-9]+\.[0-9]+\.[0-9]+)-r([1-9][0-9]*)(?:-(dev|beta))?$"
)
VEHICLE_PATTERN = re.compile(r"-(copter|plane|rover)-")
BOARD_NAMES = {
    "mini": "MyboxH743 Mini",
    "mini-v2": "MyboxH743 Mini v2",
    "mini-v2-vib": "MyboxH743 Mini v2 Vib",
    "pro": "MyboxH743 Pro",
}

INAV_TARGETS = {
    "mini": "MYBOXH743MINI",
    "mini-v2": "MYBOXH743MINIV2",
    "mini-v2-vib": "MYBOXH743MINIV2VIB_BENCH",
}


def github_get(url: str, token: str, *, allow_missing: bool = False) -> tuple[Any, dict[str, str]]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MYBOXES-firmware-site-builder",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response), dict(response.headers.items())
    except urllib.error.HTTPError as error:
        if allow_missing and error.code == 404:
            return None, {}
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API returned {error.code}: {body}") from error


def load_releases(repository: str, token: str) -> list[dict[str, Any]]:
    releases: list[dict[str, Any]] = []
    page = 1
    while True:
        url = (
            f"https://api.github.com/repos/{repository}/releases"
            f"?per_page=100&page={page}"
        )
        batch, _ = github_get(url, token)
        if not isinstance(batch, list):
            raise TypeError("GitHub releases response is not a list")
        releases.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    # The releases listing can lag behind a published release's tag endpoint.
    refs, _ = github_get(f"https://api.github.com/repos/{repository}/git/matching-refs/tags/myboxh743-", token)
    if not isinstance(refs, list):
        raise TypeError("GitHub tag refs response is not a list")
    known = {release.get("tag_name") for release in releases}
    for ref in refs:
        tag = ref.get("ref", "").removeprefix("refs/tags/")
        if tag in known or RELEASE_TAG.fullmatch(tag) is None:
            continue
        release, _ = github_get(
            f"https://api.github.com/repos/{repository}/releases/tags/{quote(tag, safe='')}", token, allow_missing=True
        )
        if release is not None:
            releases.append(release)
            known.add(tag)
    return releases


def classify_asset(asset: dict[str, Any]) -> dict[str, Any]:
    name = asset["name"]
    lower = name.lower()
    extension = Path(name).suffix.lower().lstrip(".")
    vehicle_match = VEHICLE_PATTERN.search(lower)

    if "-iomcu-" in lower:
        component = "iomcu"
    elif "-bootloader-" in lower:
        component = "bootloader"
    elif vehicle_match:
        component = "vehicle"
    else:
        component = "metadata"

    return {
        "name": name,
        "size": asset.get("size", 0),
        "download_count": asset.get("download_count", 0),
        "url": asset["browser_download_url"],
        "component": component,
        "vehicle": vehicle_match.group(1) if vehicle_match else None,
        "format": extension,
        "with_bootloader": "with-bootloader" in lower,
    }


def normalize_release(release: dict[str, Any], firmware: str = "ardupilot") -> dict[str, Any] | None:
    if release.get("draft"):
        return None
    tag = release.get("tag_name", "")
    match = RELEASE_TAG.fullmatch(tag)
    if match is None:
        return None

    board, version, revision_text, channel_suffix = match.groups()
    channel = channel_suffix
    if channel is None:
        channel = "beta" if release.get("prerelease") else "stable"

    assets = [
        classify_asset(asset) for asset in release.get("assets", [])
        if asset.get("state", "uploaded") == "uploaded"
    ]
    if firmware == "inav":
        target = INAV_TARGETS.get(board)
        if target is None:
            return None
        expected = f"inav_{version}_{target}.hex"
        files = {asset["name"]: asset for asset in assets}
        if not {expected, "manifest.json", "SHA256SUMS.txt"} <= files.keys():
            return None
        files[expected]["component"] = "firmware"
        assets = [files[name] for name in (expected, "manifest.json", "SHA256SUMS.txt")]

    return {
        "firmware": firmware,
        "bench_only": firmware == "inav" and channel != "stable",
        "board": board,
        "board_name": BOARD_NAMES[board],
        "version": version,
        "revision": int(revision_text),
        "channel": channel,
        "tag": tag,
        "title": release.get("name") or tag,
        "notes": str(release.get("body") or "")[:12000],
        "published_at": release.get("published_at") or release.get("created_at"),
        "release_url": release["html_url"],
        "target": release.get("target_commitish", ""),
        "prerelease": bool(release.get("prerelease")),
        "assets": assets,
    }


def version_key(release: dict[str, Any]) -> tuple[int, ...]:
    version = tuple(int(part) for part in release["version"].split("."))
    return (*version, release["revision"])


def load_catalog_policy() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[2] / "site/firmware-download/release-policy.json"
    policy = json.loads(path.read_text(encoding="utf-8"))
    for item in policy["archived_releases"]:
        if item["firmware"] not in ("inav", "ardupilot") or RELEASE_TAG.fullmatch(item["tag"]) is None:
            raise ValueError("invalid archived release policy")
    return policy


def build_catalog(repository: str, token: str, inav_repository: str | None = None) -> dict[str, Any]:
    policy = load_catalog_policy()
    archived = {(item["firmware"], item["tag"]) for item in policy["archived_releases"]}
    sources = {"ardupilot": repository}
    if inav_repository:
        sources["inav"] = inav_repository
    normalized = [
        item
        for firmware, source in sources.items()
        for release in load_releases(source, token)
        if (item := normalize_release(release, firmware)) is not None
        and (firmware, item["tag"]) not in archived
    ]
    normalized.sort(key=version_key, reverse=True)
    return {
        "schema": 2,
        "archived_releases": policy["archived_releases"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": repository,
        "repository_url": f"https://github.com/{repository}",
        "repositories": {firmware: f"https://github.com/{source}" for firmware, source in sources.items()},
        "requires_github_access": False,
        "releases": normalized,
    }


def validate_diagnostics(index: dict[str, Any], repository: str) -> dict[str, Any]:
    version = index.get("version", "")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("invalid diagnostic version")
    if index.get("schema") != 3 or index.get("protocol") != 3:
        raise ValueError("two-board diagnostic protocol required")
    expected = {"MyboxH743_mini", "MyboxH743_mini_v2", "MyboxH743_mini_v2_vib"}
    profiles = index.get("profiles", [])
    mini_only = index.get("supported_dut_profiles") == ["v2"]
    if mini_only:
        expected = {"MyboxH743_mini_v2"}
    if len(profiles) != len(expected) or {p.get("profile") for p in profiles} != expected:
        raise ValueError("incomplete diagnostic board matrix")
    base = f"https://github.com/{repository}/releases/download/v{version}/"
    tester = index.get("tester", {})
    if tester.get("role") != "tester" or tester.get("profile") != "MyboxH743_mini_v2":
        raise ValueError("V2 diagnostic tester required")
    for row in [*profiles, tester, index.get("bundle", {}),
                {"file": index.get("windows_exe", ""), "sha256": index.get("windows_sha256", "")}]:
        url = row.get("file", "")
        if not url.startswith(base) or not re.fullmatch(r"[A-Za-z0-9_.-]+", url[len(base):]) or not re.fullmatch(r"[0-9a-f]{64}", row.get("sha256", "")):
            raise ValueError("invalid diagnostic download or checksum")
    labels = {"MyboxH743_mini": "V1", "MyboxH743_mini_v2": "V2", "MyboxH743_mini_v2_vib": "V2-Vib"}
    for row in [*profiles, tester]:
        if not re.fullmatch(r"\d+\.\d+\.\d+", row.get("version", "")):
            raise ValueError("invalid diagnostic image version")
        role = "MyboxTester" if row is tester else "MyboxDut"
        expected_file = f'{role}-{row["version"]}-{labels[row["profile"]]}-with-bootloader.hex'
        if mini_only:
            role = "Tester" if row is tester else "DUT"
            expected_file = f'MyboxDiag-{role}-Mini-1.2-{row["version"]}-FULL-with-bootloader.hex'
            if row.get("bootloader_included") is not True:
                raise ValueError("diagnostic FULL bootloader required")
        if row["file"] != base + expected_file or (row is not tester and row.get("role") != "dut"):
            raise ValueError("diagnostic image role/profile mismatch")
    application = index.get("application_version", "")
    exe_name = f"MyboxDiag-{application}-Mini-1.2-Windows-x64.exe" if mini_only else f"MyboxDiag-{application}-windows-x64.exe"
    if not re.fullmatch(r"\d+\.\d+\.\d+", application) or index["windows_exe"] != base + exe_name:
        raise ValueError("invalid diagnostic application version")
    return index


def latest_diagnostics(repository: str, token: str) -> dict[str, Any]:
    release, _ = github_get(f"https://api.github.com/repos/{repository}/releases/latest", token)
    asset = next((a for a in release.get("assets", []) if a["name"] == "diagnostic-index.json"
                  and a.get("state") == "uploaded"), None)
    if asset is None:
        raise ValueError("diagnostic release has no index")
    # The repository is public; never forward the API credential to an asset redirect.
    request = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "MYBOXES-firmware-site-builder"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("diagnostic index too large")
    return validate_diagnostics(json.loads(data), repository)


def validate_technical_notes(notes: dict[str, Any], catalog: dict[str, Any]) -> None:
    """Require a reviewed Pages-only annotation for every exact active binary set."""
    entries = notes.get("entries", {})
    if notes.get("schema") != 1 or not isinstance(entries, dict):
        raise ValueError("invalid technical notes schema")
    if set(entries) != {row["id"] for row in catalog["releases"]}:
        raise ValueError("technical notes must cover exactly the current variants")
    for row in catalog["releases"]:
        entry = entries[row["id"]]
        if (entry.get("content_sha256") != row["content_sha256"]
                or entry.get("source_commit") != row["source_commit"]):
            raise ValueError(f'technical notes identity mismatch: {row["id"]}')
        if not isinstance(entry.get("text"), str) or not entry["text"].strip():
            raise ValueError(f'empty technical notes: {row["id"]}')


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", required=True)
    parser.add_argument("--inav-repository")
    parser.add_argument("--diag-repository")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    source = args.source.resolve()
    output = args.output.resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"site source directory does not exist: {source}")
    if output == source or source in output.parents or output in source.parents:
        raise ValueError("source and output directories must not contain one another")

    token = os.environ.get("GH_TOKEN", "")
    if args.registry:
        from release_status import catalog as registry_catalog
        catalog = registry_catalog(json.loads(args.registry.read_text(encoding="utf-8")))
        validate_technical_notes(json.loads((source / "technical-notes.json").read_text(encoding="utf-8")), catalog)
    else:
        catalog = build_catalog(args.repository, token, args.inav_repository)

    if output.exists():
        shutil.rmtree(output)
    shutil.copytree(source, output)
    (output / "firmware-index.json").write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / ".nojekyll").touch()
    for diagnostic_page in ("diagnostics.html", "diagnostics/0.3.6.html"):
        page = output / diagnostic_page
        if page.exists():
            html = page.read_text(encoding="utf-8")
            if 'name="robots"' not in html:
                page.write_text(html.replace("<head>", '<head>\n  <meta name="robots" content="noindex, nofollow">', 1), encoding="utf-8")

    if args.diag_repository:
        try:
            diagnostics = latest_diagnostics(args.diag_repository, token)
            (output / "diagnostic-index.json").write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2) + "\n",
                                                         encoding="utf-8")
        except (RuntimeError, ValueError, OSError) as error:
            print(f"Diagnostic refresh unavailable; retained bundled index: {error}", flush=True)

    print(
        f"Built firmware site with {len(catalog['releases'])} releases at {output}",
        flush=True,
    )


if __name__ == "__main__":
    main()
