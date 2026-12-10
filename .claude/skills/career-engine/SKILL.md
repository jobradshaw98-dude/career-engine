---
name: career-engine
description: Run a job search with career-engine - set up a profile from the user's resume folder, find and score job postings, write tailored one-page resumes and cover letters, and fill application forms up to (never past) the submit button. Use when the user wants help finding jobs, tailoring a resume or cover letter to a posting, or applying, and the career-engine repo is (or should be) cloned.
---

# career-engine

career-engine is a command-line job-search pipeline. You drive it; the person decides.

**First:** if the repo isn't cloned, clone `https://github.com/jobradshaw98-dude/career-engine`,
then read its `AGENTS.md`. It holds the rules (never submit, never invent facts, ask about work
authorization) and links a playbook for each task:

- new user -> `playbooks/setup.md` (`career-engine init --from <their folder>`, then ask the
  questions from `career-engine questions --json`, record answers, `init --refresh`, `doctor`)
- find roles -> `playbooks/find-jobs.md` (`add-job`, `source scan`, `qualify run`)
- tailored documents -> `playbooks/tailor.md` (`build --job <id>`)
- fill an application -> `playbooks/apply.md` (`apply --job <id> --live`, stops before submit)
- every day -> `playbooks/daily.md` (`engage run`)

`career-engine doctor` always says what the next step is. Show the person every document and
filled form before they act on it.
