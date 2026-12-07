"""Root-only controller; persistence, atomic replacement and reconciliation."""

import concurrent.futures
import contextlib
import fcntl
import hashlib
import ipaddress
import json
import os
import subprocess
import tempfile
import time

from . import core


def atomic_json(path, value):
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".cryguard-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o644)
        os.replace(name, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def state():
    data = read_json(core.STATE_DIR / "state.json", {"enabled": False, "mode": "ai"})
    if type(data.get("enabled")) is not bool or data.get("mode") not in ("ai", "all"):
        raise ValueError("Повреждён state.json")
    return data


@contextlib.contextmanager
def locked():
    if os.geteuid() != 0:
        raise PermissionError("Нужны права root: используй sudo или окно CryGuard")
    core.RUN_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)
    with (core.RUN_DIR / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def reconcile(desired=None, force=False):
    """Caller holds the lock. Commit desired state only after nft succeeded."""
    wanted = desired if desired is not None else state()
    current = core.current_table()
    if wanted["enabled"]:
        config = core.load_config()
        cache = read_json(core.STATE_DIR / "addresses.json", [])
        script = core.render(config, wanted["mode"], cache, replace=current is not None)
        fingerprint = hashlib.sha256(core.render(config, wanted["mode"], cache).encode()).hexdigest()
        previous = read_json(core.RUN_DIR / "applied.json", {})
        if force or current is None or previous.get("fingerprint") != fingerprint or previous.get("rules") != current:
            core.nft(["-f", "-"], script=script)
            current = core.current_table()
            if current is None:
                raise RuntimeError("Таблица не найдена после применения")
            atomic_json(core.RUN_DIR / "applied.json", {"fingerprint": fingerprint, "rules": current})
    elif current is not None:
        core.nft(["delete", "table", "inet", core.TABLE])
    if desired is not None:
        atomic_json(core.STATE_DIR / "state.json", wanted)
    health = {**wanted, "checked_at": time.time(), "rules_present": wanted["enabled"], "error": None}
    atomic_json(core.RUN_DIR / "health.json", health)
    return health


def change(command, mode=None):
    if (command == "on" and state()["mode"] == "ai" or
            command == "mode" and mode == "ai" and state()["enabled"]):
        if not read_json(core.STATE_DIR / "addresses.json", []):
            refresh()
    with locked():
        wanted = state()
        if command in ("on", "off"):
            wanted["enabled"] = command == "on"
        elif command == "mode":
            core.validate_mode(mode, core.load_config())
            wanted["mode"] = mode
        return reconcile(wanted, force=True)


def query(domain):
    try:
        result = subprocess.run(["/usr/bin/getent", "ahosts", domain], text=True,
                                capture_output=True, timeout=5)
        found = set()
        for line in result.stdout.splitlines():
            address = ipaddress.ip_address(line.split()[0])
            # Keep fake-IP answers as well: they may be used by a TUN DNS engine.
            if not address.is_loopback and not address.is_multicast and not address.is_unspecified:
                found.add(str(address))
        return found
    except (subprocess.TimeoutExpired, ValueError):
        return set()


def refresh():
    # Resolve outside the mutation lock, so off never waits for DNS timeouts.
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        found = set().union(*pool.map(query, core.DOMAINS))
    if not found:
        raise RuntimeError("DNS не вернул адресов; прежний кэш и правила сохранены")
    with locked():
        old = read_json(core.STATE_DIR / "addresses.json", [])
        merged = sorted(set(old) | found)
        if len(merged) > 16384:
            raise RuntimeError("Кэш больше 16384 адресов; старые адреса автоматически не удаляются")
        atomic_json(core.STATE_DIR / "addresses.json", merged)
        reconcile()
    return len(merged)


def status():
    from . import services
    wanted = state()
    health = read_json(core.RUN_DIR / "health.json", {})
    recent = 0 <= time.time() - health.get("checked_at", 0) <= 15
    consistent = all(health.get(k) == wanted[k] for k in ("enabled", "mode"))
    verified = recent and consistent and not health.get("error")
    links = core.tunnel_links()
    config = core.load_config()
    up = [link["name"] for link in links if link["up"] and (link["kind"] == "tun" or config.wireguard)]
    return {**wanted, "recently_verified": bool(verified), "tunnels_up": up,
            "daemon_active": services.active(),
            "vpn_connectivity_verified": False, "error": health.get("error"),
            "cached_addresses": len(read_json(core.STATE_DIR / "addresses.json", []))}


def watch():
    while True:
        try:
            with locked():
                reconcile()
        except Exception as exc:
            atomic_json(core.RUN_DIR / "health.json", {"checked_at": time.time(), "error": str(exc)})
            print(f"CryGuard: {exc}", flush=True)
        time.sleep(5)
