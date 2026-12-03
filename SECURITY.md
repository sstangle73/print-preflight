# Security

## Reporting a vulnerability

Please report a security problem privately, not in a public issue. This project lives on [GitLab](https://gitlab.com/sstangle73/print-preflight) and is mirrored to GitHub, and either route works:
- **[Report a vulnerability](https://github.com/sstangle73/print-preflight/security/advisories/new)** on the GitHub mirror's *Security* tab, or
- a [GitLab issue](https://gitlab.com/sstangle73/print-preflight/-/issues/new) marked **confidential**.

Only you and the maintainer see either one. Say what you can of:
- the version or commit, and the printer and slicer the file came from;
- how to reproduce it (a .gcode.3mf that shows it, or how to make one);
- what someone could do with it.

## What happens next

- You'll hear back within 7 days.
- Once it's confirmed, it gets fixed and the fix is described in the release, crediting you unless you'd rather not be named.
- Please keep it private until a fix is out, or for 90 days after your report, whichever comes first.

This is a one-person project, and reports aren't paid.

## Supported versions

Only the latest `main` gets fixes.

## What's in scope

- **The checks:** a sliced file that would harm a printer configured here but passes `check`, such as a file for another printer that reads as yours, or G-code that changes after the check and still matches its record.
- **The card:** a card that shows a different file than the one that passed, or a Bambuddy library file accepted as the checked one when it isn't.
- **Reading files:** a .gcode.3mf that makes `check` or `card` write outside the output and records folders, or run code.

Out of scope: getting around the Claude Code gate with commands written to evade it. The README says it's a guard against mistakes, not a security boundary. Also out: anything done in Bambuddy's own web page, the printer's firmware, and denial of service with a huge file.
