# What is private

The software folder is for reusable code, fictional data and instructions. Personal records live in the user's private directory. Keep backups, exports and source documents away from Git, shared folders and public troubleshooting reports.

| Area | Contents |
|---|---|
| career.sqlite3 | Authoritative facts, references, search results, decisions, budget reservations, application history and activity |
| career.md | Readable profile snapshot; excludes one-off overrides |
| packages/ | Word and PDF files, evidence and any supplied answers and letter |
| interviews/ | Dated briefing versions, model answers and notes |
| applications.csv and activity.jsonl | Exported tracker and action names/times; use export to refresh |

This is ordinary local storage, not an encrypted vault. Use a private OS account and protect your disk and backups. Do not record passwords, API keys, sign-in links, access tokens, identity numbers or unneeded sensitive information. Use short source labels rather than copied documents. The CLI does not search personal folders or automatically open an inbox. Consent to draft is distinct from consent to upload. Previously disclosed data is not withdrawn by a local pause.

**Who sees what:** The host AI can process conversation content, tool output and selected sources. Use its own privacy controls. Search connectors should see only public criteria. The opt-in job.fetch reader contacts a public board using its board name, not a candidate profile. Employer forms may autosave. Inspect destinations and disclosures first. The author does not operate an intermediary, account or telemetry service.

## Optional GitHub support

The launcher saves your reminder preference in your private workspace. It survives CareerKit backup and restore. Setup never requests GitHub credentials, adds a star or checks whether you starred the project. Choosing to open GitHub sends your browser to the public repository without any profile or application data in the link.

The README's star count is an image hosted by Shields.io. Viewing the README may load that public image through your viewer or its image proxy. The badge URL contains no user identifier, and setup doesn't fetch the badge.

## Moving or recovering

1. Stop the host scheduler and pause active assistant work. Use `policy.pause` then `backup`. This leaves the old workspace paused, invalidates live reservations and saves a new **unencrypted private ZIP** in that workspace. Check the result before moving it. Never confuse this with the software release ZIP.
2. Transfer the private ZIP securely yourself. Back up original source documents, private user notes outside the managed folders and any independently kept files separately. The archive includes the database and tracked packages and interview notes, not browser sessions, host credentials, active grants, old backups, input files or folder-wide contents. Some stored application fields and evidence are personal.
3. Use the new installation with an **unused**, absolute private destination and a protected JSON input containing `{"archive":"ABSOLUTE_PATH_TO_PRIVATE_ZIP","trusted_local_backup":true}`. Use forward slashes in Windows JSON paths. Run `python -m careerkit restore --home NEW_PATH --input INPUT_PATH`. Only restore your own trusted archive. Never restore a stranger's backup.
4. Use that same home in both assistants. Check status, run export, compare counts, check files and review unknown outcomes against employer records. The restored copy starts paused and manual. Reconnect accounts and review any package again before use. Resume with `policy.resume` and `{"confirmed":true}` only once the old copy is stopped. Opt in to a schedule separately.
5. If the previous computer was lost, revoke access from the affected providers. There is no remote lock or automatic synchronization. Verify activity since the backup. If no backup exists, rebuild the historical record from receipts before enabling automation.

A damaged package blocks migration. Restore its original bytes from a trusted source first; never rewrite evidence or hashes to force success. Only the current database schema is supported. Incompatible future migrations must be tested separately.
