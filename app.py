"""
SaaSGuard: SaaS compliance, renewal and downtime tracker.

Application tier: Flask routes receive requests from the browser, validate input,
call the business logic (logic/), the data tier (db.py) and the outside services
(services/), and render Jinja templates back to the browser.
"""
import csv
import io
import os
from datetime import date, datetime, timedelta

from flask import Flask, Response, abort, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

import db
from config import Config
from logic import compliance, maintenance
from seed import seed_demo
from services import ai_service, email_service
from validation import (BILLING_CYCLES, CATEGORIES, MAINTENANCE_REASONS, SENSITIVITY_LEVELS,
                        parse_window, validate_app_form, validate_maintenance_request)

app = Flask(__name__)
app.config.from_object(Config)

if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env and fill in the values.")

csrf = CSRFProtect(app)   # every POST form must include a valid CSRF token
db.init_app(app)          # creates the SQLite tables on first run


# ======================================================================
# Security headers added to every response
# ======================================================================
@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    # connect-src 'self' means browser JavaScript can only talk to this Flask server,
    # never directly to Resend, OpenAI or any other outside service.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; "
        "connect-src 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    return response


# ======================================================================
# Template helpers (formatting)
# ======================================================================
@app.template_filter("money")
def money(value, cents=False):
    value = value or 0
    return f"${value:,.2f}" if cents else f"${value:,.0f}"


@app.template_filter("nice_date")
def nice_date(value):
    d = compliance.parse_date(value)
    return f"{d:%b} {d.day}, {d.year}" if d else "—"


@app.template_filter("nice_dt")
def nice_dt(value):
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return f"{dt:%a, %b} {dt.day} · {dt:%I:%M %p}".replace(" 0", " ")


@app.template_filter("days_label")
def days_label(days):
    if days < 0:
        return f"{abs(days)}d overdue"
    if days == 0:
        return "Today"
    return f"in {days}d"


@app.context_processor
def inject_globals():
    return {"today": date.today()}


# ======================================================================
# Helpers
# ======================================================================
def load_scored_apps():
    """Read every app from SQLite and attach its compliance score."""
    apps = db.list_apps()
    for a in apps:
        a["result"] = compliance.score_app(a)
    return apps


def get_app_or_404(app_id):
    record = db.get_app(app_id)
    if record is None:
        abort(404)
    return record


def row_to_form(row):
    """Convert a database row into the string values the HTML form expects."""
    form = {}
    for key, value in row.items():
        if key in ("soc2", "iso27001", "hipaa", "pci_dss", "mfa_enforced", "sso_enabled", "auto_renew"):
            form[key] = "on" if value else ""
        elif value is None:
            form[key] = ""
        elif isinstance(value, float):
            form[key] = f"{value:g}"
        else:
            form[key] = str(value)
    return form


def form_options():
    return {"categories": CATEGORIES, "sensitivities": SENSITIVITY_LEVELS, "cycles": BILLING_CYCLES}


def run_alert_check():
    """Find everything due within the alert window and email it. Used by the button and the CLI."""
    window = app.config["ALERT_WINDOW_DAYS"]
    items = compliance.upcoming_deadlines(load_scored_apps(), window_days=window)
    recipient = app.config["ALERT_EMAIL_TO"]

    if not items:
        db.log_alert(recipient, 0, "Skipped", f"Nothing due in the next {window} days.")
        return True, f"Nothing is due in the next {window} days, so no email was needed."
    if not app.config["RESEND_API_KEY"] or not recipient:
        db.log_alert(recipient, len(items), "Failed", "Email not configured")
        return False, "Email is not configured. Set RESEND_API_KEY and ALERT_EMAIL_TO in your .env file."

    subject, html, text = email_service.build_alert_email(items, window)
    ok, message = email_service.send_email(app.config["RESEND_API_KEY"], app.config["ALERT_EMAIL_FROM"],
                                           recipient, subject, html, text)
    db.log_alert(recipient, len(items), "Sent" if ok else "Failed", message)
    return ok, message


