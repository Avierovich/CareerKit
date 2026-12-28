# First run

**Use an extracted copy on your own computer, not a folder synced with another user.** The ZIP includes both sets of project instructions. Install only the assistant you prefer. Sign in yourself. You do not need Git, an AI API key, a hosted database or both clients.

```mermaid
flowchart LR
    Z[Extract full ZIP] --> A[Double-click Start Here]
    A --> D[Checks and fictional demo]
    D -->|Opt in| W[Create a private workspace]
    D -->|Decline| X[Exit without a profile]
    W --> P[Set goals locally or in an assistant]
    P --> S[Rank first real job]
```

## One-click setup

Download **CareerKit-0.1.0-rc3.zip** from the [release page](https://github.com/Avierovich/CareerKit/releases/tag/v0.1.0-rc3), not GitHub's automatically generated source code archives. If you're upgrading from rc1 or rc2, follow the backup steps below first.

| Computer | Extract first | Double-click inside the extracted folder |
|---|---|---|
| Mac | Open the ZIP in Finder | `Start Here.command` |
| Windows | Right-click the ZIP and choose **Extract All** | `Start Here.cmd` |

The setup window checks Python 3.11+, SQLite, both sets of 12 skills and optional LibreOffice. It runs a temporary example that recognizes two links to the same job. If Python is missing, install it using the appropriate link below and reopen Start Here. The launcher doesn't install third-party software, change system settings or need administrator access.

- **Just looking?** Press Enter at the workspace question to stop. The demo uses fictional data and leaves no applicant profile.
- **First setup:** Check the private path and type `y` to create a database, a Markdown career profile, an application tracker and an activity log. These files are outside the software folder and are not encrypted. To choose a different location, set `CAREERKIT_HOME` to an absolute, empty, private folder outside Git before starting setup. Use that same setting in every assistant session.
- **Next step:** Choose **1** for Codex Desktop or **2** for Claude Code. Setup checks common installation locations, not your sign-in status. It tries to open the selected client or gives manual instructions. Open the extracted project if prompted and paste the starter prompt yourself. Only share data you're comfortable sending to that provider.
- **No AI yet?** Choose **3** when creating a workspace to enter a role, location and language locally. Nothing is saved to your profile until you confirm. Or press Enter to finish. Reopening setup leaves an existing workspace alone.

If your computer blocks an unsigned script, don't disable its protections. Verify the download source and use the manual steps below if permitted. If the launcher can't find an installed Python on Windows, check `py -3 --version` or `python --version` in a new terminal. You can also run `python -m careerkit.setup` with your Python 3.11+ command from the extracted project.

### Optional GitHub star

When you create a workspace interactively, the launcher asks once if you'd like to support CareerKit. This is separate from choosing an assistant. Reopening the launcher won't repeat the question.

- **1 — Open GitHub:** Opens the repository in your browser. Click **Star** there if you want to. No further reminder.
- **2 or Enter — Maybe later:** Get one text link with the first verified receipt for an application submitted through CareerKit. The reminder doesn't open a browser.
- **3 — Don't ask again:** Skip the reminder too.

All features work without a star or a GitHub account. Redirected input cannot open the repository.

## Manual setup: macOS

1. Extract the ZIP in Finder, keeping the hidden folders. Install [Python 3.11 or later](https://www.python.org/downloads/macos/) if needed. Install [LibreOffice with Writer](https://www.libreoffice.org/download/download-libreoffice/) for Word and PDF generation. Launch Writer once yourself.
2. In Terminal, change to the extracted CareerKit folder. Run the following commands individually, or ask the assistant to do so:

```sh
python3 -m careerkit doctor
python3 -m careerkit demo
```

3. Check both skill counts show 12. For personal use run `python3 -m careerkit init`. The default workspace is `~/Library/Application Support/CareerKit`, outside the software folder. Grant your host access only to intended files and the private workspace if prompted.

## Manual setup: Windows

1. Use **Extract All** to a short local path, not inside OneDrive. Install [Python 3.11 or later](https://www.python.org/downloads/windows/) with the Python launcher and [LibreOffice with Writer](https://www.libreoffice.org/download/download-libreoffice/). Open PowerShell in the extracted folder.
2. Run individually (use `python` instead of `py -3` if that is the name of your Python 3.11+ install):

```powershell
py -3 -m careerkit doctor
py -3 -m careerkit demo
```

3. Windows may not have the local IANA time zone data needed for named time zones. Use UTC or install the optional data with `py -3 -m pip install tzdata` in the same Python environment. For personal use run `py -3 -m careerkit init`. The default is `%LOCALAPPDATA%\CareerKit`. Use native Python and the same OS account in both clients. A separate Linux subsystem has different paths.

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
