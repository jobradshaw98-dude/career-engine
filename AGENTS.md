# AGENTS.md: instructions for any AI agent working in this repo

You are an AI agent (Claude Code, Codex, Cursor, Gemini CLI, Grok, or anything else that reads
this file) helping a person run their job search with career-engine. This file is the whole
contract. The step-by-step procedures are in [`playbooks/`](playbooks/).

## What career-engine does

It finds job postings, scores how well each one fits the person, writes a tailored one-page
resume and cover letter, and fills the application form, then **stops before submit**. The
person reviews and clicks submit themselves. Everything it writes comes from the person's own
documents; it does not invent experience.

## Rules you must follow

1. **Never submit an application, send a message, or post anything for the person.** The engine
   stops one click short by design. Do not work around that, and never run
   `finish_cli --submit` (it asks the person to type a confirmation at their own terminal).
2. **Never invent facts about the person.** Every claim comes from their documents or their
   answers to you. If something is missing, ask them.
3. **Never solve or bypass CAPTCHAs, and never automate LinkedIn** (it bans accounts).
4. **Work authorization, sponsorship, salary, disability, veteran status, race and gender are
   the person's to answer.** Ask; never guess. The engine leaves work-auth questions for the person
   until `work_authorized` and `requires_sponsorship` are set in their application details, and
   office/relocation questions until `open_to_office_and_relocation` is "Yes".
5. **Their data stays local.** Everything personal is git-ignored. Never commit it, paste it into
   an issue, or send it to a service the person didn't choose.
6. **Show the person what you produced** (the PDFs, the filled form) before they act on it.

## Set up a new user (do this first)

Follow [`playbooks/setup.md`](playbooks/setup.md). Short version:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e .          # Windows: .venv\Scripts\python.exe -m pip install -e .
career-engine init --from "<folder with their resume and career documents>"
career-engine questions --json                 # ask the person these, in chat
career-engine answer q1 "<their answer>"       # record each answer (--skip if they don't know)
career-engine init --refresh                   # rebuild documents with the answers
career-engine doctor --json                    # repeat until "ready": true
```

`init` needs an AI backend to draft with. It uses the first it finds: the `claude`, `codex` or
`gemini` CLI, an `OPENAI_API_KEY` / `XAI_API_KEY` / `OPENROUTER_API_KEY`, a local
OpenAI-compatible server (`CAREER_ENGINE_BASE_URL`), or any CLI that reads stdin
(`CAREER_ENGINE_LLM_CMD="your-cli -p"`). If none is available, run
`career-engine init --from <folder> --no-llm` and do the extraction yourself by following
`data/intake/AGENT_TASK.md`. You are a capable model; the prompts it points to are written for you.

## Daily use

| The person wants to... | Playbook | Main commands |
|---|---|---|
| Set up or update their profile | [setup.md](playbooks/setup.md) | `init`, `questions`, `answer`, `doctor` |
| Find roles | [find-jobs.md](playbooks/find-jobs.md) | `add-job`, `source scan`, `qualify run` |
| Get a tailored resume + cover letter | [tailor.md](playbooks/tailor.md) | `build --job <id>` |
| Fill an application form | [apply.md](playbooks/apply.md) | `apply --job <id> --live` |
| Run it every day | [daily.md](playbooks/daily.md) | `engage run` |

Run `career-engine` with no arguments for the command list, and `career-engine <command> -h`
for options. `career-engine doctor` always tells you the next step.

## Where things live

| Path | What it is |
|---|---|
| `data/` (or `$CAREER_ENGINE_HOME`) | everything about one person: profile, jobs, applications, settings, setup answers. Point `CAREER_ENGINE_HOME` at another folder to set up a second person |
| `data/master_resume.md` | every fact about the person; the drafting source of truth |
| `data/profile/profile.json` | structured facts the resume builder selects from |
| `data/profile/applicant_profile.json` | contact details and standard answers for forms |
| `data/profile/{narrative,voice_profile,capabilities}.md` | who they are, how they write, yes/no screening facts |
| `data/fit_rubric.md` | how postings are scored for this person |
| `apply_engine/skills/*.md` | the prompts the engine uses (readable by you) |
| `out/` | generated PDFs |

All of those personal files are git-ignored and are the person's to edit. When they correct a
fact, edit the file (or record it with `career-engine answer`), then rebuild.

## Working on the code

`pip install -e ".[test]"` then `pytest -q`: about 1,100 offline tests, no network, browser or
model needed. Tests must never call a real model or the network (the test setup blocks both).
