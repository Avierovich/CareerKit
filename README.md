# CareerKit

[![Star CareerKit on GitHub](https://img.shields.io/github/stars/Avierovich/CareerKit?style=social)](https://github.com/Avierovich/CareerKit)

**One private job search on your computer. Bring your own Claude Code or Codex Desktop account.**

CareerKit helps you build a career profile, find relevant jobs, prepare a tailored CV, keep track of applications and practise for interviews. Your profession, country, qualifications and pay expectations start blank. The assistant asks about the evidence you choose to provide.

**Release candidate · 0.1.0-rc3 · MIT · @Avierovich.** Check [test coverage and limitations](docs/release.md) before enabling automatic submissions. No web account or key is provided by this project.

[Download CareerKit for Windows and macOS](https://github.com/Avierovich/CareerKit/releases/download/v0.1.0-rc3/CareerKit-0.1.0-rc3.zip) · [Setup instructions](docs/setup.md) · [Privacy guide](docs/privacy.md)

## Start here

1. Extract the full ZIP. On **macOS**, double-click `Start Here.command`. On **Windows**, double-click `Start Here.cmd`. You need Python 3.11 or newer. The launcher explains what's missing; it doesn't install other software.
2. Try the offline demo. Press Enter to finish without saving a profile, or type `y` to create a private workspace. No automatic applications or schedules are enabled.
3. Pick Codex Desktop or Claude Code and use the starter prompt, or choose **3** to enter goals locally without AI. You can skip every question.

Already using rc1 or rc2? [Back up and restore into a new private folder](docs/privacy.md) before switching versions. The launcher never upgrades an old database in place.

## Agent architecture

Point Codex Desktop and Claude Code at the same private workspace on your computer. You can then start an application in one and pick it up in the other.

```mermaid
flowchart TB
    accTitle: CareerKit agent architecture
    accDescr: Codex Desktop and Claude Code use the same skills and local coordinator. It matches listings to private evidence and checks authorization before an application. Confirmed outcomes return to the workspace. Uncertain results block retries.

    codex["Codex Desktop"] --> skills["12 shared skills"]
    claude["Claude Code"] --> skills
    skills --> core
    sources["Job boards and<br/>employer feeds"] -->|Listings| core

    subgraph device["On your computer"]
        core["CareerKit coordinator<br/>Match roles and tailor CVs"] <--> records[("Private workspace<br/>Career facts, CVs<br/>and history")]
        core --> gate{"Evidence, permission<br/>and duplicate checks<br/>passed?"}
        gate -->|No| hold["Pause for review"]
    end

    gate -->|Yes| portal["You or your assistant<br/>submit on the job site"]
    portal -->|Uncertain result| check["Verify before retrying"]
    portal -->|Verified receipt| records

    classDef primary fill:#17496b,stroke:#378ab4,color:#fff
    classDef local fill:#11594b,stroke:#39977f,color:#fff
    class core primary
    class records local
```

The local program never clicks Submit. If the employer site times out, both assistants hold that application until you can verify what happened.

[Explore the 12 skills, interview preparation and feedback loop →](docs/architecture.md)

## Your first search

Open the extracted project in [Codex Desktop](https://learn.chatgpt.com/docs/app) or [Claude Code](https://code.claude.com/docs/en/setup). You only need one. Sign in yourself and share only documents you want that assistant to process.

Once you've reviewed your profile, try **“Find recent roles in my target market. Explain your coverage, the match and evidence gaps. Don't apply.”** For an application, name the role and the scope. Always inspect your first package.

## Who pays for AI?

CareerKit itself runs no language model and calls no LLM API. The AI work runs in **your own assistant session** using its configured model and usage plan. These [Codex sign-in options](https://developers.openai.com/codex/auth/) and [Claude Code usage options](https://code.claude.com/docs/en/costs) belong to the host. A subscription can have limits. Your own metered API, search provider, add-on or organizational account may incur charges. Nothing is billed through the author. Local commands don't need an AI subscription. No bundled model, independent arbitrary model endpoint or token meter is implied.

## What works where?

| Need | Local program | Your assistant or other tools |
|---|---|---|
| Build your profile | Conflicts, scope, expiry, Markdown knowledge base | Review selected sources and interview you |
| Discover jobs | Import listings, optionally read public Greenhouse and Lever feeds, match evidence, deduplicate and budget provider attempts | Permitted search connectors, job boards and browser; check completeness |
| Tailor | Versioned Word and PDF CVs via local LibreOffice; saved answers and letter | Analyse the role, write and check claims, inspect layout |
| Apply | Check permission, reserve the job, prevent repeated attempts and reconcile receipts | Signed-in, permitted browser tools or your own manual action |
| Improve | Export tracker, measure outcomes, make interview folders | Review messages with permission, research, practise and adapt |

A local database is not an offline AI guarantee. Selected information may reach your AI provider, other connected services or employers. Read [privacy and backups](docs/privacy.md). No automatic submissions or scheduled searches are enabled when you install.

## Guides

- [Setup, upgrades and removal](docs/setup.md) · [Architecture and 12 skills](docs/architecture.md) · [Command map](docs/commands.md)
- [Personal evidence](docs/evidence.md) · [Search](docs/discovery.md) · [Public feeds](docs/feeds.md) · [CV and interview preparation](docs/documents.md)
- [Application safeguards](docs/applications.md) · [Optional schedules](docs/schedule.md) · [Results and learning](docs/outcomes.md)
- [Testing and release](docs/release.md) · [MIT licence](LICENSE)

Never include a real application, personal records, generated files, tokens or sign-in details in a public issue. Reproduce problems using fictional examples only.
