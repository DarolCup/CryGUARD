import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryguard_linux import control, core
from cryguard_linux.cli import waybar


class ConfigTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text(text)
            return core.load_config(path)

    def test_injection_and_invalid_values_rejected(self):
        for text in (
            'extra_networks = ["1.2.3.4; flush ruleset"]',
            'protected_uids = ["0 accept"]', 'protected_uids = [true]',
            'wireguard = "false"', 'tunnel = "wlan0"',
            '[[endpoints]]\naddress="server.example"\nport=443\nprotocol="tcp"',
            '[[endpoints]]\naddress="1.2.3.4"\nport=0\nprotocol="tcp"',
            '[[endpoints]]\naddress="1.2.3.4"\nport=443\nprotocol="tcp; accept"',
        ):
            with self.subTest(text=text), self.assertRaises((ValueError, TypeError)):
                self.load(text)

    def test_all_requires_explicit_transport(self):
        with self.assertRaises(ValueError):
            core.render(core.Config(), "all")
        conf = self.load('[[endpoints]]\naddress="2001:db8::1"\nport=443\nprotocol="udp"')
        self.assertIn("ip6 daddr 2001:db8::1 udp dport 443 accept", core.render(conf, "all"))

    def test_rules_cover_final_egress_and_both_families(self):
        text = core.render(core.Config(), addresses=["1.2.3.4", "2001:db8::1"], replace=True)
        self.assertIn("hook postrouting", text)
        self.assertIn('meta oifkind "tun" meta oiftype 65534 accept', text)
        self.assertIn("ip daddr @ai4 counter drop", text)
        self.assertIn("ip6 daddr @ai6 counter drop", text)
        self.assertNotIn("ct state", text)
        self.assertNotIn("flush ruleset", text)
        self.assertTrue(text.startswith("delete table inet cryguard\n"))

    def test_overlapping_addresses_collapse(self):
        text = core.render(core.Config(), addresses=["160.79.104.1", "160.79.104.1"])
        self.assertNotIn("160.79.104.1/32", text)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name, value in (("STATE_DIR", root / "state"), ("RUN_DIR", root / "run")):
            patcher = patch.object(core, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        config = patch.object(core, "load_config", return_value=core.Config())
        config.start()
        self.addCleanup(config.stop)

    def test_failed_apply_does_not_commit_enabled_state(self):
        with patch.object(core, "current_table", return_value=None), \
             patch.object(core, "nft", side_effect=RuntimeError("rejected")):
            with self.assertRaises(RuntimeError):
                control.reconcile({"enabled": True, "mode": "ai"})
        self.assertFalse(control.state()["enabled"])

    def test_successful_apply_persists_and_reconciles_tampering(self):
        wanted = {"enabled": True, "mode": "ai"}
        with patch.object(core, "current_table", side_effect=[None, "expected"]), \
             patch.object(core, "nft") as nft:
            control.reconcile(wanted)
            self.assertEqual(nft.call_count, 1)
        with patch.object(core, "current_table", return_value="expected"), \
             patch.object(core, "nft") as nft:
            control.reconcile()
            nft.assert_not_called()
        with patch.object(core, "current_table", side_effect=["tampered", "expected"]), \
             patch.object(core, "nft") as nft:
            control.reconcile()
            self.assertEqual(nft.call_count, 1)

    def test_failed_off_retains_enabled_state(self):
        control.atomic_json(core.STATE_DIR / "state.json", {"enabled": True, "mode": "ai"})
        with patch.object(core, "current_table", return_value="rules"), \
             patch.object(core, "nft", side_effect=RuntimeError("error")):
            with self.assertRaises(RuntimeError):
                control.reconcile({"enabled": False, "mode": "ai"})
        self.assertTrue(control.state()["enabled"])

    def test_dns_failure_keeps_cache(self):
        control.atomic_json(core.STATE_DIR / "addresses.json", ["1.2.3.4"])
        with patch.object(control, "query", return_value=set()), self.assertRaises(RuntimeError):
            control.refresh()
        self.assertEqual(control.read_json(core.STATE_DIR / "addresses.json", []), ["1.2.3.4"])

    def test_stale_health_never_claims_verified(self):
        control.atomic_json(core.RUN_DIR / "health.json", {"checked_at": 0, "enabled": False, "mode": "ai"})
        with patch.object(core, "tunnel_links", return_value=[]):
            data = control.status()
        self.assertFalse(data["recently_verified"])
        self.assertEqual(waybar(data)["class"], "unknown")

    def test_tun_is_not_vpn_connectivity_claim(self):
        control.atomic_json(core.STATE_DIR / "state.json", {"enabled": True, "mode": "ai"})
        control.atomic_json(core.RUN_DIR / "health.json", {
            "checked_at": control.time.time(), "enabled": True, "mode": "ai", "error": None,
        })
        with patch.object(core, "tunnel_links", return_value=[{"name": "happ-xray", "kind": "tun", "up": True}]):
            data = control.status()
        self.assertTrue(data["recently_verified"])
        self.assertFalse(data["vpn_connectivity_verified"])
        self.assertEqual(waybar(data)["class"], "tunnel")


if __name__ == "__main__":
    unittest.main()
