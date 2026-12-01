import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(os.environ.get("PROFILE_TOOLS", ".local/profile-tools"))
PROFILE = Path("profiles/browser-proof")


class BrowserProfileTests(unittest.TestCase):
    def assert_rejection(self, before: str, after: str, detail: str):
        rendered = subprocess.check_output(
            [TOOLS / "kubectl", "kustomize", PROFILE], text=True, timeout=30
        )
        self.assertIn(before, rendered)
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory) / "rendered.yaml"
            altered.write_text(rendered.replace(before, after))
            result = subprocess.run(
                ["bash", "scripts/check_browser_profile.sh", altered],
                text=True,
                capture_output=True,
                timeout=60,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(detail, result.stdout)

    def test_browser_listener_on_pod_address_is_rejected(self):
        self.assert_rejection(
            "127.0.0.1:8081",
            "0.0.0.0:8081",
            "Gateway browser listener must use literal pod loopback",
        )

    def test_ui_image_cannot_evade_digest_check_by_renaming_container(self):
        self.assert_rejection(
            "name: ui\n",
            "name: changed-ui\n",
            "Render the exact authenticated Gateway and UI image digests",
        )

    def test_service_cannot_target_gateway_process_port(self):
        self.assert_rejection(
            "targetPort: https",
            "targetPort: 8081",
            "Gateway Service must publish only the HTTPS proxy port",
        )
