import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.verify_browser_transition import check_coexistence

FIXTURES = Path(__file__).parent / "fixtures"
BASELINE = FIXTURES / "browser-transition-v0.1.0.json"
BASELINE_REVISION = "7dd665d4a6c0ec8ae57e808ac8caaa916a2a38d0"
BASELINE_STATE = {
    "profile": "browser-argo",
    "revision": BASELINE_REVISION,
    "profileTree": "29559635b4b3d8a710d4b0989d087738d66f55d3",
    "database": "absent",
}


def run_gate(operation="promote", *, current=BASELINE, target=BASELINE, extra=()):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.verify_browser_transition",
            operation,
            "--current",
            str(current),
            "--target",
            str(target),
            "--trusted-root",
            str(FIXTURES / "sigstore-trusted-root.jsonl"),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


class BrowserTransitionTests(unittest.TestCase):
    def test_signed_baseline_passes_offline_as_an_unchanged_selection(self):
        result = run_gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["operation"], "promote")
        self.assertEqual(report["profile"], "browser-argo")
        self.assertEqual(report["target"]["revision"], BASELINE_REVISION)
        self.assertEqual(len(report["compatiblePairs"]), 1)
        self.assertEqual(
            set(report["compatiblePairs"][0]["browserApiContracts"]),
            {"edgeagent.gateway.browser.research-outcome", "edgeagent.gateway.browser.session"},
        )

    def write_record(self, record):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "input.json"
        path.write_text(json.dumps(record))
        return path

    def assert_rejected(self, result, detail):
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn(detail, result.stderr)

    def test_rollback_requires_a_current_database_free_observation(self):
        state = self.write_record(BASELINE_STATE)
        result = run_gate("rollback", extra=("--current-state", str(state)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["currentState"], BASELINE_STATE)

        self.assert_rejected(run_gate("rollback"), "Rollback requires a current-state record")

    def test_rollback_rejects_stale_or_stateful_observations(self):
        for update, error in (
            ({"revision": "a" * 40}, "does not match the running desired state"),
            ({"profileTree": "b" * 40}, "does not match the running desired state"),
            ({"database": "present"}, "Stateful rollback requires source-owned"),
            ({"database": "unknown"}, "Stateful rollback requires source-owned"),
        ):
            with self.subTest(update=update):
                state = self.write_record(BASELINE_STATE | update)
                self.assert_rejected(
                    run_gate("rollback", extra=("--current-state", str(state))), error
                )

    def test_rollback_rejects_same_images_at_unqualified_revision(self):
        candidate = json.loads(BASELINE.read_bytes())
        candidate["revision"] = "467629e5cbcf3c825a4f036368cfa6bb6fc5caf2"
        self.assert_rejected(
            run_gate(
                "rollback",
                target=self.write_record(candidate),
                extra=("--current-state", str(self.write_record(BASELINE_STATE))),
            ),
            "Rollback target does not match the retained browser Argo qualification",
        )

    def test_signed_images_do_not_qualify_a_revision_without_the_profile(self):
        candidate = json.loads(BASELINE.read_bytes())
        candidate["revision"] = "22790c736d5388318ec5c8820dfbebb902324718"
        self.assert_rejected(
            run_gate(target=self.write_record(candidate)),
            "Browser Argo fixture permits only Gateway and UI image digest changes",
        )

    def test_promotion_rejects_candidate_with_mismatched_release_evidence(self):
        candidate = json.loads(BASELINE.read_bytes())
        candidate["gateway"]["image"] = (
            "ghcr.io/stanimirivanov/edge-agent-gateway@sha256:" + "a" * 64
        )
        self.assert_rejected(
            run_gate(target=self.write_record(candidate)),
            "OCI manifest digest differs from the reviewed image digest",
        )


class BrowserCoexistenceTests(unittest.TestCase):
    def pair(self, backend_byte, ui_byte, *, changed_pins=False):
        ui = json.loads((FIXTURES / "ui-v0.1.0/deployment-handoff.json").read_bytes())
        if changed_pins:
            ui["browserApiContracts"][0]["sha256"] = "c" * 64
        ui["image"]["digest"] = f"sha256:{ui_byte * 64}"
        gateway = {
            "image": {"digest": f"sha256:{backend_byte * 64}"},
            "runtime": json.loads(Path("policy/gateway-browser-runtime-v1.json").read_bytes()),
            "browserApiContracts": ui["browserApiContracts"],
        }
        return {"gateway": gateway, "ui": ui}

    def test_checks_every_combination_when_both_release_digests_change(self):
        current = self.pair("1", "2")
        target = self.pair("3", "4")
        pairs = check_coexistence(current, target)
        old_gateway, old_ui = (current[name]["image"]["digest"] for name in ("gateway", "ui"))
        new_gateway, new_ui = (target[name]["image"]["digest"] for name in ("gateway", "ui"))
        self.assertEqual(
            [(pair["gateway"], pair["ui"]) for pair in pairs],
            [
                (old_gateway, old_ui),
                (old_gateway, new_ui),
                (new_gateway, old_ui),
                (new_gateway, new_ui),
            ],
        )

    def test_matching_final_pair_does_not_make_cached_ui_compatible(self):
        current = self.pair("1", "2")
        target = self.pair("3", "4", changed_pins=True)
        with self.assertRaisesRegex(ValueError, "Browser API pin differs"):
            check_coexistence(current, target)

    def test_conflicting_pins_cannot_be_hidden_by_reusing_the_same_digest(self):
        current = self.pair("1", "2")
        target = self.pair("1", "2", changed_pins=True)
        with self.assertRaisesRegex(ValueError, "Conflicting handoff contracts for the same image"):
            check_coexistence(current, target)

    def test_ui_runtime_must_fit_the_qualified_profile(self):
        current = self.pair("1", "2")
        target = self.pair("1", "4")
        target["ui"]["runtime"]["httpPort"] = 9090
        with self.assertRaisesRegex(
            ValueError, "UI runtime differs from the qualified browser fixture"
        ):
            check_coexistence(current, target)
