import argparse
import json
import subprocess
import sys

from . import __version__, core, control


def waybar(data):
    if not data["recently_verified"]:
        text, css, label = "GUARD ?", "unknown", "Состояние правил не подтверждено"
    elif not data["enabled"]:
        text, css, label = "GUARD OFF", "disabled", "Защита выключена"
    elif data["tunnels_up"]:
        text, css, label = "GUARD TUN", "tunnel", "Правила включены; TUN поднят (связность VPN не проверена)"
    else:
        text, css, label = "GUARD BLOCK", "blocked", "Правила включены; TUN не найден"
    return {"text": text, "class": css, "tooltip": f"{label}\nРежим: {data['mode']}\nTUN: {', '.join(data['tunnels_up']) or '—'}"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="CryGuard: VPN kill switch для Arch-based / CachyOS")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("on", "off", "start", "stop", "apply", "watch", "refresh", "gui", "tunnels", "waybar", "self-test", "setup-niri"):
        commands.add_parser(command)
    commands.add_parser("tray").add_argument("--autostart", action="store_true")
    commands.add_parser("doctor").add_argument("--json", action="store_true")
    commands.add_parser("mode").add_argument("mode", choices=("ai", "all"))
    commands.add_parser("status").add_argument("--json", action="store_true")
    preview = commands.add_parser("rules", help="Показать правила без применения")
    preview.add_argument("--mode", choices=("ai", "all"), default="ai")
    preview.add_argument("--config", type=core.Path, default=core.CONFIG)
    args = parser.parse_args(argv)
    try:
        if args.command == "gui":
            from .gui import launch
            launch()
        elif args.command == "setup-niri":
            from .niri import configure
            print(configure())
        elif args.command == "tray":
            from .tray import launch
            launch(args.autostart)
        elif args.command in ("start", "stop"):
            from . import services
            print(json.dumps(getattr(services, args.command)(), ensure_ascii=False))
        elif args.command == "doctor":
            from .doctor import diagnose
            checks = diagnose()
            if args.json:
                print(json.dumps(checks, ensure_ascii=False, indent=2))
            else:
                for check in checks:
                    label = "OK" if check["ok"] else ("FAIL" if check["required"] else "INFO")
                    print(f"{label}  {check['name']}: {check['detail']}")
            return 0 if all(check["ok"] for check in checks if check["required"]) else 1
        elif args.command == "self-test":
            with control.locked():
                pass
            code = ("import sys,runpy; sys.path.insert(0,'/usr/lib/cryguard'); "
                    "runpy.run_path('/usr/share/cryguard/tests/integration_netns.py',run_name='__main__')")
            result = subprocess.run([core.system_binary("unshare"), "--net", "/usr/bin/python3", "-I", "-c", code], timeout=90)
            return result.returncode
        elif args.command in ("on", "off", "mode"):
            print(json.dumps(control.change(args.command, getattr(args, "mode", None)), ensure_ascii=False))
        elif args.command == "apply":
            with control.locked():
                control.reconcile(force=True)
        elif args.command == "watch":
            with control.locked():
                pass
            control.watch()
        elif args.command == "refresh":
            with control.locked():
                pass
            print(f"Адресов в кэше: {control.refresh()}")
        elif args.command == "rules":
            print(core.render(core.load_config(args.config), args.mode), end="")
        elif args.command == "tunnels":
            print(json.dumps(core.tunnel_links(), ensure_ascii=False, indent=2))
        else:
            data = control.status()
            if args.command == "waybar":
                print(json.dumps(waybar(data), ensure_ascii=False))
            elif args.json:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(f"Защита: {'включена' if data['enabled'] else 'выключена'}; режим: {data['mode']}")
                print(f"Daemon: {'работает' if data['daemon_active'] else 'остановлен'}")
                print(f"Правила недавно проверены: {'да' if data['recently_verified'] else 'нет'}")
                print(f"Поднятые TUN: {', '.join(data['tunnels_up']) or 'нет'}; связность VPN не проверялась")
                if data["error"]:
                    print(data["error"])
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        if args.command == "waybar":
            print(json.dumps({"text": "GUARD !", "class": "unknown", "tooltip": str(exc)}, ensure_ascii=False))
        else:
            print(f"CryGuard: {exc}", file=sys.stderr)
        return 1
    return 0
