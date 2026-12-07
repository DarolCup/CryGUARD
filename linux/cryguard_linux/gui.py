"""Compact GTK4 control window. Privileged actions still go through polkit."""

import subprocess
import threading

from . import control, session

CSS = b"""
.cryguard-window { background: #211f2a; color: #eeeaf6; }
.cryguard-header { padding: 10px 18px; border-bottom: 1px solid #393442; }
.cryguard-brand { font-size: 18px; font-weight: 750; }
.cryguard-logo { color: #aba0ff; }
.cryguard-window button.cryguard-close { color: #ddd5ed; min-width: 28px; min-height: 28px; padding: 2px; border-radius: 9px; background: transparent; border: none; box-shadow: none; }
.cryguard-window button.cryguard-close:hover { background: #443346; color: #ffb4bc; }
.cryguard-status { padding: 16px; background: #2b2836; border: 1px solid #413b50; border-radius: 14px; }
.cryguard-status-icon { color: #afa2ff; margin-right: 4px; }
.cryguard-heading { font-size: 20px; font-weight: 700; }
.cryguard-muted { color: #b0a9bf; font-size: 12px; }
.cryguard-pill { border-radius: 8px; padding: 6px 10px; font-size: 10px; font-weight: 800; }
.cryguard-pill.on { color: #a4e5c1; background: #294438; }
.cryguard-pill.off { color: #c7c1d5; background: #403b4c; }
.cryguard-pill.warning { color: #f4d296; background: #4a3e2d; }
.cryguard-metrics { padding: 12px 16px; background: #282530; border-radius: 12px; }
.cryguard-value { font-weight: 650; font-size: 14px; }
.cryguard-window button { border-radius: 10px; min-height: 36px; box-shadow: none; }
.cryguard-window button.cryguard-primary { background: #8975ee; color: #fff; font-weight: 750; min-height: 42px; border: none; }
.cryguard-window button.cryguard-primary:hover { background: #9c8af7; }
.cryguard-window button.cryguard-secondary { background: #37323f; color: #eeeaf6; border: 1px solid #494252; }
.cryguard-window button.cryguard-secondary:hover { background: #443c4e; }
.cryguard-window button.cryguard-stop { color: #f0bbc4; }
.cryguard-window button:disabled { opacity: 0.45; }
.cryguard-mode { font-weight: 650; }
.cryguard-feedback { font-size: 12px; color: #d3c9f3; }
.cryguard-window dropdown button { min-height: 36px; background: #37323f; color: #eeeaf6; border: 1px solid #494252; }
"""


