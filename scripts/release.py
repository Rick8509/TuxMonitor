#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Release helper, used by the "Prepare Release" and "Build and Publish" workflows
(see docs/RELEASING.md).

  scripts/release.py prepare <patch|minor|major|keep|X.Y.Z> [--date YYYY-MM-DD] [--notes-out FILE] [--dry-run]
      Raise the version everywhere (the app, the widget, the app store file), move
      the changelog's Unreleased notes under the new version and print it.
  scripts/release.py check [VERSION]
      Check that every file has the same version (and, with VERSION, that it's that
      one and the changelog has its notes).
  scripts/release.py notes VERSION
      Print the changelog notes for VERSION.
  scripts/release.py current
      Print the current version.
  scripts/release.py test-version
      Print a version for a test build (make test-build).

In GitHub Actions, prepare and check also write version= to $GITHUB_OUTPUT.
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/Rick8509/TuxMonitor"
APP = "app/tuxmonitor/__init__.py"
WIDGET = "extension/metadata.json"
METAINFO = "data/io.github.Rick8509.TuxMonitor.metainfo.xml"
CHANGELOG = "CHANGELOG.md"

BUMPS = ("patch", "minor", "major", "keep")
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class ReleaseError(Exception):
    """A problem the person releasing can fix; the message says how."""


# ---------------------------------------------------------------- versions

def parse_version(v: str) -> tuple[int, int, int]:
    m = VERSION.match(v)
    if not m:
        hint = ""
        if re.match(r"^\d+\.\d+\.\d+[-~+]", v):
            hint = (" Pre-release versions such as 1.0.0-beta.1 aren't used: Linux packages"
                    " would sort them in the wrong order. Use a test build instead (docs/RELEASING.md).")
        raise ReleaseError(f'"{v}" isn\'t a version like 1.2.3.{hint}')
    return int(m[1]), int(m[2]), int(m[3])


def next_version(current: str, bump: str) -> str:
    """patch: 1.2.3 → 1.2.4, minor: → 1.3.0, major: → 2.0.0, keep: the same,
    or an exact version that isn't older than the current one."""
    major, minor, patch = parse_version(current)
    if bump == "keep":
        return current
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "major":
        return f"{major + 1}.0.0"
    if parse_version(bump) < (major, minor, patch):
        raise ReleaseError(f"{bump} is older than the current version {current}")
    return bump


def test_version(current: str, released: bool, now: datetime.datetime) -> str:
    """0.1.0 → 0.1.1~test.20261231.235959. Linux packages sort "~" before
    everything, so a test build replaces the last release and older test
    builds, and the next release replaces it."""
    base = next_version(current, "patch") if released else current
    return f"{base}~test.{now:%Y%m%d.%H%M%S}"


def is_released(version: str, root: Path) -> bool:
    """Whether the version has a tag on GitHub, or in this copy when offline."""
    tag = f"refs/tags/v{version}"
    for cmd in (["git", "ls-remote", "--exit-code", "--tags", "origin", tag],
                ["git", "show-ref", "--verify", "--quiet", tag]):
        try:
            if subprocess.run(cmd, cwd=root, capture_output=True, timeout=15).returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    return False


# ---------------------------------------------------------------- changelog

UNRELEASED = re.compile(r"^## Unreleased[ \t]*$", re.M)
SECTION = re.compile(r"^## ", re.M)


def _section_end(text: str) -> int:
    m = SECTION.search(text)
    return m.start() if m else len(text)


def unreleased_notes(changelog: str) -> str:
    m = UNRELEASED.search(changelog)
    if not m:
        raise ReleaseError('CHANGELOG.md has no "## Unreleased" section')
    rest = changelog[m.end():]
    return rest[:_section_end(rest)].strip()


def _heading(version: str) -> re.Pattern:
    return re.compile(rf"^## \[?{re.escape(version)}\]?(?: .*)?$", re.M)


def release_notes(changelog: str, version: str) -> str | None:
    m = _heading(version).search(changelog)
    if not m:
        return None
    rest = changelog[m.end():]
    return rest[:_section_end(rest)].strip()


def release_changelog(changelog: str, version: str, date: str, reopen: bool = False) -> str:
    """Move the Unreleased notes under "## <version> - <date>", leaving an empty
    Unreleased section on top. With reopen, a version that already has a section
    (prepared but never published) gets the new date and any new notes on top."""
    notes = unreleased_notes(changelog)
    m = UNRELEASED.search(changelog)
    rest = changelog[m.end():]
    after = rest[_section_end(rest):]
    if release_notes(changelog, version) is not None:
        if not reopen:
            raise ReleaseError(f"CHANGELOG.md already has a section for {version}")
        out = f"{changelog[:m.start()]}## Unreleased\n\n{after}"
        new = f"## {version} - {date}\n\n" + (f"{notes}\n\n" if notes else "")
        return re.sub(_heading(version).pattern + r"\n*", lambda _m: new, out, count=1, flags=re.M)
    if not notes:
        raise ReleaseError('Nothing to release: "## Unreleased" in CHANGELOG.md is empty.'
                           " Add a line for each change first.")
    return f"{changelog[:m.start()]}## Unreleased\n\n## {version} - {date}\n\n{notes}\n" + (f"\n{after}" if after else "")


