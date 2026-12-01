"""Authenticate the release selection used by the disposable browser Argo proof."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from scripts.verify_browser_transition import check_coexistence, verify_selection

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
BASELINE = FIXTURES / "browser-transition-v0.1.0.json"


def check_argo_selection(
    revision: str,
    baseline: tuple[dict[str, Any], dict[str, dict[str, Any]]],
    candidate: tuple[dict[str, Any], dict[str, dict[str, Any]]],
) -> dict[str, Any]:
    """Authorize an authenticated UI selection for the exact Application revision."""
    baseline_report, baseline_handoffs = baseline
    candidate_report, candidate_handoffs = candidate
    if candidate_report["revision"] != revision:
        raise ValueError("Release selection revision differs from the Application pin.")
    if any(
        baseline_report[key]["gateway"] != candidate_report[key]["gateway"]
        for key in ("images", "releaseTags", "sourceRevisions")
    ):
        raise ValueError("The browser Argo proof requires the signed Gateway v0.1.0 release.")
    check_coexistence(baseline_handoffs, candidate_handoffs)
    return {**candidate_report, **candidate_handoffs}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--selection", type=Path, default=BASELINE)
    parser.add_argument(
        "--trusted-root", type=Path, default=FIXTURES / "sigstore-trusted-root.jsonl"
    )
    args = parser.parse_args()
    try:
        verified = {}
        baseline = verify_selection(BASELINE, args.trusted_root, verified)
        candidate = baseline
        if args.selection.resolve() != BASELINE:
            candidate = verify_selection(args.selection, args.trusted_root, verified)
        report = check_argo_selection(args.revision, baseline, candidate)
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired) as error:
        print(f"Browser Argo release rejected: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
