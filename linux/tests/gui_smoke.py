"""Exercise the real GTK4 window on Broadway, without host firewall actions.

Run in dbus-run-session. The close button must not send any protection command.
"""

import os
import select
import subprocess
import sys


def main():
    display = 20000 + os.getpid() % 10000
    server = subprocess.Popen(["gtk4-broadwayd", "--address", "127.0.0.1", "--port", "0", f":{display}"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        if not select.select([server.stdout], [], [], 5)[0]:
            raise RuntimeError("GTK4 Broadway did not start")
        server.stdout.readline()
        os.environ["GDK_BACKEND"] = "broadway"
        os.environ["BROADWAY_DISPLAY"] = f":{display}"
        sys.path.insert(0, os.getcwd())
        from cryguard_linux import gui
        from gi.repository import GLib
        data = dict(enabled=True, daemon_active=True, recently_verified=True,
                    tunnels_up=["happ-test"], cached_addresses=46, mode="ai")
        calls, errors = [], []
        gui.session.start_polkit_fallback = lambda: None

        def status():
            if data.get("error"):
                raise RuntimeError("Test read failure")
            return data.copy()

        gui.control.status = status
        original_run = subprocess.run

        def run(args, **kwargs):
            if args[0] != "/usr/bin/pkexec":
                return original_run(args, **kwargs)
            calls.append(args[2:])
            if args[2] == "off":
                data["enabled"] = False
            elif args[2] == "mode":
                data["mode"] = args[3]
            return subprocess.CompletedProcess(args, 0, "", "")

        subprocess.run = run
        app = gui.create_application()
        phase = 0

        def check():
            nonlocal phase
            try:
                if not hasattr(app, "window") or app.busy:
                    return True
                if phase == 0:
                    assert tuple(app.window.get_default_size()) == (820, 540)
                    assert app.close_button.get_visible()
                    assert app.toggle.get_label() == "Выключить защиту"
                    app.toggle.emit("clicked")
                    phase = 1
                elif phase == 1:
                    assert app.toggle.get_label() == "Включить защиту"
                    app.mode.set_selected(1)
                    phase = 2
                else:
                    assert data["mode"] == "all"
                    data["error"] = True
                    app.poll()
                    assert not app.toggle.get_sensitive()
                    data.pop("error")
                    app.poll()
                    assert app.toggle.get_sensitive()
                    assert calls == [["off"], ["mode", "all"]], calls
                    app.close_button.emit("clicked")
                    return False
            except BaseException as exc:
                errors.append(exc)
                app.quit()
                return False
            return True

        def timeout():
            errors.append(AssertionError("GTK window test timed out"))
            app.quit()
            return False

        GLib.timeout_add(100, check)
        GLib.timeout_add_seconds(8, timeout)
        result = app.run([])
        subprocess.run = original_run
        if errors:
            raise errors[0]
        assert result == 0
        assert calls == [["off"], ["mode", "all"]], "Closing the window changed protection"
        print("PASS: GTK4 820x540 window, toggle, mode, read failure/recovery, close without stopping protection")
    finally:
        server.terminate()
        server.wait(timeout=5)


if __name__ == "__main__":
    main()
