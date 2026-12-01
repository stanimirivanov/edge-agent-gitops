import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.export_browser_fixture import pack_market_root


class BrowserFixtureTests(unittest.TestCase):
    def test_owner_snapshot_carries_evidence_without_the_private_launcher_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "owner"
            root.mkdir()
            (root / "browser-image-profile.json").write_text("private launcher input")
            (root / "evidence").mkdir()
            (root / "evidence" / "snapshot").write_bytes(b"synthetic evidence")
            archive = Path(directory) / "owner.tgz"
            pack_market_root(root, archive)
            with tarfile.open(archive) as snapshot:
                self.assertEqual(snapshot.getnames(), ["evidence", "evidence/snapshot"])

    def test_owner_snapshot_refuses_symbolic_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "outside").symlink_to("/var/run/docker.sock")
            with self.assertRaisesRegex(ValueError, "regular files"):
                pack_market_root(root, root / "owner.tgz")
