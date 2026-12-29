// SPDX-License-Identifier: GPL-3.0-or-later
// Sizes and speeds as GNOME writes them, in the top bar and the dropdown.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {formatBytes, formatMem, formatNetRate, formatRate, formatRateCompact} from '../extension/format.js';

test('sizes use decimal units and move on at 1000', () => {
    assert.equal(formatBytes(361), '361 B');
    assert.equal(formatBytes(1000), '1.0 kB');
    assert.equal(formatBytes(999_499), '999 kB');
    assert.equal(formatBytes(999_500), '1.0 MB');
    assert.equal(formatBytes(12_345_678), '12.3 MB');
    assert.equal(formatBytes(15e9, 0), '15 GB');
});

test('memory is counted in 1024s, as it is sold', () => {
    assert.equal(formatMem(361), '361 B');
    assert.equal(formatMem(1024), '1.0 KB');
    assert.equal(formatMem(16 * 1024 ** 3), '16.0 GB');
    assert.equal(formatMem(14_981_513_216), '14.0 GB');
    assert.equal(formatMem(14_981_513_216, 0), '14 GB');
    assert.equal(formatMem(1000 * 1024 ** 2), '1.0 GB');
    assert.equal(formatMem(2_642_505_728), '2.5 GB');
});

test('speeds in bytes or bits', () => {
    assert.equal(formatRate(1500), '1.5 kB/s');
    assert.equal(formatRate(1500, true), '12.0 kb/s');
    assert.equal(formatRate(125_000, true), '1.0 Mb/s');
    assert.equal(formatRate(100, true), '800 b/s');
    assert.equal(formatRate(0), '0 B/s');
});

test('the top bar starts at kilo', () => {
    assert.equal(formatRateCompact(0), '0kB');
    assert.equal(formatRateCompact(40), '0kB');
    assert.equal(formatRateCompact(361), '0.4kB');
    assert.equal(formatRateCompact(9_940), '9.9kB');
    assert.equal(formatRateCompact(9_960), '10kB');
    assert.equal(formatRateCompact(361_000), '361kB');
    assert.equal(formatRateCompact(999_400), '999kB');
    assert.equal(formatRateCompact(999_600), '1.0MB');
    assert.equal(formatRateCompact(1_234_567_890), '1.2GB');
});

test('the top bar in bits', () => {
    assert.equal(formatRateCompact(361, true), '2.9kb');
    assert.equal(formatRateCompact(125_000, true), '1.0Mb');
    assert.equal(formatRateCompact(12_500_000, true), '100Mb');
});

test('the dropdown writes network speeds as the top bar does', () => {
    assert.equal(formatNetRate(0), '0 kB/s');
    assert.equal(formatNetRate(229), '0.2 kB/s');
    assert.equal(formatNetRate(12_345), '12 kB/s');
    assert.equal(formatNetRate(999_600), '1.0 MB/s');
    assert.equal(formatNetRate(361, true), '2.9 kb/s');
    for (const n of [0, 40, 361, 9_940, 9_960, 361_000, 999_600, 1_234_567])
        assert.equal(formatNetRate(n).replace(' ', '').replace('/s', ''), formatRateCompact(n));
});