# ======================================================================
# Dashboard
# ======================================================================
@app.route("/")
def dashboard():
    apps = load_scored_apps()
    return render_template(
        "dashboard.html",
        apps=apps,
        portfolio=compliance.portfolio_summary(apps),
        spend=compliance.spend_summary(apps),
        deadlines=compliance.upcoming_deadlines(apps, window_days=60)[:8],
        lowest=sorted(apps, key=lambda a: a["result"]["score"])[:6],
        maintenance=db.list_maintenance(status="Scheduled")[:4],
    )


# ======================================================================
# SaaS applications: create, read, update, delete
# ======================================================================
@app.route("/apps")
def apps_list():
    return render_template("apps.html", apps=load_scored_apps())


@app.route("/apps/new", methods=["GET", "POST"])
def app_new():
    if request.method == "POST":
        data, errors = validate_app_form(request.form)
        if errors:
            flash("Please fix the highlighted fields.", "error")
            return render_template("app_form.html", form=request.form, errors=errors,
                                   mode="new", **form_options()), 400
        new_id = db.insert_app(data)
        flash(f"{data['name']} was added.", "success")
        return redirect(url_for("app_detail", app_id=new_id))
    return render_template("app_form.html", form={"data_sensitivity": "Internal", "billing_cycle": "Monthly"},
                           errors={}, mode="new", **form_options())


@app.route("/apps/<int:app_id>")
def app_detail(app_id):
    record = get_app_or_404(app_id)
    record["result"] = compliance.score_app(record)
    return render_template(
        "app_detail.html",
        app_rec=record,
        deadlines=compliance.upcoming_deadlines([record], window_days=400),
        windows=db.list_maintenance_for_app(app_id),
        policy=compliance.POLICY,
    )


@app.route("/apps/<int:app_id>/edit", methods=["GET", "POST"])
def app_edit(app_id):
    record = get_app_or_404(app_id)
    if request.method == "POST":
        data, errors = validate_app_form(request.form)
        if errors:
            flash("Please fix the highlighted fields.", "error")
            return render_template("app_form.html", form=request.form, errors=errors, mode="edit",
                                   app_rec=record, **form_options()), 400
        db.update_app(app_id, data)
        flash(f"{data['name']} was updated. Its compliance score has been recalculated.", "success")
        return redirect(url_for("app_detail", app_id=app_id))
    return render_template("app_form.html", form=row_to_form(record), errors={}, mode="edit",
                           app_rec=record, **form_options())


@app.route("/apps/<int:app_id>/delete", methods=["POST"])
def app_delete(app_id):
    record = get_app_or_404(app_id)
    db.delete_app(app_id)
    flash(f"{record['name']} was removed.", "success")
    return redirect(url_for("apps_list"))


# ======================================================================
# Downtime / maintenance planner
# ======================================================================
@app.route("/maintenance", methods=["GET", "POST"])
def maintenance_planner():
    apps = db.list_apps()
    apps_by_id = {a["id"]: a for a in apps}
    form = {"earliest": (date.today() + timedelta(days=1)).isoformat(), "duration_hours": "2",
            "app_id": request.args.get("app_id", "")}
    errors, suggestions, request_data, conflicts = {}, None, None, 0

    if request.method == "POST":
        form = request.form
        request_data, errors = validate_maintenance_request(request.form, apps_by_id)
        if not errors:
            target = apps_by_id[request_data["app_id"]]
            # No deadline given? Use the app's next certificate expiration or renewal date.
            if request_data["deadline"] is None:
                upcoming = [d for d in (compliance.parse_date(target["cert_expiration"]),
                                        compliance.parse_date(target["renewal_date"]))
                            if d and d > request_data["earliest"]]
                request_data["deadline"] = min(upcoming) if upcoming else request_data["earliest"] + timedelta(days=30)

            existing = [(datetime.fromisoformat(m["window_start"]), datetime.fromisoformat(m["window_end"]))
                        for m in db.list_maintenance(status="Scheduled")]
            suggestions, conflicts = maintenance.suggest_windows(
                request_data["duration_hours"], request_data["earliest"], request_data["deadline"],
                target["users_count"], existing)
            request_data["app_name"] = target["name"]
            if not suggestions:
                flash("No open window fits before that deadline. Try a shorter duration or a later deadline.", "error")
        else:
            flash("Please fix the highlighted fields.", "error")

    return render_template("maintenance/planner.html", apps=apps, form=form, errors=errors,
                           reasons=MAINTENANCE_REASONS, suggestions=suggestions, req=request_data,
                           conflicts=conflicts, scheduled=db.list_maintenance(status="Scheduled"),
                           past=[m for m in db.list_maintenance() if m["status"] != "Scheduled"][:8]), \
        (400 if errors else 200)


