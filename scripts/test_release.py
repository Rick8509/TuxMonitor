# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for scripts/release.py. Run with `make check` or `python3 -m unittest discover scripts`."""
import datetime
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402
from release import ReleaseError  # noqa: E402

CHANGELOG = """# Changelog

All notable changes to TuxMonitor are listed here.

## Unreleased

### Fixed
- A fix.

## 0.1.0 - 2026-12-04

The first version.
"""


class NextVersion(unittest.TestCase):
    def test_bumps(self):
        self.assertEqual(release.next_version("1.2.3", "patch"), "1.2.4")
        self.assertEqual(release.next_version("1.2.3", "minor"), "1.3.0")
        self.assertEqual(release.next_version("1.2.3", "major"), "2.0.0")
        self.assertEqual(release.next_version("1.2.3", "keep"), "1.2.3")
        self.assertEqual(release.next_version("1.2.3", "1.10.0"), "1.10.0")

    def test_test_builds(self):
        now = datetime.datetime(2026, 12, 12, 2, 5, 9)
        self.assertEqual(release.test_version("0.1.0", True, now), "0.1.1~test.20261212.020509")
        self.assertEqual(release.test_version("0.1.1", False, now), "0.1.1~test.20261212.020509")

    def test_refuses_older_or_malformed(self):
        for bad in ("1.2.2", "0.9.9", "1.2", "v1.2.4", "next"):
            with self.assertRaises(ReleaseError, msg=bad):
                release.next_version("1.2.3", bad)

    def test_explains_pre_release_versions(self):
        with self.assertRaisesRegex(ReleaseError, "Pre-release"):
            release.next_version("1.2.3", "2.0.0-beta.1")

    def test_compares_numerically(self):
        self.assertEqual(release.next_version("0.9.0", "0.10.0"), "0.10.0")


class Changelog(unittest.TestCase):
    def test_reads_notes(self):
        self.assertEqual(release.unreleased_notes(CHANGELOG), "### Fixed\n- A fix.")
        self.assertEqual(release.release_notes(CHANGELOG, "0.1.0"), "The first version.")
        self.assertIsNone(release.release_notes(CHANGELOG, "0.1.1"))

    def test_moves_notes_and_keeps_empty_unreleased(self):
        out = release.release_changelog(CHANGELOG, "0.1.1", "2026-12-24")
        self.assertIn("## Unreleased\n\n## 0.1.1 - 2026-12-24\n\n### Fixed\n- A fix.\n\n## 0.1.0 - 2026-12-04", out)
        self.assertEqual(release.unreleased_notes(out), "")
        self.assertEqual(release.release_notes(out, "0.1.0"), "The first version.")

    def test_first_release(self):
        first = "# Changelog\n\n## Unreleased\n\nThe first version.\n"
        out = release.release_changelog(first, "0.1.0", "2026-12-04")
        self.assertEqual(out, "# Changelog\n\n## Unreleased\n\n## 0.1.0 - 2026-12-04\n\nThe first version.\n")

    def test_reopens_unpublished_version(self):
        prepared = release.release_changelog(CHANGELOG, "0.1.1", "2026-12-24")
        newer = prepared.replace("## Unreleased\n", "## Unreleased\n\n- Another fix.\n")
        out = release.release_changelog(newer, "0.1.1", "2026-12-26", reopen=True)
        self.assertEqual(release.release_notes(out, "0.1.1"), "- Another fix.\n\n### Fixed\n- A fix.")
        self.assertIn("## 0.1.1 - 2026-12-26", out)
        self.assertNotIn("2026-12-24", out)
        self.assertEqual(release.unreleased_notes(out), "")
        # Re-opening without new notes only changes the date.
        again = release.release_changelog(out, "0.1.1", "2026-12-27", reopen=True)
        self.assertEqual(again, out.replace("2026-12-26", "2026-12-27"))

    def test_refuses_empty_or_existing(self):
        empty = release.release_changelog(CHANGELOG, "0.1.1", "2026-12-24")
        with self.assertRaisesRegex(ReleaseError, "Nothing to release"):
            release.release_changelog(empty, "0.1.2", "2026-12-25")
        with self.assertRaisesRegex(ReleaseError, "already has a section"):
            release.release_changelog(CHANGELOG, "0.1.0", "2026-12-25")


class Metainfo(unittest.TestCase):
    XML = ('<releases>\n    <release version="0.1.0" date="2026-12-04">\n'
           '      <url type="details">x</url>\n    </release>\n  </releases>\n')

    def test_adds_release_on_top(self):
        out = release.add_metainfo_release(self.XML, "0.1.1", "2026-12-24")
        self.assertTrue(out.startswith('<releases>\n    <release version="0.1.1" date="2026-12-24">'))
        self.assertIn('<release version="0.1.0" date="2026-12-04">', out)

    def test_updates_date_of_listed_version(self):
        out = release.add_metainfo_release(self.XML, "0.1.0", "2026-12-06")
        self.assertEqual(out.count("<release "), 1)
        self.assertIn('<release version="0.1.0" date="2026-12-06">', out)


class Files(unittest.TestCase):
    """prepare() and check() on a copy of the real files."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        for name in (release.APP, release.WIDGET, release.METAINFO, release.CHANGELOG):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(release.ROOT / name, self.root / name)
        self.current = release.check(self.root)

    def test_real_files_agree(self):
        self.assertEqual(set(release.versions(self.root).values()), {self.current})

    def test_prepare_changes_every_file(self):
        changelog = self.root / release.CHANGELOG
        changelog.write_text(changelog.read_text().replace("## Unreleased\n", "## Unreleased\n\n- Test line.\n", 1))
        version, notes = release.prepare(self.root, "minor", "2030-01-02")
        self.assertEqual(release.check(self.root, version), version)
        self.assertIn("- Test line.", notes)
        self.assertIn(f'"version-name": "{version}"', (self.root / release.WIDGET).read_text())
        self.assertIn(f'<release version="{version}" date="2030-01-02">', (self.root / release.METAINFO).read_text())

    def test_dry_run_changes_nothing(self):
        before = {n: (self.root / n).read_text() for n in (release.APP, release.WIDGET, release.METAINFO, release.CHANGELOG)}
        changelog = self.root / release.CHANGELOG
        changelog.write_text(changelog.read_text().replace("## Unreleased\n", "## Unreleased\n\n- Test line.\n", 1))
        before[release.CHANGELOG] = changelog.read_text()
        release.prepare(self.root, "patch", "2030-01-02", dry_run=True)
        self.assertEqual(before, {n: (self.root / n).read_text() for n in before})

    def test_check_finds_a_mismatch(self):
        widget = self.root / release.WIDGET
        widget.write_text(widget.read_text().replace(self.current, "9.9.9"))
        with self.assertRaisesRegex(ReleaseError, "extension/metadata.json has 9.9.9"):
            release.check(self.root)


if __name__ == "__main__":
    unittest.main()
