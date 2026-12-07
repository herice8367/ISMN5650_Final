# SaaSGuard

**SaaS compliance, renewal and downtime tracker for small and mid-size IT/security teams.**

A construction company can run on dozens of SaaS tools: project management, ERP, identity, file storage. Usually nobody tracks which ones meet the company's security policy, how long they keep logs, what they cost in total, or when certificates and contracts come due. When something gets missed, an integration breaks because a certificate expired, an annual plan auto-renews for thousands of dollars, or an auditor asks for SOC 2 reports nobody has.

SaaSGuard keeps all of that in one place:

- **SaaS inventory**: compliance certifications (SOC 2, ISO 27001, HIPAA, PCI DSS), log retention, MFA/SSO, data sensitivity, monthly cost, renewal dates and certificate expirations
- **Compliance scoring**: every app is scored 0–100 against company policy, with findings that explain each lost point
- **Dashboard**: total spend, spend by department, auto-renew commitments, lowest scores and everything coming due
- **Email alerts** through the **Resend API** for renewals, certificate expirations and stale SOC 2 reports
- **Downtime planner**: recommends the maintenance windows that disrupt the business the least before a deadline, and exports a calendar invite (.ics)
- **AI writing assistant** (gpt-5.4-nano): drafts employee downtime notices and an executive risk summary
- **CSV export** of the full inventory

![Architecture](docs/architecture.png)

## Tech stack

| Tier | Technology |
|---|---|
| Presentation | Flask/Jinja templates (shared `base.html`), custom CSS, vanilla JavaScript |
| Application | Python 3.10+, Flask, Flask-WTF (CSRF protection) |
| Data | SQLite (`saasguard.db`), created automatically on first run |
| Integrations | Resend email API, OpenAI API, CSV and .ics file export |

## Install and run

```bash
# 1. Clone and enter the project
git clone https://github.com/<your-username>/saasguard.git
cd saasguard

# 2. Create a virtual environment
python -m venv venv
# Windows:  venv\Scripts\activate
# Mac/Linux: source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your .env file from the example and fill in your values
cp .env.example .env          # Windows: copy .env.example .env

# 5. (Optional) load demo data for a construction company
flask --app app seed-demo

# 6. Start the app
flask --app app run
```

Open http://127.0.0.1:5000.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | Yes | Signs session cookies and CSRF tokens. Generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `RESEND_API_KEY` | For alerts | API key from https://resend.com/api-keys |
| `ALERT_EMAIL_TO` | For alerts | Where alert emails go. With the test sender, this must be your Resend account email |
| `ALERT_EMAIL_FROM` | No | Defaults to `SaaSGuard <onboarding@resend.dev>` (Resend's test sender) |
| `ALERT_WINDOW_DAYS` | No | How many days ahead to alert on (default 30) |
| `OPENAI_API_KEY` | For AI | Class API key |
| `OPENAI_MODEL` | No | Defaults to `gpt-5.4-nano` |
| `OPENAI_BASE_URL` | No | Only if the class key uses a custom endpoint |
| `DATABASE_PATH` | No | SQLite file path (default `saasguard.db`) |

The app refuses to start without `SECRET_KEY`. If the email or AI keys are missing, those features show a friendly message instead of crashing. The AI features also fall back to a standard template.

## Scheduling the daily alert email

The **Run alert check now** button sends the email on demand. To send it every morning:

```bash
flask --app app send-alerts
```

Schedule that command with cron (Mac/Linux) or Task Scheduler (Windows).

## Project structure

```
app.py                 Flask routes, error handlers, security headers, CLI commands
config.py              Loads all settings and secrets from environment variables
db.py                  Data tier: SQLite schema and all queries (parameterized)
validation.py          Server-side input validation
seed.py                Demo data
logic/compliance.py    Compliance scoring, deadline tracking, spend analysis
logic/maintenance.py   Downtime window recommendations, .ics calendar files
services/email_service.py  Resend API integration
services/ai_service.py     OpenAI integration
templates/             Jinja templates (base.html is the shared layout)
static/css/style.css   Custom design system and responsive layout
static/js/main.js      Client-side validation, search/filter, UI behavior
docs/architecture.png  Architecture diagram
```

## Security

- **Secrets in environment variables only.** `.env` is in `.gitignore`; `.env.example` shows the names with placeholders.
- **Server-side validation** of every form (types, ranges, allowed values, cross-field rules), in addition to JavaScript validation in the browser.
- **SQL injection protection.** Every query uses `?` placeholders.
- **CSRF protection.** Every POST form carries a token (Flask-WTF).
- **XSS protection.** Jinja auto-escapes all output, and AI and email content is escaped too.
- **Content Security Policy.** `connect-src 'self'` means browser JavaScript can only talk to this server. All calls to Resend and OpenAI happen in Flask.
- **Security headers:** `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`.
- **Hardened cookies:** `HttpOnly` and `SameSite=Lax`.
- **CSV injection protection.** Cells starting with `= + - @` are neutralized in exports.
- **Friendly error pages** for 400, 404, 405, 500 and expired forms. Outside-service failures are caught and explained.
- **Minimal data sent to AI.** Only app names, scores and finding titles, never keys or personal data.