@app.route("/maintenance/schedule", methods=["POST"])
def maintenance_schedule():
    """Save the suggestion the user picked. Re-validate, because hidden fields can be edited."""
    try:
        app_id = int(request.form.get("app_id", ""))
        duration = float(request.form.get("duration_hours", ""))
    except ValueError:
        abort(400)
    target = get_app_or_404(app_id)
    start = parse_window(request.form.get("window_start"))
    end = parse_window(request.form.get("window_end"))
    deadline = compliance.parse_date(request.form.get("deadline"))
    reason = (request.form.get("reason") or "").strip()[:250]

    if not start or not end or end <= start or start <= datetime.now() or not reason:
        flash("That window is no longer valid. Please plan it again.", "error")
        return redirect(url_for("maintenance_planner"))
    for m in db.list_maintenance(status="Scheduled"):
        if maintenance.overlaps(start, end, datetime.fromisoformat(m["window_start"]),
                                datetime.fromisoformat(m["window_end"])):
            flash(f"That window now overlaps maintenance for {m['app_name']}. Please pick another.", "error")
            return redirect(url_for("maintenance_planner"))

    maint_id = db.insert_maintenance(app_id, reason, duration, start.isoformat(), end.isoformat(),
                                     deadline.isoformat() if deadline else None)
    flash(f"Maintenance for {target['name']} is scheduled. Next, draft the employee notice.", "success")
    return redirect(url_for("maintenance_detail", maint_id=maint_id))


@app.route("/maintenance/<int:maint_id>")
def maintenance_detail(maint_id):
    maint = db.get_maintenance(maint_id)
    if maint is None:
        abort(404)
    return render_template("maintenance/detail.html", m=maint)


@app.route("/maintenance/<int:maint_id>/notice", methods=["POST"])
def maintenance_notice(maint_id):
    maint = db.get_maintenance(maint_id)
    if maint is None:
        abort(404)
    text, error = ai_service.draft_downtime_notice(app.config, maint)
    if error:
        text = maintenance.fallback_notice(maint)
        flash(f"{error} A standard template was used instead.", "warning")
    else:
        flash("AI drafted the notice. Review it before sending.", "success")
    db.set_maintenance_notice(maint_id, text)
    return redirect(url_for("maintenance_detail", maint_id=maint_id))


@app.route("/maintenance/<int:maint_id>/calendar.ics")
def maintenance_ics(maint_id):
    maint = db.get_maintenance(maint_id)
    if maint is None:
        abort(404)
    return Response(maintenance.build_ics(maint), mimetype="text/calendar",
                    headers={"Content-Disposition": f"attachment; filename=maintenance-{maint_id}.ics"})


@app.route("/maintenance/<int:maint_id>/status", methods=["POST"])
def maintenance_status(maint_id):
    status = request.form.get("status")
    if status not in ("Completed", "Cancelled") or db.get_maintenance(maint_id) is None:
        abort(400)
    db.set_maintenance_status(maint_id, status)
    flash(f"Maintenance marked as {status.lower()}.", "success")
    return redirect(url_for("maintenance_planner"))


