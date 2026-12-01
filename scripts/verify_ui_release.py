"""Verify retained UI release evidence against independently reviewed coordinates."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPOSITORY = "stanimirivanov/edge-agent-ui"
IMAGE = f"ghcr.io/{REPOSITORY}"
WORKFLOW = f"{REPOSITORY}/.github/workflows/release-image.yml"
ATTESTATIONS = {
    "image": "https://sigstore.dev/cosign/sign/v1",
    "provenance": "https://slsa.dev/provenance/v1",
    "sbom": "https://cyclonedx.org/bom",
    "deployment-handoff": f"https://github.com/{REPOSITORY}/attestations/deployment-handoff/v1",
}
BROWSER_CONTRACTS = {
    "edgeagent.gateway.browser.research-outcome",
    "edgeagent.gateway.browser.session",
}
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
MAX_EVIDENCE_BYTES = 24 * 1024 * 1024


def read_evidence(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError(f"Missing regular evidence file {path.name}.")
    with path.open("rb") as stream:
        data = stream.read(MAX_EVIDENCE_BYTES + 1)
    if not 0 < len(data) <= MAX_EVIDENCE_BYTES:
        raise ValueError(f"Evidence file {path.name} is empty or too large.")
    return data


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("JSON evidence has duplicate fields.")
    return fields


def verify_bundle(
    snapshot: Path, name: str, workflow: str, tag: str, revision: str
) -> dict[str, Any]:
    result = subprocess.run(
        [
            "gh",
            "attestation",
            "verify",
            str(snapshot / "manifest.json"),
            "--bundle",
            str(snapshot / f"{name}.sigstore.json"),
            "--custom-trusted-root",
            str(snapshot / "trusted-root.jsonl"),
            "--repo",
            REPOSITORY,
            "--signer-workflow",
            workflow,
            "--source-ref",
            f"refs/tags/{tag}",
            "--signer-digest",
            revision,
            "--source-digest",
            revision,
            "--deny-self-hosted-runners",
            "--predicate-type",
            ATTESTATIONS[name],
            "--format",
            "json",
        ],
        env={
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": str(snapshot),
            "GH_CONFIG_DIR": str(snapshot / "gh-config"),
            "GH_NO_UPDATE_NOTIFIER": "1",
            "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=15,
    )
    if result.returncode != 0:
        raise ValueError(f"{name} signature verification failed for workflow {workflow} at {tag}.")
    try:
        [verified] = json.loads(result.stdout, object_pairs_hook=unique_fields)
        statement = verified["verificationResult"]["statement"]
        if statement["predicateType"] != ATTESTATIONS[name]:
            raise ValueError("Unexpected predicate type.")
        return statement
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Unexpected verifier output for {name}.") from error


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
    pins = handoff.get("browserApiContracts")
    if (
        not isinstance(pins, list)
        or len(pins) != len(BROWSER_CONTRACTS)
        or any(
            not isinstance(pin, dict)
            or not isinstance(pin.get("contract"), str)
            or not isinstance(pin.get("version"), str)
            or not re.fullmatch(VERSION, pin["version"])
            or not isinstance(pin.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", pin["sha256"])
            for pin in pins
        )
        or {pin["contract"] for pin in pins} != BROWSER_CONTRACTS
    ):
        raise ValueError("Expected both Browser API schema pins.")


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
    manifest = read_evidence(evidence_dir / "manifest.json")
    if hashlib.sha256(manifest).hexdigest() != digest[1]:
        raise ValueError("OCI manifest digest differs from the reviewed image digest.")
    descriptor = json.loads(manifest, object_pairs_hook=unique_fields)
    if (
        not isinstance(descriptor, dict)
        or descriptor.get("schemaVersion") != 2
        or descriptor.get("mediaType") != "application/vnd.oci.image.manifest.v1+json"
    ):
        raise ValueError("Expected the raw OCI image manifest.")
    handoff = json.loads(
        read_evidence(evidence_dir / "deployment-handoff.json"), object_pairs_hook=unique_fields
    )
    check_handoff(handoff, tag, revision, digest[1])

    with tempfile.TemporaryDirectory(prefix="edgeagent-ui-verification-") as directory:
        snapshot = Path(directory)
        (snapshot / "manifest.json").write_bytes(manifest)
        (snapshot / "trusted-root.jsonl").write_bytes(read_evidence(trusted_root))
        for name in ATTESTATIONS:
            filename = f"{name}.sigstore.json"
            (snapshot / filename).write_bytes(read_evidence(evidence_dir / filename))
            statement = verify_bundle(snapshot, name, workflow, tag, revision)
            if name != "image" and statement.get("subject") != [
                {"name": IMAGE, "digest": {"sha256": digest[1]}}
            ]:
                raise ValueError(f"{name} attestation has an unexpected image subject.")
            predicate = statement.get("predicate")
            if name == "sbom" and (
                not isinstance(predicate, dict) or predicate.get("bomFormat") != "CycloneDX"
            ):
                raise ValueError("The signed SBOM must be CycloneDX.")
            if name == "deployment-handoff" and json.dumps(
                predicate, sort_keys=True, allow_nan=False
            ) != json.dumps(handoff, sort_keys=True, allow_nan=False):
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
