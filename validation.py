"""
Server-side input validation.

JavaScript checks the forms in the browser first for a quick response, but it can be
turned off or bypassed, so the server checks everything again here before anything
is saved. Each function returns (clean_data, errors); errors is a dict of
field name -> friendly message, and an empty dict means the input is valid.
"""
from datetime import date, datetime

SENSITIVITY_LEVELS = ("Public", "Internal", "Confidential", "Restricted")
BILLING_CYCLES = ("Monthly", "Annual")
CATEGORIES = ("Project Management", "Productivity", "Finance / ERP", "Communication",
              "Design / CAD", "Identity", "Security", "Storage", "HR / Payroll", "Other")
MAINTENANCE_REASONS = ("Certificate rotation", "Version upgrade", "SSO / identity change",
                       "Security patch", "Data migration", "Configuration change")


def _text(form, key, label, errors, required=False, max_len=100):
    value = (form.get(key) or "").strip()
    if required and not value:
        errors[key] = f"{label} is required."
    elif len(value) > max_len:
        errors[key] = f"{label} must be {max_len} characters or fewer."
    return value or None


def _number(form, key, label, errors, cast, minimum, maximum):
    raw = (form.get(key) or "").strip()
    if raw == "":
        errors[key] = f"{label} is required."
        return None
    try:
        value = cast(raw)
    except ValueError:
        errors[key] = f"{label} must be a {'whole ' if cast is int else ''}number."
        return None
    if not minimum <= value <= maximum:
        errors[key] = f"{label} must be between {minimum:,} and {maximum:,}."
        return None
    return value


def _date(form, key, label, errors, required=False):
    raw = (form.get(key) or "").strip()
    if not raw:
        if required:
            errors[key] = f"{label} is required."
        return None
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        errors[key] = f"{label} must be a valid date."
        return None


def _flag(form, key):
    """Checkboxes only appear in the submitted form when they are checked."""
    return 1 if form.get(key) in ("on", "1", "true") else 0


def validate_app_form(form):
    errors = {}
    data = {
        "name": _text(form, "name", "App name", errors, required=True),
        "vendor": _text(form, "vendor", "Vendor", errors),
        "department": _text(form, "department", "Department", errors, required=True, max_len=60),
        "owner": _text(form, "owner", "Owner", errors, max_len=60),
        "users_count": _number(form, "users_count", "Number of users", errors, int, 0, 100000),
        "log_retention_days": _number(form, "log_retention_days", "Log retention", errors, int, 0, 3650),
        "monthly_cost": _number(form, "monthly_cost", "Monthly cost", errors, float, 0, 1000000),
        "renewal_date": _date(form, "renewal_date", "Renewal date", errors, required=True),
        "cert_name": _text(form, "cert_name", "Certificate name", errors),
        "cert_expiration": _date(form, "cert_expiration", "Certificate expiration", errors),
        "notes": _text(form, "notes", "Notes", errors, max_len=1000),
    }

    # Drop-downs: only accept values from the allowed lists (someone could edit the HTML).
    for key, allowed, label in (("category", CATEGORIES, "Category"),
                                ("data_sensitivity", SENSITIVITY_LEVELS, "Data sensitivity"),
                                ("billing_cycle", BILLING_CYCLES, "Billing cycle")):
        value = form.get(key, "")
        if value not in allowed:
            errors[key] = f"Choose a valid {label.lower()}."
        data[key] = value

    for key in ("soc2", "iso27001", "hipaa", "pci_dss", "mfa_enforced", "sso_enabled", "auto_renew"):
        data[key] = _flag(form, key)

    # Rules that depend on more than one field
    data["soc2_report_date"] = None
    if data["soc2"]:
        report = _date(form, "soc2_report_date", "SOC 2 report date", errors, required=True)
        if report and date.fromisoformat(report) > date.today():
            errors["soc2_report_date"] = "The SOC 2 report date cannot be in the future."
        data["soc2_report_date"] = report
    if data["cert_expiration"] and not data["cert_name"]:
        errors["cert_name"] = "Name the certificate so the alert email makes sense."

    return data, errors


def validate_maintenance_request(form, apps_by_id):
    errors = {}
    data = {}

    try:
        app_id = int(form.get("app_id", ""))
    except ValueError:
        app_id = None
    if app_id not in apps_by_id:
        errors["app_id"] = "Choose an application."
    data["app_id"] = app_id

    reason = form.get("reason", "")
    if reason not in MAINTENANCE_REASONS:
        errors["reason"] = "Choose a reason."
    details = (form.get("details") or "").strip()
    if len(details) > 200:
        errors["details"] = "Details must be 200 characters or fewer."
    data["reason"] = f"{reason}: {details}" if details else reason

    data["duration_hours"] = _number(form, "duration_hours", "Duration", errors, float, 0.5, 24)
    earliest = _date(form, "earliest", "Earliest date", errors, required=True)
    deadline = _date(form, "deadline", "Deadline", errors)
    data["earliest"] = date.fromisoformat(earliest) if earliest else None
    data["deadline"] = date.fromisoformat(deadline) if deadline else None

    if data["earliest"] and data["earliest"] < date.today():
        errors["earliest"] = "The earliest date cannot be in the past."
    if data["earliest"] and data["deadline"] and data["deadline"] <= data["earliest"]:
        errors["deadline"] = "The deadline must be after the earliest date."
    return data, errors


def parse_window(value):
    """Parse a window start/end submitted from a suggestion card; returns None if tampered with."""
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
