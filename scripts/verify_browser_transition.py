"""Verify a digest-only transition for the qualified browser Argo fixture offline."""

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

from scripts import verify_gateway_release, verify_ui_release
from scripts.release_evidence import browser_pins, read_evidence, unique_fields

ROOT = Path(__file__).resolve().parents[1]
PROFILE = "browser-argo"
SOURCE_PATH = "profiles/browser-proof"
BASELINE_REVISION = "7dd665d4a6c0ec8ae57e808ac8caaa916a2a38d0"
QUALIFICATION_REVISION = "467629e5cbcf3c825a4f036368cfa6bb6fc5caf2"
QUALIFICATION_PATH = "docs/development/evidence/browser-argo-v0.1.0.json"
QUALIFIED_UI_HANDOFF = "tests/fixtures/ui-v0.1.0/deployment-handoff.json"
VERIFIERS = {"gateway": verify_gateway_release, "ui": verify_ui_release}


@dataclass(frozen=True)
class Release:
    image: str
    tag: str
    source_revision: str
    evidence_directory: Path


def read_record(path: Path) -> dict[str, Any]:
    record = json.loads(read_evidence(path), object_pairs_hook=unique_fields)
    if not isinstance(record, dict):
        raise ValueError(f"Expected a JSON object in {path.name}.")
    return record


def git(*args: str) -> bytes:
    result = subprocess.run(
        ["git", "--no-replace-objects", *args],
        cwd=ROOT,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
        capture_output=True,
        check=False,
        timeout=15,
    )
    if result.returncode:
        raise ValueError("Could not read the pinned desired-state revision from local Git.")
    return result.stdout


