<div align="center">

<img src="data/icons/io.github.Rick8509.TuxMonitor.svg" width="112" alt="TuxMonitor icon">

# TuxMonitor

**A live system monitor for Linux, right in your GNOME top bar.**<br>
CPU, memory, disks, network, temperatures and processes at a glance, with the full app one click away.

[![Checks](https://github.com/Rick8509/TuxMonitor/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Rick8509/TuxMonitor/actions/workflows/checks.yml)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
![GNOME 48 to 50](https://img.shields.io/badge/GNOME-48%20to%2050-informational)

[Features](#features) · [Screenshots](#screenshots) · [Install](#install) · [Contributing](CONTRIBUTING.md)

</div>

![TuxMonitor's Overview page: rings for CPU, memory, disk and temperature, and live charts](docs/screenshots/overview.png)

## How it works

TuxMonitor comes in two parts that work together:

| | What it does |
|---|---|
| **Top bar widget** | Small live readouts for CPU, memory, GPU, network, disk and temperature, always in view. |
| **Left-click** it | A dashboard drops down: usage rings (or half-circle gauges, or line graphs), network speed and the busiest processes right now. Click a card to open that page in the app. |
| **Right-click** it | A menu: **Open TuxMonitor** (the full app), **Processes**, **Widget Settings** and **Quit TuxMonitor**. |

## Features

### Top bar and dropdown
- Choose what the top bar shows: CPU, memory, GPU, network speed, disk activity and CPU temperature
- A dropdown with usage rings for CPU, memory, GPU and disk, or half-circle gauges like a car's dashboard, or line graphs, with the CPU temperature at the top
- The five busiest processes, updated live while the dropdown is open
- Alerts when the CPU stays hot (on at first) or busy (off at first), at limits you choose; click one to open the app
- A right-click menu: open the app or its Processes page, the widget's settings, or **Quit TuxMonitor** to hide the widget until you open the app again
- Settings for icons, position in the top bar (left, center or right), order and refresh rate
- Network speed in bytes (kB/s, MB/s, as GNOME shows it) or in bits (kb/s, Mb/s, as internet providers write it): **Network speed** in the widget's settings
- Light on your computer: reads `/proc` and `/sys` directly, and only looks at processes while the dropdown is open, or to name the busiest program in an alert

### The app
- **Overview**: rings for CPU, memory, disk and temperature, live charts and the top processes
- **Processes**: grouped by app (all of a browser's processes as one row, with their CPU and memory added up), or one row per process; sort, search, and show all processes or only yours; end, kill, stop and continue a process or a whole app (asks for your password when needed); double-click a process for details like its command line, open files and connections
- **CPU**: total and kernel load, frequency, load average, context switches and a tile per thread
- **Memory**: how much memory is installed and how much Linux can use, what it's used for, swap, history and the biggest users
- **GPU**: how busy your graphics are, video memory, clock, temperature and power (AMD and Intel graphics)
- **Storage**: read and write speed, space used on every drive, and each disk by its own name with its size and activity
- **Network**: download and upload speed, totals, and each connection (Wi-Fi, Ethernet, mobile broadband) with the Wi-Fi network's name, its addresses and link speed, connected ones first
- **Sensors**: every temperature sensor, grouped by chip, plus fans, and your battery with its health (what it holds compared with when it was new) and charge cycles
- **System**: your Linux version, kernel, desktop, CPU, graphics and memory, with **Copy system info** for bug reports
- Point at any chart for exact values, and **Pause** to freeze the charts and look closer
- Network speeds in bytes (MB/s) or bits (Mb/s): main menu → **Network Speed**
- Light and dark look, and keyboard shortcuts
- Tells you when a new version is out: once a day the app asks GitHub which version is the latest, and a card at the bottom of the sidebar says when there's a newer one, with **Get It** (its release page) and ✕ (hide it until the next version). **Check Now** and **Check Once a Day** are in the main menu.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/cpu.png" alt="The CPU page with load, frequency and a tile per thread"><br><sub><b>CPU</b>: load, frequency and a tile per thread</sub></td>
    <td width="50%"><img src="docs/screenshots/sensors.png" alt="The Sensors page with temperatures and the battery's health"><br><sub><b>Sensors</b>: temperatures, fans and battery health</sub></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="docs/screenshots/dropdown.png" alt="The dropdown under the top bar widget, with usage rings, network speed and the busiest processes" width="420"><br><sub><b>The dropdown</b>: usage rings, network speed and the busiest processes</sub></td>
  </tr>
</table>

## Install

**Requirements:** GNOME 48, 49 or 50 for the top bar widget, and GTK 4.14 and libadwaita 1.8 or newer for the app (for example Ubuntu 26.04 or Fedora 43 and newer). The app also works on other desktops.

### Ubuntu, Debian, Mint

1. Download `tuxmonitor_…_all.deb` from the [latest release](https://github.com/Rick8509/TuxMonitor/releases/latest).
2. Install it (the password is asked once):

   ```bash
   sudo apt install ./tuxmonitor_*_all.deb
   ```

3. **Log out and back in**, then turn on the top bar widget in the Extensions app, or with:

   ```bash
   gnome-extensions enable tuxmonitor@rick8509.github.io
   ```

### Fedora

Download `tuxmonitor-…noarch.rpm` from the [latest release](https://github.com/Rick8509/TuxMonitor/releases/latest), install it with `sudo dnf install ./tuxmonitor-*.noarch.rpm`, then do step 3 above.

### Only the top bar widget

Get **TuxMonitor** from [extensions.gnome.org](https://extensions.gnome.org) or the Extensions app. **Open TuxMonitor** and **Processes** in its right-click menu work only when the app is installed too.

### Other Linux, or without admin rights

This installs TuxMonitor in your home folder (`~/.local`), so no admin password is needed.

1. Install what TuxMonitor needs:

   | Your Linux | Command |
   |---|---|
   | Ubuntu, Debian | `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-psutil` |
   | Fedora | `sudo dnf install python3-gobject gtk4 libadwaita python3-psutil` |
   | Arch | `sudo pacman -S python-gobject gtk4 libadwaita python-psutil` |

2. Download the source code (`.tar.gz`) from the [latest release](https://github.com/Rick8509/TuxMonitor/releases/latest), unpack it, and run the installer in that folder:

   ```bash
   ./install.sh
   ```

3. **Log out and back in** once, so GNOME picks up the top bar widget.

- **Only one part:** `./install.sh --app-only` or `./install.sh --extension-only`.
- **Updating:** download the new version and run `./install.sh` again.
- **Uninstalling:** `./uninstall.sh`. Add `--purge` to delete your settings too.

### Updating and uninstalling

- **Updating:** the app tells you when a new version is out. Install the new `.deb` or `.rpm` the same way. If the widget changed, log out and back in.
- **Uninstalling:** `sudo apt remove tuxmonitor` or `sudo dnf remove tuxmonitor`. Your settings stay in your home folder (see below).
- **Switching from `install.sh` to a package:** run `./uninstall.sh` first, since a copy in your home folder is used instead of the package's.

## Using TuxMonitor

| To | Do this |
|---|---|
| See the dashboard | Left-click the top bar widget |
| Open the app | Right-click the widget → **Open TuxMonitor**, or open **TuxMonitor** from your apps |
| Jump to a page | Click a card in the dropdown, or run `tuxmonitor --page cpu` (overview, processes, cpu, memory, gpu, storage, network, sensors, system) |
| Change the widget | Right-click it → **Widget Settings**, the gear button in the dropdown, or the Extensions app |
| Hide the widget | Right-click it → **Quit TuxMonitor**. It also closes the app. Opening the app brings the widget back, and so does **Show in top bar** in the widget's settings. |

<details>
<summary><b>Keyboard shortcuts</b></summary>

| Action | Shortcut |
|---|---|
| Go to a page | `Ctrl+1` … `Ctrl+9` |
| Search processes | `Ctrl+F` |
| Pause or continue live updates | `Ctrl+P` |
| End the selected process or app | `Delete` |
| Process details, or open an app's row | `Enter` |
| Show all shortcuts | `Ctrl+?` |
| Quit | `Ctrl+Q` |
</details>

## Your settings

The app keeps its settings (last page, window size, refresh rate, network speed unit, the last version check) in `~/.config/tuxmonitor/settings.json`. GNOME stores the widget's settings under `/org/gnome/shell/extensions/tuxmonitor/`.

The only thing TuxMonitor asks the internet is whether a new version is out: once a day the app asks GitHub for the latest TuxMonitor release. Only that question is sent; GitHub sees the address it comes from and “TuxMonitor/” with the app's version. To turn it off, open the main menu and uncheck **Check Once a Day**. The top bar widget never asks.

## Contributing

Bug reports, ideas and code are all welcome.

- **Found a bug or have an idea?** [Open an issue](https://github.com/Rick8509/TuxMonitor/issues/new/choose).
- **Found a security problem?** Please report it privately: see [SECURITY.md](SECURITY.md).
- **Want to work on the code?** [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run TuxMonitor from the code, how it's organized and how to test changes.

## License

TuxMonitor is free software under the [GNU General Public License v3.0 or later](LICENSE). It's built with [GTK 4](https://gtk.org), [libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/), [PyGObject](https://pygobject.gnome.org) and [psutil](https://github.com/giampaolo/psutil).
