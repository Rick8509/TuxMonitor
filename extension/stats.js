// SPDX-License-Identifier: GPL-3.0-or-later
// Lightweight /proc and /sys readers used by the TuxMonitor panel indicator.
// Everything here is synchronous but only touches small virtual files,
// so a full sample takes well under a millisecond (processes excluded).

import GLib from 'gi://GLib';
import Gio from 'gi://Gio';

const decoder = new TextDecoder('utf-8');

const exists = path => GLib.file_test(path, GLib.FileTest.EXISTS);

function readNumber(path) {
    const v = parseFloat(readText(path) ?? '');
    return Number.isFinite(v) ? v : null;
}

function listDir(path) {
    const names = [];
    try {
        const en = Gio.File.new_for_path(path).enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
        let info;
        while ((info = en.next_file(null)))
            names.push(info.get_name());
        en.close(null);
    } catch {}
    return names.sort();
}

function readText(path) {
    try {
        const [ok, bytes] = GLib.file_get_contents(path);
        return ok ? decoder.decode(bytes) : null;
    } catch {
        return null;
    }
}

const VIRTUAL_IFACE = /^(lo|veth|docker|br-|virbr|vnet|tun|tap|wg|zt|tailscale|vmnet|vboxnet|cni|flannel|kube)/;
const PHYSICAL_DISK = /^(sd[a-z]+|nvme\d+n\d+|vd[a-z]+|xvd[a-z]+|hd[a-z]+|mmcblk\d+)$/;
const DRM = '/sys/class/drm';
// Where Intel's drivers (i915, xe) keep the time the chip was idle, and its clock.
const INTEL_IDLE = ['gt/gt0/rc6_residency_ms', 'power/rc6_residency_ms', 'device/tile0/gt0/gtidle/idle_residency_ms'];
const INTEL_CLOCK = ['gt/gt0/rps_act_freq_mhz', 'gt_act_freq_mhz', 'device/tile0/gt0/freq0/act_freq'];
const TEMP_CHIPS = ['coretemp', 'k10temp', 'zenpower', 'cpu_thermal', 'soc_thermal', 'thinkpad', 'acpitz'];

export class History {
    constructor(size = 60) {
        this.size = size;
        this.values = [];
    }

    push(v) {
        this.values.push(v);
        if (this.values.length > this.size)
            this.values.shift();
    }

    get last() {
        return this.values.length ? this.values[this.values.length - 1] : 0;
    }
}

export class StatsReader {
    constructor({drm = DRM} = {}) {
        this._drm = drm;
        this._gpus = undefined;
        this._prevCpu = null;
        this._prevNet = null;
        this._prevDisk = null;
        this._prevProcs = new Map();
        this._prevProcTime = 0;
        this._topProcs = [];
        this._tempPath = undefined;
        this.ncpu = GLib.get_num_processors();
        this.cpuModel = this._readCpuModel();
    }

    _readCpuModel() {
        const txt = readText('/proc/cpuinfo') ?? '';
        const m = txt.match(/^model name\s*:\s*(.+)$/m) ?? txt.match(/^Hardware\s*:\s*(.+)$/m);
        return m ? m[1].replace(/\s+/g, ' ').replace(/\(R\)|\(TM\)|CPU|Processor/g, '').replace(/@.*/, '').trim() : 'CPU';
    }

    cpu() {
        const txt = readText('/proc/stat');
        if (!txt)
            return 0;
        const f = txt.slice(0, txt.indexOf('\n')).trim().split(/\s+/).slice(1, 9).map(Number);
        const idle = f[3] + f[4];
        const total = f.reduce((a, b) => a + b, 0);
        let usage = 0;
        if (this._prevCpu) {
            const dt = total - this._prevCpu.total;
            const di = idle - this._prevCpu.idle;
            usage = dt > 0 ? Math.min(100, Math.max(0, (1 - di / dt) * 100)) : 0;
        }
        this._prevCpu = {total, idle};
        return usage;
    }

    memory() {
        const txt = readText('/proc/meminfo') ?? '';
        const get = key => {
            const m = txt.match(new RegExp(`^${key}:\\s+(\\d+)`, 'm'));
            return m ? Number(m[1]) * 1024 : 0;
        };
        const total = get('MemTotal');
        const available = get('MemAvailable');
        const swapTotal = get('SwapTotal');
        const swapFree = get('SwapFree');
        const used = total - available;
        return {
            total, used, available,
            percent: total ? (used / total) * 100 : 0,
            swapTotal,
            swapUsed: swapTotal - swapFree,
        };
    }

