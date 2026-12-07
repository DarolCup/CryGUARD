import subprocess
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from cryguard_linux import services, session
from cryguard_linux.tray import presentation


class ServiceTests(unittest.TestCase):
    def test_start_enables_daemon_before_protection(self):
        calls = []
        with patch.object(services.control, "locked", return_value=nullcontext()), \
             patch.object(services.core, "load_config"), \
             patch.object(services.core, "validate_mode"), \
             patch.object(services.control, "state", return_value={"mode": "ai"}), \
             patch.object(services, "systemctl", side_effect=lambda *args: calls.append(args)), \
             patch.object(services.control, "change", side_effect=lambda *args: calls.append(args)):
            services.start()
        self.assertEqual(calls, [("enable", "--now", *services.UNITS), ("on",)])

    def test_stop_persists_off_before_stopping_refresh_and_monitor(self):
        calls = []
        with patch.object(services.control, "change", side_effect=lambda *args: calls.append(args)), \
             patch.object(services, "systemctl", side_effect=lambda *args: calls.append(args)):
            services.stop()
        self.assertEqual(calls[0], ("off",))
        self.assertIn("--now", calls[1])
        self.assertEqual(calls[2], ("stop", "cryguard-refresh.service"))

    def test_stop_failure_keeps_monitor_running(self):
        with patch.object(services.control, "change", side_effect=RuntimeError("nft failed")), \
             patch.object(services, "systemctl") as systemctl:
            with self.assertRaises(RuntimeError):
                services.stop()
        systemctl.assert_not_called()

    def test_systemd_failure_is_reported(self):
        with patch.object(services.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "access denied")):
            with self.assertRaisesRegex(RuntimeError, "access denied"):
                services.systemctl("enable", "--now", *services.UNITS)

    def test_full_stop_preference_survives_login_until_manual_tray_launch(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(session.os.environ, {"XDG_CONFIG_HOME": directory}):
            session.set_autostart(False)
            self.assertTrue(session.disabled_marker().exists())
            session.set_autostart(True)
            self.assertFalse(session.disabled_marker().exists())

    def test_stopped_daemon_with_enabled_state_is_never_green(self):
        icon, _ = presentation({"enabled": True, "daemon_active": False, "recently_verified": True,
                                "tunnels_up": ["happ-xray"], "mode": "ai"})
        self.assertEqual(icon, "cryguard-unknown")


if __name__ == "__main__":
    unittest.main()
