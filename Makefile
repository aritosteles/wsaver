PREFIX     ?= /usr/local
BINDIR     ?= $(PREFIX)/bin
SHAREDIR   ?= $(PREFIX)/share/wsaver
SYSTEMDDIR ?= $(PREFIX)/lib/systemd/user
INSTALL    ?= install

.PHONY: all run daemon install uninstall enable-service disable-service

all:
	@echo "Targets:"
	@echo "  make run              Launch wsaver immediately"
	@echo "  make daemon           Run idle watcher daemon in foreground"
	@echo "  sudo make install     Install wsaver and systemd user unit"
	@echo "  make enable-service   Enable and start the systemd --user daemon"
	@echo "  make disable-service  Disable and stop the systemd --user daemon"
	@echo "  sudo make uninstall   Remove installed files"

run:
	./bin/wsaver

daemon:
	./bin/wsaver --daemon

install:
	$(INSTALL) -d $(DESTDIR)$(SHAREDIR)/wsaver/views
	$(INSTALL) -d $(DESTDIR)$(SHAREDIR)/wsaver/assets/deep_space
	$(INSTALL) -d $(DESTDIR)$(SHAREDIR)/wsaver/assets/ships
	$(INSTALL) -m 0644 wsaver/*.py $(DESTDIR)$(SHAREDIR)/wsaver/
	$(INSTALL) -m 0644 wsaver/views/*.py $(DESTDIR)$(SHAREDIR)/wsaver/views/
	$(INSTALL) -m 0644 wsaver/assets/deep_space/* $(DESTDIR)$(SHAREDIR)/wsaver/assets/deep_space/
	$(INSTALL) -m 0644 wsaver/assets/ships/* $(DESTDIR)$(SHAREDIR)/wsaver/assets/ships/
	$(INSTALL) -D -m 0755 bin/wsaver $(DESTDIR)$(BINDIR)/wsaver
	$(INSTALL) -d $(DESTDIR)$(SYSTEMDDIR)
	sed "s|/usr/local/bin|$(BINDIR)|g" systemd/wsaver.service > $(DESTDIR)$(SYSTEMDDIR)/wsaver.service
	chmod 0644 $(DESTDIR)$(SYSTEMDDIR)/wsaver.service
	@echo "Installed binary:  $(DESTDIR)$(BINDIR)/wsaver"
	@echo "Installed modules: $(DESTDIR)$(SHAREDIR)/wsaver"
	@echo "Installed service: $(DESTDIR)$(SYSTEMDDIR)/wsaver.service"

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/wsaver
	rm -rf $(DESTDIR)$(SHAREDIR)
	rm -f $(DESTDIR)$(SYSTEMDDIR)/wsaver.service
	@echo "Uninstalled wsaver."

enable-service:
	systemctl --user daemon-reload
	systemctl --user enable --now wsaver.service

disable-service:
	-systemctl --user disable --now wsaver.service
	systemctl --user daemon-reload
