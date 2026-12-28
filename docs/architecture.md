# Architecture and skills

```mermaid
flowchart TB
    subgraph Software["Shared software · no applicant records"]
      SK["12 skill definitions"] --> CX["Codex project"]
      SK --> CL["Claude Code project"]
    end
    CX --> K["Local coordinator"]
    CL --> K
    T["One optional host schedule"] --> K
    K --> D["Discovery and evidence matching"]
    D --> R["Reviewed documents"]
    R --> G{"Current permission, identity and file match?"}
    G -->|No| H["Hold the affected job"]
    G -->|Yes| B["Authorized host or applicant uses employer portal"]
    B -->|Uncertain| H
    B -->|Verified| E["Record milestone"]
    E --> L["Compare outcomes and prepare interviews"]
    L -->|Suggestions, subject to review| K
    subgraph Private["Private, outside the software folder"]
      DB[("SQLite: facts, roles, review, permissions, attempts, history")]
      F["CVs, evidence, interview notes, exports"]
    end
    K <--> DB
    K <--> F
    E --> DB
```

The same Python command runs on demand from either project. SQLite serializes state changes. One attempt per job, one active schedule owner, no central server. Both clients must point at the **same** local folder. A different computer or OS account cannot see this state. No remote kill switch or cross-device sync exists. The assistant and browser are outside the database transaction; follow the [application protocol](applications.md) before each disclosure.

## Use a skill by asking normally

| Skill | Example request |
|---|---|
| career-guide | Show my pending work and resume the identified application. |
| career-start | Interview me using two selected CVs and this certificate. |
| career-find | Look for part-time roles posted since Monday. Report sources you couldn't verify. |
| career-fit | Assess this opening; distinguish missing evidence from an actual gap. |
| career-pay | Compare the annual base salary to local roles with similar scope. |
| career-tailor | Create a master CV for my new field and a second, tailored version. |
| career-review | Independently check this priority application, especially the evidence. |
| career-linkedin | Prepare the selected Easy Apply job under my current permissions. |
| career-portal | Resume this employer form and verify the parsed dates. |
| career-track | Reconcile these selected receipts with my records. |
| career-learn | Which sources resulted in interviews? Show sample sizes. |
| career-interview | Build my next-round dossier and ask one question at a time. |

Project discovery uses `AGENTS.md` and `.agents/skills` for Codex and `CLAUDE.md` and `.claude/skills` for Claude Code. If automatic discovery is missing, request the matching local SKILL.md explicitly. The two trees are materialized copies, not symbolic links. They have no effect outside the project. Maintainers edit the Codex source and run `python tools/mirror.py`. See [OpenAI's skill guide](https://developers.openai.com/codex/skills/) and [Anthropic's skill guide](https://code.claude.com/docs/en/skills).

## Ownership and information flow

- The operating system handles file access. The assistant uses only authorized sources and selects the minimum relevant evidence. Public searches need role criteria, not the career KB.
- The local coordinator writes the single source of truth. It does not train a model. Reports suggest experiments; only a user's decision updates reusable facts or authority.
- The profile and job ID define which facts are reusable. A confirmed salary for one employer is not permission to use it elsewhere. An urgent job changes the queue, never its permissions.
- The portal can save details before submission. The host checks the destination and fields before filling. A consumed click instruction leaves an unknown result until there is proof. This is duplicate protection for cooperating assistants, not control over other software or a promise that every site will work.
