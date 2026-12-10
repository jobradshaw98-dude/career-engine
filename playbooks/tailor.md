# Playbook: tailored resume and cover letter

```bash
career-engine build --job JOB-004                    # both documents
career-engine build --job JOB-004 --type resume      # just one
career-engine build --jd-file jd.txt --company Acme --title "Analyst"   # a posting not in jobs.json
```

Output: one-page PDFs in `out/<job-id>/`. The builder picks and rephrases facts from
`apply_engine/builder/profile.json` to fit the posting; it never adds a fact that isn't there.

Show the person both PDFs. When they want a change:
- **A fact is wrong or missing**: fix it in `profile.json` (and `data/master_resume.md`), then rebuild.
  Fixing the source fixes every future application.
- **Wording or emphasis**: rebuild; or note the preference in `apply_engine/voice_profile.md` so it
  sticks.
