# SPDX-License-Identifier: GPL-3.0-or-later
"""“A new version is out”: once a day the app asks GitHub which TuxMonitor
release is the latest. Only that question is sent: GitHub sees the address
it comes from and the user agent “TuxMonitor/<version>”. The main menu turns
it off. The same rules as TuxNotes' update notice.

The widget doesn't ask: extensions.gnome.org updates it, and the packages
bring it along with the app.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from gi.repository import GLib

from . import __version__

LATEST_URL = "https://api.github.com/repos/Rick8509/TuxMonitor/releases/latest"
# GitHub's answer is only trusted for pages of TuxMonitor's own releases.
RELEASES = "https://github.com/Rick8509/TuxMonitor/releases/"
DAY = 24 * 3600
FIRST_CHECK_DELAY = 10  # seconds after starting: start-up stays quick
CHECK_EVERY = 3 * 3600  # how often to see whether a day has passed


@dataclass(frozen=True)
class Release:
    version: str  # "0.1.3"
    url: str  # its release page: what's new and the downloads


class UpdateError(Exception):
    """Why the check didn't work, in words for the person using the app."""


def version_key(v: str) -> tuple | None:
    """'v0.1.3' → ((0, 1, 3), 1). Test builds like 0.1.3~test.20261219.000409
    are made before 0.1.3 comes out, so they come before it: ((0, 1, 3), 0)."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(~\S*)?", v.strip())
    if not m:
        return None
    return (int(m[1]), int(m[2]), int(m[3])), 0 if m[4] else 1


def is_newer(latest: str, current: str) -> bool:
    """Whether ``latest`` is a newer version than ``current``."""
    lk, ck = version_key(latest), version_key(current)
    return lk is not None and ck is not None and lk > ck


def latest_release(current: str, url: str = LATEST_URL, timeout: float = 20) -> Release:
    """Asks ``url`` (GitHub's latest release) which version is out."""
    request = urllib.request.Request(url, headers={
        "User-Agent": f"TuxMonitor/{current}",
        "Accept": "application/vnd.github+json",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read(1_000_000))
    except urllib.error.HTTPError as e:
        code = e.code
        e.close()
        if code == 404:
            raise UpdateError("No TuxMonitor release is published yet.") from None
        if code in (403, 429):
            raise UpdateError("GitHub asked to wait a bit. Try again later.") from None
        raise UpdateError(f"Couldn't check for a new version (GitHub answered {code}).") from None
    except (urllib.error.URLError, OSError):
        raise UpdateError("Couldn't reach GitHub. Are you online?") from None
    except ValueError:
        raise UpdateError("GitHub's answer wasn't understood.") from None
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str) or version_key(tag) is None:
        raise UpdateError("GitHub's answer wasn't understood.")
    version = tag.strip().removeprefix("v")
    page = data.get("html_url")
    if not isinstance(page, str) or not page.startswith(RELEASES):
        page = f"{RELEASES}tag/v{version}"
    return Release(version, page)


class Checker:
    """Asks in the background and keeps the answer in the app's settings,
    so the notice shows right away at the next start.

    ``changed`` runs when what the notice should show may have changed."""

    def __init__(self, config: dict, save, changed, fetch=latest_release, version: str = __version__):
        self.config, self._save, self._changed = config, save, changed
        self._fetch, self.version = fetch, version
        self._busy = False

    @property
    def enabled(self) -> bool:
        return self.config.get("check_updates", True) is not False

    def set_enabled(self, on: bool) -> None:
        self.config["check_updates"] = bool(on)
        self._save()
        self._changed()

    def notice(self) -> Release | None:
        """The newer version to tell about: checks on, not closed with ✕.
        After updating, an old notice goes away by itself."""
        latest, page = self.config.get("update_latest"), self.config.get("update_url")
        if not (self.enabled and isinstance(latest, str) and isinstance(page, str) and page.startswith(RELEASES)):
            return None
        if not is_newer(latest, self.version) or latest == self.config.get("update_dismissed"):
            return None
        return Release(latest, page)

    def dismiss(self) -> None:
        """Hide the notice until a later version is out."""
        if isinstance(self.config.get("update_latest"), str):
            self.config["update_dismissed"] = self.config["update_latest"]
            self._save()
            self._changed()

    def due(self, now: float | None = None) -> bool:
        try:
            last = float(self.config.get("update_checked", 0))
        except (TypeError, ValueError):
            last = 0.0
        return self.enabled and (time.time() if now is None else now) - last >= DAY

    def start(self) -> None:
        """Background checks: a while after starting, then whenever a day has passed."""
        def tick(again):
            if self.due():
                self.check()
            return again
        GLib.timeout_add_seconds(FIRST_CHECK_DELAY, tick, GLib.SOURCE_REMOVE)
        GLib.timeout_add_seconds(CHECK_EVERY, tick, GLib.SOURCE_CONTINUE)

    def check(self, report=None) -> None:
        """Ask now, without waiting for the answer. ``report(release, error)``
        runs with the answer (Check Now)."""
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._ask, args=(report,), daemon=True, name="tuxmonitor-update-check").start()

    def _ask(self, report) -> None:
        try:
            release, error = self._fetch(self.version), None
        except UpdateError as e:
            release, error = None, str(e)
        except Exception as e:  # never let a check take the app down
            release, error = None, f"Couldn't check for a new version: {e}"
        GLib.idle_add(self._done, release, error, report)

    def _done(self, release: Release | None, error: str | None, report) -> bool:
        self._busy = False
        if release is not None:
            self.config.update(update_latest=release.version, update_url=release.url, update_checked=time.time())
            self._save()
            self._changed()
        if report is not None:
            report(release, error)
        return GLib.SOURCE_REMOVE
