import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.verify_gateway_release import check_browser_compatibility

FIXTURES = Path(__file__).parent / "fixtures"
GATEWAY = FIXTURES / "gateway-v0.1.0"
UI = FIXTURES / "ui-v0.1.0"
TRUST = FIXTURES / "sigstore-trusted-root.jsonl"
GATEWAY_DIGEST = "9fe46d66460cfd655b386cb4f17b7ee6ee99728821e5aeef98ff07b2a029d130"
UI_DIGEST = "bca80a686ad516a06707f3a4b28b04143b1360dbe7da2e2c0ac43b13f7aaab23"


def run_gate(
    evidence: Path = GATEWAY,
    *,
    digest: str = GATEWAY_DIGEST,
    ui_evidence: Path = UI,
):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.verify_gateway_release",
            "--evidence-dir",
            str(evidence),
            "--trusted-root",
            str(TRUST),
            "--image",
            f"ghcr.io/stanimirivanov/edge-agent-gateway@sha256:{digest}",
            "--tag",
            "v0.1.0",
            "--source-revision",
            "1535181fe8f7698c41bf88688a2d056f0fb5b17e",
            "--ui-evidence-dir",
            str(ui_evidence),
            "--ui-image",
            f"ghcr.io/stanimirivanov/edge-agent-ui@sha256:{UI_DIGEST}",
            "--ui-tag",
            "v0.1.0",
            "--ui-source-revision",
            "395a07ef8d97fb4aa2f3950e1d2450544b42f2d3",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


class GatewayReleaseTests(unittest.TestCase):
    def test_published_gateway_and_ui_v010_are_accepted_offline(self):
        result = run_gate()
        self.assertEqual(result.returncode, 0, result.stderr)
        accepted = json.loads(result.stdout)
        self.assertEqual(accepted["gateway"]["image"]["digest"], f"sha256:{GATEWAY_DIGEST}")
        self.assertEqual(accepted["ui"]["image"]["digest"], f"sha256:{UI_DIGEST}")
        runtime = accepted["gateway"]["runtime"]
        self.assertEqual(runtime["command"], ["/edgeagent-service", "serve-browser"])
        self.assertEqual(runtime["listener"]["bind"], "loopback")
        self.assertTrue(runtime["proxy"]["sameOrigin"])
        self.assertEqual(
            {pin["contract"]: pin["sha256"] for pin in accepted["gateway"]["browserApiContracts"]},
            {
                "edgeagent.gateway.browser.research-outcome": "834a3eb812d0f631b9a8503a27d34f7268d06e83fd2f6b070adcbd1f61c514f0",
                "edgeagent.gateway.browser.session": "bc6ffe4232dbfeda02151dafd5e07aa58cd6313d92142c94a07b1d901bfb2458",
            },
        )

    def copy_evidence(self, fixture: Path) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return shutil.copytree(fixture, Path(temporary.name) / "evidence")

    def assert_rejected(self, result, detail: str):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(detail, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_selected_digest_must_match_raw_manifest(self):
        self.assert_rejected(
            run_gate(digest="a" * 64), "OCI manifest digest differs from the reviewed image digest."
        )

    def test_tampered_gateway_runtime_in_signed_handoff_is_rejected(self):
        evidence = self.copy_evidence(GATEWAY)
        bundle_path = evidence / "deployment-handoff.sigstore.json"
        bundle = json.loads(bundle_path.read_bytes())
        statement = json.loads(base64.b64decode(bundle["dsseEnvelope"]["payload"]))
        statement["predicate"]["runtime"]["listener"]["bind"] = "all"
        bundle["dsseEnvelope"]["payload"] = base64.b64encode(
            json.dumps(statement).encode()
        ).decode()
        bundle_path.write_text(json.dumps(bundle))
        self.assert_rejected(run_gate(evidence), "deployment-handoff signature verification failed")

    def test_ui_pin_comparison_requires_authenticated_ui_handoff(self):
        evidence = self.copy_evidence(UI)
        handoff_path = evidence / "deployment-handoff.json"
        handoff = json.loads(handoff_path.read_bytes())
        handoff["browserApiContracts"][0]["sha256"] = "a" * 64
        handoff_path.write_text(json.dumps(handoff))
        self.assert_rejected(
            run_gate(ui_evidence=evidence),
            "Deployment handoff differs from its verified attestation.",
        )

    def test_gateway_image_signature_cannot_be_substituted(self):
        evidence = self.copy_evidence(GATEWAY)
        shutil.copyfile(UI / "image.sigstore.json", evidence / "image.sigstore.json")
        self.assert_rejected(run_gate(evidence), "image signature verification failed")


class BrowserCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = run_gate()
        result.check_returncode()
        cls.verified_pair = result.stdout

    def handoffs(self):
        pair = json.loads(self.verified_pair)
        return pair["gateway"], pair["ui"]

    def test_authenticated_runtime_must_match_reviewed_policy(self):
        gateway, ui = self.handoffs()
        gateway["runtime"]["readOnlyRootFilesystem"] = False
        with self.assertRaisesRegex(ValueError, "Gateway runtime differs from the reviewed"):
            check_browser_compatibility(gateway, ui)

    def test_proxy_path_must_be_inside_ui_gateway_route(self):
        gateway, ui = self.handoffs()
        ui["runtime"]["gatewayPathPrefix"] = "/browser/v10/"
        with self.assertRaisesRegex(ValueError, "UI Gateway path"):
            check_browser_compatibility(gateway, ui)

    def test_each_schema_digest_and_version_must_match(self):
        for index in range(2):
            for field, value in [("sha256", "a" * 64), ("version", "2.0.0")]:
                with self.subTest(index=index, field=field):
                    gateway, ui = self.handoffs()
                    pin = ui["browserApiContracts"][index]
                    pin[field] = value
                    with self.assertRaisesRegex(
                        ValueError, f"Browser API pin differs.*{pin['contract']}"
                    ):
                        check_browser_compatibility(gateway, ui)

    def test_both_pins_must_be_present(self):
        gateway, ui = self.handoffs()
        gateway["browserApiContracts"].pop()
        with self.assertRaisesRegex(ValueError, "Expected both Browser API schema pins"):
            check_browser_compatibility(gateway, ui)
