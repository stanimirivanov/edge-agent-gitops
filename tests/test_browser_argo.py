import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PROFILE = Path("profiles/browser-argo")


class ArgoBrowserTests(unittest.TestCase):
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
