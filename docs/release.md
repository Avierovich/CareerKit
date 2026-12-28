# Release candidate 0.1.0-rc3

This prerelease is a portable skill set with a local program, not a hosted bot. Original work: MIT, @Avierovich. Python and LibreOffice, AI assistants, optional time zone data and search providers are installed separately under their own terms. No provider code, accounts or sessions are included.

## Evidence so far

The suite uses fictional data, including local LibreOffice conversion, an application with a simulated receipt, migration and the first-run wizard. The installer tests build a release ZIP, extract it under a path containing spaces and punctuation and run the native launcher. They check cancellation, first use, reopening without overwriting a profile, and incomplete extraction. Other tests cover missing tools, a different database release and local-only onboarding.

The optional GitHub prompt tests use a simulated browser. They verify that only an explicit choice in an interactive session requests the public repository, opting out survives a backup and restore, and only the first verified local submission can return a reminder. No test signs in to GitHub or adds a star.

See the [Windows and macOS installer runs](https://github.com/Avierovich/CareerKit/actions/workflows/installer.yml) for the result on each commit. Runners without Writer or time zone data may skip those optional tests. Launching a script in a test is not a desktop double-click with download warnings, a live assistant session, a visit to a job board or a real application.

| Environment | Evidence | Still needed before claiming full support |
|---|---|---|
| macOS / Codex Desktop | Program tested locally and project skills validated | Fresh-user discovery, account and permitted browser handoff |
| macOS / Claude Code | Project files matched, independent instruction walkthrough | A real Claude Code project session and browser handoff |
| Windows / Codex Desktop | Windows launcher and offline tests in the workflow above | Fresh desktop sign-in, folder selection and browser handoff |
| Windows / Claude Code | Same launcher with optional Claude handoff | Live terminal session, sign-in and browser handoff |

## Run locally

From the project root with Python 3.11+, local LibreOffice Writer and time zone data available, run each command separately. Replace python with your platform's Python command. Poppler is optional for an extra text extraction check. No credentials are needed.

```text
python tools/mirror.py --check
python -m unittest discover -s tests -v
python -m careerkit demo
python tools/release.py
```

For every environment above, extract to a new path and use a new private temporary folder outside repositories. Open only one host. Ask it to run doctor, demo and the offline practice in [commands](commands.md). Verify the visible CV, correct task selection, stopping before disclosure and a simulated receipt. Switch hosts on the same computer. Verify the same job and receipt appear and neither attempts to apply. Test with permission to the private folder denied, without browser tools and without a model connection. Report every skip or unavailable capability; never use a real employer to test a submission.

## Prepare a local archive

Run `python tools/release.py --out PATH` with an empty destination outside the source folder. The check uses an explicit allowlist, checks selected text for common signs of private data and verifies the ZIP byte for byte. It sets the Mac launcher's executable bit and the Windows launcher's CRLF line endings. The GitHub test workflow is repository-only. The check does not inspect the identity or history of future commits, prove the absence of secrets, upload anything or authorize publication. Treat the ZIP as a review artifact. Never upload a private backup.

Before any public release, review the archive and its links manually, verify notices and contributor rights, compare the allowlist to the entire Git tree, review every commit and tag, and inspect the platform's automatic source archive before distributing links. Use only the agreed public handle and a verified account noreply address. Do not inherit personal Git history or global author settings. Do not attach application screenshots, diagnostic logs, test workspaces or private records. Confirm permission to publish separately.
