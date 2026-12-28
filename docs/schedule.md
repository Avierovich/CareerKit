# Optional scheduled check-ins

Scheduling starts **off**. CareerKit does not register background tasks, wake a
computer or contact a service. A schedule only lets one cooperating host claim
one check-in per window. It doesn't authorize applications, paid searches or
messages. The owner is a coordination label, not a password or access control.

## Configure one host

1. Choose one computer or assistant with access to the **same private workspace**
   and working Python installation. Confirm its clock is correct. Stop competing
   tasks before enabling a schedule.
2. Place these example inputs in private files outside the repository. Adjust the
   timezone, times and limits to your needs. Use an IANA timezone supported by
   the computer, or `UTC` if timezone data is unavailable.

`schedule.json`:

```json
{
  "owner": "my-desktop",
  "timezone": "Europe/Lisbon",
  "times": ["08:30", "13:00", "17:30"],
  "window_minutes": 20,
  "daily_limit": 2
}
```

`owner.json`:

```json
{"owner":"my-desktop"}
```

Run these from the CareerKit directory, replacing the file arguments with your
private paths. Use the same explicit `--home` on every command if you chose a
custom workspace.

```sh
python -m careerkit schedule.configure --input schedule.json
python -m careerkit schedule.status
```

There can be 1–24 distinct daily start times, with equal windows of 1–120
minutes that don't overlap or run past midnight. In this example a trigger at
08:49 can claim the first window; 08:50 is too late. The daily limit counts
**claims**, not applications, and resets at local midnight. The third window is
available only if an earlier one went unclaimed.

## Connect the trigger yourself

In your chosen scheduler or assistant, create **one** recurring task. Set the
working directory to CareerKit and use absolute paths to Python and the input
file. For this example, run every ten minutes, with overlapping runs disabled.
Use the following instructions:

> Run `python -m careerkit schedule.claim --input owner.json`. Stop on error,
> missing output or any result except JSON with `claimed: true`. If claimed,
> prepare one local review of the saved shortlist, then report what needs my
> attention. Do not submit, contact anyone, or start additional tasks.

A shell timer alone only records a claim. Connect an available assistant or
local review script **before** starting the timer. Test with `schedule.status`
first: a real claim consumes the slot even if the follow-up fails. Claiming does
not cancel work already running or ensure the assistant stays online.

## Missed runs and stopping

`schedule.status` reports the local clock, due slot, claims today and missed
windows for today and yesterday under the current configuration. Missed means
unclaimed, **not** that a search or application failed. A sleeping device,
unavailable assistant or slow trigger may miss a window. There is no automatic
catch-up. A skipped daylight-saving time is missed; repeated times run at most
once, in the first occurrence.

Stop the external task first, then run
`python -m careerkit schedule.disable --input owner.json`. Disable before
switching owner or changing times. `policy.pause` also clears the configuration;
resuming policy does not restart the schedule. Recent claims remain recorded
to prevent replays after reconfiguration.
