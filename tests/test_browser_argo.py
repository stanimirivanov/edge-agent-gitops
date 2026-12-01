import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.verify_browser_argo_release import check_argo_selection

PROFILE = Path("profiles/browser-argo")
FIXTURES = Path(__file__).parent / "fixtures"
BASELINE = FIXTURES / "browser-transition-v0.1.0.json"
BASELINE_REVISION = "7dd665d4a6c0ec8ae57e808ac8caaa916a2a38d0"


class ArgoBrowserTests(unittest.TestCase):
    def test_explicit_signed_selection_renders_the_pinned_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            rendered = Path(directory) / "rendered.yaml"
            releases = Path(directory) / "releases.json"
            result = subprocess.run(
                [
                    "bash",
                    "scripts/check_browser_argo.sh",
                    "--selection",
                    BASELINE,
                    "--trusted-root",
                    FIXTURES / "sigstore-trusted-root.jsonl",
                    PROFILE,
                    rendered,
                    releases,
                ],
                text=True,
                capture_output=True,
                timeout=45,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            verified = json.loads(releases.read_bytes())
            self.assertEqual(verified["revision"], BASELINE_REVISION)
            self.assertEqual(verified["releaseTags"], {"gateway": "v0.1.0", "ui": "v0.1.0"})
            self.assertEqual(
                hashlib.sha256(rendered.read_bytes()).hexdigest(),
                "d3922d4cf0ab759988e840d3a1c2a19789ee6665a4239c616876ffa9b964ce17",
            )
            for image in verified["images"].values():
                self.assertIn(image, rendered.read_text())

    def test_signed_selection_cannot_substitute_a_different_application_pin(self):
        self.assert_rejection(
            "application.json",
            lambda spec: spec["source"].update(
                targetRevision="467629e5cbcf3c825a4f036368cfa6bb6fc5caf2"
            ),
            "Release selection revision differs from the Application pin",
        )

    def test_candidate_cannot_claim_a_digest_without_matching_release_evidence(self):
        candidate = json.loads(BASELINE.read_bytes())
        candidate["ui"]["image"] = "ghcr.io/stanimirivanov/edge-agent-ui@sha256:" + "a" * 64
        with tempfile.TemporaryDirectory() as directory:
            selection = Path(directory) / "selection.json"
            selection.write_text(json.dumps(candidate))
            result = subprocess.run(
                [
                    "bash",
                    "scripts/check_browser_argo.sh",
                    "--selection",
                    selection,
                    "--trusted-root",
                    FIXTURES / "sigstore-trusted-root.jsonl",
                    PROFILE,
                ],
                text=True,
                capture_output=True,
                timeout=45,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("OCI manifest digest differs from the reviewed image digest", result.stderr)

    def assert_rejection(self, filename, mutate, reason):
        with tempfile.TemporaryDirectory() as directory:
            candidate = shutil.copytree(PROFILE, Path(directory) / "profile")
            path = candidate / filename
            document = json.loads(path.read_bytes())
            mutate(document["spec"])
            path.write_text(json.dumps(document))
            result = subprocess.run(
                ["bash", "scripts/check_browser_argo.sh", candidate],
                text=True,
                capture_output=True,
                timeout=45,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stdout + result.stderr)

    def test_application_refuses_moving_git_refs(self):
        self.assert_rejection(
            "application.json",
            lambda spec: spec["source"].update(targetRevision="main"),
            "Application must pin one reviewed Git revision",
        )

    def test_application_refuses_automated_sync(self):
        self.assert_rejection(
            "application.json",
            lambda spec: spec["syncPolicy"].update(automated={"prune": True}),
            "Application must use explicit sync without automated pruning",
        )

    def test_project_refuses_cluster_scoped_resources(self):
        self.assert_rejection(
            "project.json",
            lambda spec: spec["clusterResourceWhitelist"].append(
                {"group": "", "kind": "Namespace"}
            ),
            "AppProject must deny cluster-scoped resources",
        )

    def test_project_refuses_additional_namespaces(self):
        self.assert_rejection(
            "project.json",
            lambda spec: spec["destinations"].append(
                {"server": "https://kubernetes.default.svc", "namespace": "other"}
            ),
            "AppProject must allow exactly one repository and destination",
        )


class ArgoReleaseSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verified = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "scripts.verify_browser_argo_release",
                "--revision",
                BASELINE_REVISION,
            ],
            text=True,
            timeout=30,
        )

    def selections(self):
        current = json.loads(self.verified)
        handoffs = {name: current.pop(name) for name in ("gateway", "ui")}
        return (current, handoffs), (deepcopy(current), deepcopy(handoffs))

    def test_distinct_compatible_ui_selection_carries_forward_the_verified_images(self):
        baseline, candidate = self.selections()
        candidate_report, handoffs = candidate
        revision = "f" * 40
        candidate_report["revision"] = revision
        candidate_report["releaseTags"]["ui"] = "v0.1.1"
        digest = "sha256:" + "b" * 64
        handoffs["ui"]["image"]["digest"] = digest
        candidate_report["images"]["ui"] = "ghcr.io/stanimirivanov/edge-agent-ui@" + digest

        report = check_argo_selection(revision, baseline, candidate)
        self.assertEqual(report["images"]["ui"], candidate_report["images"]["ui"])
        self.assertEqual(report["images"]["gateway"], baseline[0]["images"]["gateway"])

        handoffs["ui"]["browserApiContracts"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Browser API pin differs"):
            check_argo_selection(revision, baseline, candidate)

    def test_argo_proof_refuses_a_different_gateway_release(self):
        baseline, candidate = self.selections()
        candidate[0]["releaseTags"]["gateway"] = "v0.1.1"
        with self.assertRaisesRegex(ValueError, "requires the signed Gateway v0.1.0"):
            check_argo_selection(BASELINE_REVISION, baseline, candidate)


class BrowserImageObservationTests(unittest.TestCase):
    def test_running_image_requires_both_selected_repository_and_digest(self):
        gateway = json.loads(BASELINE.read_bytes())["gateway"]["image"]
        ui = "ghcr.io/stanimirivanov/edge-agent-ui@sha256:" + "b" * 64
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "releases.json"
            report.write_text(json.dumps({"images": {"gateway": gateway, "ui": ui}}))
            for image, matches in (
                (ui, True),
                ("docker-pullable://" + ui, True),
                (ui.replace("stanimirivanov", "unexpected"), False),
                (ui.replace("b" * 64, "c" * 64), False),
            ):
                with self.subTest(image=image):
                    statuses = [
                        {"name": "gateway", "image": gateway, "imageID": gateway},
                        {"name": "ui", "image": ui, "imageID": image},
                    ]
                    pods = {"items": [{"status": {"containerStatuses": statuses}}]}
                    result = subprocess.run(
                        [
                            "jq",
                            "-e",
                            "--slurpfile",
                            "release",
                            report,
                            "-f",
                            "scripts/check_browser_images.jq",
                        ],
                        input=json.dumps(pods),
                        text=True,
                        capture_output=True,
                        check=False,
                        timeout=15,
                    )
                    if matches:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(json.loads(result.stdout), statuses)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("Running browser images differ", result.stderr)
                        self.assertEqual(result.stdout, "")
