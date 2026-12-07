"""
Integration: AI writing assistant (OpenAI API, gpt-5.4-nano with the class key).

Business purpose: write the two documents IT would otherwise write by hand:
  1. the employee notice for a planned downtime window
  2. an executive summary of SaaS compliance risk for leadership

Only non-sensitive facts are sent (app names, scores, finding titles, dates).
No API keys, passwords or personal data are ever included in a prompt.
"""
from openai import OpenAI, OpenAIError

MAX_OUTPUT_CHARS = 4000


def _ask(config, system_prompt, user_prompt):
    """Send one prompt. Returns (text, error). Exactly one of the two is None."""
    api_key = config.get("OPENAI_API_KEY")
    if not api_key:
        return None, "AI is not configured (OPENAI_API_KEY is missing from .env)."
    try:
        client = OpenAI(api_key=api_key, base_url=config.get("OPENAI_BASE_URL") or "https://api.openai.com/v1",
        timeout=30, max_retries=1)
        response = client.chat.completions.create(
            model=config.get("OPENAI_MODEL", "gpt-5.4-nano"),
            messages=[{"role": "system", "content": system_prompt},
                      {"role": "user", "content": user_prompt}],
        )
        text = (response.choices[0].message.content or "").strip()
        if not text:
            return None, "The AI service returned an empty response."
        return text[:MAX_OUTPUT_CHARS], None
    except OpenAIError as exc:
        return None, f"The AI service is unavailable right now ({type(exc).__name__})."


def draft_downtime_notice(config, maint):
    system = ("You are an IT communications writer at a construction company. Write short, clear, "
              "friendly notices for office staff and field crews. Plain text only, no markdown. "
              "Include a subject line, when the outage starts and ends, what is affected, why, "
              "and what employees should do. Keep it under 150 words.")
    user = (f"Application: {maint['app_name']}\n"
            f"Window start: {maint['window_start']}\n"
            f"Window end: {maint['window_end']}\n"
            f"Reason for maintenance: {maint['reason']}\n"
            f"Number of users affected: {maint.get('users_count', 0)}")
    return _ask(config, system, user)


def compliance_summary(config, apps, spend, portfolio):
    system = ("You are a cybersecurity analyst writing for a construction company's leadership team, "
              "who are not technical. Using only the data provided, write a summary of SaaS risk in "
              "plain text (no markdown symbols): a two-sentence overview, then the top three risks "
              "with the business impact of each, then three recommended next steps. Under 250 words.")
    lines = [
        f"Apps tracked: {portfolio['total']}, average compliance score {portfolio['avg_score']}/100",
        f"Compliant: {portfolio['good']}, needs attention: {portfolio['warn']}, at risk: {portfolio['risk']}",
        f"MFA coverage {portfolio['mfa_pct']}%, SSO coverage {portfolio['sso_pct']}%",
        f"Monthly SaaS spend ${spend['monthly']:,.0f}; auto-renewing in next 60 days: "
        f"${spend['auto_renew_commitment']:,.0f} across {spend['auto_renew_count']} apps",
        "Per-app results (lowest score first):",
    ]
    for a in sorted(apps, key=lambda x: x["result"]["score"])[:10]:
        titles = "; ".join(f["title"] for f in a["result"]["findings"]) or "no findings"
        lines.append(f"- {a['name']} ({a.get('data_sensitivity')} data): score "
                     f"{a['result']['score']}; findings: {titles}")
    return _ask(config, system, "\n".join(lines))
