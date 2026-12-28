# Make a CV and rehearse an interview

Use a private folder outside this repository for your JSON input and output.
Install LibreOffice with Writer locally for CV export. The builder looks for
`soffice` or `libreoffice` on PATH, then standard Windows/macOS installations.
No cloud conversion or extra Python packages are required.

## Build a package

Use `python -m careerkit package.build --input PATH` with a JSON file like
this fictional example. Substitute the real local job ID and eligible fact IDs.
Omit `job_id` for a master CV.

```json
{
  "job_id": "role-1",
  "name": "Alex Reed",
  "headline": "Production planner",
  "contact": "alex@example.org",
  "sections": [
    {"title": "Experience", "facts": ["f1", "f2"]},
    {"title": "Education", "facts": ["f3"]}
  ],
  "answers": {"Availability": "Four weeks after accepting an offer"},
  "supporting_ids": ["f4"],
  "cover_letter": "Dear hiring team,\nI would like to discuss the planning role."
}
```

- The CV uses exact claim text in the order given. Use one ID per claim, once.
  Unconfirmed, unauthorized, expired or out-of-scope facts cannot be selected.
- The last three fields are optional. Use `supporting_ids` for additional evidence
  behind answers or the letter, not for material to print on the CV. Free text,
  including headings and answers, still requires human fact-checking.
- Every build creates a new `packages/` subfolder. Inspect both the editable
  Word CV and its PDF for layout, missing characters and accuracy. The builder
  checks Word text and basic PDF structure, not visual quality or truth.
- Keep `evidence.json` private: it contains source notes and file checksums.
  Never upload the entire folder. Building does not send anything.
  Correct the inputs and rebuild instead of editing a reviewed package.

## Prepare for an interview

After the application is recorded, run
`python -m careerkit interview.build --input PATH` with the same job ID:

```json
{
  "job_id": "role-1",
  "brief": "The panel will discuss scheduling across two production lines.",
  "qa": [{
    "question": "How did you plan shifts?",
    "answer": "I checked staffing against the production plan before publishing each rota.",
    "facts": ["f1"]
  }],
  "cheat_sheet": "Explain the rota example and the tradeoff between shifts.",
  "priority": true,
  "questions": ["Who approves changes after a rota is published?"],
  "plan_90_days": "Days 1–30: shadow planners. Days 31–60: test a handoff. Days 61–90: review results."
}
```

Each answer needs evidence IDs from this application. Check that they actually
support the answer. For standard interviews omit `priority`, `questions` and
`plan_90_days` together. Add a `debrief` string after the meeting or use the
generated prompts. Each build creates a separate `interviews/` folder with
Markdown notes and a private evidence file referencing the originals, which remain
unchanged. If the originals are missing, consult your own saved copies and prepare
manually; don't invent a submission record.
