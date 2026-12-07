"""Real AppIndicator/DBusMenu protocol on an isolated session bus.

Run: dbus-run-session -- python3 tests/tray_smoke.py
Only authorization results and system status are mocked; no host services change.
"""

import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

import gi
from gi.repository import Gio, GLib

XML = """<node><interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
<property name="RegisteredStatusNotifierItems" type="as" access="read"/>
<property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
<property name="ProtocolVersion" type="i" access="read"/>
</interface></node>"""


def wait_for(predicate, description):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError(f"Timed out: {description}")


def main():
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("Run in dbus-run-session")
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    # Refuse to impersonate an existing desktop panel.
    exists = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "NameHasOwner", GLib.Variant("(s)", ("org.kde.StatusNotifierWatcher",)),
                           GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE, 3000, None)
    if exists.unpack()[0]:
        raise RuntimeError("Use a fresh dbus-run-session, not your desktop session bus")
    items = []

    def method(connection, sender, path, interface, name, parameters, invocation):
        items.append((sender, parameters.unpack()[0]))
        invocation.return_value(None)

    def prop(connection, sender, path, interface, name):
        return {"RegisteredStatusNotifierItems": GLib.Variant("as", []),
                "IsStatusNotifierHostRegistered": GLib.Variant("b", True),
                "ProtocolVersion": GLib.Variant("i", 0)}[name]

    info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
    registration = bus.register_object("/StatusNotifierWatcher", info, method, prop, None)
    owner = Gio.bus_own_name_on_connection(bus, "org.kde.StatusNotifierWatcher", Gio.BusNameOwnerFlags.NONE, None, None)
    display = 10000 + os.getpid() % 10000
    server = subprocess.Popen(["broadwayd", "--address", "127.0.0.1", "--port", "0", f":{display}"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    tray = None
    try:
        if not select.select([server.stdout], [], [], 5)[0]:
            raise RuntimeError("Broadway did not start")
        server.stdout.readline()
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            calls = directory / "calls.json"
            calls.write_text("[]")
            state = directory / "state.json"
            state.write_text('{"enabled":true}')
            code = f"""
import json, subprocess
from pathlib import Path
from cryguard_linux import tray
calls = Path({str(calls)!r})
state = Path({str(state)!r})
original = subprocess.run
def run(args, **kwargs):
    if args[0] == '/usr/bin/pkexec':
        log = json.loads(calls.read_text()); log.append(args[-1]); calls.write_text(json.dumps(log))
        cancelled = len(log) == 1 and args[-1] == 'off'
        if not cancelled and args[-1] in ('off','start'):
            state.write_text(json.dumps(dict(enabled=args[-1] == 'start')))
        return subprocess.CompletedProcess(args, 126 if cancelled else 0, '', 'Авторизация отменена' if cancelled else '')
    return original(args, **kwargs)
subprocess.run = run
def status():
    value = json.loads(state.read_text())
    if value.get('error'):
        raise RuntimeError('Test status unavailable')
    return dict(enabled=value['enabled'],daemon_active=True,recently_verified=True,tunnels_up=['happ-test'],mode='ai')
tray.control.status = status
tray.session.start_polkit_fallback = lambda: None
tray.launch()
"""
            env = {**os.environ, "GDK_BACKEND": "broadway", "BROADWAY_DISPLAY": f":{display}",
                   "XDG_CONFIG_HOME": str(directory / "config")}
            tray = subprocess.Popen([sys.executable, "-c", code], env=env)
            wait_for(lambda: bool(items), "StatusNotifier registration")
            sender, path = items[0]
            if not path.startswith("/"):
                sender, path = path, "/StatusNotifierItem"
            properties = bus.call_sync(sender, path, "org.freedesktop.DBus.Properties", "GetAll",
                                       GLib.Variant("(s)", ("org.kde.StatusNotifierItem",)),
                                       None, Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
            assert properties["Status"] == "Active", properties
            menu_path = properties["Menu"]

            def layout():
                value = bus.call_sync(sender, menu_path, "com.canonical.dbusmenu", "GetLayout",
                                      GLib.Variant("(iias)", (0, -1, [])), None,
                                      Gio.DBusCallFlags.NONE, 5000, None).unpack()[1]
                result = {}
                def visit(item):
                    result[item[1].get("label", "")] = item[0]
                    for child in item[2]:
                        visit(child)
                visit(value)
                return result

            labels = layout()
            for label in ("Выключить защиту", "Полностью остановить и выйти", "Открыть окно"):
                assert label in labels, labels
            assert "Включить защиту" not in labels, labels
            assert "Отключить защиту" not in labels, labels
            assert not any("Скрыть значок" in label for label in labels), labels
            toggle_id = labels["Выключить защиту"]
            assert properties["IconName"] == "cryguard-tunnel", properties

            def click(label):
                current = layout()
                bus.call_sync(sender, menu_path, "com.canonical.dbusmenu", "Event",
                              GLib.Variant("(isvu)", (current[label], "clicked", GLib.Variant("s", ""), 0)),
                              None, Gio.DBusCallFlags.NONE, 5000, None)

            click("Выключить защиту")
            wait_for(lambda: "Авторизация отменена" in layout(), "cancelled authentication displayed")
            assert tray.poll() is None, "Tray exited after cancellation"
            assert layout()["Выключить защиту"] == toggle_id
            assert "Включить защиту" not in layout()
            click("Выключить защиту")
            wait_for(lambda: "Включить защиту" in layout(), "toggle reflects disabled protection")
            assert layout()["Включить защиту"] == toggle_id
            assert "Выключить защиту" not in layout()
            click("Включить защиту")
            wait_for(lambda: "Выключить защиту" in layout(), "toggle reflects enabled protection")
            assert layout()["Выключить защиту"] == toggle_id
            assert "Включить защиту" not in layout()
            # The same item also follows changes made outside the tray.
            state.write_text('{"enabled":false}')
            wait_for(lambda: "Включить защиту" in layout(), "external state change")
            assert layout()["Включить защиту"] == toggle_id
            state.write_text('{"enabled":false,"error":true}')
            wait_for(lambda: "Состояние защиты недоступно" in layout(), "unavailable state disables toggle")
            toggle_props = bus.call_sync(sender, menu_path, "com.canonical.dbusmenu", "GetProperty",
                                         GLib.Variant("(is)", (toggle_id, "enabled")), None,
                                         Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
            assert toggle_props is False, toggle_props
            state.write_text('{"enabled":false}')
            wait_for(lambda: "Включить защиту" in layout(), "recovery after status error")
            click("Полностью остановить и выйти")
            wait_for(lambda: tray.poll() is not None, "full exit")
            assert tray.returncode == 0, tray.returncode
            assert json.loads(calls.read_text()) == ["off", "off", "start", "stop"]
            assert (directory / "config/cryguard/tray-disabled").exists()
            print("PASS: single toggle, cancellation, both directions, external state, status failure/recovery, full stop and autostart suppression")
    finally:
        if tray is not None and tray.poll() is None:
            tray.terminate()
            tray.wait(timeout=5)
        server.terminate()
        server.wait(timeout=5)
        bus.unregister_object(registration)
        Gio.bus_unown_name(owner)


if __name__ == "__main__":
    main()
