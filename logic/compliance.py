"""
Business logic: compliance scoring, deadline tracking and spend analysis.

These functions are plain Python. They take app records (dicts) and return
results, without knowing anything about Flask, HTML or SQLite, so each one
can be tested and explained on its own.
"""
from datetime import date, timedelta

# Company security policy. Changing a number here changes how every app is scored.
POLICY = {
    "min_log_retention_days": 365,   # keep at least 1 year of logs for incident investigations
    "critical_log_retention_days": 90,
    "soc2_max_age_days": 365,        # SOC 2 reports are only current for about a year
    "cert_warning_days": 30,         # warn this many days before a certificate expires
}
SENSITIVE_LEVELS = {"Confidential", "Restricted"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def parse_date(value):
    """Turn a 'YYYY-MM-DD' string into a date, or return None if blank or invalid."""
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


# ---------------------------------------------------------------- scoring

def score_app(app, today=None):
    """
    Score one SaaS app from 0 to 100 against POLICY.

    Every app starts at 100 and loses points for each policy gap found.
    Returns the score, a rating and the list of findings that explain the score.
    """
    today = today or date.today()
    score = 100
    findings = []

    def add_finding(points, severity, title, detail):
        nonlocal score
        score -= points
        findings.append({"points": points, "severity": severity, "title": title, "detail": detail})

    # 1. Log retention: can we investigate an incident months after it happened?
    retention = app.get("log_retention_days") or 0
    required = POLICY["min_log_retention_days"]
    if retention < POLICY["critical_log_retention_days"]:
        add_finding(30, "high", "Log retention far below policy",
                    f"Keeps logs for {retention} days; policy requires {required}. "
                    "Breaches are often discovered months later.")
    elif retention < required:
        add_finding(15, "medium", "Log retention below policy",
                    f"Keeps logs for {retention} days; policy requires {required}.")

    # 2. Access controls
    if not app.get("mfa_enforced"):
        add_finding(20, "high", "MFA not enforced",
                    "A stolen or phished password alone is enough to log in.")
    if not app.get("sso_enabled"):
        add_finding(10, "low", "No single sign-on",
                    "Accounts must be removed by hand when an employee leaves.")

    # 3. Independent audits, weighted by how sensitive the data is
    sensitivity = app.get("data_sensitivity") or "Internal"
    has_audit = bool(app.get("soc2") or app.get("iso27001"))
    if not has_audit:
        if sensitivity in SENSITIVE_LEVELS:
            add_finding(25, "high", "No independent security audit",
                        f"Stores {sensitivity.lower()} data but has no SOC 2 or ISO 27001 report on file.")
        elif sensitivity == "Internal":
            add_finding(10, "medium", "No independent security audit",
                        "No SOC 2 or ISO 27001 report on file.")

    report_date = parse_date(app.get("soc2_report_date"))
    if app.get("soc2") and report_date:
        age = (today - report_date).days
        if age > POLICY["soc2_max_age_days"]:
            add_finding(10, "medium", "SOC 2 report is out of date",
                        f"The report on file is {age} days old. Request the current report from the vendor.")

    # 4. Certificates
    cert_date = parse_date(app.get("cert_expiration"))
    if cert_date:
        days_left = (cert_date - today).days
        cert_name = app.get("cert_name") or "Certificate"
        if days_left < 0:
            add_finding(20, "high", "Certificate expired",
                        f"{cert_name} expired {abs(days_left)} days ago. Integrations or sign-in may fail.")
        elif days_left <= POLICY["cert_warning_days"]:
            add_finding(10, "medium", "Certificate expiring soon",
                        f"{cert_name} expires in {days_left} days. Plan a maintenance window to rotate it.")

    score = max(score, 0)
    if score >= 80:
        rating, rating_key = "Compliant", "good"
    elif score >= 60:
        rating, rating_key = "Needs attention", "warn"
    else:
        rating, rating_key = "At risk", "risk"

    findings.sort(key=lambda f: SEVERITY_ORDER[f["severity"]])
    return {"score": score, "rating": rating, "rating_key": rating_key, "findings": findings}


def portfolio_summary(apps):
    """Roll the individual scores up into company-wide numbers for the dashboard."""
    total = len(apps)
    if total == 0:
        return {"total": 0, "avg_score": 0, "good": 0, "warn": 0, "risk": 0,
                "mfa_pct": 0, "sso_pct": 0, "findings": 0}
    return {
        "total": total,
        "avg_score": round(sum(a["result"]["score"] for a in apps) / total),
        "good": sum(1 for a in apps if a["result"]["rating_key"] == "good"),
        "warn": sum(1 for a in apps if a["result"]["rating_key"] == "warn"),
        "risk": sum(1 for a in apps if a["result"]["rating_key"] == "risk"),
        "mfa_pct": round(100 * sum(1 for a in apps if a.get("mfa_enforced")) / total),
        "sso_pct": round(100 * sum(1 for a in apps if a.get("sso_enabled")) / total),
        "findings": sum(len(a["result"]["findings"]) for a in apps),
    }


# ---------------------------------------------------------------- deadlines

def _urgency(days_left):
    if days_left < 0:
        return "overdue"
    if days_left <= 7:
        return "urgent"
    if days_left <= 30:
        return "soon"
    return "upcoming"


def upcoming_deadlines(apps, window_days=30, today=None):
    """
    Collect every renewal, certificate expiration and SOC 2 refresh that is due within
    `window_days` (overdue items are always included), sorted with the most urgent first.
    """
    today = today or date.today()
    items = []

    def consider(app, kind, due, detail):
        if not due:
            return
        days_left = (due - today).days
        if days_left <= window_days:
            items.append({
                "app_id": app["id"], "app_name": app["name"], "type": kind, "date": due,
                "days_left": days_left, "urgency": _urgency(days_left), "detail": detail,
            })

    for app in apps:
        cost = app.get("monthly_cost") or 0
        renew_style = "auto-renews" if app.get("auto_renew") else "manual renewal"
        consider(app, "Subscription renewal", parse_date(app.get("renewal_date")),
                 f"${cost:,.2f}/mo, {app.get('billing_cycle', 'Monthly').lower()} plan, {renew_style}")
        consider(app, "Certificate expiration", parse_date(app.get("cert_expiration")),
                 app.get("cert_name") or "Certificate")
        report_date = parse_date(app.get("soc2_report_date"))
        if app.get("soc2") and report_date:
            consider(app, "SOC 2 report refresh",
                     report_date + timedelta(days=POLICY["soc2_max_age_days"]),
                     "Request the vendor's updated SOC 2 Type II report")

    items.sort(key=lambda i: i["days_left"])
    return items


# ---------------------------------------------------------------- spend

def spend_summary(apps, today=None):
    """Total spend, spend by department, cost per user and upcoming auto-renew commitments."""
    today = today or date.today()
    monthly = sum(a.get("monthly_cost") or 0 for a in apps)

    by_dept = {}
    for a in apps:
        dept = a.get("department") or "Unassigned"
        by_dept[dept] = by_dept.get(dept, 0) + (a.get("monthly_cost") or 0)
    top = max(by_dept.values(), default=0) or 1
    departments = [
        {"name": name, "monthly": amount, "pct": round(100 * amount / top)}
        for name, amount in sorted(by_dept.items(), key=lambda kv: kv[1], reverse=True)
    ]

    per_user = []
    for a in apps:
        users = a.get("users_count") or 0
        if users:
            per_user.append({"id": a["id"], "name": a["name"], "monthly": a.get("monthly_cost") or 0,
                             "per_user": (a.get("monthly_cost") or 0) / users})
    per_user.sort(key=lambda x: x["per_user"], reverse=True)

    # Money that will be committed automatically in the next 60 days unless someone acts.
    # An annual plan locks in 12 months of cost; a monthly plan locks in one month.
    auto_renew_commitment = 0.0
    auto_renew_count = 0
    for a in apps:
        renewal = parse_date(a.get("renewal_date"))
        if a.get("auto_renew") and renewal and 0 <= (renewal - today).days <= 60:
            months = 12 if a.get("billing_cycle") == "Annual" else 1
            auto_renew_commitment += (a.get("monthly_cost") or 0) * months
            auto_renew_count += 1

    return {
        "monthly": monthly,
        "annual": monthly * 12,
        "departments": departments,
        "per_user": per_user[:5],
        "auto_renew_commitment": auto_renew_commitment,
        "auto_renew_count": auto_renew_count,
    }
