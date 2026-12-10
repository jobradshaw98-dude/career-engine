# Playbook: fill an application (never submit)

```bash
career-engine apply --job JOB-004 --dry-run      # reads the form and plans; touches nothing
career-engine apply --job JOB-004 --live         # opens the real form, fills it, verifies, STOPS
career-engine apply --job JOB-004 --live --answer   # also drafts answers to the custom questions
```

Needs `playwright install chromium` once. Supports Greenhouse, Lever, Ashby and Workday forms,
with a generic fallback.

What happens:
- Standard fields come from `data/profile/applicant_profile.json`; the tailored resume and cover
  letter are attached (built first if missing).
- With `--answer`, custom questions are drafted from the person's facts, then checked by fixed
  rules for invented claims. Anything that fails is left for the person.
- Yes/no screening questions are answered only when `data/profile/capabilities.md` clearly covers them.
- Work authorization: answered only from the person's own `work_authorized` / `requires_sponsorship`.
- It stops on a CAPTCHA, and always before the final submit click.

Afterwards, tell the person exactly what still needs them (the run lists it), and that they must
review the filled form and click submit themselves. Do not click it for them.
