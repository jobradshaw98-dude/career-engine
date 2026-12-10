# career-engine

[![CI](https://github.com/jobradshaw98-dude/career-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/jobradshaw98-dude/career-engine/actions/workflows/ci.yml)
&nbsp;Linux · macOS · Windows &nbsp;·&nbsp; works with Claude Code, Codex, Gemini CLI, Grok, Cursor or any OpenAI-compatible model

**Give it a folder with your resume. It builds your profile, asks what's missing, then finds
roles, scores your fit, writes a tailored one-page resume and cover letter for each, and fills the
application form, stopping one click before submit.**

I built this for my own job search. v2 makes it
usable by anyone: point your AI agent at this repo, or run the commands yourself.

> ### It never clicks submit, and it never invents experience.
> Every claim comes from your own documents and answers. You review each document and filled form,
> then *you* submit. See [Safety & scope](#safety--scope).

---

## Quick start

### With an AI agent (easiest)

Open this repo in Claude Code, Codex, Cursor, Gemini CLI, or any coding agent, and say:

> *Set up career-engine for me. My resume and career documents are in `~/Documents/career`.*

The agent reads [`AGENTS.md`](AGENTS.md), installs everything, builds your profile, asks you the
questions it needs, and checks it's ready. A portable [`SKILL.md`](skills/career-engine/SKILL.md)
is included for agents that load skills.

### By hand

```bash
git clone https://github.com/jobradshaw98-dude/career-engine && cd career-engine
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .

career-engine init --from ~/Documents/career   # reads PDF / Word / Markdown / text / LinkedIn export
career-engine questions --ask                  # fills the gaps it found
career-engine init --refresh                   # rebuilds your documents with your answers
career-engine doctor                           # READY? if not, it tells you the next step
```

Then:

```bash
career-engine add-job --url "https://boards.greenhouse.io/acme/jobs/123"
career-engine qualify run              # fetch the description, score your fit 1-10, promote keepers
career-engine build --job JOB-001      # tailored one-page resume + cover letter (PDF)
career-engine apply --job JOB-001 --live   # fill the real form, then STOP for your review
```

`career-engine source scan` checks a watchlist of companies' job boards for new postings, and
`career-engine engage run` does the daily tidy-up and staging on its own. Each task has a
step-by-step guide in [`playbooks/`](playbooks/).

## What it needs

- **Python 3.11+** and a **Chromium-family browser** (Edge, Chrome or Chromium) to render PDFs.
- **One AI to draft with.** It uses the first it finds:

  | You have | Setup |
  |---|---|
  | Claude Code (`claude`), Codex (`codex`) or Gemini CLI (`gemini`), logged in | nothing: runs on your existing plan |
  | An OpenAI, xAI (Grok) or OpenRouter API key | `OPENAI_API_KEY` / `XAI_API_KEY` / `OPENROUTER_API_KEY` |
  | A local model (Ollama, LM Studio, vLLM) or another compatible API | `CAREER_ENGINE_BASE_URL` + `CAREER_ENGINE_MODEL` |
  | Any other CLI that reads a prompt on stdin | `CAREER_ENGINE_LLM_CMD="your-cli -p"` |

  No AI configured at all? `career-engine init --from <folder> --no-llm` writes a task file your
  agent can complete by hand. It never falls back to a paid API you didn't choose.
- **For filling live forms only:** `playwright install chromium`.

## What setup builds

`init` reads everything in your folder (resume, CV, LinkedIn export, past cover letters, reviews,
project notes) and writes:

| File | Used for |
|---|---|
| `data/master_resume.md` | every fact about you; the source all drafting draws from |
| `data/profile/profile.json` | structured roles, bullets, skills the resume builder selects from |
| `data/profile/applicant_profile.json` | contact details and standard answers for application forms |
| `data/profile/narrative.md`, `voice_profile.md` | who you are and how you write (learned from your own writing) |
| `data/profile/capabilities.md` | the only basis for answering yes/no screening questions |
| `data/fit_rubric.md` | how postings are scored for *you* |

Anything it can't find stays empty and becomes a question; it never fills gaps with guesses. All
of these are git-ignored and yours to edit.

## What it produces

| Résumé | Cover letter |
|---|---|
| ![sample résumé](docs/img/sample_resume.png) | ![sample cover letter](docs/img/sample_cover_letter.png) |

*Generated from the bundled sample profile ("Sam Rivera", a fictional person) against a sample job.
Tailored to the posting, grounded only in the profile, auto-fit to one page.*

---

## Safety & scope

- **It never submits on its own.** Forms are filled and verified to the submit button; the click is
  yours. (The one built-in submit command, `python -m apply_engine.finish_cli <job> --submit`, only runs
  when you type a confirmation at a real terminal; scripts and AI agents can't trigger it.)
- **It never invents.** Answers come from your facts; fixed rule checks block invented tools,
  numbers, employers or outcomes, and anything that fails goes back to you.
- **Sensitive answers stay yours.** Work authorization and sponsorship are answered only from what
  you set (`work_authorized`, `requires_sponsorship`), and office/relocation questions only when
  `open_to_office_and_relocation` is "Yes"; until then every such question is left for you. Self-identification answers default to "prefer not to say".
- **No CAPTCHA solving, no anti-detection, no LinkedIn automation.** It stops and hands off.
- **Your data stays on your machine** except what your chosen AI provider sees when drafting.
- **You own ToS compliance** for the sites you use it on, for your own applications.

## Architecture

The whole pipeline is **AI-orchestrated**, but the decisions that must be exact are made by
**deterministic, tested code**, not the model. Four kinds of moving part: an **AI routine** (a stage
that runs end-to-end), a **subagent** (a smaller AI spun up for one bounded job), a **tool / gate**
(deterministic Python), and a **skill** (a markdown rule-sheet the AI loads). The flow: `source`
finds leads → `qualify` enriches and scores them → `build` drafts the documents → `apply` fills the
form → **you** submit. `engage` is the daily routine that drives it all to
the brink autonomously.

```mermaid
flowchart TD
    subgraph SRC["① source · routine"]
        direction TB
        FEEDS["scan ATS feeds<br/>Greenhouse · Lever · Ashby"]:::tool
        ALERTS["LinkedIn job alerts<br/>(needs your inbox)"]:::priv
    end
    SRC --> HOLD[("holding<br/>unqualified stubs")]:::data

    HOLD --> QUAL
    subgraph QUAL["② qualify · routine"]
        direction TB
        RES["resolve direct URL"]:::tool --> JD["fetch full JD"]:::tool --> GATE["enrichment gate<br/>≥1200 chars + real URL"]:::tool --> FIT["fit-score<br/>rubric skill + model"]:::skill
    end
    QUAL -->|promote| JOBS[("jobs<br/>qualified")]:::data

    JOBS --> BUILD["③ build · routine<br/>tailor résumé + cover + answers<br/>(model drafts)"]:::routine
    BUILD --> AUD
    subgraph AUD["④ audit"]
        direction TB
        GATE2["deterministic gate DECIDES<br/>fabrication / forbidden-phrase"]:::tool
        DA["draft-auditor subagent<br/>+ quality judge — ADVISORY"]:::sub
    end
    AUD --> APP
    subgraph APP["⑤ apply · routine"]
        direction TB
        ADP["ats_detect → adapter<br/>gh · lever · ashby · workday · generic"]:::tool --> CV["converge<br/>fill + verify"]:::tool --> GT["gates → finish<br/>staged to brink"]:::tool
    end
    ADP -. "adapter can't drive" .-> FD["form-driver subagent<br/>live browser"]:::sub
    FD --> GT
    APP --> SUB["⑥ submit<br/>YOU — manual (reCAPTCHA v3)"]:::human
    SUB --> TRK["⑦ track · reply-tracker subagent<br/>inbox → classify → status"]:::sub

    ENG["⑧ engage · daily routine<br/>drives ①–⑤ to the brink autonomously<br/>buckets A/B/C · journal + one-commit rollback"]:::routine
    ENG -. "daily, autonomous" .-> QUAL
    ENG -.-> APP
    ENG --> HYG["contact hygiene<br/>deterministic repair"]:::tool
    ENG -.-> WP["warm-path<br/>stub — plug in your own keys"]:::priv

    classDef routine fill:#1e3a5f,stroke:#5b9bd5,color:#eaf2fb;
    classDef sub fill:#2a1f3d,stroke:#a472d9,color:#f1e9fb;
    classDef tool fill:#11261a,stroke:#3fa66a,color:#e7f7ed;
    classDef skill fill:#10303a,stroke:#46b3c9,color:#e3f6fb;
    classDef human fill:#222,stroke:#cfcf55,color:#fbfbe2;
    classDef data fill:#1c1c22,stroke:#8a8a99,color:#e8e8ef;
    classDef priv fill:#2b2b2b,stroke:#888,color:#cfcfcf,stroke-dasharray:4 3;
```

**Legend** — 🟦 AI routine · 🟪 subagent · 🟩 deterministic tool / gate · 🟦̲ skill (markdown rules) ·
🟨 you · ⬛ data store · ▱ dashed = needs your own keys or part of the broader system. The model
drafts and scores; every must-be-exact decision (filled? fabricated? promote? safe to submit?) is a
tested gate. Note the **audit** stage: the deterministic gate **decides**; the LLM accuracy and
quality judges are **advisory** review — your own eyes plus the gate are the submit authority.

> **What ships in this repo:** `source`, `qualify`, `build`, `apply`, and `engage` all run here —
> `engage` ships its reversibility spine (per-run journal + scoped, opt-in git commit for rollback)
> and its deterministic contact-hygiene lane. The **dashed** nodes need your own keys or belong to the
> broader [ARIA](https://github.com/jobradshaw98-dude/aria-fleet) system this was extracted from: the
> LinkedIn-alert source feed (your inbox), `warm-path` outreach (plug in your own contact-source +
> email-verify provider), and the `form-driver` / `reply-tracker` subagents. The fit rubric ships as a
> generic example — replace it with your own.

## Test suite

About **1,100 offline tests**: no API key, network, browser or model needed. The suite parses saved
copies of real ATS forms and fakes every model call; the test setup blocks real model calls and
network requests outright.

```bash
pip install -e ".[test]"
pytest -q
```

Opt-in groups need host resources CI doesn't have: `pytest -m browser` (drives a live browser) and
`pytest -m llm` (calls your real AI backend). CI runs the offline suite on Linux, macOS and Windows,
Python 3.11 and 3.12.

## Layout

| Path | Role |
|---|---|
| `AGENTS.md`, `playbooks/`, `skills/career-engine/SKILL.md` | instructions for AI agents (any harness) |
| `apply_engine/onboard/` | `init` / `questions` / `answer` / `doctor` / `add-job` |
| `apply_engine/backends.py` | which AI drafts: Claude, Codex, Gemini, any OpenAI-compatible API, any CLI |
| `apply_engine/source/`, `qualify/` | find postings; fetch, score and promote them |
| `apply_engine/builder/` | tailored resume + cover letter to PDF |
| `apply_engine/adapters/`, `converge.py`, `finish.py` | per-ATS form filling, fill-and-verify loop, stop-before-submit |
| `apply_engine/{completeness,compliance,screening,quality_judge}.py` | the fixed-rule gates |
| `apply_engine/engage/` | the daily routine |
| `apply_engine/skills/` | the prompts the engine uses (plain markdown) |
| `examples/` | the fictional sample profile and files |

## About

Built by **Jordan Bradshaw**, an R&D / simulation engineer who builds multi-agent AI systems that
do real work. career-engine is the job-search part of a larger personal agent system,
[ARIA](https://github.com/jobradshaw98-dude/aria-fleet).

## License

[MIT](LICENSE) © 2026 Jordan Bradshaw.
