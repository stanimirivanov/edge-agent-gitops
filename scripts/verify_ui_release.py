"""Verify retained UI release evidence against independently reviewed coordinates."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts.release_evidence import (
    VERSION,
    browser_pins,
    read_evidence,
    read_manifest,
    unique_fields,
    verified_handoff,
)

REPOSITORY = "stanimirivanov/edge-agent-ui"
IMAGE = f"ghcr.io/{REPOSITORY}"
WORKFLOW = f"{REPOSITORY}/.github/workflows/release-image.yml"
HANDOFF_TYPE = f"https://github.com/{REPOSITORY}/attestations/deployment-handoff/v1"


def check_handoff(handoff: Any, tag: str, revision: str, digest: str) -> None:
    if (
        not isinstance(handoff, dict)
        or type(handoff.get("schemaVersion")) is not int
        or handoff["schemaVersion"] != 1
        or handoff.get("component") != "edge-agent-ui"
        or not isinstance(handoff.get("runtime"), dict)
    ):
        raise ValueError("Expected the UI deployment handoff v1.")
    if handoff.get("source") != {
        "repository": f"https://github.com/{REPOSITORY}",
        "revision": revision,
        "tag": tag,
    }:
        raise ValueError("Deployment handoff source differs from the reviewed release.")
    if handoff.get("image") != {
        "repository": IMAGE,
        "digest": f"sha256:{digest}",
        "platform": "linux/amd64",
    }:
        raise ValueError("Deployment handoff image differs from the reviewed Linux amd64 image.")
    browser_pins(handoff)


def accept_release(
    evidence_dir: Path,
    trusted_root: Path,
    image: str,
    tag: str,
    revision: str,
    *,
    workflow: str = WORKFLOW,
) -> dict[str, Any]:
    digest = re.fullmatch(rf"{re.escape(IMAGE)}@sha256:([0-9a-f]{{64}})", image)
    if not digest:
        raise ValueError("Expected the reviewed UI image reference by SHA-256 digest.")
    if not re.fullmatch(rf"v{VERSION}", tag) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Expected a stable release tag and full source revision.")
    manifest = read_manifest(evidence_dir, digest[1])
    handoff = json.loads(
        read_evidence(evidence_dir / "deployment-handoff.json"), object_pairs_hook=unique_fields
    )
    check_handoff(handoff, tag, revision, digest[1])

    predicate = verified_handoff(
        evidence_dir,
        trusted_root,
        manifest,
        digest=digest[1],
        image=IMAGE,
        repository=REPOSITORY,
        workflow=workflow,
        tag=tag,
        revision=revision,
        handoff_type=HANDOFF_TYPE,
    )
    if json.dumps(predicate, sort_keys=True, allow_nan=False) != json.dumps(
        handoff, sort_keys=True, allow_nan=False
    ):
        raise ValueError("Deployment handoff differs from its verified attestation.")

    return handoff


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--trusted-root", required=True, type=Path)
    parser.add_argument("--image", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--source-revision", required=True)
    args = parser.parse_args()
    try:
        handoff = accept_release(
            args.evidence_dir, args.trusted_root, args.image, args.tag, args.source_revision
        )
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as error:
        print(f"UI release rejected: {error}", file=sys.stderr)
        return 1
    print(json.dumps(handoff, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
