# Playbook: run it every day

```bash
career-engine engage run --dry-run     # shows what it would do, changes nothing
career-engine engage run               # does it
```

The daily routine tidies the job list and contacts, and (if turned on) qualifies new postings and
stages applications to the submit brink. It sorts results into: done automatically / staged for
the person to review / needs work. Lanes that act outside the computer are off until enabled in
`data/engage_config.json`:

| Setting | Default | Turns on |
|---|---|---|
| `enable_hygiene` | true | fixing malformed job and contact records |
| `enable_sourcing` | false | scanning the watchlist and qualifying new postings |
| `enable_staging` | false | filling forms for jobs scoring at least `min_fit` (stops before submit) |
| `commit` | false | one git commit of changed data per run, for easy undo |

Schedule it with whatever the person uses: cron, Windows Task Scheduler, or their agent's own
scheduler (Claude Code and Codex both have one). Start with `--dry-run` for a few days.
