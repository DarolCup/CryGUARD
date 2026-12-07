from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cryguard_linux import niri


class NiriTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config.kdl"
        self.original = '// Existing setup\ninclude "user-rules.kdl"\n'
        self.config.write_text(self.original)
        patcher = patch.object(niri.os, "geteuid", return_value=1000)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_existing_config_is_preserved_and_setup_is_idempotent(self):
        with patch.object(niri.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            niri.configure(self.config)
            changed = self.config.read_text()
            niri.configure(self.config)
        self.assertTrue(changed.startswith(self.original))
        self.assertEqual(self.config.read_text(), changed)
        self.assertEqual(changed.count(niri.INCLUDE), 1)
        backups = list(self.root.glob("config.kdl.cryguard-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), self.original)
        self.assertEqual((self.root / "cryguard-window.kdl").read_text(), niri.RULE)

    def test_failed_validation_rolls_back_both_files(self):
        results = [subprocess.CompletedProcess([], 0), subprocess.CompletedProcess([], 1, stderr="invalid config")]
        with patch.object(niri.subprocess, "run", side_effect=results), self.assertRaises(RuntimeError):
            niri.configure(self.config)
        self.assertEqual(self.config.read_text(), self.original)
        self.assertFalse((self.root / "cryguard-window.kdl").exists())

    def test_user_owned_rule_is_not_overwritten(self):
        rule = self.root / "cryguard-window.kdl"
        rule.write_text("// My own rules\n")
        with patch.object(niri.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), self.assertRaises(ValueError):
            niri.configure(self.config)
        self.assertEqual(rule.read_text(), "// My own rules\n")
        self.assertEqual(self.config.read_text(), self.original)

    def test_config_symlink_is_preserved(self):
        target = self.root / "dotfiles.kdl"
        self.config.rename(target)
        self.config.symlink_to(target)
        with patch.object(niri.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            niri.configure(self.config)
        self.assertTrue(self.config.is_symlink())
        self.assertIn(niri.INCLUDE, target.read_text())

    @unittest.skipUnless(shutil.which("niri"), "niri is not installed")
    def test_rule_is_accepted_by_real_niri(self):
        self.config.write_text("// Minimal niri config\n")
        niri.configure(self.config)
        result = subprocess.run([shutil.which("niri"), "validate", "-c", str(self.config)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