# ======================================================================
# Email alerts
# ======================================================================
@app.route("/alerts")
def alerts():
    window = app.config["ALERT_WINDOW_DAYS"]
    return render_template("alerts.html", window=window,
                           items=compliance.upcoming_deadlines(load_scored_apps(), window_days=window),
                           recipient=app.config["ALERT_EMAIL_TO"],
                           configured=bool(app.config["RESEND_API_KEY"] and app.config["ALERT_EMAIL_TO"]),
                           history=db.list_alerts())


@app.route("/alerts/send", methods=["POST"])
def alerts_send():
    ok, message = run_alert_check()
    flash(message, "success" if ok else "error")
    return redirect(url_for("alerts"))


# ======================================================================
# AI executive report
# ======================================================================
@app.route("/reports", methods=["GET", "POST"])
def reports():
    apps = load_scored_apps()
    summary, error = None, None
    if request.method == "POST":
        if not apps:
            error = "Add at least one application before generating a report."
        else:
            summary, error = ai_service.compliance_summary(
                app.config, apps, compliance.spend_summary(apps), compliance.portfolio_summary(apps))
    return render_template("reports.html", summary=summary, error=error,
                           portfolio=compliance.portfolio_summary(apps))


# ======================================================================
# CSV export
# ======================================================================
def _csv_safe(value):
    """Stop spreadsheet formula injection: a cell starting with = + - @ would run as a formula in Excel."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@app.route("/export/apps.csv")
def export_csv():
    apps = load_scored_apps()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Name", "Vendor", "Department", "Users", "Data sensitivity", "Score", "Rating",
                     "SOC 2", "ISO 27001", "MFA", "SSO", "Log retention (days)", "Monthly cost",
                     "Billing", "Renewal date", "Auto-renew", "Certificate", "Cert expires"])
    for a in apps:
        writer.writerow([_csv_safe(v) for v in (
            a["name"], a["vendor"], a["department"], a["users_count"], a["data_sensitivity"],
            a["result"]["score"], a["result"]["rating"], "Yes" if a["soc2"] else "No",
            "Yes" if a["iso27001"] else "No", "Yes" if a["mfa_enforced"] else "No",
            "Yes" if a["sso_enabled"] else "No", a["log_retention_days"], f"{a['monthly_cost']:.2f}",
            a["billing_cycle"], a["renewal_date"], "Yes" if a["auto_renew"] else "No",
            a["cert_name"], a["cert_expiration"])])
    return Response(buffer.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=saas-inventory-{date.today()}.csv"})


# ======================================================================
# Friendly error pages instead of crashes
# ======================================================================
@app.errorhandler(CSRFError)
def handle_csrf(_e):
    return render_template("error.html", code=400, title="Form expired",
                           message="Your form session expired. Go back, refresh the page and try again."), 400


@app.errorhandler(400)
def bad_request(_e):
    return render_template("error.html", code=400, title="Bad request",
                           message="Something about that request was not valid."), 400


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, title="Page not found",
                           message="That page or record does not exist."), 404


@app.errorhandler(405)
def method_not_allowed(_e):
    return render_template("error.html", code=405, title="Not allowed",
                           message="That action is not allowed on this page."), 405


@app.errorhandler(500)
def server_error(_e):
    return render_template("error.html", code=500, title="Something went wrong",
                           message="An unexpected error occurred. Your data is safe. Please try again."), 500


# ======================================================================
# Command-line tools:  flask --app app <command>
# ======================================================================
@app.cli.command("seed-demo")
def seed_demo_command():
    """Load demo SaaS apps (only if the database is empty)."""
    if db.count_apps():
        print("Database already has apps; skipping demo data.")
        return
    print(f"Added {seed_demo()} demo apps.")


@app.cli.command("send-alerts")
def send_alerts_command():
    """Send the deadline email. Schedule this daily with cron or Windows Task Scheduler."""
    ok, message = run_alert_check()
    print(("OK: " if ok else "FAILED: ") + message)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
