"""One opt-in local schedule. A claim consumes a slot, not authority to apply."""

from datetime import datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .store import now, put, required, setting


def _zone(name):
    if name == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Choose a valid IANA zone. Install local timezone data or use UTC.") from exc


def _configure(payload, stamp):
    zone = required(payload, "timezone")
    _zone(zone)
    times = payload.get("times")
    if (not isinstance(times, list) or not 1 <= len(times) <= 24 or any(
            not isinstance(t, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t)
            for t in times)):
        raise ValueError("Use 1–24 local times in HH:MM format.")
    width = payload.get("window_minutes")
    limit = payload.get("daily_limit")
    if type(width) is not int or not 1 <= width <= 120:
        raise ValueError("window_minutes must be an integer from 1 to 120.")
    if type(limit) is not int or not 1 <= limit <= len(times):
        raise ValueError("daily_limit must be an integer from 1 to the number of times.")
    minutes = sorted(int(t[:2]) * 60 + int(t[3:]) for t in times)
    if any(start + width > end for start, end in zip(minutes, minutes[1:] + [1440])):
        raise ValueError("Windows cannot overlap or cross midnight.")
    return {"owner": required(payload, "owner"), "timezone": zone, "times": sorted(times),
            "window_minutes": width, "daily_limit": limit, "since": stamp}


def _window(config, history, instant):
    zone = _zone(config["timezone"])
    local = instant.astimezone(zone)
    since = datetime.fromisoformat(config["since"])
    width = timedelta(minutes=config["window_minutes"])
    claimed = {item["slot"] for item in history}
    used = sum(datetime.fromisoformat(item["at"]).astimezone(zone).date() == local.date()
               for item in history)
    missed = []
    due = None
    for day in (local.date() - timedelta(days=1), local.date()):
        for clock in config["times"]:
            slot = f"{day}T{clock}"
            wall = datetime.fromisoformat(slot)
            # Use only the first occurrence of a repeated wall time. A time
            # skipped by a DST jump is never silently shifted to a later run.
            start = wall.replace(tzinfo=zone, fold=0).astimezone(timezone.utc)
            if start + width <= since:
                continue
            exists = start.astimezone(zone).replace(tzinfo=None) == wall
            if (exists and day == local.date() and start <= instant < start + width
                    and wall <= local.replace(tzinfo=None) < wall + width):
                due = slot
            elif slot not in claimed and wall <= local.replace(tzinfo=None):
                missed.append(slot)
    reason = "due"
    if due is None:
        reason = "outside_window"
    elif due in claimed:
        reason = "duplicate"
    elif used >= config["daily_limit"]:
        reason = "daily_limit"
    return {"local_time": local.isoformat(), "slot": due, "missed": missed,
            "claims_today": used, "reason": reason}


def dispatch(db, action, payload):
    """Caller holds the SQLite write transaction, including the read/check/write."""
    fields = {
        "schedule.status": set(),
        "schedule.configure": {"owner", "timezone", "times", "window_minutes", "daily_limit"},
        "schedule.claim": {"owner"},
        "schedule.disable": {"owner"},
    }
    if action not in fields or set(payload) != fields[action]:
        raise ValueError("Unknown schedule action or incorrect fields.")
    state = setting(db, "schedule", {})
    config = state.get("config")
    paused = setting(db, "policy")["paused"]
    stamp = now()
    instant = datetime.fromisoformat(stamp)
    history = [item for item in state.get("history", [])
               if datetime.fromisoformat(item["at"]) >= instant - timedelta(days=3)]
    if action == "schedule.configure":
        if paused or config:
            raise ValueError("Resume policy and disable any existing schedule before configuring.")
        config = _configure(payload, stamp)
        put(db, "schedule", {"config": config, "history": history})
    if not config:
        return {"enabled": False, "claimed": False, "reason": "paused" if paused else "disabled"}
    if action != "schedule.status" and required(payload, "owner") != config["owner"]:
        raise ValueError("Another owner controls this schedule.")
    if action == "schedule.disable":
        put(db, "schedule", {"history": history})
        return {"enabled": False, "claimed": False, "reason": "disabled"}
    result = {"enabled": True, "claimed": False, **config, **_window(config, history, instant)}
    if paused:
        result["reason"] = "paused"
    elif action == "schedule.claim" and result["reason"] == "due":
        history.append({"slot": result["slot"], "at": stamp})
        put(db, "schedule", {"config": config, "history": history})
        result.update(claimed=True, reason="claimed", claims_today=result["claims_today"] + 1)
    return result
