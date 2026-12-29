# Changelog

All notable changes to TuxMonitor are listed here.

## Unreleased

### Added
- Top bar: a right-click menu with Open TuxMonitor, Processes, Widget Settings and Quit TuxMonitor. Quit takes the widget out of the top bar (it stops all its work, alerts too) and closes the app. Opening the app brings the widget back, and so does the new “Show in top bar” switch in the widget's settings. The Menu key or Shift+F10 opens the menu from the keyboard.
- Network speeds in bits (kb/s, Mb/s) as well as bytes (kB/s, MB/s): “Network speed” in the widget's settings, and main menu → Network Speed in the app. Bytes stay the default, as in GNOME. Disk speeds and amounts of data are always in bytes.
- Dropdown: a third graph style, Gauges: half circles with tick marks, like a car's dashboard, next to Rings and Line graphs. Widget settings → Dropdown → Graph style.
- A process name that is cut short with “…” shows in full when you point at it: in the dropdown, and in the app's Overview, Memory and Processes pages.

### Changed
- Top bar: right-click opens that menu instead of the app. Open TuxMonitor is its first item.
- Top bar: speeds start at kilo, like other monitors (“0.4kB” instead of “361B”, which changed every second), and say what they count: kB and MB for bytes (kb and Mb in bits) instead of K and M. Units are decimal, as GNOME writes them: 1 kB = 1000 bytes, and 1000 kB shows as 1.0 MB.
- Dropdown and app: network speeds are written as in the top bar, from kilo on (“0.4 kB/s” instead of “361 B/s”) and in whole numbers from 10 (“12 kB/s”), so all three show the same number. The sidebar always shows it now. Disk speeds and amounts of data don't change.
- Network: connections are called Wi-Fi, Ethernet or Mobile broadband instead of by their system names (wlp3s0, enp2s0, which now follow in small print). Wi-Fi says which network it's connected to, “Down” now reads “Not connected”, and connected ones come first, moving up by themselves when you plug in a cable or join a network.
- Storage: each physical disk shows its own name (like “Samsung SSD 870 EVO”) and its size, with the system name (/dev/sda) after them. “Total read … written” now says “since startup”, which is what it counts.
- Processes: Kill is now the red button, as it can't be refused and loses unsaved work. End Process (or End App), which only asks the program to quit, looks like the other buttons.
- Dropdown: with Rings and Gauges, the temperature is at the top, as with Line graphs, instead of in a ring of its own. That leaves four rings: CPU, memory, GPU and disk (three without a GPU).
- System: plain names for three rows: “Device name” instead of “Hostname” (the name GNOME Settings shows, including one typed there with spaces or capitals), “Display system” instead of “Windowing system”, and “System disk” instead of “Disk (/)”.
- Memory is counted as it's sold (1 GB = 1024 MB), as GNOME Settings, Windows and macOS show it, in the app and the dropdown. A laptop with 16 GB no longer shows a puzzling “15.0 GB”; disks and network speeds are counted as before.
- Memory: Details shows the memory installed (“16 GB”) and what Linux can use of it (“14.0 GB”), with a line on where the rest goes (built-in graphics, firmware, Linux itself). System shows both too: “16 GB installed, 14.0 GB usable”.

### Removed
- Top bar: the mini graphs next to each value, and their “Mini graphs” switch in the widget's settings. The dropdown keeps its line graphs.
- System: the TuxMonitor section shows just its version, without the Python, GTK / libadwaita and psutil versions.

