# Playbook: set up a new user

Goal: from "here is my resume" to `career-engine doctor` saying READY, without inventing anything.

## 1. Install

```bash
git clone https://github.com/jobradshaw98-dude/career-engine && cd career-engine
python -m venv .venv
# macOS/Linux                              # Windows
.venv/bin/python -m pip install -e .       # .venv\Scripts\python.exe -m pip install -e .
```

Activate the venv (or call `.venv/bin/career-engine`) so `career-engine` is on PATH. Python 3.11+.
A Chromium-family browser (Edge, Chrome or Chromium) is needed to render PDFs.

## 2. Pick the AI it drafts with

Nothing to do if the person already has one of: the `claude`, `codex` or `gemini` CLI logged in,
or an `OPENAI_API_KEY`, `XAI_API_KEY` (Grok) or `OPENROUTER_API_KEY` in the environment.
Otherwise set one of:

```bash
export CAREER_ENGINE_BASE_URL=http://localhost:11434/v1 CAREER_ENGINE_MODEL=llama3.1   # Ollama / LM Studio / vLLM
export CAREER_ENGINE_LLM_CMD="grok -p"                                                  # any CLI: prompt on stdin, answer on stdout
```

To force a choice, set `CAREER_ENGINE_LLM` (claude | codex | gemini | openai | command) or edit
`data/settings.json`. `career-engine doctor` shows which one it found. Subscription CLIs cost
nothing extra; API keys are billed by their provider.

## 3. Gather their documents

Ask the person for a folder with whatever they have: resume or CV (PDF, Word, Markdown, text),
a LinkedIn profile export, past cover letters (these teach it their writing voice), performance
reviews, project write-ups, a portfolio. More material means better documents. Images are skipped.

## 4. Build

```bash
career-engine init --from "/path/to/their/folder"
```

It reads every file, then writes their profile files (listed in AGENTS.md) and a list of questions.
Existing files are backed up (dated `*.bak` copies) before being replaced. It usually takes 1-5 minutes and prints
"still working" every 30 seconds: wait for it, and never start a second copy (it refuses anyway).

No AI backend at all? `career-engine init --from <folder> --no-llm`, then follow
`data/intake/AGENT_TASK.md` yourself: read `data/intake/sources.md`, follow
`apply_engine/skills/intake-facts.md` and `intake-docs.md`, write the files it names.

## 5. Ask the questions

```bash
career-engine questions --json
```

Ask the person each question in your own words, in conversation; batch related ones. Record each:

```bash
career-engine answer q3 "Led the migration; cut monthly close from 6 days to 2"
```

If they don't know or won't say, record that so it is never asked again:

```bash
career-engine answer q7 --skip          # or: career-engine questions --skip-all
```

A question tied to a single field (like their phone number) updates the file at once. Everything
else (results, gaps, goals) is folded in by:

```bash
career-engine init --refresh
```

Always make sure these are answered, because they decide how forms get filled:
- phone, city/country, LinkedIn URL
- **work authorization and sponsorship**: set `work_authorized` and `requires_sponsorship`
  ("Yes"/"No") in `data/profile/applicant_profile.json`. Until both are set, the engine hands every
  work-authorization question back to the person instead of answering it.
- **office / hybrid / relocation**: set `open_to_office_and_relocation` ("Yes"/"No"). Only "Yes"
  lets the engine answer those questions Yes; otherwise it asks the person each time.
- target roles, levels and locations (this drives the fit score)

## 6. Check

```bash
career-engine doctor
```

`init --refresh` only asks about gaps that are still open, so a round or two of steps 5-6 is
normal; stop when `doctor` says READY and the person has nothing more to add. Open questions
are optional improvements, not blockers. Then ask the person to read `data/master_resume.md` and
`data/profile/profile.json`: anything wrong there will be repeated in every application,
so corrections now pay off. Edit the files directly for small fixes.

## 7. Point it at companies

Edit `data/ats_watchlist.json` to the companies they want to watch (it starts with four examples).
Each entry is `{"company": "...", "ats": "greenhouse|lever|ashby", "slug": "..."}`; the slug is
the company's name in its job-board URL (boards.greenhouse.io/**slug**, jobs.lever.co/**slug**,
jobs.ashbyhq.com/**slug**). Then continue with [find-jobs.md](find-jobs.md).