    network(dt) {
        const txt = readText('/proc/net/dev') ?? '';
        let rx = 0, tx = 0;
        for (const line of txt.split('\n').slice(2)) {
            const idx = line.indexOf(':');
            if (idx < 0)
                continue;
            const name = line.slice(0, idx).trim();
            if (VIRTUAL_IFACE.test(name))
                continue;
            const f = line.slice(idx + 1).trim().split(/\s+/);
            rx += Number(f[0]);
            tx += Number(f[8]);
        }
        let down = 0, up = 0;
        if (this._prevNet && dt > 0) {
            down = Math.max(0, (rx - this._prevNet.rx) / dt);
            up = Math.max(0, (tx - this._prevNet.tx) / dt);
        }
        this._prevNet = {rx, tx};
        return {down, up, totalDown: rx, totalUp: tx};
    }

    diskIO(dt) {
        const txt = readText('/proc/diskstats') ?? '';
        let r = 0, w = 0;
        for (const line of txt.split('\n')) {
            const f = line.trim().split(/\s+/);
            if (f.length < 10 || !PHYSICAL_DISK.test(f[2]))
                continue;
            r += Number(f[5]) * 512;
            w += Number(f[9]) * 512;
        }
        let read = 0, write = 0;
        if (this._prevDisk && dt > 0) {
            read = Math.max(0, (r - this._prevDisk.r) / dt);
            write = Math.max(0, (w - this._prevDisk.w) / dt);
        }
        this._prevDisk = {r, w};
        return {read, write};
    }

    // Counts like df and the app: the space Linux keeps for itself is neither
    // used nor free.
    rootUsage() {
        try {
            const info = Gio.File.new_for_path('/').query_filesystem_info(
                'filesystem::used,filesystem::free', null);
            const used = info.get_attribute_uint64('filesystem::used');
            const free = info.get_attribute_uint64('filesystem::free');
            return {free, percent: used + free ? (used / (used + free)) * 100 : 0};
        } catch {
            return {free: 0, percent: 0};
        }
    }

    _findTempPath() {
        const base = '/sys/class/hwmon';
        const found = [];
        try {
            const en = Gio.File.new_for_path(base).enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
            let info;
            while ((info = en.next_file(null))) {
                const dir = `${base}/${info.get_name()}`;
                const name = (readText(`${dir}/name`) ?? '').trim();
                const rank = TEMP_CHIPS.indexOf(name);
                if (rank >= 0 && GLib.file_test(`${dir}/temp1_input`, GLib.FileTest.EXISTS))
                    found.push({rank, path: `${dir}/temp1_input`});
            }
            en.close(null);
        } catch {}
        if (!found.length) {
            // Fall back to the thermal zone interface.
            const tz = '/sys/class/thermal/thermal_zone0/temp';
            return GLib.file_test(tz, GLib.FileTest.EXISTS) ? tz : null;
        }
        found.sort((a, b) => a.rank - b.rank);
        return found[0].path;
    }

    temperature() {
        if (this._tempPath === undefined)
            this._tempPath = this._findTempPath();
        if (!this._tempPath)
            return null;
        const v = Number((readText(this._tempPath) ?? '').trim());
        return Number.isFinite(v) && v > 0 ? v / 1000 : null;
    }

    // Graphics chips that say how busy they are: AMD's (amdgpu) directly,
    // Intel's through the time they were idle. The one driving the screen
    // comes first.
    _findGpus() {
        const gpus = [];
        for (const name of listDir(this._drm)) {
            if (!/^card\d+$/.test(name))
                continue;
            const card = `${this._drm}/${name}`;
            const dev = `${card}/device`;
            const hwmon = listDir(`${dev}/hwmon`)[0];
            const gpu = {dev, main: (readText(`${dev}/boot_vga`) ?? '').trim() === '1', prev: null};
            if (exists(`${dev}/gpu_busy_percent`)) {
                gpus.push({...gpu, busy: `${dev}/gpu_busy_percent`,
                    clockHz: hwmon ? `${dev}/hwmon/${hwmon}/freq1_input` : null,
                    vram: exists(`${dev}/mem_info_vram_total`) ? dev : null});
                continue;
            }
            const idle = INTEL_IDLE.map(p => `${card}/${p}`).find(exists);
            if (idle)
                gpus.push({...gpu, idle, clockMhz: INTEL_CLOCK.map(p => `${card}/${p}`).find(exists) ?? null});
        }
        return gpus.sort((a, b) => b.main - a.main);
    }

    get hasGpu() {
        if (this._gpus === undefined)
            this._gpus = this._findGpus();
        return this._gpus.length > 0;
    }

    // Reading a switched-off chip would wake it up and use the battery.
    _asleep(gpu) {
        return (readText(`${gpu.dev}/power/runtime_status`) ?? '').trim() === 'suspended';
    }

    // How busy the busiest graphics chip is, in %, or null if none says.
    gpu() {
        if (!this.hasGpu)
            return null;
        const now = GLib.get_monotonic_time() / 1e6;
        let busiest = null;
        for (const g of this._gpus) {
            let busy = null;
            if (this._asleep(g)) {
                g.prev = null;
                busy = 0;
            } else if (g.busy) {
                busy = readNumber(g.busy);
            } else {
                const idle = readNumber(g.idle); // ms
                if (idle !== null && g.prev && now > g.prev.time)
                    busy = Math.min(100, Math.max(0, 100 - (idle - g.prev.idle) / (now - g.prev.time) / 10));
                g.prev = idle === null ? null : {idle, time: now};
            }
            if (busy !== null)
                busiest = Math.max(busiest ?? 0, busy);
        }
        return busiest;
    }

