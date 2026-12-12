# Security

Print Series Generator composes G-code files on your computer. This page says
what it touches, what it does not protect against, and how to report a problem.

## Reporting a problem

Write to **celeautech.contact@gmail.com** (the contact of the [license](LICENSE)).
Please do not open a public issue for a vulnerability. Describe what you saw and
how to reproduce it, **without your real files or paths**: use made-up values.

## What the application does

* No network code, no telemetry, no account, no API key. The Documentation and
  Source code buttons only open your web browser.
* It reads the folder you select (and watches it for changes while it is open).
* It writes only what you ask for: `serie.csv`, the compiled G-code (one file
  or a split series), the production sheet, tagged copies in `tagged/`, and its
  own `settings.json` in your user configuration folder. Output files are
  written to a temporary file first and renamed when complete.
* Nothing in the repository or in the builds is specific to a user, a host or a
  machine. The traceability header of the output holds file names and SHA-256
  digests, never folder paths.

## What it does not protect against

* **The G-code is trusted.** The checks (tags, compatibility, commands inside a
  body, machine limits) read comments and a few commands; they are not a G-code
  simulation and cannot prove that a series is safe for your machine. Review the
  output and test a transition without a part before a production series.
* **The binaries are not signed** by Apple or Microsoft. Verify a download with
  `SHA256SUMS.txt` or the build provenance attestation (see the README).
* Anyone who can write to your source folder or to `settings.json` can change
  what gets generated.
