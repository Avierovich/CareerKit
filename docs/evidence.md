# Build a private career profile

Start with the work you want, then collect examples that support it. A search
preference is not a claim about your experience. No name, employer, profession,
language, location or qualification is assumed.

After initialization use `python -m careerkit ACTION --input PATH` with a
private JSON file, or pass `--input -` to read UTF-8 JSON from standard input.
For example, save this as a private input for `profile.set`:

```json
{"targets":["Scenic artist"],"locations":["Lyon"],"constraints":["Weekdays only"],"language":"fr"}
```

All four fields are optional. Updates replace only the supplied fields; use
an empty list for no constraints. `profile.get` with `{}` returns the choices.
Use `profile.interview` with `{}` to see the next questions; add
`{"job_id":"show-1"}` to include that application's issues. The host assistant
can ask them in the chosen language. Skip anything you don't want to disclose.

## Review one claim at a time

1. Give the assistant permission for **specific** sources, e.g. one résumé,
   selected portfolio entries or an interview in this chat. Ask it to show
   its proposed claims and source labels. It should ask what you personally
   did, when, what changed, how you know and what may be reused. Do not infer
   metrics, licenses, exact dates or personal details from adjacent facts.
2. Import the approved material for review with `fact.import`. CareerKit treats
   sources as labels. It does not open files, visit links or search an inbox.
   Keep labels short and traceable; don't include credentials or raw documents.
3. Inspect `fact.list` with `{}` (all scopes, including private claims) or
   `{"scope":"profile"}`. Show conflicting sources side by side. Ask which
   answer is correct, or leave both disputed. Never choose the latest
   document merely because it is newer.

Example `fact.import` input:

```json
{"facts":[
  {"id":"a","claim":"Joined the set crew in 2016","source":"CV, page 1","key":"crew.start"},
  {"id":"b","claim":"Joined the set crew in 2017","source":"Crew log, first entry","key":"crew.start"},
  {"id":"c","claim":"Painted three sets","source":"Interview, project 2","tags":["painting"]}
]}
```

Use the **same key** on mutually exclusive versions of one answer. Different
claim strings in the same scope and key trigger a dispute. Wording differences
can cause false alarms; unrelated keys and free text are not semantically
compared. Tags organize evidence; they are not proof. Imports must be pending
and duplicate IDs are rejected. For one claim, `fact.add` takes a single object
like one above; ID is optional and status defaults to pending.

| Action | Example JSON | Result |
| --- | --- | --- |
| `fact.confirm` | `{"id":"b"}` | Approve reuse and leave competing claims disputed. |
| `fact.confirm` | `{"id":"c","authorized":false}` | Accurate but private; also revokes prior reuse. |
| `fact.dispute` | `{"id":"b"}` | Suspend reuse until resolved. |
| `fact.expire` | `{"id":"c"}` | Retire permanently; add fresh evidence to replace it. |
| `fact.usable` | `{}` | Return only current, confirmed, authorized profile facts. |

An optional `expires` date (YYYY-MM-DD) is inclusive in the machine's local
calendar. Expired claims are excluded on read. A single `fact.add` with
`"status":"confirmed"` is equivalent to explicit approval for reuse unless
`"authorized":false`. Never set confirmed from unreviewed source text.
Approval to reuse in a draft does not authorize sending or uploading it.

## One application only

If an answer applies only to a particular vacancy, use its exact job ID in
`scope`. For example, after explicit approval use `fact.add`:

```json
{"scope":"show-1","key":"availability","claim":"Available in one week","source":"User, this application only","status":"confirmed"}
```

Check `fact.usable` with `{"job_id":"show-1"}`. The job answer replaces any
profile answer with that key for this job only. An unapproved or expired
override blocks fallback to the profile answer; get an explicit replacement.
Without a key an exception only adds evidence. The local Markdown export
includes search preferences and usable profile facts, not exceptions. Treat
it as a private snapshot; refresh it after edits or expiry. Previously
exported copies are not retroactively changed.
