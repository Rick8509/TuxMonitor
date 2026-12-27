# SPDX-License-Identifier: GPL-3.0-or-later
"""Background sampler.

All measuring happens on a worker thread. Each sample is handed to the GTK
main loop, where histories are updated and the ``updated`` signal fires.
"""

from __future__ import annotations

import os
import pwd
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import psutil
from gi.repository import GLib, GObject

from . import battery as batteries
from . import diskinfo
from . import gpu as graphics
from . import netinfo
from .battery import Battery

VIRTUAL_IFACE = re.compile(r"^(lo|veth|docker|br-|virbr|vnet|tun|tap|wg|zt|tailscale|vmnet|vboxnet|cni|flannel|kube)")
PHYSICAL_DISK = re.compile(r"^(sd[a-z]+|nvme\d+n\d+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|mmcblk\d+)$")
SKIP_FS = {"squashfs", "tmpfs", "devtmpfs", "overlay", "efivarfs", "fuse.snapfuse", "fuse.portal"}
CPU_CHIPS = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "soc_thermal", "thinkpad", "acpitz")

HISTORY_SIZE = 120

CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
PF_KTHREAD = 0x00200000  # in the flags of /proc/<pid>/stat
SNAP_UNIT = re.compile(r"^snap\.([^.]+)\.([^.]+?)(?:-[0-9a-f-]{36})?\.(?:scope|service)$")
# Process states in /proc/<pid>/stat, named like psutil names them.
STATES = {"R": "running", "S": "sleeping", "D": "disk-sleep", "T": "stopped", "t": "tracing-stop",
          "Z": "zombie", "X": "dead", "x": "dead", "I": "idle", "P": "parked", "W": "waking", "K": "wake-kill"}


def is_virtual_iface(name: str) -> bool:
    return bool(VIRTUAL_IFACE.match(name))


def cpu_temp_source(temps: dict) -> tuple[str, int] | None:
    """The reading to show as "the" CPU temperature, as (chip, its place in
    temps[chip]): the processor's own sensor if there is one (Package on
    Intel, Tctl or Tdie on AMD), else the first reading found."""
    for chip in CPU_CHIPS:
        entries = temps.get(chip)
        if not entries:
            continue
        for i, e in enumerate(entries):
            if e.label.startswith(("Package", "Tctl", "Tdie")):
                return chip, i
        return chip, 0
    for chip, entries in temps.items():
        if entries:
            return chip, 0
    return None


def percent(part: float, whole: float) -> float:
    """The exact share. psutil's own percentages are already rounded to 0.1,
    and rounding them again turns 18.51% into 18%, where the widget says 19%."""
    return part / whole * 100 if whole else 0.0


def is_system_mount(path: str) -> bool:
    # USB drives are in /run/media on Fedora and Arch (in /media on Ubuntu).
    return path.startswith(("/snap", "/var/snap", "/run/")) and not path.startswith("/run/media/")


def app_of_unit(unit: str) -> str:
    """The app ID in the name of a process group, or "". GNOME and Flatpak
    start every app in its own group, named like
    app-gnome-org.gnome.Nautilus-1234.scope, and the processes the app
    starts stay in it."""
    snap = SNAP_UNIT.match(unit)
    if snap:
        return f"{snap[1]}_{snap[2]}"
    name, _, kind = unit.rpartition(".")
    if kind not in ("scope", "service"):
        return ""
    name = name.split("@")[0]
    if name.startswith("app-"):
        parts = name[4:].split("-")  # [launcher-]ID[-number]; a - in the ID is \x2d
        if kind == "scope" and len(parts) > 1:
            parts.pop()
        return parts[-1].replace("\\x2d", "-")
    # D-Bus services named after their app, like org.gnome.Shell@ubuntu.service
    return name if name.count(".") >= 2 and "-" not in name else ""


def app_of(pid: int) -> str:
    """The ID of the app process ``pid`` belongs to, or ""."""
    try:
        with open(f"/proc/{pid}/cgroup", "rb") as f:
            lines = f.read().decode(errors="replace").splitlines()
    except OSError:
        return ""
    path = next((line[3:] for line in lines if line.startswith("0::")), lines[-1] if lines else "")
    return app_of_unit(path.rsplit("/", 1)[-1])


