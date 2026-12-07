"""StatusNotifier/AppIndicator tray for Waybar, Plasma, Xfce and other hosts."""

import subprocess
import threading

from . import control, session


def presentation(data):
    if not data["daemon_active"] and not data["enabled"]:
        return "cryguard-disabled", "CryGuard остановлен · защита снята"
    if not data["recently_verified"] or not data["daemon_active"]:
        return "cryguard-unknown", "CryGuard · состояние правил не подтверждено"
    if not data["enabled"]:
        return "cryguard-disabled", "CryGuard · защита отключена"
    if data["tunnels_up"]:
        return "cryguard-tunnel", f"CryGuard · {data['mode']} · TUN: {', '.join(data['tunnels_up'])}"
    return "cryguard-blocked", f"CryGuard · {data['mode']} · TUN отсутствует"


def launch(autostart=False):
    if autostart and session.disabled_marker().exists():
        return
    if not autostart:
        session.set_autostart(True)
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("AppIndicator3", "0.1")
    from gi.repository import AppIndicator3, Gio, GLib, Gtk

    class Application(Gtk.Application):
        def __init__(self):
            super().__init__(application_id=session.TRAY_ID)
            self.started = False
            self.busy = False
            self.agent = None

        def do_activate(self):
            if self.started:
                return
            self.started = True
            self.agent = session.start_polkit_fallback()
            self.hold()
            quit_action = Gio.SimpleAction.new("quit", None)
            quit_action.connect("activate", lambda *_: self.quit())
            self.add_action(quit_action)
            self.indicator = AppIndicator3.Indicator.new(
                "cryguard", "cryguard-unknown", AppIndicator3.IndicatorCategory.SYSTEM_SERVICES)
            self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
            self.indicator.set_title("CryGuard")
            self.menu = Gtk.Menu()
            self.info = Gtk.MenuItem(label="Проверка состояния…")
            self.info.set_sensitive(False)
            self.menu.append(self.info)
            self.message = Gtk.MenuItem(label="Связность VPN не проверяется")
            self.message.set_sensitive(False)
            self.menu.append(self.message)
            self.menu.append(Gtk.SeparatorMenuItem())
            self.toggle = Gtk.MenuItem(label="Проверка состояния…")
            self.toggle.set_sensitive(False)
            self.toggle.connect("activate", self.toggle_clicked)
            self.menu.append(self.toggle)
            refresh = Gtk.MenuItem(label="Обновить адреса ИИ")
            refresh.connect("activate", lambda *_: self.action("refresh"))
            self.menu.append(refresh)
            self.actions = [self.toggle, refresh]
            window = Gtk.MenuItem(label="Открыть окно")
            window.connect("activate", lambda *_: subprocess.Popen(["/usr/bin/cryguard", "gui"]))
            self.menu.append(window)
            self.menu.append(Gtk.SeparatorMenuItem())
            stop = Gtk.MenuItem(label="Полностью остановить и выйти")
            stop.connect("activate", lambda *_: self.action("stop"))
            self.actions.append(stop)
            self.menu.append(stop)
            hide = Gtk.MenuItem(label="Скрыть значок (защита продолжит работать)")
            hide.connect("activate", lambda *_: self.quit())
            self.menu.append(hide)
            self.menu.show_all()
            self.indicator.set_menu(self.menu)
            self.poll()
            GLib.timeout_add_seconds(3, self.poll)

        def do_shutdown(self):
            session.stop_polkit_fallback(self.agent)
            Gtk.Application.do_shutdown(self)

        def poll(self):
            if self.busy:
                return True
            try:
                data = control.status()
                icon, label = presentation(data)
                self.toggle.set_label("Выключить защиту" if data["enabled"] else "Включить защиту")
                self.toggle.set_sensitive(True)
            except Exception as exc:
                icon, label = "cryguard-unknown", f"Ошибка: {exc}"
                self.toggle.set_label("Состояние защиты недоступно")
                self.toggle.set_sensitive(False)
            self.indicator.set_icon_full(icon, label)
            self.info.set_label(label)
            return True

        def toggle_clicked(self, *_):
            if self.busy:
                return
            try:
                # Re-read state in case it changed through the CLI or window
                # since the last periodic menu update.
                enabled = control.status()["enabled"]
            except Exception as exc:
                self.message.set_label(str(exc))
                self.poll()
                return
            self.action("off" if enabled else "start")

        def action(self, command):
            if self.busy:
                return
            self.busy = True
            for item in self.actions:
                item.set_sensitive(False)
            self.message.set_label("Ожидание авторизации / выполнение…")

            def work():
                try:
                    result = subprocess.run(["/usr/bin/pkexec", "/usr/bin/cryguard", command],
                                            capture_output=True, text=True, timeout=180)
                    success = result.returncode == 0
                    message = "Готово" if success else (result.stderr.strip() or "Авторизация отменена")
                except Exception as exc:
                    success, message = False, str(exc)
                GLib.idle_add(done, success, message)

            def done(success, message):
                self.busy = False
                for item in self.actions:
                    item.set_sensitive(True)
                self.message.set_label(message)
                if success and command == "stop":
                    session.stop_tray_autostart()
                    self.quit()
                else:
                    self.poll()
                return False

            threading.Thread(target=work, daemon=True).start()

    Application().run([])
