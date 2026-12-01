import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.verify_ui_release import accept_release

FIXTURE = Path(__file__).parent / "fixtures" / "ui-v0.1.0"
TRUST = FIXTURE.parent / "sigstore-trusted-root.jsonl"
IMAGE = "ghcr.io/stanimirivanov/edge-agent-ui"
DIGEST = "bca80a686ad516a06707f3a4b28b04143b1360dbe7da2e2c0ac43b13f7aaab23"
REVISION = "395a07ef8d97fb4aa2f3950e1d2450544b42f2d3"


def run_gate(evidence: Path = FIXTURE, image: str = f"{IMAGE}@sha256:{DIGEST}"):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.verify_ui_release",
            "--evidence-dir",
            str(evidence),
            "--trusted-root",
            str(TRUST),
            "--image",
            image,
            "--tag",
            "v0.1.0",
            "--source-revision",
            REVISION,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


class UIReleaseTests(unittest.TestCase):
    def test_published_v010_is_accepted_offline(self):
        result = run_gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        accepted = json.loads(result.stdout)
        self.assertEqual(accepted["image"]["digest"], f"sha256:{DIGEST}")
        self.assertEqual(
            {pin["contract"]: pin["sha256"] for pin in accepted["browserApiContracts"]},
            {
                "edgeagent.gateway.browser.research-outcome": "834a3eb812d0f631b9a8503a27d34f7268d06e83fd2f6b070adcbd1f61c514f0",
                "edgeagent.gateway.browser.session": "bc6ffe4232dbfeda02151dafd5e07aa58cd6313d92142c94a07b1d901bfb2458",
            },
        )

    def write_handoff(self, mutate):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        evidence = Path(temporary.name) / "evidence"
        shutil.copytree(FIXTURE, evidence)
        path = evidence / "deployment-handoff.json"
        handoff = json.loads(path.read_text())
        mutate(handoff)
        path.write_text(json.dumps(handoff))
        return evidence

    def assert_rejected(self, result, detail):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(detail, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_tampered_handoff_does_not_match_the_signed_predicate(self):
        def change_health_path(handoff):
            handoff["runtime"]["healthPath"] = "/changed"

        result = run_gate(self.write_handoff(change_health_path))
        self.assert_rejected(result, "Deployment handoff differs from its verified attestation.")

    def test_reviewed_digest_must_match_the_manifest_bytes(self):
        result = run_gate(image=f"{IMAGE}@sha256:{'a' * 64}")
        self.assert_rejected(result, "OCI manifest digest differs from the reviewed image digest.")

    def test_both_browser_schema_pins_are_required(self):
        def remove_session_pin(handoff):
            handoff["browserApiContracts"].pop()

        result = run_gate(self.write_handoff(remove_session_pin))
        self.assert_rejected(result, "Expected both Browser API schema pins.")

    def test_valid_signature_is_rejected_by_a_different_workflow_policy(self):
        with self.assertRaisesRegex(ValueError, "image signature verification failed"):
            accept_release(
                FIXTURE,
                TRUST,
                f"{IMAGE}@sha256:{DIGEST}",
                "v0.1.0",
                REVISION,
                workflow="stanimirivanov/edge-agent-ui/.github/workflows/quality.yml",
            )
