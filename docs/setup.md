# First run

**Use an extracted copy on your own computer, not a folder synced with another user.** The ZIP includes both sets of project instructions. Install only the assistant you prefer. Sign in yourself. You do not need Git, an AI API key, a hosted database or both clients.

```mermaid
flowchart LR
    Z[Extract full ZIP] --> A[Open project in one assistant]
    A --> D[Doctor and fictional demo]
    D --> W[Initialize private workspace]
    W --> P[Choose sources and confirm facts]
    P --> S[Rank first real job]
```

## macOS

1. Extract the ZIP in Finder, keeping the hidden folders. Install [Python 3.11 or later](https://www.python.org/downloads/macos/) if needed. Install [LibreOffice with Writer](https://www.libreoffice.org/download/download-libreoffice/) for Word and PDF generation. Launch Writer once yourself.
2. In Terminal, change to the extracted CareerKit folder. Run the following commands individually, or ask the assistant to do so:

```sh
python3 -m careerkit doctor
python3 -m careerkit demo
```

3. Check both skill counts show 12. For personal use run `python3 -m careerkit init`. The default workspace is `~/Library/Application Support/CareerKit`, outside the software folder. Grant your host access only to intended files and the private workspace if prompted.

## Windows

1. Use **Extract All** to a short local path, not inside OneDrive. Install [Python 3.11 or later](https://www.python.org/downloads/windows/) with the Python launcher and [LibreOffice with Writer](https://www.libreoffice.org/download/download-libreoffice/). Open PowerShell in the extracted folder.
2. Run individually (use `python` instead of `py -3` if that is the name of your Python 3.11+ install):

```powershell
py -3 -m careerkit doctor
py -3 -m careerkit demo
```

3. Windows may not have the local IANA time zone data needed for named time zones. Use UTC or install the optional data with `py -3 -m pip install tzdata` in the same Python environment. For personal use run `py -3 -m careerkit init`. The default is `%LOCALAPPDATA%\\CareerKit`. Use native Python and the same OS account in both clients. A separate Linux subsystem has different paths.

## Codex Desktop

Open the folder that contains AGENTS.md as the local project, not its parent. Start a new conversation: “Read AGENTS.md and use career-start. Show me the fictional demo before creating a personal profile.” If necessary point to `.agents/skills/career-start/SKILL.md`. Check that doctor, demo and each requested local capability work. A cloud-only task without access to the private workspace cannot take over local work.

## Claude Code

Open the project directory in a terminal, start `claude`, review project trust and ask “Use /career-start and run the fictional example first.” Check CLAUDE.md and `.claude/skills/career-start/SKILL.md` if discovery is unavailable. Use the same workspace as Codex. No key should be copied between accounts. Check permitted browser tools separately.

## First personal search

Confirm the profile location and current policy using status. Choose sources explicitly. Let the assistant extract draft claims, check dates, specify which can be reused and separate one-off answers. Start with a pasted job listing or a small permitted search. A cloud service sees the material you choose to put into its context. If the host cannot use a browser, it can still assess and prepare the files. You can submit yourself and import the receipt.

## Updates and removal

Stop scheduled host tasks and ongoing actions. Use [backup and restore](privacy.md) before changing versions. Extract the new release beside the old one; use a new private directory for migration. Check status, counts, files and unresolved jobs. Keep old sessions stopped. If the update fails before resuming, return to the old version and its paused workspace. Never reactivate an out-of-date copy after new activity without reconciliation.

To uninstall, stop tasks, disconnect optional services and remove the extracted software folder. Personal files remain in the private location shown by status. Review any backups before choosing to delete your own records separately.

## Troubleshooting

- Missing instructions: open the directory containing both host files. Missing folders often mean a partial copy. Extract the original ZIP.
- Conversion failure: install local Writer, close setup dialogs and verify doctor reports office:true. Do not upload to a public conversion tool.
- Access blocked: grant access only to the intended project and private location. Do not disable system protections or move personal data into the repository.
- Can't access a job board: mark the coverage incomplete. Use an authorized alternative, a public listing or a pasted description.
