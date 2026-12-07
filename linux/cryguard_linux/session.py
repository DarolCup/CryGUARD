"""Unprivileged tray preferences, independent of firewall configuration."""

import os
from pathlib import Path
import subprocess

TRAY_ID = "io.github.cryguard.Tray"


def start_polkit_fallback():
    # Polkit rejects duplicate agents for the same login session. If the desktop
    # already supplies one, this child exits without replacing it.
    agent = Path("/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1")
    if agent.is_file():
        return subprocess.Popen([str(agent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return None


def stop_polkit_fallback(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)


def disabled_marker():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "cryguard" / "tray-disabled"


def set_autostart(enabled):
    path = disabled_marker()
    if enabled:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def stop_tray_autostart():
    set_autostart(False)
    # Don't stop our own service synchronously (that would kill the caller).
    try:
        subprocess.run(["/usr/bin/systemctl", "--user", "disable", "cryguard-tray.service"],
                       capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass  # The XDG autostart marker still suppresses the next login.


def request_tray_quit():
    from gi.repository import Gio
    stop_tray_autostart()
    application = Gio.Application(application_id=TRAY_ID, flags=Gio.ApplicationFlags.IS_LAUNCHER)
    application.register(None)
    if application.get_is_remote():
        application.activate_action("quit", None)
