"""Run ONLY in a new network namespace; never change the host firewall.

make integration (unprivileged user namespaces), or:
sudo unshare --net python3 tests/integration_netns.py
"""

import fcntl
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cryguard_linux import core, control


def ip(*args):
    subprocess.run(["ip", *args], check=True, capture_output=True)


def dropped():
    data = json.loads(core.nft(["-j", "list", "table", "inet", core.TABLE]))
    count = 0
    for item in data["nftables"]:
        expressions = item.get("rule", {}).get("expr", [])
        if any("drop" in e for e in expressions):
            count += sum(e["counter"]["packets"] for e in expressions if "counter" in e)
    return count


def udp(address, port=443):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        try:
            sock.sendto(b"cryguard-integration", (address, port))
        except PermissionError:
            pass  # A local postrouting drop may return EPERM; counters are checked below.


class NetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A fresh namespace contains only loopback. Bail out otherwise.
        links = json.loads(subprocess.check_output(["ip", "-j", "link", "show"], text=True))
        if {link["ifname"] for link in links} != {"lo"}:
            raise RuntimeError("Refusing tests outside a fresh network namespace")
        ip("link", "set", "lo", "up")
        ip("link", "add", "uplink", "type", "dummy")
        ip("link", "set", "uplink", "up")
        ip("addr", "add", "192.0.2.2/24", "dev", "uplink")
        ip("addr", "add", "2001:db8::2/64", "dev", "uplink", "nodad")
        ip("route", "add", "default", "dev", "uplink")
        ip("-6", "route", "add", "default", "dev", "uplink")
        core.nft(["-f", "-"], script='table inet unrelated {\n chain output {\n type filter hook output priority 0; policy accept;\n ct state established,related accept\n }\n}\n')

    def tearDown(self):
        if core.current_table() is not None:
            core.nft(["delete", "table", "inet", core.TABLE])
        core.nft(["list", "table", "inet", "unrelated"])

    def install(self, mode="ai", config=None, addresses=()):
        config = config or core.Config(endpoints=(core.Endpoint("198.51.100.10", 443, "udp"),))
        text = core.render(config, mode, addresses, replace=core.current_table() is not None)
        core.nft(["-c", "-f", "-"], script=text)
        core.nft(["-f", "-"], script=text)

    def test_ai_ipv4_ipv6_and_unrelated_traffic(self):
        self.install(addresses=["198.51.100.25", "2001:db8:1::25"])
        before = dropped()
        udp("198.51.100.25")
        udp("2001:db8:1::25")
        self.assertEqual(dropped(), before + 2)
        udp("198.51.100.50")
        self.assertEqual(dropped(), before + 2)

    def test_existing_flow_cannot_bypass(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("160.79.104.5", 443))
            sock.send(b"before")
            self.install()
            before = dropped()
            try:
                sock.send(b"after")
            except PermissionError:
                pass
            self.assertEqual(dropped(), before + 1)

    def test_all_endpoint_is_exact_and_dns_is_blocked(self):
        self.install("all")
        before = dropped()
        udp("198.51.100.10", 443)
        self.assertEqual(dropped(), before)
        udp("198.51.100.10", 444)
        udp("198.51.100.11", 443)
        udp("1.1.1.1", 53)
        udp("2001:4860:4860::8888", 53)
        self.assertEqual(dropped(), before + 4)

    def test_uid_protection_blocks_unlisted_addresses(self):
        self.install(config=core.Config(protected_uids=(os.getuid(),)))
        before = dropped()
        udp("198.51.100.55")
        self.assertEqual(dropped(), before + 1)

    def test_all_ipv6_transport_exception(self):
        self.install("all", config=core.Config(endpoints=(core.Endpoint("2001:db8:1::10", 443, "udp"),)))
        before = dropped()
        udp("2001:db8:1::10")
        self.assertEqual(dropped(), before)
        udp("2001:db8:1::10", 444)
        self.assertEqual(dropped(), before + 1)

    def test_any_tun_name_and_immediate_fallback_block(self):
        self.install("all")
        fd = os.open("/dev/net/tun", os.O_RDWR | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, 0x400454CA, struct.pack("16sH", b"anything42", 0x1001))
            ip("link", "set", "anything42", "up")
            ip("addr", "add", "10.250.0.1/24", "dev", "anything42")
            ip("route", "add", "203.0.113.25/32", "dev", "anything42")
            before = dropped()
            udp("203.0.113.25")
            self.assertEqual(dropped(), before)
            payload = b""
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline and b"cryguard-integration" not in payload:
                if select.select([fd], [], [], 0.1)[0]:
                    payload = os.read(fd, 4096)
            self.assertIn(b"cryguard-integration", payload)
        finally:
            os.close(fd)  # Interface/route disappear, no userspace polling involved.
        udp("203.0.113.25")
        self.assertEqual(dropped(), before + 1)

    def test_tap_is_not_trusted(self):
        self.install("all")
        fd = os.open("/dev/net/tun", os.O_RDWR | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, 0x400454CA, struct.pack("16sH", b"tap-test", 0x1002))
            ip("link", "set", "tap-test", "up")
            ip("addr", "add", "10.251.0.1/24", "dev", "tap-test")
            before = dropped()
            udp("10.251.0.2")
            # Bringing TAP up can also generate blocked IPv6 MLD reports.
            self.assertGreaterEqual(dropped(), before + 1)
        finally:
            os.close(fd)

    def test_failed_atomic_batch_keeps_old_rules(self):
        self.install()
        old = core.current_table()
        with self.assertRaises(RuntimeError):
            core.nft(["-f", "-"], script="delete table inet cryguard\nthis is invalid\n")
        self.assertEqual(core.current_table(), old)

    def test_controller_restores_deleted_table_and_off_removes_only_own_table(self):
        with tempfile.TemporaryDirectory() as directory:
            old_state, old_run, old_config = core.STATE_DIR, core.RUN_DIR, core.CONFIG
            try:
                core.STATE_DIR = Path(directory) / "state"
                core.RUN_DIR = Path(directory) / "run"
                core.CONFIG = Path(directory) / "config.toml"
                core.CONFIG.write_text("wireguard = true\n")
                control.atomic_json(core.STATE_DIR / "addresses.json", ["198.51.100.25"])
                control.change("on")
                udp("198.51.100.25")
                before = dropped()
                with control.locked():
                    control.reconcile()
                self.assertEqual(dropped(), before, "Unchanged rules were unnecessarily replaced")
                core.nft(["delete", "table", "inet", core.TABLE])
                with control.locked():
                    control.reconcile()
                self.assertIsNotNone(core.current_table())
                control.change("off")
                self.assertIsNone(core.current_table())
            finally:
                core.STATE_DIR, core.RUN_DIR, core.CONFIG = old_state, old_run, old_config

    def test_daemon_restart_repairs_rules_and_crash_keeps_them(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "config.toml").write_text("wireguard = true\n")
            (directory / "state").mkdir()
            (directory / "state/state.json").write_text('{"enabled":true,"mode":"ai"}')
            (directory / "state/addresses.json").write_text('["198.51.100.25"]')
            code = (
                f"import sys; sys.path.insert(0,{str(Path(core.__file__).resolve().parents[1])!r}); "
                "from pathlib import Path; from cryguard_linux import core,control; "
                f"base=Path({str(directory)!r}); core.CONFIG=base/'config.toml'; "
                "core.STATE_DIR=base/'state'; core.RUN_DIR=base/'run'; control.watch()"
            )

            def wait_for(predicate):
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if predicate():
                        return
                    time.sleep(0.05)
                self.fail("Daemon did not reconcile within 8 seconds")

            daemon = subprocess.Popen([sys.executable, "-c", code])
            try:
                wait_for(lambda: core.current_table() is not None)
                core.nft(["delete", "table", "inet", core.TABLE])
                wait_for(lambda: core.current_table() is not None)
                daemon.kill()
                daemon.wait(timeout=3)
                self.assertIsNotNone(core.current_table())
                before = dropped()
                udp("198.51.100.25")
                self.assertEqual(dropped(), before + 1)
                # Restart loads persistent state and checks the existing rules.
                health = directory / "run/health.json"
                health.unlink(missing_ok=True)
                daemon = subprocess.Popen([sys.executable, "-c", code])
                wait_for(health.exists)
                self.assertTrue(json.loads(health.read_text())["enabled"])
                # Off remains off across another daemon restart.
                daemon.terminate()
                daemon.wait(timeout=3)
                (directory / "state/state.json").write_text('{"enabled":false,"mode":"ai"}')
                daemon = subprocess.Popen([sys.executable, "-c", code])
                wait_for(lambda: core.current_table() is None)
            finally:
                if daemon.poll() is None:
                    daemon.terminate()
                    daemon.wait(timeout=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