def create_application():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib, Gtk, Pango

    class Application(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="io.github.cryguard.Linux")
            self.busy = False
            self.snapshot = None
            self.agent = None

        def do_activate(self):
            if self.get_active_window():
                self.get_active_window().present()
                return
            self.agent = session.start_polkit_fallback()
            self.window = Gtk.ApplicationWindow(application=self, title="CryGuard")
            self.window.set_default_size(820, 540)
            # Keep our close button visible even with niri's prefer-no-csd.
            self.window.set_decorated(False)
            self.window.add_css_class("cryguard-window")
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_display(self.window.get_display(), provider,
                                                       Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.window.set_child(root)
            header = Gtk.Box(spacing=10)
            header.add_css_class("cryguard-header")
            logo = Gtk.Image.new_from_icon_name("security-high-symbolic")
            logo.add_css_class("cryguard-logo")
            header.append(logo)
            brand = Gtk.Label(label="CryGuard", xalign=0, hexpand=True)
            brand.add_css_class("cryguard-brand")
            header.append(brand)
            self.close_button = Gtk.Button.new_from_icon_name("window-close-symbolic")
            self.close_button.add_css_class("cryguard-close")
            self.close_button.set_tooltip_text("Закрыть окно — защита продолжит работать")
            self.close_button.update_property([Gtk.AccessibleProperty.LABEL], ["Закрыть окно"])
            self.close_button.connect("clicked", lambda *_: self.window.close())
            header.append(self.close_button)
            handle = Gtk.WindowHandle()
            handle.set_child(header)
            root.append(handle)
            keys = Gtk.EventControllerKey()
            keys.connect("key-pressed", self.key_pressed)
            self.window.add_controller(keys)
            scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            root.append(scroll)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            for side, margin in (("top", 20), ("bottom", 20), ("start", 24), ("end", 24)):
                getattr(box, f"set_margin_{side}")(margin)
            scroll.set_child(box)
            status = Gtk.Box(spacing=12)
            status.add_css_class("cryguard-status")
            icon = Gtk.Image.new_from_icon_name("security-high-symbolic")
            icon.set_pixel_size(32)
            icon.add_css_class("cryguard-status-icon")
            status.append(icon)
            status_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, hexpand=True)
            self.label = Gtk.Label(xalign=0, wrap=True)
            self.label.add_css_class("cryguard-heading")
            self.subtitle = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            self.subtitle.add_css_class("cryguard-muted")
            status_text.append(self.label)
            status_text.append(self.subtitle)
            status.append(status_text)
            self.pill = Gtk.Label(valign=Gtk.Align.CENTER)
            self.pill.add_css_class("cryguard-pill")
            status.append(self.pill)
            box.append(status)
            metrics = Gtk.Box(spacing=22, homogeneous=True)
            metrics.add_css_class("cryguard-metrics")
            self.values = []
            for title in ("СЛУЖБА", "TUN-ИНТЕРФЕЙС", "АДРЕСА В КЭШЕ"):
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, hexpand=True)
                caption = Gtk.Label(label=title, xalign=0)
                caption.add_css_class("cryguard-muted")
                value = Gtk.Label(label="—", xalign=0, ellipsize=Pango.EllipsizeMode.END)
                value.add_css_class("cryguard-value")
                value.set_max_width_chars(28)
                column.append(caption)
                column.append(value)
                self.values.append(value)
                metrics.append(column)
            box.append(metrics)
            self.toggle = Gtk.Button(label="Проверка состояния…")
            self.toggle.set_sensitive(False)
            self.toggle.add_css_class("cryguard-primary")
            self.toggle.connect("clicked", self.toggle_clicked)
            box.append(self.toggle)
            row = Gtk.Box(spacing=16)
            description = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            caption = Gtk.Label(label="Режим защиты", xalign=0)
            caption.add_css_class("cryguard-mode")
            self.mode_note = Gtk.Label(xalign=0, wrap=True)
            self.mode_note.add_css_class("cryguard-muted")
            description.append(caption)
            description.append(self.mode_note)
            row.append(description)
            self.mode = Gtk.DropDown.new_from_strings(["Только ИИ", "Весь трафик через VPN"])
            self.mode.set_valign(Gtk.Align.CENTER)
            self.mode.connect("notify::selected", self.mode_changed)
            row.append(self.mode)
            box.append(row)
            buttons = Gtk.Box(spacing=12, homogeneous=True)
            self.refresh = Gtk.Button(label="Обновить адреса ИИ")
            self.refresh.add_css_class("cryguard-secondary")
            self.refresh.connect("clicked", lambda *_: self.action("refresh"))
            buttons.append(self.refresh)
            self.stop = Gtk.Button(label="Остановить и выйти")
            self.stop.add_css_class("cryguard-secondary")
            self.stop.add_css_class("cryguard-stop")
            self.stop.connect("clicked", lambda *_: self.action("stop"))
            buttons.append(self.stop)
            box.append(buttons)
            note = Gtk.Label(label="Все TUN распознаются автоматически. Поднятый интерфейс не подтверждает связь с VPN.", xalign=0, wrap=True)
            note.add_css_class("cryguard-muted")
            box.append(note)
            self.message = Gtk.Label(xalign=0, wrap=True, selectable=True)
            self.message.set_lines(2)
            self.message.set_ellipsize(Pango.EllipsizeMode.END)
            self.message.add_css_class("cryguard-feedback")
            box.append(self.message)
            self.poll()
            self.poll_source = GLib.timeout_add_seconds(2, self.poll)
            self.window.present()

        def key_pressed(self, controller, keyval, keycode, state):
            if keyval == Gdk.KEY_Escape:
                self.window.close()
                return True
            return False

        def do_shutdown(self):
            if hasattr(self, "poll_source"):
                GLib.source_remove(self.poll_source)
            session.stop_polkit_fallback(self.agent)
            Gtk.Application.do_shutdown(self)

        def poll(self):
            if self.busy:
                return True
            try:
                data = control.status()
                self.snapshot = data
                enabled = data["enabled"]
                self.toggle.set_label("Выключить защиту" if enabled else "Включить защиту")
                self.toggle.set_sensitive(True)
                self.mode.set_selected(0 if data["mode"] == "ai" else 1)
                if not data["recently_verified"] or (enabled and not data["daemon_active"]):
                    title, subtitle, pill, style = "Состояние не подтверждено", "Проверь службу и журнал CryGuard", "ПРОВЕРКА", "warning"
                elif not enabled:
                    title, subtitle, pill, style = "Защита выключена", "Нажми кнопку ниже, чтобы включить защиту", "ВЫКЛЮЧЕНО", "off"
                elif data["tunnels_up"]:
                    title, subtitle, pill, style = "Защита включена", "TUN поднят · связь с VPN не проверялась", "ВКЛЮЧЕНО", "on"
                else:
                    title, subtitle, pill, style = "Ожидание VPN", "TUN отсутствует · действует выбранный режим блокировки", "БЛОКИРОВКА", "warning"
                self.label.set_text(title)
                self.subtitle.set_text(subtitle)
                self.pill.set_text(pill)
                for name in ("on", "off", "warning"):
                    self.pill.remove_css_class(name)
                self.pill.add_css_class(style)
                values = ("Работает" if data["daemon_active"] else "Остановлена",
                          ", ".join(data["tunnels_up"]) or "Не найден", str(data["cached_addresses"]))
                for widget, value in zip(self.values, values):
                    widget.set_text(value)
                    widget.set_tooltip_text(value)
                self.mode_note.set_text("Известные адреса Claude, ChatGPT и Copilot" if data["mode"] == "ai" else "Укажи VPN-сервер в /etc/cryguard/config.toml")
            except Exception as exc:
                self.snapshot = None
                self.toggle.set_label("Состояние защиты недоступно")
                self.toggle.set_sensitive(False)
                self.label.set_text("Не удалось прочитать состояние")
                self.subtitle.set_text("Проверь службу и журнал CryGuard")
                self.message.set_text(str(exc))
            return True

        def toggle_clicked(self, *_):
            if self.snapshot:
                self.action("off" if self.snapshot["enabled"] else "start")

        def mode_changed(self, *_):
            selected = "ai" if self.mode.get_selected() == 0 else "all"
            if self.snapshot and self.snapshot["mode"] != selected and not self.busy:
                self.action("mode", selected)

        def action(self, *args):
            if self.busy:
                return
            self.busy = True
            for widget in (self.toggle, self.mode, self.refresh, self.stop):
                widget.set_sensitive(False)
            self.message.set_text("Ожидание авторизации / выполнение…")

            def work():
                try:
                    result = subprocess.run(["/usr/bin/pkexec", "/usr/bin/cryguard", *args],
                                            capture_output=True, text=True, timeout=180)
                    message = "Готово" if result.returncode == 0 else (result.stderr.strip() or "Авторизация отменена")
                    success = result.returncode == 0
                except Exception as exc:
                    success, message = False, str(exc)
                GLib.idle_add(done, message, success)

            def done(message, success):
                self.busy = False
                for widget in (self.toggle, self.mode, self.refresh, self.stop):
                    widget.set_sensitive(True)
                self.message.set_text(message)
                if success and args == ("stop",):
                    try:
                        session.request_tray_quit()
                    finally:
                        self.quit()
                    return False
                self.poll()
                return False

            threading.Thread(target=work, daemon=True).start()

    return Application()


def launch():
    create_application().run([])