    // The main chip's clock (MHz) and video memory (bytes), if it says.
    gpuDetails() {
        const g = this.hasGpu ? this._gpus[0] : null;
        if (!g || this._asleep(g))
            return null;
        const hz = g.clockHz ? readNumber(g.clockHz) : null;
        const clock = hz ? hz / 1e6 : g.clockMhz ? readNumber(g.clockMhz) : null;
        const used = g.vram ? readNumber(`${g.vram}/mem_info_vram_used`) : null;
        const total = g.vram ? readNumber(`${g.vram}/mem_info_vram_total`) : null;
        return {clock, used, total};
    }

    uptime() {
        const txt = readText('/proc/uptime');
        return txt ? Number(txt.split(' ')[0]) : 0;
    }

    loadAvg() {
        const txt = readText('/proc/loadavg');
        return txt ? txt.split(' ').slice(0, 3).map(Number) : [0, 0, 0];
    }

    frequency() {
        // Average of current scaling frequencies, in GHz.
        let sum = 0, n = 0;
        for (let i = 0; i < this.ncpu; i++) {
            const v = Number((readText(`/sys/devices/system/cpu/cpu${i}/cpufreq/scaling_cur_freq`) ?? '').trim());
            if (v > 0) {
                sum += v;
                n++;
            }
        }
        return n ? sum / n / 1e6 : null;
    }

    // Top processes by CPU. Only called while the dropdown is open.
    topProcesses(limit = 5) {
        const now = GLib.get_monotonic_time() / 1e6;
        const dt = this._prevProcTime ? now - this._prevProcTime : 0;
        // CPU time is counted in steps of 10 ms: two readings this close
        // together would only give random numbers.
        if (this._prevProcTime && dt < 0.2)
            return this._topProcs;
        const pageSize = 4096;
        const hz = 100;
        const next = new Map();
        const rows = [];
        try {
            const en = Gio.File.new_for_path('/proc').enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
            let info;
            while ((info = en.next_file(null))) {
                const pid = info.get_name();
                if (!/^\d+$/.test(pid))
                    continue;
                const stat = readText(`/proc/${pid}/stat`);
                if (!stat)
                    continue;
                const open = stat.indexOf('(');
                const close = stat.lastIndexOf(')');
                const name = stat.slice(open + 1, close);
                const rest = stat.slice(close + 2).split(' ');
                const ticks = Number(rest[11]) + Number(rest[12]);
                const rss = Number(rest[21]) * pageSize;
                next.set(pid, ticks);
                const prev = this._prevProcs.get(pid);
                if (prev === undefined || dt <= 0)
                    continue;
                const cpu = ((ticks - prev) / hz / dt / this.ncpu) * 100;
                rows.push({pid: Number(pid), name, cpu, rss});
            }
            en.close(null);
        } catch {}
        this._prevProcs = next;
        this._prevProcTime = now;
        rows.sort((a, b) => b.cpu - a.cpu || b.rss - a.rss);
        this._topProcs = rows.slice(0, limit);
        return this._topProcs;
    }

    resetProcesses() {
        this._prevProcs = new Map();
        this._prevProcTime = 0;
        this._topProcs = [];
    }
}

export function formatBytes(bytes, decimals = 1) {
    const units = ['B', 'kB', 'MB', 'GB', 'TB'];
    let i = 0;
    let v = bytes;
    // The limits are where rounding would show "1000" or "100.0".
    while (v >= 999.5 && i < units.length - 1) {
        v /= 1000;
        i++;
    }
    return `${v.toFixed(i === 0 || v >= 99.95 ? 0 : decimals)} ${units[i]}`;
}

export function formatRate(bytes) {
    return `${formatBytes(bytes)}/s`;
}

// Very compact form for the top bar: "1.2M", "640K", "12B".
export function formatRateCompact(bytes) {
    const units = ['B', 'K', 'M', 'G'];
    let i = 0;
    let v = bytes;
    while (v >= 999.5 && i < units.length - 1) {
        v /= 1000;
        i++;
    }
    return `${v >= 9.95 || i === 0 ? Math.round(v) : v.toFixed(1)}${units[i]}`;
}

export function formatClock(mhz) {
    return mhz >= 1000 ? `${(mhz / 1000).toFixed(2)} GHz` : `${Math.round(mhz)} MHz`;
}

export function formatDuration(seconds) {
    const d = Math.floor(seconds / 86400);
    const h = Math.floor((seconds % 86400) / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (d > 0)
        return `${d}d ${h}h`;
    if (h > 0)
        return `${h}h ${m}m`;
    return `${m}m`;
}
