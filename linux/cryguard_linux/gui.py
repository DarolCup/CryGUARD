"""Small GTK4 frontend. Only the installed controller is elevated via polkit."""

import subprocess
import threading

from . import control


def launch():
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk

    class Application(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="io.github.cryguard.Linux")
            self.busy = False
            self.snapshot = None

        def do_activate(self):
            if self.get_active_window():
                self.get_active_window().present()
                return
            window = Gtk.ApplicationWindow(application=self, title="CryGuard Linux")
            window.set_default_size(480, 430)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
            for side in ("top", "bottom", "start", "end"):
                getattr(box, f"set_margin_{side}")(28)
            window.set_child(box)
            title = Gtk.Label(label="CryGuard", xalign=0)
            title.add_css_class("title-1")
            box.append(title)
            self.label = Gtk.Label(xalign=0, wrap=True)
            self.label.add_css_class("title-3")
            box.append(self.label)
            self.details = Gtk.Label(xalign=0, wrap=True, selectable=True)
            box.append(self.details)
            self.toggle = Gtk.Button(label="Включить защиту")
            self.toggle.add_css_class("suggested-action")
            self.toggle.connect("clicked", self.toggle_clicked)
            box.append(self.toggle)
            row = Gtk.Box(spacing=10)
            row.append(Gtk.Label(label="Режим:"))
            self.mode = Gtk.DropDown.new_from_strings(["Только ИИ (по адресам)", "Весь трафик через VPN"])
            self.mode.connect("notify::selected", self.mode_changed)
            row.append(self.mode)
            box.append(row)
            self.refresh = Gtk.Button(label="Обновить адреса ИИ")
            self.refresh.connect("clicked", lambda *_: self.action("refresh"))
            box.append(self.refresh)
            note = Gtk.Label(label="Все TUN распознаются автоматически. Наличие TUN не подтверждает связь с VPN. Для режима «Весь трафик» сначала укажи VPN-сервер в конфиге.", xalign=0, wrap=True)
            note.add_css_class("dim-label")
            box.append(note)
            self.message = Gtk.Label(xalign=0, wrap=True, selectable=True)
            box.append(self.message)
            self.poll()
            GLib.timeout_add_seconds(2, self.poll)
            window.present()

        def poll(self):
            if self.busy:
                return True
            try:
                data = control.status()
                self.snapshot = data
                enabled = data["enabled"]
                self.toggle.set_label("Выключить защиту" if enabled else "Включить защиту")
                self.mode.set_selected(0 if data["mode"] == "ai" else 1)
                if not data["recently_verified"]:
                    title = "Состояние правил не подтверждено"
                elif not enabled:
                    title = "Защита выключена"
                elif data["tunnels_up"]:
                    title = "Защита включена · TUN поднят"
                else:
                    title = "Защита включена · TUN отсутствует"
                self.label.set_text(title)
                self.details.set_text(f"Интерфейсы: {', '.join(data['tunnels_up']) or '—'}\nАдресов в кэше: {data['cached_addresses']}\nСвязность VPN не проверялась")
            except Exception as exc:
                self.label.set_text("Не удалось прочитать состояние")
                self.message.set_text(str(exc))
            return True

        def toggle_clicked(self, *_):
            if self.snapshot:
                self.action("off" if self.snapshot["enabled"] else "on")

        def mode_changed(self, *_):
            selected = "ai" if self.mode.get_selected() == 0 else "all"
            if self.snapshot and self.snapshot["mode"] != selected and not self.busy:
                self.action("mode", selected)

        def action(self, *args):
            if self.busy:
                return
            self.busy = True
            for widget in (self.toggle, self.mode, self.refresh):
                widget.set_sensitive(False)
            self.message.set_text("Ожидание авторизации / выполнение…")

            def work():
                try:
                    result = subprocess.run(["/usr/bin/pkexec", "/usr/bin/cryguard", *args],
                                            capture_output=True, text=True, timeout=180)
                    message = "Готово" if result.returncode == 0 else (result.stderr.strip() or "Авторизация отменена")
                except Exception as exc:
                    message = str(exc)
                GLib.idle_add(done, message)

            def done(message):
                self.busy = False
                for widget in (self.toggle, self.mode, self.refresh):
                    widget.set_sensitive(True)
                self.message.set_text(message)
                self.poll()
                return False

            threading.Thread(target=work, daemon=True).start()

    Application().run([])
