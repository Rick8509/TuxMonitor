UUID := tuxmonitor@rick8509.github.io

.PHONY: install uninstall run zip clean

install:          ## Install app + extension for the current user
	./install.sh

uninstall:        ## Remove TuxMonitor
	./uninstall.sh

run:              ## Run the app straight from the source tree
	cd app && python3 -m tuxmonitor

zip:              ## Build a zip for extensions.gnome.org
	mkdir -p dist
	gnome-extensions pack extension --force --out-dir=dist \
		--extra-source=stats.js --extra-source=icons --schema=schemas/org.gnome.shell.extensions.tuxmonitor.gschema.xml
	@ls -1 dist

clean:
	rm -rf dist
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	rm -f extension/schemas/gschemas.compiled
