"""Recurring workflow scheduling with a small, well-tested cron evaluator.

Supported schedule types: hourly (at minute M), daily (HH:MM), weekly
(weekday + HH:MM), and custom 5-field cron expressions
(minute hour day month weekday). All times are interpreted in the
schedule's IANA timezone and stored in UTC (naive, like the rest of
the codebase).

Missed schedules fire at most once per schedule per pass — overdue
occurrences are skipped, never backfilled in a burst. Claiming is
atomic (``find_one_and_update``), so a restart never double-enqueues.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bson import ObjectId
from pymongo import ReturnDocument

from core.diff import utcnow
from core.recon.audit_logger import audit
from core.recon.models import (
    AUDIT_SCHEDULE_ENQUEUED, SCHEDULE_CRON, SCHEDULE_DAILY, SCHEDULE_HOURLY,
    SCHEDULE_TYPES, SCHEDULE_WEEKLY, TRIGGER_SCHEDULED,
)
from core.recon.store import WORKFLOW_SCHEDULES

log = logging.getLogger(__name__)

_FIELD_SPECS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6))


def _parse_field(field: str, lo: int, hi: int) -> frozenset[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise ValueError("empty cron list element")
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            try:
                step = int(step_text)
            except ValueError as exc:
                raise ValueError(f"invalid cron step {step_text!r}") from exc
            if step < 1:
                raise ValueError("cron step must be >= 1")
        if part in ("*", ""):
            start, end = lo, hi
        elif "-" in part:
            left, right = part.split("-", 1)
            try:
                start, end = int(left), int(right)
            except ValueError as exc:
                raise ValueError(f"invalid cron range {part!r}") from exc
        else:
            try:
                start = end = int(part)
            except ValueError as exc:
                raise ValueError(f"invalid cron value {part!r}") from exc
        if start < lo or end > hi or start > end:
            raise ValueError(f"cron value {part!r} out of bounds [{lo},{hi}]")
        values.update(range(start, end + 1, step))
    return frozenset(values)


def parse_cron(expression: str) -> tuple[frozenset, ...]:
    fields = (expression or "").split()
    if len(fields) != 5:
        raise ValueError("cron requires exactly 5 fields (minute hour day month weekday)")
    return tuple(_parse_field(field, lo, hi) for field, (lo, hi) in zip(fields, _FIELD_SPECS))


def _cron_next(fields: tuple[frozenset, ...], after_local: datetime) -> datetime | None:
    minutes, hours, days, months, weekdays = fields
    start = after_local.replace(second=0, microsecond=0) + timedelta(minutes=1)
    cursor = start
    for _ in range(366 * 6 * 24):  # cap at ~6 years, iterate day by day
        if cursor.month not in months:
            cursor = (cursor.replace(day=1) + timedelta(days=32)).replace(day=1, hour=0, minute=0)
            continue
        if cursor.day not in days or cursor.weekday() not in _cron_weekdays(weekdays):
            cursor = (cursor + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        for hour in sorted(h for h in hours if h >= cursor.hour):
            for minute in sorted(m for m in minutes if hour > cursor.hour or m >= cursor.minute):
                return cursor.replace(hour=hour, minute=minute, second=0, microsecond=0)
        cursor = (cursor + timedelta(days=1)).replace(hour=0, minute=0)
    return None


def _cron_weekdays(weekdays: frozenset[int]) -> set[int]:
    # cron: 0 and 7 are Sunday; datetime.weekday(): Monday=0 .. Sunday=6
    mapped = set()
    for value in weekdays:
        if value == 0 or value == 7:
            mapped.add(6)
        else:
            mapped.add(value - 1)
    return mapped


def validate_cron(expression: str) -> str | None:
    try:
        parse_cron(expression)
        return None
    except ValueError as exc:
        return str(exc)


def compute_next_run(schedule: dict, after: datetime | None = None) -> datetime | None:
    """Next UTC fire time (naive) strictly after ``after`` for this schedule."""
    after = after or utcnow()
    try:
        tz = ZoneInfo(schedule.get("timezone") or "UTC")
    except Exception:  # noqa: BLE001 - invalid tz fails closed to UTC
        tz = ZoneInfo("UTC")
    local_after = after.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).replace(tzinfo=None)

    schedule_type = schedule.get("schedule_type")
    if schedule_type == SCHEDULE_HOURLY:
        minute = int(schedule.get("minute", 0))
        candidate = local_after.replace(minute=minute, second=0, microsecond=0)
        if candidate <= local_after:
            candidate += timedelta(hours=1)
        local_next = candidate
    elif schedule_type == SCHEDULE_DAILY:
        local_next = _daily_next(local_after, schedule, weekday=None)
    elif schedule_type == SCHEDULE_WEEKLY:
        weekday = int(schedule.get("day_of_week", 0))
        local_next = _daily_next(local_after, schedule, weekday=weekday)
    elif schedule_type == SCHEDULE_CRON:
        error = validate_cron(schedule.get("cron") or "")
        if error:
            return None
        local_next = _cron_next(parse_cron(schedule["cron"]), local_after)
    else:
        return None
    if local_next is None:
        return None
    return local_next.replace(tzinfo=tz).astimezone(ZoneInfo("UTC"))


def _daily_next(after_local: datetime, schedule: dict, weekday: int | None) -> datetime | None:
    hour = int(schedule.get("hour", 6))
    minute = int(schedule.get("minute", 0))
    cursor = after_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    for _ in range(0, 370):
        if weekday is None or cursor.weekday() == weekday:
            if cursor > after_local:
                return cursor
        cursor += timedelta(days=1)
    return None


def due_schedules(db, now: datetime | None = None) -> list[dict]:
    """Atomically claim due schedules and compute their next occurrence."""
    now = now or utcnow()
    claimed = []
    candidates = list(db[WORKFLOW_SCHEDULES].find(
        {"enabled": True, "next_run_at": {"$lte": now}}).limit(20))
    for schedule in candidates:
        next_run = compute_next_run(schedule, now)
        update = {"$set": {"next_run_at": next_run, "updated_at": now,
                           "last_due_at": schedule.get("next_run_at")}}
        claimed_doc = db[WORKFLOW_SCHEDULES].find_one_and_update(
            {"_id": schedule["_id"], "enabled": True, "next_run_at": schedule.get("next_run_at")},
            update, return_document=ReturnDocument.AFTER)
        if claimed_doc is None:
            continue  # another worker claimed it first
        claimed_doc["scheduled_for"] = schedule.get("next_run_at")
        claimed.append(claimed_doc)
    return claimed


def enqueue_due(db, engine, now: datetime | None = None) -> list[dict]:
    """Claim due schedules and enqueue runs (idempotent per occurrence)."""
    from core.recon.workflow_manager import WorkflowError, enqueue_run

    now = now or utcnow()
    created = []
    for schedule in due_schedules(db, now):
        scheduled_for = schedule.get("scheduled_for") or now
        key = f"schedule:{schedule['_id']}:{scheduled_for:%Y%m%dT%H%M}"
        try:
            run = enqueue_run(
                db, schedule.get("workflow_id"),
                program_id=schedule.get("program_id"),
                owner=schedule.get("owner") or "scheduler",
                trigger=TRIGGER_SCHEDULED,
                scheduled_for=scheduled_for,
                idempotency_key=key,
                actor="scheduler",
            )
        except WorkflowError as exc:
            log.warning("schedule %s could not be enqueued: %s", schedule.get("_id"), exc)
            audit(db, AUDIT_SCHEDULE_ENQUEUED, workflow_id=schedule.get("workflow_id"),
                  program_id=schedule.get("program_id"), actor="scheduler",
                  decision="REJECTED", details={"reason": str(exc)})
            continue
        db[WORKFLOW_SCHEDULES].update_one(
            {"_id": schedule["_id"]},
            {"$set": {"last_enqueued_at": now, "last_run_id": run.get("_id")}})
        audit(db, AUDIT_SCHEDULE_ENQUEUED, run_id=run.get("_id"),
              workflow_id=schedule.get("workflow_id"),
              program_id=schedule.get("program_id"), actor="scheduler",
              decision="ENQUEUED", details={"scheduled_for": str(scheduled_for)})
        created.append(run)
    return created


def create_schedule(db, *, workflow_id, program_id, schedule_type, actor: str = "system",
                    timezone: str = "UTC", hour: int = 6, minute: int = 0,
                    day_of_week: int = 0, cron: str | None = None,
                    owner: str | None = None, now: datetime | None = None) -> dict:
    from core.recon.workflow_manager import get_definition

    if schedule_type not in SCHEDULE_TYPES:
        raise ValueError(f"schedule_type must be one of {', '.join(SCHEDULE_TYPES)}")
    try:
        ZoneInfo(timezone)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"unknown timezone {timezone!r}") from exc
    if not (0 <= int(hour) <= 23 and 0 <= int(minute) <= 59):
        raise ValueError("hour must be 0..23 and minute 0..59")
    if schedule_type == SCHEDULE_WEEKLY and not (0 <= int(day_of_week) <= 6):
        raise ValueError("day_of_week must be 0..6 (Monday=0)")
    if schedule_type == SCHEDULE_CRON:
        error = validate_cron(cron or "")
        if error:
            raise ValueError(f"invalid cron expression: {error}")

    definition = get_definition(db, workflow_id)
    if definition is None:
        raise ValueError("workflow not found")

    now = now or utcnow()
    doc = {
        "workflow_id": definition["_id"],
        "workflow_key": definition.get("builtin_key") or definition.get("key"),
        "workflow_name": definition.get("name"),
        "program_id": _oid(program_id) if program_id is not None else None,
        "owner": owner or actor,
        "schedule_type": schedule_type,
        "timezone": timezone,
        "hour": int(hour), "minute": int(minute),
        "day_of_week": int(day_of_week),
        "cron": cron if schedule_type == SCHEDULE_CRON else None,
        "enabled": True,
        "created_at": now, "updated_at": now,
        "created_by": actor,
    }
    doc["next_run_at"] = compute_next_run(doc, now)
    try:
        result = db[WORKFLOW_SCHEDULES].insert_one(doc)
    except Exception as exc:  # unique workflow+program pair
        raise ValueError("a schedule already exists for this workflow and program") from exc
    doc["_id"] = result.inserted_id
    return doc


def pause_schedule(db, schedule_id) -> bool:
    return _set_enabled(db, schedule_id, False)


def resume_schedule(db, schedule_id) -> bool:
    return _set_enabled(db, schedule_id, True)


def _set_enabled(db, schedule_id, enabled: bool) -> bool:
    now = utcnow()
    result = db[WORKFLOW_SCHEDULES].update_one(
        {"_id": _oid(schedule_id)},
        {"$set": {"enabled": bool(enabled), "updated_at": now,
                  **({"next_run_at": compute_next_run(
                      db[WORKFLOW_SCHEDULES].find_one({"_id": _oid(schedule_id)}) or {}, now)}
                     if enabled else {})}})
    return result.modified_count > 0


def _oid(value):
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(str(value))
    except Exception:  # noqa: BLE001
        return value
