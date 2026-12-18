// SPDX-License-Identifier: GPL-3.0-or-later
// The widget's alert rules. Run with: node --test extension-tests/*.test.mjs (make check-widget)
import assert from 'node:assert/strict';
import test from 'node:test';

import {Watch} from '../extension/alerts.js';

const RULE = {limit: 90, seconds: 30, margin: 5};

// Feeds one reading every `step` seconds and returns what came back.
function feed(watch, readings, {start = 0, step = 1, rule = RULE} = {}) {
    return readings.map((v, i) => watch.update(v, rule, start + i * step));
}

test('alerts once the reading has stayed high long enough', () => {
    const w = new Watch();
    const out = feed(w, [50, 91, ...Array(30).fill(95)]);
    assert.equal(out[1], 'started');
    assert.equal(out.indexOf('alert'), 31); // 30 seconds after reaching 90
    assert.equal(out.filter(e => e === 'alert').length, 1);
});

test('a short spike is not an alert', () => {
    const out = feed(new Watch(), [95, 95, 95, 80, 95, 95, 95, 80]);
    assert.ok(!out.includes('alert'));
});

test('one alert per stretch, even when it dips just under the limit', () => {
    const w = new Watch();
    const first = feed(w, Array(40).fill(95));
    assert.equal(first.filter(e => e === 'alert').length, 1);
    // 88 is under the limit but not 5 below it: still the same stretch.
    const after = feed(w, [88, ...Array(40).fill(95)], {start: 40});
    assert.ok(!after.includes('alert'));
    assert.ok(!after.includes('started'));
});

test('after cooling down, the next alert waits 10 minutes', () => {
    const w = new Watch();
    feed(w, Array(40).fill(95)); // alert at 30 s
    // Cools down at 40 s, then hot again from 41 s: more than 30 seconds,
    // but too soon after the first alert.
    const soon = feed(w, [70, ...Array(589).fill(95)], {start: 40});
    assert.equal(soon[1], 'started');
    assert.ok(!soon.includes('alert'));
    // Still hot 10 minutes after the first alert: now it alerts.
    assert.equal(w.update(95, RULE, 630), 'alert');
});

test('missing readings and long gaps start over', () => {
    const w = new Watch();
    feed(w, Array(20).fill(95));
    assert.equal(w.update(null, RULE, 20), null);
    assert.equal(w.update(95, RULE, 21), 'started');
    // Asleep for an hour: the time before doesn't count.
    assert.equal(w.update(95, RULE, 3621), 'started');
    assert.equal(w.update(95, RULE, 3640), null);
    assert.equal(w.update(95, RULE, 3651), 'alert');
});

test('turned off and on again starts over', () => {
    const w = new Watch();
    feed(w, Array(20).fill(95));
    w.reset();
    const out = feed(w, Array(31).fill(95), {start: 20});
    assert.equal(out[0], 'started');
    assert.equal(out.indexOf('alert'), 30);
});