# ---------------------------------------------------------------- version files

APP_VERSION = re.compile(r'^(__version__ = ")([^"]*)(")', re.M)
WIDGET_VERSION = re.compile(r'("version-name":\s*")([^"]*)(")')
METAINFO_RELEASE = re.compile(r'<release version="([^"]+)"')


def _get(pattern: re.Pattern, text: str, group: int = 2) -> str | None:
    m = pattern.search(text)
    return m[group] if m else None


def _set(pattern: re.Pattern, text: str, version: str, what: str) -> str:
    if not pattern.search(text):
        raise ReleaseError(f"{what} has no version to change")
    return pattern.sub(lambda m: f"{m[1]}{version}{m[3]}", text, count=1)


def add_metainfo_release(xml: str, version: str, date: str) -> str:
    """Add (or update) the <release> entry for a version at the top of <releases>."""
    entry = (f'    <release version="{version}" date="{date}">\n'
             f'      <url type="details">{REPO_URL}/releases/tag/v{version}</url>\n'
             f'    </release>\n')
    existing = re.compile(rf'[ \t]*<release version="{re.escape(version)}"[\s\S]*?</release>\n')
    if existing.search(xml):
        return existing.sub(lambda _m: entry, xml, count=1)
    if "<releases>\n" not in xml:
        raise ReleaseError(f"{METAINFO} has no <releases> section")
    return xml.replace("<releases>\n", f"<releases>\n{entry}", 1)


# ---------------------------------------------------------------- commands

def _read(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def _write(root: Path, name: str, text: str) -> None:
    (root / name).write_text(text, encoding="utf-8")


def versions(root: Path = ROOT) -> dict[str, str | None]:
    """Every place that holds the version, and what it says."""
    return {
        APP: _get(APP_VERSION, _read(root, APP)),
        WIDGET: _get(WIDGET_VERSION, _read(root, WIDGET)),
        METAINFO: _get(METAINFO_RELEASE, _read(root, METAINFO), 1),
    }


def check(root: Path = ROOT, expected: str | None = None) -> str:
    found = versions(root)
    want = expected or found[APP]
    wrong = [f"{f} has {v or 'none'}" for f, v in found.items() if v != want]
    if wrong:
        raise ReleaseError(f"Versions don't match {want}: " + ", ".join(wrong))
    if expected and release_notes(_read(root, CHANGELOG), expected) is None:
        raise ReleaseError(f'CHANGELOG.md has no "## {expected} - <date>" section')
    return want


def prepare(root: Path, bump: str, date: str, dry_run: bool = False) -> tuple[str, str]:
    """Returns the new version and its notes."""
    current = check(root)
    version = next_version(current, bump)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise ReleaseError(f'--date must look like 2026-12-31, not "{date}"')
    # "keep" may re-open a release that was prepared but never published.
    changelog = release_changelog(_read(root, CHANGELOG), version, date, reopen=version == current)
    notes = release_notes(changelog, version)
    if not dry_run:
        _write(root, APP, _set(APP_VERSION, _read(root, APP), version, APP))
        _write(root, WIDGET, _set(WIDGET_VERSION, _read(root, WIDGET), version, WIDGET))
        _write(root, METAINFO, add_metainfo_release(_read(root, METAINFO), version, date))
        _write(root, CHANGELOG, changelog)
        check(root, version)
    return version, notes


def _output(version: str) -> None:
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"version={version}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TuxMonitor release helper (docs/RELEASING.md)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="raise the version and move the changelog notes")
    p.add_argument("bump", help="patch, minor, major, keep or an exact version")
    p.add_argument("--date", default=datetime.date.today().isoformat())
    p.add_argument("--notes-out")
    p.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("check", help="check that every file has the same version")
    c.add_argument("version", nargs="?")
    n = sub.add_parser("notes", help="print the changelog notes for a version")
    n.add_argument("version")
    sub.add_parser("current", help="print the current version")
    sub.add_parser("test-version", help="print a version for a test build")
    args = parser.parse_args(argv)

    try:
        if args.command == "prepare":
            version, notes = prepare(ROOT, args.bump, args.date, args.dry_run)
            if args.notes_out:
                Path(args.notes_out).write_text(notes + "\n", encoding="utf-8")
            _output(version)
            print(version)
        elif args.command == "check":
            if args.version:
                parse_version(args.version)
            version = check(ROOT, args.version)
            _output(version)
            print(f"All files say {version}")
        elif args.command == "notes":
            notes = release_notes(_read(ROOT, CHANGELOG), args.version)
            if not notes:
                raise ReleaseError(f"CHANGELOG.md has no notes for {args.version}")
            print(notes)
        elif args.command == "test-version":
            current = check(ROOT)
            print(test_version(current, is_released(current, ROOT), datetime.datetime.now()))
        else:
            print(versions()[APP])
    except ReleaseError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
