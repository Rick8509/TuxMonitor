# Contributing to TuxMonitor

Thanks for helping! This guide covers running TuxMonitor from the code, how it's organized, how to test changes to the top bar widget safely, and the checks.

- **Bugs and ideas:** [open an issue](https://github.com/Rick8509/TuxMonitor/issues/new/choose) (there are templates for both).
- **Security problems:** report them privately, see [SECURITY.md](SECURITY.md).
- **Code:** read on. Pull requests go to the `dev` branch.

## Set up

Install the same packages as in the [README](README.md#install), plus a few tools for the checks:

```bash
# Ubuntu / Debian
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-psutil \
  libglib2.0-bin desktop-file-utils appstream nodejs
```

## Run it

```bash
make run          # runs the app from the code (cd app && python3 -m tuxmonitor)
```

The app is plain Python, so changes show up the next time you start it. Quit the installed TuxMonitor first (`Ctrl+Q`), otherwise the command opens the window that's already running.

`python3 -m tuxmonitor --page processes` opens a page straight away.

## The top bar widget

The widget is a GNOME Shell extension. It runs inside GNOME Shell itself, so GNOME only loads a changed version after you log out and back in (on Wayland).

```bash
./install.sh --extension-only    # copy the changed widget into place
```

To try changes without logging out, start a separate GNOME Shell in a window:

```bash
dbus-run-session gnome-shell --devkit --wayland           # GNOME 49 and newer
dbus-run-session -- gnome-shell --nested --wayland        # GNOME 48
```

- Widget errors: `journalctl -f -o cat /usr/bin/gnome-shell`
- Widget settings window: `gnome-extensions prefs tuxmonitor@rick8509.github.io`
- App errors: start `tuxmonitor` from a terminal

## How the code is organized

```
extension/              The top bar widget (GNOME Shell extension, GJS)
  extension.js            the widget, the dropdown, the right-click menu and Quit
  stats.js                small readers for /proc and /sys
  alerts.js               when to send an alert (no GNOME imports, so it can be tested with Node)
  format.js               sizes and speeds as GNOME writes them, in bytes or bits (also tested with Node)
  prefs.js                the widget's settings window
  schemas/                the widget's settings (GSettings)
  stylesheet.css          the widget's look
extension-tests/        The widget's tests (Node), kept out of extension/ so they aren't installed
app/tuxmonitor/         The app (Python, GTK 4 + libadwaita)
  application.py          start-up, command line, About, settings file
  sampler.py              collects the numbers in the background (psutil)
  gpu.py                  reads graphics chips (AMD, Intel) from /sys
  battery.py              reads the battery, and how worn it is, from /sys
  apps.py                 which app each process belongs to, for the grouped process list
  updates.py              asks GitHub once a day whether a new version is out
  window.py               the window, sidebar and navigation
  widgets.py              charts, rings and bars, drawn with GTK's snapshot API
  pages/                  one file per page: overview, processes, cpu, memory, gpu, storage, network, sensors, system
  util.py                 number formatting and colours
app/tests/              The app's tests, with made-up copies of the files Linux and the drivers write
data/                   The app's desktop file, icon and app store information (AppStream)
install.sh, uninstall.sh  Install for the current user (no root)
scripts/release.py      Raises the version and moves the changelog notes for a release (docs/RELEASING.md)
packaging/              Builds the .deb, .rpm and the widget's .zip (make packages), and tests them
```

## Rules

- **The widget must stay light.** It runs inside GNOME Shell, so a slow or broken widget slows down or breaks the whole desktop. Don't block, don't start other programs on every refresh, and stop every timer and signal when the widget is turned off.
- **Don't touch real settings in tests.** Test the widget in a separate GNOME Shell (above), not by changing your own desktop's settings.
- **Plain language.** Buttons, messages and docs say what happens in words anyone understands.
- **No personal data** in code, tests or screenshots: no real host names, user names or private process lists.

## Checks

Run these before you push. GitHub runs the same ones (**Checks**) on every push and pull request.

```bash
make check        # JavaScript syntax, settings schema, metadata, Python syntax, shell scripts, desktop file,
                  # app store file, the tests (release tool, app, widget alerts), and that every file has the same version
```

GitHub also builds the `.deb` and `.rpm`, installs each one on a clean Ubuntu and Fedora, starts the app and removes it again (the **Packages** check). To build them yourself: `make packages` (the `.rpm` needs `sudo apt install rpm`); they end up in `dist/`. To try your changes as an installed package, use `make test-build`, which gives the `.deb` its own version (see [docs/RELEASING.md](docs/RELEASING.md#trying-the-code-before-a-release)).

## Making a change

1. Branch from `dev`, and keep each pull request to one feature or fix.
2. Add a line under **## Unreleased** in [CHANGELOG.md](CHANGELOG.md) for anything people will notice.
3. If the look changed, update the pictures in `docs/screenshots/`.
4. Open the pull request against `dev`; the template lists what to check.

## Releases

`main` only receives releases: when `dev` is ready, the **Prepare Release** workflow opens a pull request from `dev` to `main`, and merging it publishes the packages on GitHub. [docs/RELEASING.md](docs/RELEASING.md) explains every step, including the upload to extensions.gnome.org.
