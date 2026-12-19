# Releasing TuxMonitor

A release runs on GitHub: no local build, no tags by hand. It takes three clicks and about 15 minutes, most of it waiting, plus one upload to extensions.gnome.org.

## How it fits together

```
 work ──push──▶ dev ──"Prepare Release"──▶ pull request "Release vX.Y.Z" ──merge──▶ main ──▶ GitHub Release vX.Y.Z
                 │                          (checks must be green)                          (.deb, .rpm, widget .zip)
                 └─ every push is tested (Checks)                                                    │
                                                                         you upload the .zip ──▶ extensions.gnome.org
```

- **`dev`** is where work happens and the repository's default branch. Every push and pull request runs **Checks** (`.github/workflows/checks.yml`), which also builds the packages and tries them on a clean Ubuntu and Fedora.
- **`main`** only receives releases. It's protected: changes only through a pull request whose checks are all green.
- **Prepare Release** (`.github/workflows/prepare-release.yml`) raises the version, moves the changelog notes under it, commits that to `dev` and opens the pull request into `main`.
- **Build and Publish** (`.github/workflows/build-publish.yml`) runs when that pull request is merged: it builds the files, tries the packages again, signs a record of the build, tags the version and publishes the GitHub Release.

## What a release contains

| File | For |
|---|---|
| `tuxmonitor_X.Y.Z_all.deb` | Ubuntu, Debian, Mint and others: the app and the widget, for everyone on the computer |
| `tuxmonitor-X.Y.Z-1.noarch.rpm` | Fedora: the same |
| `tuxmonitor@rick8509.github.io.shell-extension.zip` | The widget on its own, for extensions.gnome.org |
| `SHA256SUMS.txt` | Checksums of the three files |

GitHub adds the source code as `.zip` and `.tar.gz`; people on other Linux unpack it and run `./install.sh`.

## Release a new version

