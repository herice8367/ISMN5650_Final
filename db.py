"""
Data tier: every SQLite read and write in the app goes through this module.

All queries use ? placeholders (parameterized queries), so user input is always
passed to SQLite as data and can never change the SQL itself (SQL injection).
"""
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS saas_apps (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    name               TEXT    NOT NULL,
    vendor             TEXT,
    category           TEXT,
    department         TEXT,
    owner              TEXT,
    users_count        INTEGER NOT NULL DEFAULT 0,
    data_sensitivity   TEXT    NOT NULL DEFAULT 'Internal',
    soc2               INTEGER NOT NULL DEFAULT 0,
    soc2_report_date   TEXT,
    iso27001           INTEGER NOT NULL DEFAULT 0,
    hipaa              INTEGER NOT NULL DEFAULT 0,
    pci_dss            INTEGER NOT NULL DEFAULT 0,
    mfa_enforced       INTEGER NOT NULL DEFAULT 0,
    sso_enabled        INTEGER NOT NULL DEFAULT 0,
    log_retention_days INTEGER NOT NULL DEFAULT 0,
    monthly_cost       REAL    NOT NULL DEFAULT 0,
    billing_cycle      TEXT    NOT NULL DEFAULT 'Monthly',
    renewal_date       TEXT,
    auto_renew         INTEGER NOT NULL DEFAULT 0,
    cert_name          TEXT,
    cert_expiration    TEXT,
    notes              TEXT,
    created_at         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at         TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS maintenance_windows (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id         INTEGER NOT NULL REFERENCES saas_apps(id) ON DELETE CASCADE,
    reason         TEXT    NOT NULL,
    duration_hours REAL    NOT NULL,
    window_start   TEXT    NOT NULL,
    window_end     TEXT    NOT NULL,
    deadline       TEXT,
    status         TEXT    NOT NULL DEFAULT 'Scheduled',
    notice_text    TEXT,
    created_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alert_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sent_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    recipient  TEXT,
    item_count INTEGER NOT NULL DEFAULT 0,
    status     TEXT    NOT NULL,
    detail     TEXT
);
"""

# Columns a user is allowed to set through the app form. Column names in the
# INSERT/UPDATE statements come only from this fixed list, never from user input.
APP_FIELDS = (
    "name", "vendor", "category", "department", "owner", "users_count",
    "data_sensitivity", "soc2", "soc2_report_date", "iso27001", "hipaa", "pci_dss",
    "mfa_enforced", "sso_enabled", "log_retention_days", "monthly_cost",
    "billing_cycle", "renewal_date", "auto_renew", "cert_name", "cert_expiration", "notes",
)


# ---------- connection handling ----------

def get_db():
    """Open one SQLite connection per request and reuse it (stored on Flask's g object)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE_PATH"])
        g.db.row_factory = sqlite3.Row          # rows behave like dicts: row["name"]
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    """Create the tables if they do not exist yet (safe to run on every start)."""
    get_db().executescript(SCHEMA)
    get_db().commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


# ---------- SaaS applications (create / read / update / delete) ----------

def list_apps():
    return [dict(r) for r in get_db().execute("SELECT * FROM saas_apps ORDER BY name COLLATE NOCASE")]


def get_app(app_id):
    row = get_db().execute("SELECT * FROM saas_apps WHERE id = ?", (app_id,)).fetchone()
    return dict(row) if row else None


def insert_app(data):
    columns = ", ".join(APP_FIELDS)
    placeholders = ", ".join("?" for _ in APP_FIELDS)
    values = [data.get(f) for f in APP_FIELDS]
    cur = get_db().execute(f"INSERT INTO saas_apps ({columns}) VALUES ({placeholders})", values)
    get_db().commit()
    return cur.lastrowid


def update_app(app_id, data):
    assignments = ", ".join(f"{f} = ?" for f in APP_FIELDS)
    values = [data.get(f) for f in APP_FIELDS] + [app_id]
    get_db().execute(
        f"UPDATE saas_apps SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?", values
    )
    get_db().commit()


def delete_app(app_id):
    get_db().execute("DELETE FROM saas_apps WHERE id = ?", (app_id,))
    get_db().commit()


def count_apps():
    return get_db().execute("SELECT COUNT(*) FROM saas_apps").fetchone()[0]


# ---------- maintenance windows ----------

_MAINT_SELECT = """
    SELECT m.*, a.name AS app_name, a.users_count AS users_count
    FROM maintenance_windows m JOIN saas_apps a ON a.id = m.app_id
"""


def list_maintenance(status=None):
    if status:
        rows = get_db().execute(_MAINT_SELECT + " WHERE m.status = ? ORDER BY m.window_start", (status,))
    else:
        rows = get_db().execute(_MAINT_SELECT + " ORDER BY m.window_start DESC")
    return [dict(r) for r in rows]


def list_maintenance_for_app(app_id):
    rows = get_db().execute(_MAINT_SELECT + " WHERE m.app_id = ? ORDER BY m.window_start DESC", (app_id,))
    return [dict(r) for r in rows]


def get_maintenance(maint_id):
    row = get_db().execute(_MAINT_SELECT + " WHERE m.id = ?", (maint_id,)).fetchone()
    return dict(row) if row else None


def insert_maintenance(app_id, reason, duration_hours, window_start, window_end, deadline):
    cur = get_db().execute(
        """INSERT INTO maintenance_windows (app_id, reason, duration_hours, window_start, window_end, deadline)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (app_id, reason, duration_hours, window_start, window_end, deadline),
    )
    get_db().commit()
    return cur.lastrowid


def set_maintenance_notice(maint_id, text):
    get_db().execute("UPDATE maintenance_windows SET notice_text = ? WHERE id = ?", (text, maint_id))
    get_db().commit()


def set_maintenance_status(maint_id, status):
    get_db().execute("UPDATE maintenance_windows SET status = ? WHERE id = ?", (status, maint_id))
    get_db().commit()


# ---------- alert history ----------

def log_alert(recipient, item_count, status, detail):
    get_db().execute(
        "INSERT INTO alert_log (recipient, item_count, status, detail) VALUES (?, ?, ?, ?)",
        (recipient, item_count, status, detail),
    )
    get_db().commit()


def list_alerts(limit=15):
    rows = get_db().execute("SELECT * FROM alert_log ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(r) for r in rows]
