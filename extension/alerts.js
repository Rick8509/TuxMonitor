// SPDX-License-Identifier: GPL-3.0-or-later
// When to send an alert: a reading stays at or above a limit for a while.
// No GNOME imports here, so the rules can be tested on their own
// (extension-tests/alerts.test.mjs).

// After an alert, wait this long before another of the same kind, even if
// the reading drops and comes back.
const QUIET_SECONDS = 10 * 60;
// Readings further apart than this (the computer was asleep, say) don't
// count as one stretch above the limit.
const MAX_GAP_SECONDS = 30;

export class Watch {
    constructor() {
        this.reset();
        this._lastSent = -Infinity;
    }

    reset() {
        this._since = null;   // when the reading reached the limit
        this._sent = false;   // an alert went out for this stretch
        this._lastSeen = null;
    }

    // Returns 'started' when the reading reaches the limit, 'alert' once it
    // has stayed there for `seconds`, and null otherwise. One alert per
    // stretch: the next needs the reading to drop `margin` below the limit
    // first, so a reading hovering around the limit doesn't keep alerting.
    update(value, {limit, seconds, margin}, now) {
        if (this._lastSeen !== null && now - this._lastSeen > MAX_GAP_SECONDS)
            this._since = null;
        this._lastSeen = now;
        if (typeof value !== 'number' || !Number.isFinite(value)) {
            this._since = null;
            return null;
        }
        if (value < limit) {
            this._since = null;
            if (value <= limit - margin)
                this._sent = false;
            return null;
        }
        if (this._since === null) {
            this._since = now;
            return this._sent ? null : 'started';
        }
        if (!this._sent && now - this._since >= seconds && now - this._lastSent >= QUIET_SECONDS) {
            this._sent = true;
            this._lastSent = now;
            return 'alert';
        }
        return null;
    }
}