def process_start(pid: int) -> int | None:
    """When process ``pid`` started, or None if there is none. Linux reuses
    process IDs; the ID and the start time together name one process."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            stat = f.read()
        return int(stat[stat.rfind(b")") + 2:].split()[19])
    except (OSError, ValueError, IndexError):
        return None


class History(deque):
    def __init__(self, size: int = HISTORY_SIZE):
        super().__init__(maxlen=size)

    @property
    def last(self) -> float:
        return self[-1] if self else 0.0


@dataclass
class Snapshot:
    time: float = 0.0
    cpu: float = 0.0
    cpu_user: float = 0.0
    cpu_system: float = 0.0
    cpu_iowait: float = 0.0
    percpu: list[float] = field(default_factory=list)
    freq: Any = None
    percpu_freq: list[Any] = field(default_factory=list)
    load: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ctx_rate: float = 0.0
    intr_rate: float = 0.0
    mem: Any = None
    swap: Any = None
    net_down: float = 0.0
    net_up: float = 0.0
    net_total_down: int = 0
    net_total_up: int = 0
    ifaces: dict[str, dict] = field(default_factory=dict)
    disk_read: float = 0.0
    disk_write: float = 0.0
    disks: dict[str, dict] = field(default_factory=dict)
    partitions: list[dict] = field(default_factory=list)
    temps: dict[str, list] = field(default_factory=dict)
    cpu_temp: float | None = None
    # Which reading that is: (chip, its place in s.temps[chip]), so the
    # Sensors page can leave it out of its list (b7).
    cpu_temp_from: tuple[str, int] | None = None
    fans: dict[str, list] = field(default_factory=dict)
    battery: Battery | None = None
    gpus: list[graphics.GpuSample] = field(default_factory=list)
    gpu: float | None = None  # % of the busiest graphics chip
    procs: list[dict] | None = None
    nprocs: int = 0
    nthreads: int = 0
    uptime: float = 0.0

    def set_procs(self, procs: list[dict]) -> None:
        self.procs = procs
        self.nprocs = len(procs)
        self.nthreads = sum(p["threads"] or 0 for p in procs)


class Sampler(GObject.Object):
    __gtype_name__ = "TuxMonitorSampler"
    __gsignals__ = {"updated": (GObject.SignalFlags.RUN_FIRST, None, (object,))}

    def __init__(self, interval: float = 1.0):
        super().__init__()
        self.interval = interval
        self.paused = False
        self.want_procs = False
        self._procs_asked = False
        self.ncpu = psutil.cpu_count() or 1
        self.hist: dict[str, History] = {}
        self.latest: Snapshot | None = None
        self.boot_time = psutil.boot_time()
        self.gpus = graphics.find()
        self.session_start = (0, 0)

        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._prev: dict[str, Any] = {}
        self._tick = 0
        self._cache: dict[str, Any] = {}
        # Process list state: CPU ticks per PID, full names, user names.
        self._proc_ticks: dict[int, tuple[int, int]] = {}
        self._proc_time = 0.0
        self._names: dict[tuple[int, int, str], str] = {}
        self._apps: dict[tuple[int, int, str], str] = {}
        self._users: dict[int, str] = {}

    # ---------- lifecycle ----------

    def start(self) -> None:
        if self._thread:
            return
        psutil.cpu_percent(percpu=True)
        psutil.cpu_times_percent()
        self._thread = threading.Thread(target=self._run, name="tuxmonitor-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def set_interval(self, seconds: float) -> None:
        self.interval = seconds
        self._wake.set()

    def set_paused(self, paused: bool) -> None:
        """Nothing is measured while paused, so pausing saves CPU too."""
        self.paused = paused
        self._wake.set()

    def request_now(self) -> None:
        self._wake.set()

    def refresh_procs(self) -> None:
        """Read the process list again now, even while paused. Everything
        else stays frozen."""
        self._procs_asked = True
        self._wake.set()

    def history(self, key: str) -> History:
        h = self.hist.get(key)
        if h is None:
            h = self.hist[key] = History()
        return h

    # ---------- worker ----------

    def _run(self) -> None:
        # Short first wait so cpu_percent has a baseline.
        self._stop.wait(0.3)
        while not self._stop.is_set():
            if self.paused:
                if self._procs_asked:
                    self._procs_asked = False
                    self._list_while_paused()
                else:
                    self._wake.wait()
                    self._wake.clear()
                continue
            started = time.monotonic()
            self._procs_asked = False
            try:
                snap = self._sample()
                GLib.idle_add(self._deliver, snap)
            except Exception as exc:  # never let the thread die
                print(f"tuxmonitor: sampling error: {exc}")
            remaining = max(0.05, self.interval - (time.monotonic() - started))
            self._wake.wait(remaining)
            self._wake.clear()

    def _deliver(self, snap: Snapshot) -> bool:
        if self.paused:
            return False
        self.latest = snap
        h = self.history
        h("cpu").append(snap.cpu)
        h("cpu_system").append(snap.cpu_system)
        for i, v in enumerate(snap.percpu):
            h(f"core{i}").append(v)
        if snap.mem:
            h("memory").append(snap.mem.percent)
        if snap.swap:
            h("swap").append(snap.swap.percent)
        h("down").append(snap.net_down)
        h("up").append(snap.net_up)
        h("read").append(snap.disk_read)
        h("write").append(snap.disk_write)
        if snap.cpu_temp is not None:
            h("temp").append(snap.cpu_temp)
        if snap.gpu is not None:
            h("gpu").append(snap.gpu)
        for i, g in enumerate(snap.gpus):
            if g.busy is not None:
                h(f"gpu{i}").append(g.busy)
            if g.video is not None:
                h(f"gpu{i}_video").append(g.video)
        for name, d in snap.ifaces.items():
            h(f"if_down:{name}").append(d["down"])
            h(f"if_up:{name}").append(d["up"])
        self.emit("updated", snap)
        return False

    def _list_while_paused(self) -> None:
        try:
            # CPU use is the difference between two readings.
            self._processes(time.monotonic())
            self._stop.wait(0.5)
            GLib.idle_add(self._deliver_procs, self._processes(time.monotonic()))
        except Exception as exc:  # never let the thread die
            print(f"tuxmonitor: could not list processes: {exc}")

    def _deliver_procs(self, procs: list[dict]) -> bool:
        if self.paused and self.latest:
            self.latest.set_procs(procs)
            self.emit("updated", self.latest)
        return False

    def _rate(self, key: str, value: float, now: float) -> float:
        prev = self._prev.get(key)
        self._prev[key] = (value, now)
        if not prev:
            return 0.0
        dv, dt = value - prev[0], now - prev[1]
        return max(0.0, dv / dt) if dt > 0 else 0.0

    def _every(self, key: str, seconds: float, fn):
        now = time.monotonic()
        entry = self._cache.get(key)
        if entry is None or now - entry[0] >= seconds:
            try:
                value = fn()
            except Exception:
                value = entry[1] if entry else None
            self._cache[key] = (now, value)
            return value
        return entry[1]

    def _sample(self) -> Snapshot:
        now = time.monotonic()
        self._tick += 1
        s = Snapshot(time=now)

        # CPU
        s.percpu = psutil.cpu_percent(percpu=True)
        s.cpu = sum(s.percpu) / max(1, len(s.percpu))
        t = psutil.cpu_times_percent()
        s.cpu_user = getattr(t, "user", 0.0) + getattr(t, "nice", 0.0)
        s.cpu_system = getattr(t, "system", 0.0) + getattr(t, "irq", 0.0) + getattr(t, "softirq", 0.0)
        s.cpu_iowait = getattr(t, "iowait", 0.0)
        try:
            s.freq = psutil.cpu_freq()
            s.percpu_freq = psutil.cpu_freq(percpu=True) or []
        except Exception:
            pass
        try:
            s.load = os.getloadavg()
        except OSError:
            pass
        st = psutil.cpu_stats()
        s.ctx_rate = self._rate("ctx", st.ctx_switches, now)
        s.intr_rate = self._rate("intr", st.interrupts, now)

        # Memory
        mem = psutil.virtual_memory()
        s.mem = mem._replace(percent=percent(mem.total - mem.available, mem.total))
        s.swap = psutil.swap_memory()

        # Graphics
        s.gpus = [g.sample(now) for g in self.gpus]
        busy = [g.busy for g in s.gpus if g.busy is not None]
        s.gpu = max(busy, default=None)

        # Network
        stats = self._every("if_stats", 5, psutil.net_if_stats) or {}
        addrs = self._every("if_addrs", 5, psutil.net_if_addrs) or {}
        kinds = self._every("if_kinds", 10, lambda: {n: netinfo.kind(n) for n in stats}) or {}
        wifi = self._every("wifi_names", 10, lambda: {
            n: netinfo.wifi_name(n) for n, k in kinds.items() if k == "wifi" and n in stats and stats[n].isup}) or {}
        for name, c in psutil.net_io_counters(pernic=True).items():
            down = self._rate(f"rx:{name}", c.bytes_recv, now)
            up = self._rate(f"tx:{name}", c.bytes_sent, now)
            st_if = stats.get(name)
            s.ifaces[name] = {
                "down": down, "up": up,
                "recv": c.bytes_recv, "sent": c.bytes_sent,
                "virtual": is_virtual_iface(name),
                "kind": kinds.get(name),
                "wifi": wifi.get(name),
                "isup": bool(st_if and st_if.isup),
                "speed": st_if.speed if st_if else 0,
                "mtu": st_if.mtu if st_if else 0,
                "addrs": [(a.family.name if hasattr(a.family, "name") else str(a.family), a.address)
                          for a in addrs.get(name, [])],
            }
            if not s.ifaces[name]["virtual"]:
                s.net_down += down
                s.net_up += up
                s.net_total_down += c.bytes_recv
                s.net_total_up += c.bytes_sent
        if self.session_start == (0, 0):
            self.session_start = (s.net_total_down, s.net_total_up)

        # Disk I/O
        try:
            # Name and size change only when a drive is swapped: look again now and then.
            info = self._every("disk_info", 10, lambda: {
                n: (diskinfo.model(n), diskinfo.size(n)) for n in os.listdir(diskinfo.SYS_BLOCK)
                if PHYSICAL_DISK.match(n)}) or {}
            for name, c in (psutil.disk_io_counters(perdisk=True) or {}).items():
                if not PHYSICAL_DISK.match(name):
                    continue
                r = self._rate(f"dr:{name}", c.read_bytes, now)
                w = self._rate(f"dw:{name}", c.write_bytes, now)
                model, size = info.get(name, (None, 0))
                s.disks[name] = {"read": r, "write": w,
                                 "read_total": c.read_bytes, "write_total": c.write_bytes,
                                 "model": model, "size": size}
                s.disk_read += r
                s.disk_write += w
        except Exception:
            pass

        s.partitions = self._every("partitions", 5, self._partitions) or []
        s.temps = self._every("temps", 2, lambda: psutil.sensors_temperatures()) or {}
        s.cpu_temp_from = cpu_temp_source(s.temps)
        if s.cpu_temp_from:
            chip, i = s.cpu_temp_from
            s.cpu_temp = s.temps[chip][i].current
        s.fans = self._every("fans", 3, lambda: psutil.sensors_fans()) or {}
        s.battery = self._every("battery", 5, self._battery)
        s.uptime = time.time() - self.boot_time

        if self.want_procs:
            s.set_procs(self._processes(now))
        else:
            s.nprocs = self._every("npids", 3, lambda: len(psutil.pids())) or 0
        return s

    @staticmethod
    def _battery() -> Battery | None:
        b = psutil.sensors_battery()
        if b is None:
            return None
        battery = Battery(b.percent, b.secsleft, b.power_plugged, "Unknown")
        # psutil only says whether it's plugged in (and on some laptops not even
        # that), so read what the battery is doing, and how worn it is.
        path = batteries.find()
        return batteries.details(path, battery) if path else battery

    @staticmethod
    def _partitions() -> list[dict]:
        out, seen = [], set()
        for p in psutil.disk_partitions(all=False):
            if (p.fstype in SKIP_FS or p.device.startswith("/dev/loop")
                    or is_system_mount(p.mountpoint) or p.device in seen):
                continue
            seen.add(p.device)
            try:
                u = psutil.disk_usage(p.mountpoint)
            except (PermissionError, OSError):
                continue
            out.append({"device": p.device, "mount": p.mountpoint, "fstype": p.fstype,
                        "total": u.total, "used": u.used, "free": u.free,
                        "percent": percent(u.used, u.used + u.free)})
        out.sort(key=lambda d: (d["mount"] != "/", d["mount"]))
        return out


    def _processes(self, now: float) -> list[dict]:
        """Every process, read straight from /proc.

        This runs every second on three pages, and psutil takes almost
        three times as long for the same fields. Values match psutil's: CPU is
        the share of the whole machine, memory is the resident size, the
        user is the real user.
        """
        procs = []
        ticks: dict[int, tuple[int, int]] = {}
        names: dict[tuple[int, int, str], str] = {}
        apps: dict[tuple[int, int, str], str] = {}
        span = now - self._proc_time if self._proc_time else 0.0
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            try:
                with open(f"/proc/{pid}/stat", "rb") as f:
                    stat = f.read()
                uid, rss = self._status(pid)
                # The name sits in brackets and may itself hold spaces or brackets.
                end = stat.rfind(b")")
                comm = stat[stat.find(b"(") + 1:end].decode(errors="replace")
                fields = stat[end + 2:].split()
                used = int(fields[11]) + int(fields[12])  # user + system CPU ticks
                start = int(fields[19])  # see process_start()
                threads = int(fields[17])
                ppid = int(fields[1])
                kernel = bool(int(fields[6]) & PF_KTHREAD)
            except (OSError, ValueError, IndexError):  # gone meanwhile
                continue
            key = (pid, start, comm)
            names[key] = self._names.get(key) or self._full_name(pid, comm)
            apps[key] = self._apps[key] if key in self._apps else "" if kernel else app_of(pid)
            prev = self._proc_ticks.get(pid)
            cpu = 0.0
            if prev and prev[0] == start and span > 0:
                cpu = (used - prev[1]) / CLOCK_TICKS / span * 100 / self.ncpu
            ticks[pid] = (start, used)
            procs.append({
                "pid": pid,
                "ppid": ppid,
                "start": start,
                "name": names[key],
                "user": self._user(uid),
                "cpu": max(0.0, cpu),
                "mem": rss,
                "threads": threads,
                "status": STATES.get(fields[0].decode(), fields[0].decode()),
                "kernel": kernel,
                "app": apps[key],
            })
        self._proc_ticks, self._proc_time, self._names, self._apps = ticks, now, names, apps
        return procs

    @staticmethod
    def _status(pid: int) -> tuple[int, int]:
        """Real user ID and resident memory in bytes. The memory figure in
        /proc/<pid>/stat is only an estimate on newer kernels."""
        uid, rss = None, 0
        with open(f"/proc/{pid}/status", "rb") as f:
            for line in f:
                if line.startswith(b"Uid:"):
                    uid = int(line.split()[1])
                elif line.startswith(b"VmRSS:"):  # missing for kernel threads
                    rss = int(line.split()[1]) * 1024
                    break
        if uid is None:
            raise ValueError("no Uid line")
        return uid, rss

    def _user(self, uid: int) -> str:
        name = self._users.get(uid)
        if name is None:
            try:
                name = pwd.getpwuid(uid).pw_name
            except KeyError:
                name = str(uid)
            self._users[uid] = name
        return name

    @staticmethod
    def _full_name(pid: int, comm: str) -> str:
        """Linux cuts names to 15 characters; take the full one from the
        command line, like psutil does."""
        if len(comm) < 15:
            return comm or "?"
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                data = f.read().rstrip(b"\0")
        except OSError:
            return comm
        first = data.split(b"\0" if b"\0" in data else b" ")[0]
        full = os.path.basename(first.decode(errors="replace"))
        return full if full.startswith(comm) else comm