def verify_desired_state(revision: str, selected: dict[str, Release]) -> str:
    if git("cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("Desired state must pin a Git commit.")
    allowed_paths = {f"{SOURCE_PATH}/{name}.yaml" for name in VERIFIERS}
    changed = git(
        "diff", "--name-only", "--no-renames", "-z", BASELINE_REVISION, revision, "--", SOURCE_PATH
    ).rstrip(b"\0")
    if changed and not set(changed.decode().split("\0")) <= allowed_paths:
        raise ValueError("Browser Argo fixture permits only Gateway and UI image digest changes.")

    for name, verifier in VERIFIERS.items():
        path = f"{SOURCE_PATH}/{name}.yaml"
        baseline = git("show", f"{BASELINE_REVISION}:{path}")
        pattern = rf"(?m)^( +image: ){re.escape(verifier.IMAGE)}@sha256:[0-9a-f]{{64}}$"
        expected, count = re.subn(
            pattern.encode(), rb"\g<1>" + selected[name].image.encode(), baseline
        )
        if (
            count != 1
            or not git("ls-tree", revision, "--", path).startswith(b"100644 blob ")
            or git("show", f"{revision}:{path}") != expected
        ):
            raise ValueError(
                f"Pinned {name} manifest differs from the fixture with its signed image."
            )
    return git("rev-parse", f"{revision}:{SOURCE_PATH}").decode().strip()


def verify_selection(
    path: Path, trusted_root: Path, verified: dict[tuple[str, Release], dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    selection = read_record(path)
    revision = selection.get("revision")
    if (
        set(selection) != {"revision", *VERIFIERS}
        or not isinstance(revision, str)
        or not re.fullmatch(r"[0-9a-f]{40}", revision)
    ):
        raise ValueError(
            "Each selection must pin a full desired-state Git revision and both releases."
        )

    selected = {}
    handoffs = {}
    for name, verifier in VERIFIERS.items():
        entry = selection[name]
        if (
            not isinstance(entry, dict)
            or set(entry) != {"image", "tag", "sourceRevision", "evidenceDirectory"}
            or not all(isinstance(value, str) and value for value in entry.values())
        ):
            raise ValueError(f"Expected exact {name} release coordinates and evidence directory.")
        release = Release(
            entry["image"], entry["tag"], entry["sourceRevision"], Path(entry["evidenceDirectory"])
        )
        key = (name, release)
        if key not in verified:
            verified[key] = verifier.accept_release(
                release.evidence_directory,
                trusted_root,
                release.image,
                release.tag,
                release.source_revision,
            )
        selected[name] = release
        handoffs[name] = verified[key]

    tree = verify_desired_state(revision, selected)
    report = {
        "revision": revision,
        "profileTree": tree,
        "images": {name: release.image for name, release in selected.items()},
        "releaseTags": {name: release.tag for name, release in selected.items()},
        "sourceRevisions": {name: release.source_revision for name, release in selected.items()},
    }
    return report, handoffs


def distinct_handoffs(current: dict[str, Any], target: dict[str, Any]) -> dict[str, dict[str, Any]]:
    old_digest, new_digest = current["image"]["digest"], target["image"]["digest"]
    if old_digest == new_digest and (
        browser_pins(current) != browser_pins(target)
        or json.dumps(current.get("runtime"), sort_keys=True, allow_nan=False)
        != json.dumps(target.get("runtime"), sort_keys=True, allow_nan=False)
    ):
        raise ValueError(f"Conflicting handoff contracts for the same image {old_digest}.")
    return {old_digest: current, new_digest: target}


def check_coexistence(
    current: dict[str, dict[str, Any]], target: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Check all old/new combinations of authenticated handoffs, including cached UI clients."""
    gateways = distinct_handoffs(current["gateway"], target["gateway"])
    uis = distinct_handoffs(current["ui"], target["ui"])
    qualified_ui = json.loads(
        git("show", f"{QUALIFICATION_REVISION}:{QUALIFIED_UI_HANDOFF}"),
        object_pairs_hook=unique_fields,
    )
    expected_runtime = json.dumps(qualified_ui["runtime"], sort_keys=True, allow_nan=False)
    for digest, ui in uis.items():
        if json.dumps(ui.get("runtime"), sort_keys=True, allow_nan=False) != expected_runtime:
            raise ValueError(f"UI runtime differs from the qualified browser fixture for {digest}.")

    report = []
    for gateway_digest, ui_digest in product(gateways, uis):
        gateway, ui = gateways[gateway_digest], uis[ui_digest]
        try:
            verify_gateway_release.check_browser_compatibility(gateway, ui)
        except ValueError as error:
            raise ValueError(f"Gateway {gateway_digest} with UI {ui_digest}: {error}") from error
        report.append(
            {
                "gateway": gateway_digest,
                "ui": ui_digest,
                "browserApiContracts": browser_pins(gateway),
            }
        )
    return report


def verify_rollback(
    state_path: Path | None, current: dict[str, Any], target: dict[str, Any]
) -> dict[str, Any]:
    if state_path is None:
        raise ValueError("Rollback requires a current-state record.")
    state = read_record(state_path)
    if state.get("database") != "absent":
        raise ValueError(
            "Stateful rollback requires source-owned migration compatibility evidence."
        )
    if state != {
        "profile": PROFILE,
        "revision": current["revision"],
        "profileTree": current["profileTree"],
        "database": "absent",
    }:
        raise ValueError(
            "Current-state record does not match the running desired state and profile."
        )

    qualification = json.loads(
        git("show", f"{QUALIFICATION_REVISION}:{QUALIFICATION_PATH}"),
        object_pairs_hook=unique_fields,
    )
    argo = qualification["argo"]
    if (
        target["revision"] != argo["revision"]
        or target["images"]
        != {item["name"]: item["imageID"] for item in qualification["runningImages"]}
        or argo["sync"] != "Synced"
        or argo["health"] != "Healthy"
    ):
        raise ValueError("Rollback target does not match the retained browser Argo qualification.")
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("promote", "rollback"))
    parser.add_argument("--current", required=True, type=Path)
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--trusted-root", required=True, type=Path)
    parser.add_argument(
        "--current-state", type=Path, help="Current observation required for rollback"
    )
    args = parser.parse_args()
    try:
        verified: dict[tuple[str, Release], dict[str, Any]] = {}
        current, current_handoffs = verify_selection(args.current, args.trusted_root, verified)
        target, target_handoffs = verify_selection(args.target, args.trusted_root, verified)
        pairs = check_coexistence(current_handoffs, target_handoffs)
        state = None
        if args.operation == "rollback":
            state = verify_rollback(args.current_state, current, target)
        elif args.current_state is not None:
            raise ValueError("Use --current-state with rollback.")
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as error:
        print(f"Browser transition rejected: {error}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "operation": args.operation,
                "profile": PROFILE,
                "current": current,
                "target": target,
                "compatiblePairs": pairs,
                **(
                    {"currentState": state, "qualificationRevision": QUALIFICATION_REVISION}
                    if state
                    else {}
                ),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
