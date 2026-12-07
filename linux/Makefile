DESTDIR ?=
PREFIX = /usr

.PHONY: test integration tray-test gui-test install dist
test:
	python3 -m unittest discover -s tests -p 'test_*.py' -v

integration:
	unshare --user --map-root-user --net python3 tests/integration_netns.py

tray-test:
	dbus-run-session -- python3 tests/tray_smoke.py

gui-test:
	dbus-run-session -- python3 tests/gui_smoke.py

install:
	install -Dm755 bin/cryguard $(DESTDIR)$(PREFIX)/bin/cryguard
	install -d $(DESTDIR)$(PREFIX)/lib/cryguard/cryguard_linux
	install -m644 cryguard_linux/*.py $(DESTDIR)$(PREFIX)/lib/cryguard/cryguard_linux/
	install -Dm644 packaging/config.toml $(DESTDIR)/etc/cryguard/config.toml
	install -d $(DESTDIR)$(PREFIX)/lib/systemd/system
	install -m644 packaging/systemd/* $(DESTDIR)$(PREFIX)/lib/systemd/system/
	install -Dm644 packaging/cryguard-tray.service $(DESTDIR)$(PREFIX)/lib/systemd/user/cryguard-tray.service
	install -Dm644 packaging/cryguard-tray.desktop $(DESTDIR)/etc/xdg/autostart/cryguard-tray.desktop
	install -d $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/status
	install -m644 packaging/icons/*.svg $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/status/
	install -Dm644 packaging/io.github.cryguard.Linux.desktop $(DESTDIR)$(PREFIX)/share/applications/io.github.cryguard.Linux.desktop
	install -Dm644 packaging/io.github.cryguard.policy $(DESTDIR)$(PREFIX)/share/polkit-1/actions/io.github.cryguard.policy
	if [ -f ../README.md ]; then install -Dm644 ../README.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/README.md; else install -Dm644 README.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/README.md; fi
	if [ -f ../docs/assets/cryguard.svg ]; then install -Dm644 ../docs/assets/cryguard.svg $(DESTDIR)$(PREFIX)/share/doc/cryguard/docs/assets/cryguard.svg; fi
	install -Dm644 README.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/linux/README.md
	install -m644 LICENSE THIRD_PARTY_NOTICES.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/
	install -m644 LICENSE THIRD_PARTY_NOTICES.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/linux/
	install -d $(DESTDIR)$(PREFIX)/share/doc/cryguard/linux/integrations
	install -m644 integrations/* $(DESTDIR)$(PREFIX)/share/doc/cryguard/linux/integrations/
	install -Dm644 tests/integration_netns.py $(DESTDIR)$(PREFIX)/share/cryguard/tests/integration_netns.py

dist:
	git archive --format=tar.gz --prefix=cryguard-linux-0.3.0/ HEAD:linux > cryguard-linux-0.3.0.tar.gz
