UUID := tuxmonitor@rick8509.github.io

.PHONY: install uninstall run check check-widget check-app packages test-build zip clean

install:          ## Install app + extension for the current user
	./install.sh

uninstall:        ## Remove TuxMonitor
	./uninstall.sh

run:              ## Run the app straight from the source tree
	cd app && python3 -m tuxmonitor

check: check-widget check-app   ## Run the same checks as GitHub

check-widget:     ## Top bar widget: JavaScript syntax, settings schema, metadata, alert tests
	@for f in extension/*.js; do node --input-type=module --check < "$$f" || { echo "in $$f"; exit 1; }; done
	python3 -m json.tool extension/metadata.json > /dev/null
	glib-compile-schemas --strict --dry-run extension/schemas
	node --test extension-tests/*.test.mjs > /dev/null
	@echo "Top bar widget: OK"

check-app:        ## App and installer: Python syntax, shell scripts, desktop file, app store file, versions
	python3 -m compileall -q app scripts
	python3 -m unittest discover -s scripts -q
	cd app && python3 -m unittest discover -s tests -q
	python3 scripts/release.py check
	bash -n install.sh
	bash -n uninstall.sh
	bash -n packaging/build.sh
	sh -n packaging/test-install.sh
	desktop-file-validate data/*.desktop
	appstreamcli validate --no-net data/*.metainfo.xml
	@echo "App and installer: OK"

packages:         ## Build the .deb, the .rpm (needs rpmbuild) and the widget's .zip into dist/
	packaging/build.sh

test-build:       ## Build a .deb of the current code to try on this computer, with its own version
	VERSION="$$(python3 scripts/release.py test-version)" packaging/build.sh deb

zip:              ## Build only the widget's .zip for extensions.gnome.org
	packaging/build.sh zip

clean:
	rm -rf dist
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	rm -f extension/schemas/gschemas.compiled