### Fixed
- Dropdown and Overview: a process with a long name (the kernel's kworker/… names run to 37 letters) no longer makes the dropdown wider, or the Overview's Top processes card jump to the full width (in any window size: the card always asks for the same room). The name ends in “…” instead.
- Sensors: a laptop with one fan no longer shows two. Linux's ThinkPad driver reports a “second fan” on some single-fan models, which is the same fan read twice; fans that have always shown exactly the same speed are now shown as one, until their speeds differ.
- Sensors: the CPU temperature is shown once. The big CPU temperature card at the top already shows the processor's own sensor (Tctl on AMD, Package on Intel), so the list below leaves that reading out; on many AMD computers that removes the whole “CPU (AMD)” card.
- Sensors: no stretch of empty space under the CPU temperature and Battery cards when the page is shorter than the window.
- Top bar: no more wide empty gaps after the values (worst on screens scaled to 125%, 150% and similar). Each value has the same room as in 0.1.1 again, so the widget can get a little wider when a speed gets longer.

## 0.2.0 - 2026-12-18

### Added
- A GPU page: how busy your graphics are, video memory, clock, temperature and power, for AMD and Intel graphics. Other graphics, like NVIDIA's, are listed without numbers for now.
- Top bar: a “GPU usage” switch in the widget's settings (off at first), and GPU in the dropdown, as a ring or a line graph, on computers with AMD or Intel graphics.
- Sensors: battery health, what the battery holds now compared with when it was new, plus charge cycles, power, the charge limit (on laptops that have one) and the battery's model.
- Top bar: alerts when the CPU stays hot (90 °C for 30 seconds, on at first) or busy (90% for a minute, off at first). Change the limits or turn them off in the widget's settings. An alert names the busiest program, and clicking it opens the app's Sensors or CPU page.
- Processes: grouped by app at first, like GNOME's Resources app does: all of a browser's processes are one row, with their CPU, memory and threads added up. Open a row to see its processes. Your own helpers are under Background, other users' and the system's under System. On an app's row, End and Kill end the whole app after asking, and Pause stops all its processes. The Apps and Processes buttons switch between grouped and one row per process, and TuxMonitor remembers your choice.
- Processes: typing while the list has the keyboard searches.
- The app tells you when a new version is out. Once a day it asks GitHub which TuxMonitor release is the latest; only that question is sent. A card at the bottom of the sidebar shows a newer version, with Get It (its release page) and ✕ (hide it until the next version). The main menu has Check Now, and Check Once a Day to turn it off.

### Fixed
- Closing the app could skip saving its settings and the window size.

## 0.1.2 - 2026-12-18

### Fixed
- Dropdown: the text is no longer greyed out, in the dark and the light theme.
- Dropdown: “Top processes” fills in right away instead of staying empty until the next refresh.
- Dropdown: with the rings, the temperature is shown once instead of twice.
- Dropdown: the Network and Disk cards line up in the line graph view.
- Top bar: the icons next to the widget no longer move when a value gets longer.
- Top bar: with the position set to Left, the widget comes after the Activities button instead of before it.
- Processes: the titles of the number columns line up with their numbers.
- Processes: apps and everything they start show the app's icon, also for Flatpak and Snap apps.
- Processes: kernel threads (kworker and others) are left out of the list; a search still finds them.
- Memory: the bar shows used, cache and free memory without overlap, and the legend matches it.
- Memory: the swap card has a bar and legend like the memory card, instead of mostly empty space.
- Memory: the bars under “Largest processes” are long enough to compare.
- CPU: pointing at a small chart shows a one-line readout that stays inside the chart.
- Sensors: the battery's time left stays on one line when there is room.
- CPU: the tiles are named “Thread 0”, “Thread 1” and so on instead of “Core”, since there is one per thread.

## 0.1.1 - 2026-12-17

### Fixed
- The disk percentage is now the same in the widget and the app. The widget no longer counts the space Linux reserves for itself as used, and the app rounds disk and memory percentages correctly.
- Sensors: the bar for an NVMe drive's “Sensor 1” is no longer always empty.
- Pause: the sidebar says “Paused” instead of “Live”, and Processes fills in when you open it while paused.
- Processes: the stop button turns into a continue button right after you stop a process, and back again when you continue it.
- The app remembers the open page, window size and refresh rate after you log out or shut down, not only after you quit it.
- Processes: ending or stopping a process can no longer reach a different one that got the same process ID after the first one exited.
- Storage: USB drives show up on Fedora and Arch too.
- `install.sh` asks for libadwaita 1.8, which the app needs (the keyboard shortcuts window crashed with 1.7). `./install.sh --extension-only` no longer asks for anything the widget doesn't use.
- Sizes and speeds switch to the next unit in time: “1.0 MB” instead of “1000 kB”.
- Names with `&` or `<` no longer turn up empty in messages and lists.
- The battery says “Full” or “Not charging” when that's the case, instead of “Charging” whenever it's plugged in.

## 0.1.0 - 2026-12-04

The first version: a live system monitor in the GNOME top bar, with a full app one click away.

### Top bar widget
- Live readouts for CPU, memory, network speed, disk activity and CPU temperature; choose which ones to show, with optional mini graphs.
- **Left-click** opens a dashboard: usage rings for CPU, memory, disk and temperature (or line graphs), network speed and the five busiest processes. Click a card to open that page in the app.
- **Right-click** opens the app.
- Settings for icons, position in the top bar, order and refresh rate.

### App
- Pages for **Overview**, **Processes**, **CPU**, **Memory**, **Storage**, **Network**, **Sensors** and **System**.
- Processes: sort, search, show all or only yours, end, kill, stop and continue, and details for each process.
- Point at any chart for exact values; **Pause** freezes the charts.
- **Copy system info** on the System page for bug reports.

### Install
- A `.deb` for Ubuntu, Debian and Mint and an `.rpm` for Fedora, each with the app and the widget.
- The widget on its own for extensions.gnome.org.
- `install.sh` for other Linux, or to install without admin rights.