1. **Write the notes.** Every change people will notice should have a line under `## Unreleased` in `CHANGELOG.md` (on `dev`). Those lines become the release notes. The release refuses to start when that section is empty.
2. **Start it.** On GitHub: **Actions → Prepare Release → Run workflow**, choose the kind of version (see below), click **Run workflow**. After a minute there's a pull request **"Release vX.Y.Z"**.
3. **Publish it.** Open the pull request. If GitHub shows **Approve and run workflows**, click it: GitHub asks this for pull requests opened by a bot, and the checks only start after it. Wait until the checks are green (about 5 minutes), read the notes, and click **Merge pull request**. Watch **Actions → Build and Publish**: about 5 minutes later the release is on the [Releases page](https://github.com/Rick8509/TuxMonitor/releases).
4. **Upload the widget** to extensions.gnome.org (below).

To update your own computer, install the new `.deb` from the release.

### Which version?

| Choice | Example | Use it for |
|---|---|---|
| **patch** | 0.1.0 → 0.1.1 | Fixes only |
| **minor** | 0.1.1 → 0.2.0 | New features (with or without fixes) |
| **major** | 0.9.0 → 1.0.0 | A big milestone, or changes that break old settings or habits |
| **keep** | 0.1.0 → 0.1.0 | The very first release, or after closing a release pull request without merging it |
| exact version | 1.0.0 | When you want a specific number (must not be lower than the current one) |

Versions are always `X.Y.Z`. Pre-release versions like `1.0.0-beta.1` aren't used, because Linux package managers would sort them in the wrong order. To try the code before releasing it, make a test build (below).

### Trying the code before a release

`make test-build` builds a `.deb` of the current code in `dist/`, with a version such as `0.1.1~test.20261212.020509` (the date and time of the build).

1. Install it with `sudo apt install ./dist/<file>`.
2. Close TuxMonitor and open it again for the new app. Log out and back in for the new widget.

It replaces the installed TuxMonitor, and any newer test build or the next release replaces it. To see which one you have: `tuxmonitor --version`, or the **System** page. To go back to the last release, install its `.deb` with `sudo apt install --allow-downgrades ./<file>`.

Don't use `./install.sh` on a computer that has the `.deb`: its copy in your home folder hides the installed one.

## The widget on extensions.gnome.org

extensions.gnome.org is where most people find GNOME widgets, and its Extensions app and website install them in one click. Every upload is checked by a GNOME reviewer before it appears.

**The first time:**

1. Create an account at [extensions.gnome.org](https://extensions.gnome.org) and sign in. Your user name is shown as the author.
2. Download `tuxmonitor@rick8509.github.io.shell-extension.zip` from the release's *Assets*.
3. Go to [extensions.gnome.org/upload](https://extensions.gnome.org/upload/), choose the `.zip`, accept the terms and click **Upload**.
4. Wait for the review, usually a few days. You get an email. If the reviewer asks for changes, make them on `dev`, release a **patch** version and upload its `.zip`.
5. Once it's approved, open the widget's page there and add a screenshot (for example `docs/screenshots/dropdown.png`).

**Each new release:** steps 2 to 4 again. The site numbers uploads 1, 2, 3…; people see the version name (0.1.1) next to it.

Good to know:

- The review guidelines are at [gjs.guide](https://gjs.guide/extensions/review-guidelines/review-guidelines.html). Reviewers read the code and may ask you to explain parts of it. They reject extensions that look AI-generated, for example with unnecessary code, made-up functions or comments written for an AI, and expect the developer to understand every line.
- The site only accepts GNOME versions that are out. When a new GNOME comes out, try the widget on it first, then add its number to `shell-version` in `extension/metadata.json` and release a patch.
- People who install only the widget get a message with the address of this repository when they choose Open TuxMonitor in its right-click menu, since the app isn't there.

## Before you release

- [ ] The checks on `dev` are green (the badge in the README, or **Actions → Checks**).
- [ ] `CHANGELOG.md` has a line under `## Unreleased` for each change people will notice.
- [ ] If the look changed: new pictures in `docs/screenshots/` (they appear in the README and in software centres), without your computer's name or your own processes.
- [ ] For bigger releases: `make test-build`, install the `.deb` on your computer and try it.

## When something goes wrong

| What you see | What to do |
|---|---|
| Prepare Release fails with **"Nothing to release"** | Add lines under `## Unreleased` in `CHANGELOG.md` on `dev`, then run Prepare Release again. |
| Prepare Release fails with **"A release is already waiting"** | Merge that pull request, or close it and run Prepare Release again. |
| Prepare Release fails with **"was already released"** | That version exists. Choose patch, minor or major, or a higher exact version. |
| Prepare Release fails with **"GitHub Actions is not permitted to create or approve pull requests"** | **Settings → Actions → General → Workflow permissions**: tick **Allow GitHub Actions to create and approve pull requests**, save, run it again with **keep**. |
| A check fails on the release pull request | Fix it on `dev` and push. The pull request picks up the new commit and the checks run again. Merge when green. |
| The release pull request says **Merging is blocked** and no checks run | Look for **Approve and run workflows** on the pull request and click it. If there's no such button: **Actions → Checks → Run workflow** (from `dev`). |
| You want to change the notes before publishing | Edit `CHANGELOG.md` on `dev` (under the version's heading) and push. |
| You closed a release pull request and want to release later | The version was already raised on `dev`. Next time, run Prepare Release with **keep**: it re-uses that version and adds any newer notes to it. |
| **Build and Publish** failed (red X in Actions) | Nothing was published. Open the run to see which step failed. If GitHub had a hiccup, click **Re-run failed jobs**. If the code needs a fix: fix it on `dev`, then run Prepare Release with **patch**. |
| The release is published but has a bad bug | Fix it on `dev`, add a line to the changelog, run Prepare Release with **patch**. A published version is never changed or reused. |
| Need to publish again from `main` (e.g. after a GitHub outage) | **Actions → Build and Publish → Run workflow → Use workflow from: main**. It publishes only if the version isn't released yet. |
| extensions.gnome.org rejects the upload straight away | Read the message: usually `shell-version` lists a GNOME version that isn't out yet, or a file the site doesn't allow. Fix it on `dev` and release a patch. |

## Things to know

- **Everything on `dev` goes into the next release.** Keep `dev` releasable: finish bigger work on its own branch and merge it into `dev` when it's done.
- **Check names are part of `main`'s protection.** The three jobs of **Checks** (*Top bar widget…*, *App and installer…*, *Packages…*) must pass before merging. If you rename a job in `checks.yml`, update **Settings → Branches → main** too, or merging will wait forever for a check that no longer exists.
- **What a release changes in the repository:** `app/tuxmonitor/__init__.py`, `extension/metadata.json`, `data/io.github.Rick8509.TuxMonitor.metainfo.xml` and `CHANGELOG.md`. The checks fail if their versions ever disagree; `python3 scripts/release.py check` checks it by hand.
- **Dependency updates:** Dependabot opens a pull request into `dev` on Mondays when the GitHub Actions used here have updates. Merge it when its checks are green.
- **Checking a download:** every release has `SHA256SUMS.txt`, and each file can be verified with `gh attestation verify <file> --repo Rick8509/TuxMonitor`.

## Releasing by hand (only if GitHub Actions is unavailable)

```bash
git switch dev && git pull
python3 scripts/release.py prepare patch          # or minor / major / keep; prints the version
git commit -am "Release vX.Y.Z" && git push
# open and merge the pull request dev → main on GitHub, then:
git switch main && git pull
make packages                                     # needs rpmbuild for the .rpm (sudo apt install rpm)
gh release create vX.Y.Z dist/* --target main --title "TuxMonitor X.Y.Z" \
  --notes "$(python3 scripts/release.py notes X.Y.Z)"
```
