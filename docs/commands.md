# Command map

From the extracted project run `python3 -m careerkit ACTION` on macOS or `py -3 -m careerkit ACTION` on Windows. Replace ACTION with a name below. For structured input add `--input PATH` for a UTF-8 JSON object, or `--input -` for UTF-8 stdin. Empty input defaults to an empty object. No daemon. To use a dedicated absolute private directory outside any repository, set CAREERKIT_HOME in the session or add `--home PATH` **to every command**. Never pass personal answers inline or save them here.

| Actions | Purpose and inputs |
|---|---|
| doctor · demo | Check local capabilities; run a disposable fictional example |
| init · status · export | Initialize once; check for unresolved attempts; refresh local Markdown, CSV and activity log |
| support.dismiss | Disable the optional GitHub star reminder for this workspace. No input, account access or browser action. |
| profile.get · profile.set · profile.interview | [Set goals and ask focused questions](evidence.md). Include job_id to prioritize unresolved requirements |
| fact.add · fact.import · fact.confirm · fact.dispute · fact.expire · fact.list · fact.usable | [Review a claim](evidence.md); use usable, not list, to draft |
| search.start · search.reserve · search.complete · search.shortlist · search.report | [Source coverage and budgets](discovery.md) |
| job.import · job.fetch | [Manual import or opt-in public board read](feeds.md) |
| job.add · job.review · job.get · job.score · job.list | [Listings, aliases and evidence fit](discovery.md) |
| package.build · package.get · package.review | [Documents](documents.md); get takes {"package":"ID"}. [Review](applications.md) |
| policy.get · policy.set · policy.pause · policy.resume | [Scope, stop and revoke](applications.md) |
| apply.status · apply.reserve · apply.check · apply.commit · apply.cancel | [Single-use application protocol](applications.md) |
| outcome.record · outcome.history · outcome.report | [Evidence, receipts and results](outcomes.md) |
| interview.build | [Interview dossier](documents.md) with job_id and private notes |
| schedule.configure · schedule.status · schedule.claim · schedule.disable | [One optional host trigger](schedule.md) |
| backup · restore | [Private backup and replacement computer](privacy.md) |

If a command fails, check status and the affected job before retrying. Errors are not evidence that an external action failed. Never assume a second click is safe. Do not paste raw command output, logs or paths into public issues.

## Optional offline practice

Use a new disposable private folder (not a real profile), and pass its absolute path with --home on **every** command. Do not submit anything. Run init, then fact.add with examples/fact.json, job.add with examples/vacancy.json, package.build with examples/package.json and export. With LibreOffice installed, you should see Word and PDF versions of Alex Example's graduate CV. All examples are fictional. The shorter demo never writes to the active workspace.
