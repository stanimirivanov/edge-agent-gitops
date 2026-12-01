#!/usr/bin/env python3
"""Export synthetic state while the release's packaged owner test is paused."""

import gzip
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

MAX_BUNDLE_BYTES = 700_000


def pack_market_root(root: Path, destination: Path) -> None:
    entries = [
        path for path in sorted(root.rglob("*")) if path != root / "browser-image-profile.json"
    ]
    if any(path.is_symlink() or not (path.is_dir() or path.is_file()) for path in entries):
        raise ValueError("Synthetic owner evidence needs regular files and directories.")
    if sum(path.stat().st_size for path in entries if path.is_file()) > 8 * MAX_BUNDLE_BYTES:
        raise ValueError("Synthetic evidence exceeds the transport limit.")
    with tarfile.open(destination, "w:gz") as archive:
        for path in entries:
            archive.add(path, arcname=str(path.relative_to(root)), recursive=False)


def postgres(container: str, *argv: str) -> bytes:
    return subprocess.run(
        ["docker", "--context", "default", "exec", container, *argv],
        check=True,
        capture_output=True,
        timeout=30,
    ).stdout


def export(profile_path: Path, destination: Path, container: str) -> None:
    if not re.fullmatch(r"[a-f0-9]{64}", container):
        raise ValueError("The seeder requires the exact disposable PostgreSQL container ID.")
    profile = json.loads(profile_path.read_bytes())
    root = Path(profile["market_root"])
    if (
        not re.fullmatch(r"/tmp/research-processes-[0-9]+_[0-9]+", str(root))
        or root.is_symlink()
        or profile_path != root / "browser-image-profile.json"
        or profile["scope"] != "operator"
        or not re.fullmatch(r"research_[0-9]+_[0-9]+", profile["research_schema"])
    ):
        raise ValueError("Unexpected release owner fixture profile.")
    projector = (
        postgres(
            container,
            "psql",
            "-XAt",
            "-U",
            "edgeagent",
            "-d",
            "edgeagent",
            "-c",
            "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'projector_%'",
        )
        .decode()
        .strip()
    )
    if not re.fullmatch(r"projector_[0-9]+_[0-9]+", projector):
        raise ValueError("Expected one synthetic Audit Projector schema.")

    db = destination / "owner.sql.gz"
    files = destination / "market.tgz"
    db.write_bytes(
        gzip.compress(
            postgres(
                container, "pg_dump", "--no-owner", "--no-acl", "-U", "edgeagent", "-d", "edgeagent"
            )
        )
    )
    pack_market_root(root, files)
    if db.stat().st_size + files.stat().st_size > MAX_BUNDLE_BYTES:
        raise ValueError("Synthetic fixture exceeds the Kubernetes transport limit.")
    (destination / "outcome.json").write_text(
        json.dumps(
            {
                "marketRoot": str(root),
                "researchSchema": profile["research_schema"],
                "projectorSchema": projector,
                "audience": profile["review"]["audience"],
                "outcome": profile["outcome"],
            }
        )
        + "\n"
    )


def main(argv: list[str]) -> int:
    if (
        len(argv) != 7
        or not argv[0].endswith("/scripts/gateway_keycloak/verify.py")
        or argv[1:4]
        != [
            "--gateway-image",
            "ghcr.io/stanimirivanov/edge-agent-gateway@sha256:"
            "9fe46d66460cfd655b386cb4f17b7ee6ee99728821e5aeef98ff07b2a029d130",
            "--prepared-profile",
        ]
        or argv[5] != "--playwright-module"
    ):
        raise ValueError("Expected the pinned packaged owner fixture invocation.")
    export(
        Path(argv[4]),
        Path(os.environ["EDGEAGENT_BROWSER_FIXTURE_OUT"]),
        os.environ["EDGEAGENT_BROWSER_FIXTURE_POSTGRES"],
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        sys.exit("Synthetic browser fixture export failed.")
