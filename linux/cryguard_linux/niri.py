"""Install a scoped floating-window rule without replacing the user's config."""

import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from . import core

RULE = '''// Managed by CryGuard: only this application's window.
window-rule {
    match app-id="^io[.]github[.]cryguard[.]Linux$"
    open-floating true
    open-maximized false
    open-fullscreen false
    default-column-width { fixed 820; }
    default-window-height { fixed 540; }
}
'''
INCLUDE = 'include "./cryguard-window.kdl"'


def write_atomic(path, text):
    if path.is_symlink():
        path = path.resolve(strict=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    fd, temporary = tempfile.mkstemp(prefix=".cryguard-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def configure(config=None):
    if os.geteuid() == 0:
        raise PermissionError("setup-niri запускается обычным пользователем, без sudo")
    if config is None:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        config = Path(os.environ.get("NIRI_CONFIG") or base / "niri/config.kdl")
    config = config.expanduser().absolute()
    binary = core.system_binary("niri")

    def validate():
        result = subprocess.run([binary, "validate", "--config", str(config)],
                                capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "niri отклонил конфигурацию")

    validate()
    original = config.read_text()
    rule = config.parent / "cryguard-window.kdl"
    if rule.is_symlink():
        raise ValueError(f"Не буду заменять пользовательскую ссылку: {rule}")
    previous_rule = rule.read_text() if rule.exists() else None
    if previous_rule is not None and not previous_rule.startswith("// Managed by CryGuard:"):
        raise ValueError(f"Файл {rule} уже существует и не управляется CryGuard")
    has_include = re.search(r'^\s*include\s+"(?:\./)?cryguard-window[.]kdl"\s*(?://[^\n]*)?$', original, re.MULTILINE)
    updated = original if has_include else original.rstrip() + "\n\n// CryGuard floating control window\n" + INCLUDE + "\n"
    if updated == original and previous_rule == RULE:
        return f"Float-правило CryGuard уже настроено: {rule}"
    backup = None
    if updated != original:
        fd, backup = tempfile.mkstemp(prefix=config.name + ".cryguard-backup-", dir=config.parent)
        with os.fdopen(fd, "w") as stream:
            stream.write(original)
    try:
        write_atomic(rule, RULE)
        if updated != original:
            write_atomic(config, updated)
        validate()
    except Exception:
        if updated != original:
            write_atomic(config, original)
        if previous_rule is None:
            rule.unlink(missing_ok=True)
        else:
            write_atomic(rule, previous_rule)
        raise
    if backup is not None:
        return f"Float-правило установлено. Резервная копия: {backup}"
    return f"Float-правило обновлено: {rule}"
