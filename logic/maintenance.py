"""
Business logic: the downtime planner.

Given how long the work takes, which app it affects and the date it must be done by,
this module looks at candidate time slots and recommends the windows that disrupt the
business the least.
"""
from datetime import datetime, time, timedelta, timezone

# A construction company's working hours: crews and the office start early.
BUSINESS_DAYS = {0, 1, 2, 3, 4}           # Monday to Friday
BUSINESS_START_HOUR = 6                   # 6 AM
BUSINESS_END_HOUR = 18                    # 6 PM
CANDIDATE_START_HOURS = (6, 12, 18, 20, 22)
MIN_BUFFER_DAYS = 2                       # leave time to roll back before the deadline
MAX_SEARCH_DAYS = 45


def overlaps(start_a, end_a, start_b, end_b):
    """True if two time ranges overlap at all."""
    return start_a < end_b and start_b < end_a


def business_hours_overlap(start, end):
    """Count how many hours of the window fall inside business hours (in 30-minute steps)."""
    hours = 0.0
    cursor = start
    while cursor < end:
        step_end = min(cursor + timedelta(minutes=30), end)
        if cursor.weekday() in BUSINESS_DAYS and BUSINESS_START_HOUR <= cursor.hour < BUSINESS_END_HOUR:
            hours += (step_end - cursor).total_seconds() / 3600
        cursor = step_end
    return hours


def suggest_windows(duration_hours, earliest, deadline, users_count, existing, now=None, limit=3):
    """
    Score every candidate slot between `earliest` and the day before `deadline`, then
    return the `limit` lowest-impact options (at most one per day, so they differ).

    Lower penalty = better window. Penalties come from:
      * hours that fall in business hours, weighted by how many users are affected
      * finishing too close to the deadline (no time to roll back)
      * later dates (a small push to get it done sooner)
    Slots that overlap already-scheduled maintenance are skipped entirely.
    """
    now = now or datetime.now()
    duration = timedelta(hours=duration_hours)
    impact_per_hour = 10 + users_count / 10
    last_day = min(deadline - timedelta(days=1), earliest + timedelta(days=MAX_SEARCH_DAYS))

    candidates = []
    conflicts = 0
    day = earliest
    while day <= last_day:
        for hour in CANDIDATE_START_HOURS:
            start = datetime.combine(day, time(hour))
            end = start + duration
            if start <= now or end.date() >= deadline:
                continue
            if any(overlaps(start, end, s, e) for s, e in existing):
                conflicts += 1
                continue

            reasons = []
            busy_hours = business_hours_overlap(start, end)
            penalty = busy_hours * impact_per_hour
            if busy_hours == 0:
                reasons.append("Entirely outside business hours (Mon-Fri, 6 AM-6 PM)")
            else:
                reasons.append(f"{busy_hours:g} business hour(s) of downtime for {users_count} users")

            if start.weekday() >= 5:
                penalty -= 5
                reasons.append("Weekend: lowest office and field activity")

            buffer_days = (deadline - end.date()).days
            if buffer_days < MIN_BUFFER_DAYS:
                penalty += 15
                reasons.append(f"Only {buffer_days} day(s) before the deadline, so little time to roll back")
            else:
                reasons.append(f"{buffer_days} days of buffer before the deadline")

            penalty += (day - earliest).days * 0.5

            candidates.append({"start": start, "end": end, "penalty": round(penalty, 1),
                               "busy_hours": busy_hours, "reasons": reasons,
                               "impact": impact_label(busy_hours, users_count)})
        day += timedelta(days=1)

    candidates.sort(key=lambda c: c["penalty"])
    picked, used_days = [], set()
    for c in candidates:
        if c["start"].date() in used_days:
            continue
        picked.append(c)
        used_days.add(c["start"].date())
        if len(picked) == limit:
            break
    return picked, conflicts


def impact_label(busy_hours, users_count):
    if busy_hours == 0:
        return "Low"
    if busy_hours * users_count < 100:
        return "Medium"
    return "High"


# ---------------------------------------------------------------- outputs

def _ics_escape(text):
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def build_ics(maint):
    """Build a calendar invite (.ics file) for a maintenance window that Outlook/Google can import."""
    start = datetime.fromisoformat(maint["window_start"])
    end = datetime.fromisoformat(maint["window_end"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    description = f"Reason: {maint['reason']}\nAffected users: {maint.get('users_count', 0)}"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//SaaSGuard//Maintenance Planner//EN",
        "BEGIN:VEVENT",
        f"UID:saasguard-maintenance-{maint['id']}@saasguard.local",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{start:%Y%m%dT%H%M%S}",
        f"DTEND:{end:%Y%m%dT%H%M%S}",
        f"SUMMARY:{_ics_escape('Planned maintenance: ' + maint['app_name'])}",
        f"DESCRIPTION:{_ics_escape(description)}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def fallback_notice(maint):
    """Plain template notice, used when the AI service is unavailable so the feature still works."""
    start = datetime.fromisoformat(maint["window_start"])
    end = datetime.fromisoformat(maint["window_end"])

    def clock(dt):
        return dt.strftime("%I:%M %p").lstrip("0")

    return (
        f"Subject: Planned maintenance for {maint['app_name']}\n\n"
        f"Hello team,\n\n"
        f"{maint['app_name']} will be unavailable from {start:%A, %B} {start.day} at "
        f"{clock(start)} until {clock(end)} on {end:%A, %B} {end.day}.\n\n"
        f"Why: {maint['reason']}.\n\n"
        f"Please save your work and log out before the window starts. "
        f"If you notice any problems afterward, contact the IT help desk.\n\n"
        f"Thank you,\nIT & Security"
    )
