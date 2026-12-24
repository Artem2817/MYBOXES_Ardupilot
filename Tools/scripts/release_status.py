#!/usr/bin/env python3
"""Validate the immutable release registry and promote one verified variant."""

# AP_FLAKE8_CLEAN
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from datetime import datetime, timezone
import urllib.request

STATUS = {"DEV": "BETA", "BETA": "STABLE"}
REPOSITORIES = {"ardupilot": "Artem2817/MYBOXES_Ardupilot", "inav9": "Artem2817/MYBOXES_INAV", "inav10": "Artem2817/MYBOXES_INAV"}


def content_digest(variant):
    immutable = {k: v for k, v in variant.items() if k not in ("status", "history", "content_sha256")}
    return hashlib.sha256(json.dumps(immutable, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def validate(registry):
    if registry.get("variant_count", len(registry.get("variants", []))) != len(registry.get("variants", [])):
        raise ValueError("Unexpected variant count")
    if registry.get("schema") != 1 or not re.fullmatch(r"[0-9]{8}", registry.get("generation", "")):
        raise ValueError("Invalid registry schema or generation")
    ids = set()
    for row in registry["variants"]:
        platform, board, vehicle = row["platform"], row["board"], row["vehicle"]
        build_version = row.get("build_version")
        if build_version is not None and not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", build_version):
            raise ValueError("Invalid build semantic version")
        suffix = f'dev{build_version}' if build_version else f'dev{row["index"]}-{registry["generation"]}'
        artifact_revision = row.get("artifact_revision")
        if artifact_revision is not None:
            if artifact_revision != "axes1" or platform not in ("inav9", "inav10") or board != "mini-v2-vib" or build_version != "1.0.0":
                raise ValueError("Invalid artifact correction identity")
            suffix += "-" + artifact_revision
        expected = f'{platform}:{board}:{vehicle}:{suffix}'
        if row["id"] != expected or expected in ids or platform not in REPOSITORIES:
            raise ValueError("Duplicate or mismatched variant identity")
        ids.add(expected)
        if not isinstance(row["index"], int) or row["index"] < 1:
            raise ValueError("Invalid DEV index")
        expected_tag = f'myboxh743-{board}-{row["version"]}-{suffix}'
        if row["tag"] != expected_tag:
            raise ValueError("Release tag does not match the model and generation")
        if platform in ("inav9", "inav10") and not row["version"].startswith(platform[4:] + "."):
            raise ValueError("INAV line mismatch")
        if board not in ("mini-v2", "mini-v2-vib") or vehicle not in (("copter", "plane", "rover") if platform == "ardupilot" else ("inav",)):
            raise ValueError("Invalid board or vehicle")
        if row["hardware_revision"] != ("Mini 1.2 Vib" if board.endswith("vib") else "Mini 1.2"):
            raise ValueError("Hardware revision mismatch")
        if row["status"] not in ("DEV", "BETA", "STABLE") or row["content_sha256"] != content_digest(row):
            raise ValueError("Changed content or invalid status")
        if not re.fullmatch(r"[a-f0-9]{40}", row["source_commit"]):
            raise ValueError("Invalid source commit")
        base = f'https://github.com/{REPOSITORIES[platform]}/releases/download/{row["tag"]}/'
        formats = set()
        names = set()
        for item in row["files"]:
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", item["name"]) or item["name"] in names or item["url"] != base + item["name"]:
                raise ValueError("Mismatched release file")
            names.add(item["name"])
            if not re.fullmatch(r"[a-f0-9]{64}", item["sha256"]) or item["size"] <= 0:
                raise ValueError("Invalid artifact checksum or size")
            if item.get("component") in ("vehicle", "firmware"):
                formats.add(item["format"])
        if not ({"hex", "apj"} if platform == "ardupilot" else {"hex"}) <= formats:
            raise ValueError("Incomplete variant bundle")
        current = "DEV"
        for event in row["history"]:
            if event["from"] != current or STATUS.get(current) != event["to"] or event["content_sha256"] != row["content_sha256"]:
                raise ValueError("Invalid status history")
            if not event["actor"] or not event["reason"].strip():
                raise ValueError("Missing promotion evidence")
            datetime.fromisoformat(event["at"])
            current = event["to"]
        if row["status"] != current:
            raise ValueError("Status lacks an explicit transition")
    return registry


def verify_download(item):
    digest = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(item["url"], timeout=60) as response:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > item["size"]:
                raise ValueError("Artifact size exceeds manifest")
            digest.update(chunk)
    if size != item["size"] or digest.hexdigest() != item["sha256"]:
        raise ValueError("Published artifact SHA256 mismatch")


def promote(registry, variant_id, expected_status, target, expected_digest, reason, actor, verify=verify_download):
    validate(registry)
    rows = [r for r in registry["variants"] if r["id"] == variant_id]
    if len(rows) != 1:
        raise ValueError("Select exactly one known variant")
    row = rows[0]
    if row["status"] != expected_status or STATUS.get(expected_status) != target or row["content_sha256"] != expected_digest:
        raise ValueError("Stale selection or invalid transition")
    if not reason.strip() or actor != "Artem2817":
        raise ValueError("Owner identity and evidence are required")
    for item in row["files"]:
        verify(item)
    row["history"].append({"from": expected_status, "to": target, "actor": actor, "at": datetime.now(timezone.utc).isoformat(), "reason": reason.strip(), "content_sha256": expected_digest})
    row["status"] = target
    validate(registry)
    return registry


def catalog(registry):
    validate(registry)
    releases = []
    for row in registry["variants"]:
        platform = row["platform"]
        assets = [
            {**file, "with_bootloader": file.get("with_bootloader", False)}
            for file in row["files"]
        ]
        releases.append({
            **row,
            "generation": registry["generation"],
            "firmware": "ardupilot" if platform == "ardupilot" else "inav",
            "revision": row["index"],
            "channel": row["status"].lower(),
            "board_name": row["hardware_revision"],
            "assets": assets,
            "release_url": f'https://github.com/{REPOSITORIES[platform]}/releases/tag/{row["tag"]}',
            "published_at": registry["published_at"],
            "prerelease": True,
            "target": row["source_commit"],
            "notes": row.get("notes", ""),
        })
    return {
        "schema": 2,
        "registry_schema": 1,
        "generation": registry["generation"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": "Artem2817/MYBOXES_Ardupilot",
        "repository_url": "https://github.com/Artem2817/MYBOXES_Ardupilot",
        "requires_github_access": False,
        "archived_releases": [],
        "releases": releases,
    }


def select_variant(registry, platform, board, vehicle, expected_version=None):
    validate(registry)
    rows = [r for r in registry['variants'] if (r['platform'], r['board'], r['vehicle']) == (platform, board, vehicle)]
    if len(rows) != 1:
        raise ValueError('Select exactly one supported platform, board and vehicle')
    row = rows[0]
    version = row.get('build_version', f'{row["index"]}.0.0')
    if expected_version and expected_version != version:
        raise ValueError('The selected build version differs from the request snapshot')
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--id", help="Exact immutable ID, or select platform/board/vehicle")
    parser.add_argument("--platform", choices=tuple(REPOSITORIES))
    parser.add_argument("--board", choices=('mini-v2', 'mini-v2-vib'))
    parser.add_argument("--vehicle", choices=('copter', 'plane', 'rover', 'inav'))
    parser.add_argument("--expected-version", help="Optional displayed semver confirmation")
    parser.add_argument("--from-status", choices=("DEV", "BETA"))
    parser.add_argument("--to", choices=("BETA", "STABLE"), required=True)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--expected-registry-ref", help="Git commit containing the registry at request time")
    parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    actor = subprocess.check_output(["git", "config", "user.name"], text=True).strip()
    path = args.registry.resolve(strict=True)
    lock = path.with_suffix(path.suffix + ".lock")
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    temporary = None
    try:
        os.close(descriptor)
        registry = json.loads(path.read_text(encoding="utf-8"))
        if args.id and any((args.platform, args.board, args.vehicle)):
            raise ValueError('Use an exact ID or the platform/board/vehicle selector')
        if not args.id and not all((args.platform, args.board, args.vehicle)):
            raise ValueError('A complete variant selector is required')
        expected_status, expected_digest = args.from_status, args.expected_sha256
        if args.expected_registry_ref:
            if not re.fullmatch(r"[a-f0-9]{40}", args.expected_registry_ref):
                raise ValueError("Expected a complete request-time Git commit")
            snapshot = json.loads(subprocess.check_output(["git", "show", args.expected_registry_ref + ":site/firmware-download/release-registry.json"], text=True))
            validate(snapshot)
            if not args.id:
                args.id = select_variant(snapshot, args.platform, args.board, args.vehicle, args.expected_version)['id']
            selected = [r for r in snapshot["variants"] if r["id"] == args.id]
            if len(selected) != 1:
                raise ValueError("Unknown request-time variant")
            row = selected[0]
            if args.expected_version:
                select_variant(snapshot, row['platform'], row['board'], row['vehicle'], args.expected_version)
            if expected_digest and expected_digest != row["content_sha256"]:
                raise ValueError("Explicit SHA differs from request snapshot")
            if expected_status and expected_status != row["status"]:
                raise ValueError("Explicit status differs from request snapshot")
            expected_status, expected_digest = row["status"], row["content_sha256"]
        if not args.id:
            args.id = select_variant(registry, args.platform, args.board, args.vehicle, args.expected_version)['id']
        if not expected_status or not expected_digest:
            raise ValueError("A request snapshot or explicit expected status and SHA256 are required")
        promote(registry, args.id, expected_status, args.to, expected_digest, args.reason, actor)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            json.dump(registry, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
        lock.unlink()


if __name__ == "__main__":
    main()
