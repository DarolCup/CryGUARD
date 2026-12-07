"""Read-only checks for an installed Arch-based desktop."""

import os
import platform
from pathlib import Path
import subprocess
import sys

from . import control, core, services


def diagnose():
    checks = []

    def add(name, ok, detail, required=True):
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "required": required})

    release = platform.freedesktop_os_release()
    arch = release.get("ID") == "arch" or "arch" in release.get("ID_LIKE", "").split()
    add("Дистрибутив", arch, release.get("PRETTY_NAME", "unknown"))
    for binary in ("nft", "ip", "systemctl", "getent", "pkexec"):
        path = core.system_binary(binary)
        add(binary, os.access(path, os.X_OK), path)
    add("TUN", Path("/dev/net/tun").exists(), "/dev/net/tun")
    for name, code in (
        ("Окно GTK4", "import gi; gi.require_version('Gtk','4.0'); from gi.repository import Gtk"),
        ("Трей AppIndicator", "import gi; gi.require_version('Gtk','3.0'); gi.require_version('AppIndicator3','0.1'); from gi.repository import AppIndicator3, Gtk"),
    ):
        result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=10)
        add(name, result.returncode == 0, result.stderr.strip() or "библиотеки доступны")
    try:
        config = core.load_config()
        saved = control.state()
        core.render(config, saved["mode"])
        add("Конфигурация", True, str(core.CONFIG))
    except (OSError, ValueError) as exc:
        add("Конфигурация", False, str(exc))
    for unit in (*services.UNITS, "cryguard-refresh.service"):
        path = Path("/usr/lib/systemd/system") / unit
        add(unit, path.is_file(), str(path))
    try:
        data = control.status()
        add("Daemon", data["daemon_active"], "работает" if data["daemon_active"] else "остановлен (sudo cryguard start)", data["enabled"])
        add("Проверка правил", data["recently_verified"], "снимок не старше 15 секунд" if data["recently_verified"] else "нет свежего подтверждения", data["enabled"])
        add("Поднятые TUN", bool(data["tunnels_up"]), ", ".join(data["tunnels_up"]) or "нет; открой Happ и включи TUN", False)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        add("Состояние", False, str(exc))
    try:
        result = subprocess.run([core.system_binary("gdbus"), "call", "--session",
                                 "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
                                 "--method", "org.freedesktop.DBus.NameHasOwner", "org.kde.StatusNotifierWatcher"],
                                capture_output=True, text=True, timeout=5)
        host = result.returncode == 0 and "true" in result.stdout
        add("Панель с системным треем", host, "StatusNotifierWatcher найден" if host else "добавь tray в Waybar / включи системный трей панели", False)
    except (OSError, subprocess.SubprocessError) as exc:
        add("Панель с системным треем", False, str(exc), False)
    return checks
