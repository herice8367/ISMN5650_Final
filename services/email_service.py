"""
Integration: email alerts sent through the Resend API (https://resend.com).

The API key is passed in from config (which reads it from the environment).
The browser never talks to Resend; only this server-side code does.
"""
from markupsafe import escape
import requests

RESEND_URL = "https://api.resend.com/emails"


def send_email(api_key, sender, recipient, subject, html, text, timeout=10):
    """
    Send one email. Returns (ok, message) instead of raising, so a failure in the
    email service shows a friendly message rather than crashing the page.
    """
    try:
        response = requests.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"from": sender, "to": [recipient], "subject": subject, "html": html, "text": text},
            timeout=timeout,
        )
    except requests.Timeout:
        return False, "The email service took too long to respond. Please try again."
    except requests.RequestException:
        return False, "Could not reach the email service. Check your internet connection."

    if response.status_code in (200, 201):
        email_id = response.json().get("id", "unknown")
        return True, f"Alert email sent to {recipient} (Resend id {email_id})."

    try:
        reason = response.json().get("message", "")
    except ValueError:
        reason = response.text[:200]
    return False, f"The email service rejected the request ({response.status_code}): {reason}"


def _days_text(days_left):
    if days_left < 0:
        return f"{abs(days_left)} days overdue"
    if days_left == 0:
        return "today"
    return f"in {days_left} days"


def build_alert_email(items, window_days):
    """Build the subject, HTML body and plain-text body for the deadline digest."""
    subject = f"SaaSGuard: {len(items)} item(s) need attention in the next {window_days} days"
    colors = {"overdue": "#b42318", "urgent": "#b42318", "soon": "#b54708", "upcoming": "#475467"}

    rows = []
    for i in items:
        rows.append(
            "<tr>"
            f"<td style='padding:8px;border-bottom:1px solid #e4e7ec'><strong>{escape(i['app_name'])}</strong></td>"
            f"<td style='padding:8px;border-bottom:1px solid #e4e7ec'>{escape(i['type'])}<br>"
            f"<span style='color:#667085;font-size:12px'>{escape(i['detail'])}</span></td>"
            f"<td style='padding:8px;border-bottom:1px solid #e4e7ec'>{i['date']:%b} {i['date'].day}, {i['date'].year}</td>"
            f"<td style='padding:8px;border-bottom:1px solid #e4e7ec;color:{colors[i['urgency']]};font-weight:600'>"
            f"{_days_text(i['days_left'])}</td>"
            "</tr>"
        )
    html = (
        "<div style='font-family:Arial,sans-serif;color:#101828;max-width:640px'>"
        "<h2 style='color:#0b1f3a;margin-bottom:4px'>SaaSGuard deadline alert</h2>"
        f"<p style='color:#475467'>These renewals and certificates are due within {window_days} days.</p>"
        "<table style='border-collapse:collapse;width:100%;font-size:14px'>"
        "<tr style='text-align:left;background:#f2f4f7'><th style='padding:8px'>App</th>"
        "<th style='padding:8px'>Item</th><th style='padding:8px'>Due</th><th style='padding:8px'>When</th></tr>"
        + "".join(rows) +
        "</table><p style='color:#667085;font-size:12px;margin-top:16px'>"
        "Sent automatically by SaaSGuard.</p></div>"
    )
    text = "SaaSGuard deadline alert\n\n" + "\n".join(
        f"- {i['app_name']}: {i['type']} due {i['date'].isoformat()} ({_days_text(i['days_left'])})" for i in items
    )
    return subject, html, text
