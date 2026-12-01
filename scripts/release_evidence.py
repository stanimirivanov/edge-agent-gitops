"""Shared verification of OCI release evidence retained for offline review."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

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
    snapshot: Path,
    name: str,
    *,
    repository: str,
    predicate_type: str,
    workflow: str,
    tag: str,
    revision: str,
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
            repository,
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
            predicate_type,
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
        if statement["predicateType"] != predicate_type:
            raise ValueError("Unexpected predicate type.")
        return statement
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Unexpected verifier output for {name}.") from error


def read_manifest(evidence_dir: Path, digest: str) -> bytes:
    manifest = read_evidence(evidence_dir / "manifest.json")
    if hashlib.sha256(manifest).hexdigest() != digest:
        raise ValueError("OCI manifest digest differs from the reviewed image digest.")
    descriptor = json.loads(manifest, object_pairs_hook=unique_fields)
    if (
        not isinstance(descriptor, dict)
        or descriptor.get("schemaVersion") != 2
        or descriptor.get("mediaType") != "application/vnd.oci.image.manifest.v1+json"
    ):
        raise ValueError("Expected the raw OCI image manifest.")
    return manifest


def verified_handoff(
    evidence_dir: Path,
    trusted_root: Path,
    manifest: bytes,
    *,
    digest: str,
    image: str,
    repository: str,
    workflow: str,
    tag: str,
    revision: str,
    handoff_type: str,
) -> Any:
    attestations = {
        "image": "https://sigstore.dev/cosign/sign/v1",
        "provenance": "https://slsa.dev/provenance/v1",
        "sbom": "https://cyclonedx.org/bom",
        "deployment-handoff": handoff_type,
    }
    with tempfile.TemporaryDirectory(prefix="edgeagent-release-verification-") as directory:
        snapshot = Path(directory)
        (snapshot / "manifest.json").write_bytes(manifest)
        (snapshot / "trusted-root.jsonl").write_bytes(read_evidence(trusted_root))
        for name, predicate_type in attestations.items():
            filename = f"{name}.sigstore.json"
            (snapshot / filename).write_bytes(read_evidence(evidence_dir / filename))
            statement = verify_bundle(
                snapshot,
                name,
                repository=repository,
                predicate_type=predicate_type,
                workflow=workflow,
                tag=tag,
                revision=revision,
            )
            if name != "image" and statement.get("subject") != [
                {"name": image, "digest": {"sha256": digest}}
            ]:
                raise ValueError(f"{name} attestation has an unexpected image subject.")
            predicate = statement.get("predicate")
            if name == "sbom" and (
                not isinstance(predicate, dict) or predicate.get("bomFormat") != "CycloneDX"
            ):
                raise ValueError("The signed SBOM must be CycloneDX.")
            if name == "deployment-handoff":
                return predicate
    raise ValueError("No verified deployment handoff.")


def browser_pins(handoff: dict[str, Any]) -> dict[str, tuple[str, str]]:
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
    return {pin["contract"]: (pin["version"], pin["sha256"]) for pin in pins}
