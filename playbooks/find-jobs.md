# Playbook: find roles

Postings move through three stages: **holding** (found, not checked) -> **qualify** (description
fetched, fit scored) -> **jobs.json** (worth applying to, each with an id like `JOB-004`).

## A posting the person already found

```bash
career-engine add-job --url "https://boards.greenhouse.io/acme/jobs/123"
career-engine add-job --company "Acme" --title "Data Analyst"      # no URL: qualify tries to find it
career-engine add-job --company "Acme" --title "Data Analyst" --jd-file jd.txt   # pasted description: always qualifies
```

## Scan their watchlist for new postings

```bash
career-engine source scan
```

Checks every company in `data/ats_watchlist.json` and prints new postings that match. It writes a
review queue and never adds jobs on its own: show the person the list, and `add-job` the ones they
want.

## Qualify

```bash
career-engine qualify run
```

For each queued posting: finds the direct application URL, fetches the full description, skips
anything too thin to judge, scores fit 1-10 against `data/fit_rubric.md`, and promotes the keepers
into `data/jobs.json`. It prints one line per posting: promoted (with score and reason), held
(with why: usually no fetchable description; fix by pasting it with `--jd-file`), or dropped
(dead link). Report the scores and reasons to the person. If scores look wrong, the rubric
is wrong: edit `data/fit_rubric.md` with the person (what they want, what they'd refuse) and rerun.
