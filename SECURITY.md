# Security policy

TuxMonitor can end, kill and stop processes, and asks for your password (through `pkexec`) to do that for processes that aren't yours, so security reports are very welcome.

## Supported versions

Only the [latest release](https://github.com/Rick8509/TuxMonitor/releases/latest) gets security fixes. A fix goes into the `dev` branch first and comes out as a new release (usually a patch version such as 0.1.1).

## Reporting a problem

**Please don't open a public issue.** Report it privately instead:

1. Go to the [Security tab](https://github.com/Rick8509/TuxMonitor/security) of this repository.
2. Click **Report a vulnerability** and describe the problem.

Helpful details: the TuxMonitor version (`tuxmonitor --version`), your Linux distribution and GNOME version, the steps to reproduce, and what an attacker could do. Never include passwords or tokens.

You'll get an answer as soon as possible, usually within a week. Once a fix is out, the report is published as a security advisory, with credit to you if you'd like.

## Scope

Examples of what counts: running something as administrator without asking for the password, acting on a different process than the one you chose, and the top bar widget or the app running code from files or process names it reads.
