// SPDX-License-Identifier: GPL-3.0-or-later
// Sizes and speeds as GNOME writes them (GLib's g_format_size): decimal
// units, 1 kB = 1000 B, the next unit from 1000 on. Network speeds can be
// in bits (kb/s, Mb/s) instead of bytes (kB/s, MB/s).
// No GNOME imports here, so it can be tested on its own
// (extension-tests/format.test.mjs).

const BYTES = ['B', 'kB', 'MB', 'GB', 'TB'];
const BITS = ['b', 'kb', 'Mb', 'Gb', 'Tb'];

// From `unit` (an index into `units`) up, until the number is below 1000.
// The limit is where rounding would show "1000".
function scale(value, units, unit = 0) {
    let v = value / 1000 ** unit;
    let i = unit;
    while (v >= 999.5 && i < units.length - 1) {
        v /= 1000;
        i++;
    }
    return [v, units[i], i];
}

export function formatBytes(bytes, decimals = 1) {
    const [v, unit, i] = scale(bytes, BYTES);
    return `${v.toFixed(i === 0 || v >= 99.95 ? 0 : decimals)} ${unit}`;
}

// "1.2 MB/s", or "9.6 Mb/s" in bits.
export function formatRate(bytes, bits = false) {
    if (!bits)
        return `${formatBytes(bytes)}/s`;
    const [v, unit, i] = scale(bytes * 8, BITS);
    return `${v.toFixed(i === 0 || v >= 99.95 ? 0 : 1)} ${unit}/s`;
}

// A network speed as the top bar, the dropdown and the app all write it:
// from kilo on (single bytes would change every second, and other monitors
// don't show them either), one decimal below 10, whole numbers above.
function netSpeed(bytes, bits) {
    const [v, unit] = scale(bits ? bytes * 8 : bytes, bits ? BITS : BYTES, 1);
    let text;
    if (v >= 9.95)
        text = String(Math.round(v));
    else if (v < 0.05)
        text = '0';
    else
        text = v.toFixed(1);
    return [text, unit];
}

// Very compact, for the top bar: "0.4kB", "361kB", "1.2MB" (or kb, Mb).
export function formatRateCompact(bytes, bits = false) {
    const [text, unit] = netSpeed(bytes, bits);
    return `${text}${unit}`;
}

// The same in the dropdown: "0.4 kB/s", "361 kB/s", "1.2 MB/s".
export function formatNetRate(bytes, bits = false) {
    const [text, unit] = netSpeed(bytes, bits);
    return `${text} ${unit}/s`;
}

