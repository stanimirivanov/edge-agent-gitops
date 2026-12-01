"""Verify retained Gateway and UI release evidence for one browser release pair."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts import verify_ui_release
from scripts.release_evidence import (
    VERSION,
    browser_pins,
    read_evidence,
    read_manifest,
    unique_fields,
    verified_handoff,
)

REPOSITORY = "stanimirivanov/edge-agent"
IMAGE = f"ghcr.io/{REPOSITORY}-gateway"
WORKFLOW = f"{REPOSITORY}/.github/workflows/release-images.yml"
HANDOFF_TYPE = f"https://github.com/{REPOSITORY}/attestations/gateway-deployment-handoff/v1"
RUNTIME_POLICY = Path(__file__).resolve().parents[1] / "policy" / "gateway-browser-runtime-v1.json"


def check_browser_compatibility(gateway: dict[str, Any], ui: dict[str, Any]) -> None:
    """Compare the verified Gateway runtime and the two verified handoffs."""
    runtime = json.loads(read_evidence(RUNTIME_POLICY), object_pairs_hook=unique_fields)
    if json.dumps(gateway.get("runtime"), sort_keys=True, allow_nan=False) != json.dumps(
        runtime, sort_keys=True, allow_nan=False
    ):
        raise ValueError("Gateway runtime differs from the reviewed browser-session policy.")

    ui_prefix = ui["runtime"].get("gatewayPathPrefix")
    gateway_prefix = runtime["proxy"]["pathPrefix"]
    if (
        not isinstance(ui_prefix, str)
        or not re.fullmatch(r"/(?:[a-z0-9-]+/)+", ui_prefix)
        or not gateway_prefix.startswith(ui_prefix)
    ):
        raise ValueError("Gateway proxy path falls outside the UI Gateway path prefix.")

    gateway_pins = browser_pins(gateway)
    ui_pins = browser_pins(ui)
    for contract, pin in gateway_pins.items():
        if pin != ui_pins[contract]:
            raise ValueError(f"Browser API pin differs between Gateway and UI for {contract}.")


def accept_release(
    evidence_dir: Path, trusted_root: Path, image: str, tag: str, revision: str
) -> dict[str, Any]:
    digest = re.fullmatch(rf"{re.escape(IMAGE)}@sha256:([0-9a-f]{{64}})", image)
    if not digest:
        raise ValueError("Expected the reviewed Gateway image reference by SHA-256 digest.")
    if not re.fullmatch(rf"v{VERSION}", tag) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Expected a stable release tag and full source revision.")

    manifest = read_manifest(evidence_dir, digest[1])
    handoff = verified_handoff(
        evidence_dir,
        trusted_root,
        manifest,
        digest=digest[1],
        image=IMAGE,
        repository=REPOSITORY,
        workflow=WORKFLOW,
        tag=tag,
        revision=revision,
        handoff_type=HANDOFF_TYPE,
    )
    if (
        not isinstance(handoff, dict)
        or type(handoff.get("schemaVersion")) is not int
        or handoff["schemaVersion"] != 1
        or handoff.get("component") != "edgeagent.gateway"
    ):
        raise ValueError("Expected the Gateway deployment handoff v1.")
    if handoff.get("source") != {
        "repository": f"https://github.com/{REPOSITORY}",
        "revision": revision,
        "tag": tag,
    }:
        raise ValueError("Gateway handoff source differs from the reviewed release.")
    if handoff.get("image") != {
        "repository": IMAGE,
        "digest": f"sha256:{digest[1]}",
        "platform": "linux/amd64",
    }:
        raise ValueError("Gateway handoff image differs from the reviewed Linux amd64 image.")
    return handoff


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--trusted-root", required=True, type=Path)
    parser.add_argument("--image", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--ui-evidence-dir", required=True, type=Path)
    parser.add_argument("--ui-image", required=True)
    parser.add_argument("--ui-tag", required=True)
    parser.add_argument("--ui-source-revision", required=True)
    args = parser.parse_args()
    try:
        gateway = accept_release(
            args.evidence_dir, args.trusted_root, args.image, args.tag, args.source_revision
        )
        ui = verify_ui_release.accept_release(
            args.ui_evidence_dir,
            args.trusted_root,
            args.ui_image,
            args.ui_tag,
            args.ui_source_revision,
        )
        check_browser_compatibility(gateway, ui)
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as error:
        print(f"Gateway release rejected: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"gateway": gateway, "ui": ui}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
