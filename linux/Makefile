DESTDIR ?=
PREFIX = /usr

.PHONY: test integration install dist
test:
	python3 -m unittest discover -s tests -p 'test_*.py' -v

integration:
	unshare --user --map-root-user --net python3 tests/integration_netns.py

install:
	install -Dm755 bin/cryguard $(DESTDIR)$(PREFIX)/bin/cryguard
	install -d $(DESTDIR)$(PREFIX)/lib/cryguard/cryguard_linux
	install -m644 cryguard_linux/*.py $(DESTDIR)$(PREFIX)/lib/cryguard/cryguard_linux/
	install -Dm644 packaging/config.toml $(DESTDIR)/etc/cryguard/config.toml
	install -d $(DESTDIR)$(PREFIX)/lib/systemd/system
	install -m644 packaging/systemd/* $(DESTDIR)$(PREFIX)/lib/systemd/system/
	install -Dm644 packaging/io.github.cryguard.Linux.desktop $(DESTDIR)$(PREFIX)/share/applications/io.github.cryguard.Linux.desktop
	install -Dm644 packaging/io.github.cryguard.policy $(DESTDIR)$(PREFIX)/share/polkit-1/actions/io.github.cryguard.policy
	install -Dm644 README.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/README.md
	install -m644 LICENSE THIRD_PARTY_NOTICES.md $(DESTDIR)$(PREFIX)/share/doc/cryguard/
	install -d $(DESTDIR)$(PREFIX)/share/doc/cryguard/integrations
	install -m644 integrations/* $(DESTDIR)$(PREFIX)/share/doc/cryguard/integrations/

dist:
	git archive --format=tar.gz --prefix=cryguard-linux-0.1.0/ HEAD:linux > cryguard-linux-0.1.0.tar.gz
