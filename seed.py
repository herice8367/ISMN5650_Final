"""
Demo data: a realistic SaaS stack for a mid-size construction company.

Dates are relative to today, so the dashboard always has upcoming renewals and
certificates to show during a demo. Costs and settings are illustrative examples.
"""
from datetime import date, datetime, time, timedelta

import db


def _d(days):
    return (date.today() + timedelta(days=days)).isoformat()


DEMO_APPS = [
    # name, vendor, category, department, owner, users, sensitivity,
    # soc2, soc2 report age (days), iso, hipaa, pci, mfa, sso, retention,
    # monthly cost, cycle, renewal in (days), auto-renew, cert name, cert expires in (days)
    ("Procore", "Procore Technologies", "Project Management", "Operations", "J. Ramirez", 85, "Confidential",
     1, 200, 1, 0, 0, 1, 1, 365, 2850, "Annual", 24, 1, "SSO SAML signing certificate", 19),
    ("Microsoft 365", "Microsoft", "Productivity", "IT", "IT Team", 140, "Confidential",
     1, 120, 1, 1, 0, 1, 1, 180, 3080, "Monthly", 9, 1, "Exchange connector TLS certificate", 48),
    ("Autodesk Construction Cloud", "Autodesk", "Design / CAD", "Engineering", "M. Chen", 32, "Confidential",
     1, 410, 1, 0, 0, 1, 1, 365, 1760, "Annual", 75, 0, None, None),
    ("Bluebeam Revu", "Bluebeam", "Design / CAD", "Estimating", "R. Patel", 25, "Internal",
     1, 150, 0, 0, 0, 0, 0, 90, 600, "Annual", 140, 0, None, None),
    ("Viewpoint Vista", "Trimble Viewpoint", "Finance / ERP", "Accounting", "S. Okafor", 18, "Restricted",
     1, 90, 0, 0, 0, 1, 0, 730, 2400, "Annual", 210, 0, "Payroll API integration certificate", -3),
    ("Slack", "Salesforce", "Communication", "IT", "IT Team", 120, "Internal",
     1, 60, 1, 0, 0, 1, 1, 400, 1050, "Monthly", 4, 1, None, None),
    ("DocuSign", "DocuSign", "Productivity", "Contracts", "L. Brooks", 12, "Confidential",
     1, 100, 1, 0, 0, 1, 1, 365, 480, "Annual", 28, 1, None, None),
    ("Okta", "Okta", "Identity", "IT", "IT Team", 150, "Restricted",
     1, 30, 1, 0, 0, 1, 1, 90, 900, "Annual", 160, 0, "Okta SAML signing certificate", 12),
    ("KnowBe4", "KnowBe4", "Security", "IT", "Security Team", 150, "Internal",
     1, 180, 0, 0, 0, 1, 1, 365, 375, "Annual", 55, 1, None, None),
    ("HCSS HeavyJob", "HCSS", "Project Management", "Field Operations", "D. Walker", 60, "Internal",
     0, None, 0, 0, 0, 0, 0, 30, 1200, "Monthly", 15, 1, None, None),
    ("Smartsheet", "Smartsheet", "Project Management", "Operations", "J. Ramirez", 20, "Internal",
     1, 250, 1, 0, 0, 0, 1, 180, 500, "Monthly", 37, 1, None, None),
    ("Dropbox Business", "Dropbox", "Storage", "Field Operations", "D. Walker", 45, "Confidential",
     1, 300, 1, 0, 0, 0, 0, 180, 675, "Annual", 95, 1, None, None),
    ("CrowdStrike Falcon", "CrowdStrike", "Security", "IT", "Security Team", 150, "Restricted",
     1, 75, 1, 0, 0, 1, 1, 90, 1875, "Annual", 120, 0, None, None),
]


def seed_demo():
    """Insert the demo apps plus one scheduled maintenance window. Returns how many apps were added."""
    ids = {}
    for row in DEMO_APPS:
        (name, vendor, category, dept, owner, users, sens, soc2, soc2_age, iso, hipaa, pci,
         mfa, sso, retention, cost, cycle, renew_in, auto, cert_name, cert_in) = row
        ids[name] = db.insert_app({
            "name": name, "vendor": vendor, "category": category, "department": dept, "owner": owner,
            "users_count": users, "data_sensitivity": sens, "soc2": soc2,
            "soc2_report_date": _d(-soc2_age) if soc2_age is not None else None,
            "iso27001": iso, "hipaa": hipaa, "pci_dss": pci, "mfa_enforced": mfa, "sso_enabled": sso,
            "log_retention_days": retention, "monthly_cost": cost, "billing_cycle": cycle,
            "renewal_date": _d(renew_in), "auto_renew": auto, "cert_name": cert_name,
            "cert_expiration": _d(cert_in) if cert_in is not None else None, "notes": None,
        })

    # One window already on the calendar, so the planner can show conflict avoidance.
    day = date.today() + timedelta(days=(5 - date.today().weekday()) % 7 or 7)  # next Saturday
    start = datetime.combine(day, time(20))
    db.insert_maintenance(ids["Okta"], "Certificate rotation: rotate the Okta SAML signing certificate",
                          2, start.isoformat(), (start + timedelta(hours=2)).isoformat(), _d(12))
    return len(DEMO_APPS)
