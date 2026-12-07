"""Explicit system service lifecycle, separate from firewall enable/disable."""

import subprocess

from . import control, core

SYSTEMCTL = core.system_binary("systemctl")
UNITS = ("cryguard.service", "cryguard-watch.service", "cryguard-refresh.timer")


def systemctl(*args):
    result = subprocess.run([SYSTEMCTL, *args], capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "systemd не выполнил команду")


def active():
    try:
        result = subprocess.run([SYSTEMCTL, "is-active", "--quiet", "cryguard-watch.service"],
                                capture_output=True, timeout=3)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def start():
    with control.locked():
        core.validate_mode(control.state()["mode"], core.load_config())
    systemctl("enable", "--now", *UNITS)
    return control.change("on")


def stop():
    # Persist off BEFORE stopping workers: a concurrent DNS refresh must not
    # re-enable rules. Never stop a running guard if removing rules failed.
    result = control.change("off")
    systemctl("disable", "--now", "cryguard-refresh.timer", "cryguard-watch.service", "cryguard.service")
    systemctl("stop", "cryguard-refresh.service")
    return result
