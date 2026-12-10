"""`career-engine init` — build every setup file from the person's own documents.

    career-engine init --from ~/Documents/career        # a folder, or files, or both
    career-engine questions                              # what is still missing
    career-engine questions --ask                        # answer them in the terminal
    career-engine answer q3 "555-0100"                   # or answer one at a time (agents use this)
    career-engine init --refresh                         # rebuild with the new answers

Two model calls: one turns the documents into structured facts plus a list of questions, the
second writes the grounding documents (master resume, narrative, voice, capability facts, fit
rubric). Both prompts live in apply_engine/skills/intake-*.md, so an AI agent with no backend
configured can do the same job by hand (`career-engine init --from X --no-llm` writes the task).

Never invents facts: anything unknown is left empty and becomes a question.
"""
from __future__ import annotations

import argparse
import os
import time
import json
import re
import shutil
import sys
from pathlib import Path

from .. import backends, config
from . import paths
from .ingest import ingest

_SKILLS = config.PKG_DIR / "skills"
_LOCK_STALE_S = 30 * 60  # a lock older than this is from a crashed run


# --------------------------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------------------------
def _skill(name: str) -> str:
    text = (_SKILLS / f"{name}.md").read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("\n---\n", 1)[-1]
    return text.strip()


def parse_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply (tolerates code fences and chatter)."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    start = t.find("{")
    if start < 0:
        raise ValueError("no JSON object in reply")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        c = t[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(t[start:i + 1])
    raise ValueError("unterminated JSON object in reply")


def _write(path: Path, content: str, written: list):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8", errors="replace") != content:
        # A dated copy every time, so a second refresh can't overwrite the backup that holds
        # the person's own edits.
        import datetime as _dt
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copyfile(path, path.with_name(f"{path.name}.{stamp}.bak"))
    path.write_text(content, encoding="utf-8")
    written.append(path)


def _dump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def set_path(obj: dict, dotted: str, value):
    keys = dotted.split(".")
    cur = obj
    for k in keys[:-1]:
        if not isinstance(cur.get(k), dict):
            cur[k] = {}
        cur = cur[k]
    cur[keys[-1]] = value


def seed_pipeline_files() -> list:
    """Create the working files (empty job lists, default config) if they don't exist yet."""
    made = []
    for _name, (path, default) in paths.pipeline_files().items():
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(default, Path):
            shutil.copyfile(default, path)
        else:
            path.write_text(default, encoding="utf-8")
        made.append(path)
    return made


# --------------------------------------------------------------------------------------------
# answers / questions state
# --------------------------------------------------------------------------------------------
def _answers_path() -> Path:
    return paths.intake() / "answers.json"


def _questions_path() -> Path:
    return paths.intake() / "questions.json"


def load_answers() -> dict:
    p = _answers_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def load_questions() -> list:
    p = _questions_path()
    if not p.exists():
        return []
    answered = load_answers()
    return [q for q in json.loads(p.read_text(encoding="utf-8")) if q.get("id") not in answered]


MAX_NEW_QUESTIONS = 15          # first run
MAX_NEW_QUESTIONS_REFRESH = 6   # each refresh: only the most important gaps still open
_STOP = set("""a an the and or of to in on for with at by from your you yours do does did is are was
were be been have has had what which who whom how when where why would could should will can any
this that these those it its as about there their them they we our us i me my if than then into
please tell give list share describe""".split())


def _words(text: str) -> set:
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9&$%]+", (text or "").lower())
            if w not in _STOP and len(w) > 2}


def _same_question(a: set, b: set) -> bool:
    """Two questions count as the same when they share most of their meaningful words."""
    if not a or not b:
        return False
    return len(a & b) / min(len(a), len(b)) >= 0.6


def _skipped_fields(answers: dict) -> set:
    p = _questions_path()
    by_id = {q.get("id"): q for q in (json.loads(p.read_text(encoding="utf-8")) if p.exists() else [])}
    return {by_id.get(qid, {}).get("field") for qid, a in answers.items()
            if a.get("skipped") and by_id.get(qid, {}).get("field")}


def _asked_before() -> list:
    p = _questions_path()
    return [q.get("question", "") for q in (json.loads(p.read_text(encoding="utf-8")) if p.exists() else [])
            if q.get("question")]


def _answers_markdown(answers: dict) -> str:
    lines = ["# Answers the person gave during setup", ""]
    skipped = []
    for qid, a in answers.items():
        if a.get("skipped"):
            skipped.append(a.get("question", ""))
            continue
        lines += [f"**Q ({qid}):** {a.get('question', '')}", f"**A:** {a.get('answer', '')}", ""]
    if skipped:
        lines += ["## Not answered (the person didn't know or chose not to say)",
                  "Treat each of these as UNKNOWN: do not state, assume or commit to anything about "
                  "them in any document, and list them under ESCALATE in the capability facts.", ""]
        lines += [f"- {q}" for q in skipped] + [""]
    return "\n".join(lines)


def get_path(obj: dict, dotted: str):
    cur = obj
    for k in dotted.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def _field_target(field: str):
    """(file, sub-path) when an answer can be written straight into a profile field."""
    field = (field or "").strip()
    if not field.startswith(("applicant.", "profile.")):
        return None, ""
    which, sub = field.split(".", 1)
    return paths.files()[which], sub


def _applies_directly(field: str) -> bool:
    """Only plain text fields take an answer verbatim. A field holding a group of values (like
    self_id or work_history) is never overwritten by one sentence; that answer is folded in by
    `init --refresh` instead."""
    f, sub = _field_target(field)
    if not f:
        return False
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return not isinstance(get_path(data, sub), (dict, list))


def record_answer(qid: str, answer: str, skip: bool = False) -> str:
    """Save one answer (or a skip: "the person doesn't know / won't say"; never asked again).
    A question tied to a plain field updates that file at once; every answer is also kept as a
    source document, so `init --refresh` folds it into the prose files."""
    questions = {q["id"]: q for q in (json.loads(_questions_path().read_text(encoding="utf-8"))
                                      if _questions_path().exists() else [])}
    q = questions.get(qid)
    if not q:
        raise KeyError(f"no question {qid!r}; run `career-engine questions` to list them")
    answers = load_answers()
    field = (q.get("field") or "").strip()
    direct = (not skip) and _applies_directly(field)
    answers[qid] = {"question": q.get("question", ""), "field": field if direct else "",
                    "answer": "" if skip else answer, "skipped": skip}
    paths.intake().mkdir(parents=True, exist_ok=True)
    _answers_path().write_text(_dump(answers), encoding="utf-8")
    (paths.intake() / "answers.md").write_text(_answers_markdown(answers), encoding="utf-8")
    if skip:
        return f"skipped {qid}; it won't be asked again"
    if not direct:
        return f"saved answer to {qid} (run `career-engine init --refresh` to fold it in)"
    f, sub = _field_target(field)
    data = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    set_path(data, sub, answer)
    if f.name == "applicant_profile.json" and sub == "full_name" and answer and not data.get("first_name"):
        data["first_name"], _, data["last_name"] = answer.partition(" ")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(_dump(data), encoding="utf-8")
    return f"saved answer to {qid} (updated {f.name})"


# --------------------------------------------------------------------------------------------
# the build
# --------------------------------------------------------------------------------------------
# A normal step takes 2-5 minutes. A call that is still silent after 8 is almost always stuck, so
# it is stopped and tried once more (worst case ~16 minutes, not an open-ended wait).
INIT_STEP_TIMEOUT = 480


class _Heartbeat:
    """Prints "still working" every 30 s during a long model call, so a person or an agent
    watching the output can tell it is alive (and doesn't start a second copy)."""

    def __init__(self, label: str, every: float = 30.0):
        import threading
        self.label, self.every = label, every
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        import time
        start = time.monotonic()
        while not self._stop.wait(self.every):
            mins, secs = divmod(int(time.monotonic() - start), 60)
            print(f"  ...still {self.label} ({mins}m{secs:02d}s). Don't start another run; this one is working.",
                  flush=True)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        return False


def _call_json(prompt: str, system: str, label: str, llm=None) -> dict:
    def _live(p, s):
        with _Heartbeat(label):
            return backends.complete(p, system=s, timeout=INIT_STEP_TIMEOUT)
    call = llm or _live
    reply = call(prompt, system)
    try:
        return parse_json(reply)
    except ValueError as e:
        retry = (f"{prompt}\n\nYour previous reply could not be parsed as JSON ({e}). "
                 "Reply again with the JSON object only.")
        try:
            return parse_json(call(retry, system))
        except ValueError as e2:
            raise RuntimeError(f"{label}: the model did not return valid JSON ({e2}).") from e2


def _check_facts(facts: dict) -> list:
    problems = []
    prof = facts.get("profile") or {}
    if not (prof.get("identity") or {}).get("name"):
        problems.append("no name found")
    if not prof.get("work_history") and not prof.get("education"):
        problems.append("no work history or education found")
    return problems


_PLACEHOLDER = re.compile(r"\b(FILL_ME|TBD|N/A|lorem ipsum)\b", re.IGNORECASE)


def _scrub(obj):
    """Blank any placeholder a model slipped in, so doctor and questions catch it as missing."""
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    if isinstance(obj, str) and _PLACEHOLDER.fullmatch(obj.strip() or "x"):
        return ""
    return obj


def build(sources: str, llm=None, log=print) -> dict:
    """Run both extraction steps over `sources` (combined document text). Returns
    {"written": [...paths], "questions": [...]} ."""
    log("  step 1 of 2: reading your documents into structured facts...")
    asked = _asked_before()
    asked_block = ("\n\n# QUESTIONS ALREADY ASKED (answered, or the person chose not to answer)\n"
                   "Do NOT ask these again or reword them. Ask only about important gaps that are "
                   "still open; an empty list is the right answer when nothing important is missing.\n"
                   + "\n".join(f"- {q}" for q in asked)) if asked else ""
    facts = _call_json(f"# THE PERSON'S DOCUMENTS\n{sources}{asked_block}", _skill("intake-facts"),
                       "reading your documents", llm)
    facts = _scrub(facts)
    problems = _check_facts(facts)
    if problems:
        raise RuntimeError("Could not build a profile from these documents: " + "; ".join(problems)
                           + ". Add a resume or CV to the folder and run init again.")
    profile, applicant = facts.get("profile") or {}, facts.get("applicant") or {}

    # answers already given win over anything re-extracted
    for a in load_answers().values():
        field = (a.get("field") or "")
        if field.startswith("applicant.") and a.get("answer"):
            set_path(applicant, field.split(".", 1)[1], a["answer"])
        elif field.startswith("profile.") and a.get("answer"):
            set_path(profile, field.split(".", 1)[1], a["answer"])

    log("  step 2 of 2: writing your resume, narrative, voice, capability facts and fit rubric...")
    docs = _call_json(
        f"# STRUCTURED PROFILE\n{_dump(profile)}\n# THE PERSON'S DOCUMENTS\n{sources}",
        _skill("intake-docs"), "writing your documents", llm)

    f = paths.files()
    written: list = []
    _write(f["profile"], _dump(profile), written)
    _write(f["applicant"], _dump(applicant), written)
    for key, name in (("master_resume_md", "master_resume"), ("narrative_md", "narrative"),
                      ("voice_profile_md", "voice_profile"), ("capabilities_md", "capabilities"),
                      ("fit_rubric_md", "fit_rubric")):
        text = (docs.get(key) or "").strip()
        if text:
            _write(f[name], text + "\n", written)

    answered = load_answers()
    answered_fields = {a.get("field") for a in answered.values() if a.get("field")}
    answered_fields |= _skipped_fields(answered)
    paths.intake().mkdir(parents=True, exist_ok=True)
    old = json.loads(_questions_path().read_text(encoding="utf-8")) if _questions_path().exists() else []
    keep = old  # every earlier question stays (answered, skipped or still open); only new gaps are added
    used = [int(m.group(1)) for q in old if (m := re.fullmatch(r"q(\d+)", str(q.get("id", ""))))]
    next_n = max(used, default=0) + 1
    seen_fields = answered_fields | {q.get("field") for q in old if q.get("field")}
    seen = [_words(q.get("question", "")) for q in old]
    cap = MAX_NEW_QUESTIONS_REFRESH if old else MAX_NEW_QUESTIONS
    questions = []
    for q in facts.get("questions") or []:
        if len(questions) >= cap:
            break
        if not isinstance(q, dict) or not q.get("question"):
            continue
        if q.get("field") and q["field"] in seen_fields:
            continue
        w = _words(q["question"])
        if any(_same_question(w, x) for x in seen):  # already asked, maybe in other words
            continue
        seen.append(w)
        if q.get("field"):
            seen_fields.add(q["field"])
        questions.append({"id": f"q{next_n}", "field": q.get("field", ""),
                          "question": q["question"], "why": q.get("why", "")})
        next_n += 1
    _questions_path().write_text(_dump(keep + questions), encoding="utf-8")
    return {"written": written, "questions": questions}


_AGENT_TASK = """# Setup task for an AI agent

No AI backend was used, so YOU (the agent reading this) do the extraction step by hand.
Each skill file describes ONE JSON object. Produce it, then write each key's value to the file
listed below: JSON values as pretty-printed JSON files, the `*_md` values as plain markdown.
Create the folders if they don't exist.

1. Read `{sources}`: the text of the person's documents.
2. Follow `apply_engine/skills/intake-facts.md`. Write:
   - `profile` -> `{profile}`
   - `applicant` -> `{applicant}`
   - `questions` -> `{questions}` (give each an `id` like q1, q2, ...)
3. Follow `apply_engine/skills/intake-docs.md`. Write each document to:
   - `master_resume_md` -> `{master_resume}`
   - `narrative_md` -> `{narrative}`
   - `voice_profile_md` -> `{voice_profile}`
   - `capabilities_md` -> `{capabilities}`
   - `fit_rubric_md` -> `{fit_rubric}`
4. Ask the person the questions (in chat), record each with
   `career-engine answer <id> "<their answer>"`, and update the files with what you learn.
5. Run `career-engine doctor` until everything required passes.

Never invent facts. Leave unknowns empty and ask.
"""


def _write_agent_task(sources_file: Path) -> Path:
    f = paths.files()
    task = paths.intake() / "AGENT_TASK.md"
    task.write_text(_AGENT_TASK.format(sources=sources_file, questions=_questions_path(),
                                       **{k: v for k, v in f.items()}), encoding="utf-8")
    return task


def _print_questions(questions):
    if not questions:
        print("\nNo open questions.")
        return
    print(f"\n{len(questions)} question(s) would make your documents better:")
    for q in questions:
        why = f"  ({q['why']})" if q.get("why") else ""
        print(f"  [{q['id']}] {q['question']}{why}")
    print("\nAnswer them with `career-engine questions --ask`, or one at a time:\n"
          "  career-engine answer <id> \"your answer\"\n"
          "then run `career-engine init --refresh` to rebuild your documents with the answers.")


# --------------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------------
def init_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="career-engine init",
                                 description="Build your career-engine setup from your own documents.")
    ap.add_argument("--from", dest="sources", nargs="+", metavar="PATH",
                    help="folder(s) or file(s): resume, CV, LinkedIn export, cover letters, notes")
    ap.add_argument("--refresh", action="store_true",
                    help="rebuild from the same documents plus the answers you have given")
    ap.add_argument("--no-llm", action="store_true",
                    help="only read the documents and write a task file for an AI agent to finish")
    args = ap.parse_args(argv)

    intake_dir = paths.intake()
    intake_dir.mkdir(parents=True, exist_ok=True)
    src_list = intake_dir / "sources.json"
    if args.refresh:
        if not src_list.exists():
            print("Nothing to refresh yet. Run `career-engine init --from <folder>` first.")
            return 2
        sources = json.loads(src_list.read_text(encoding="utf-8"))
    elif args.sources:
        sources = [str(Path(s).expanduser().resolve()) for s in args.sources]
    else:
        ap.print_help()
        print("\nExample: career-engine init --from ~/Documents/career")
        return 2

    made = seed_pipeline_files()
    if made:
        print(f"Created {len(made)} working file(s) in {paths.data()}")

    answers_md = intake_dir / "answers.md"
    intake = ingest(sources + ([str(answers_md)] if answers_md.exists() else []))
    print(f"Read {len(intake.docs)} document(s):")
    for p, t in intake.docs:
        print(f"  + {Path(p).name} ({len(t):,} chars)")
    for p, why in intake.skipped:
        print(f"  - skipped {Path(p).name}: {why}")
    if not intake.docs:
        print("\nNo readable documents found. Point --from at a folder with your resume "
              "(.pdf, .docx, .md or .txt).")
        return 2
    src_list.write_text(_dump(sources), encoding="utf-8")
    sources_file = intake_dir / "sources.md"
    sources_file.write_text(intake.combined() + "\n", encoding="utf-8")

    if args.no_llm:
        task = _write_agent_task(sources_file)
        print(f"\nDocuments saved to {sources_file}.\nAn AI agent can finish setup by following {task}.")
        return 0
    try:
        backend = backends.active()
    except backends.LLMUnavailable as e:
        task = _write_agent_task(sources_file)
        print(f"\n{e}\n\nOr let an AI agent finish setup by hand: it should follow {task}")
        return 3

    lock = intake_dir / ".init.lock"
    if lock.exists() and (time.time() - lock.stat().st_mtime) < _LOCK_STALE_S:
        print(f"\nAnother `career-engine init` started {int(time.time() - lock.stat().st_mtime)}s ago "
              "and is still building. Wait for it to finish (it prints progress every 30 seconds).\n"
              f"If you're sure it isn't running, delete {lock} and try again.")
        return 4
    lock.write_text(str(os.getpid()), encoding="utf-8")
    print(f"\nBuilding your profile with {backend}. This takes 3-10 minutes; progress is printed "
          "every 30 seconds. Do not start a second run.", flush=True)
    try:
        result = build(intake.combined())
    except (RuntimeError, backends.LLMUnavailable) as e:
        print(f"\nSetup stopped: {e}")
        return 1
    finally:
        lock.unlink(missing_ok=True)
    print("\nWrote:")
    for p in result["written"]:
        print(f"  {p}")
    print("Review these files: they are yours to edit, and the engine only says what they say.")
    _print_questions(load_questions())
    print("\nThen run `career-engine doctor` to check everything is ready.")
    return 0


def questions_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="career-engine questions")
    ap.add_argument("--ask", action="store_true", help="answer the open questions in the terminal")
    ap.add_argument("--json", action="store_true", help="machine-readable list (for agents)")
    ap.add_argument("--skip-all", action="store_true",
                    help="mark every open question as 'don't know / won't say' (never asked again)")
    args = ap.parse_args(argv)
    qs = load_questions()
    if args.skip_all:
        for q in qs:
            record_answer(q["id"], "", skip=True)
        print(f"Skipped {len(qs)} question(s).")
        return 0
    if args.json:
        print(json.dumps(qs, indent=2))
        return 0
    if not args.ask:
        _print_questions(qs)
        return 0
    if not qs:
        print("No open questions.")
        return 0
    print("Type an answer. Enter = ask me later, s = I don't know / skip for good, q = stop.\n")
    for q in qs:
        try:
            ans = input(f"[{q['id']}] {q['question']}\n> ").strip()
        except EOFError:
            break
        if ans.lower() == "q":
            break
        if ans.lower() == "s":
            print("  " + record_answer(q["id"], "", skip=True))
        elif ans:
            print("  " + record_answer(q["id"], ans))
    print("\nRun `career-engine init --refresh` to rebuild your documents with these answers.")
    return 0


def answer_main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="career-engine answer",
                                 description="Record the person's answer to one setup question.")
    ap.add_argument("id", help="question id, e.g. q3")
    ap.add_argument("text", nargs="*", help="the answer")
    ap.add_argument("--skip", action="store_true",
                    help="the person doesn't know or won't say; never ask again")
    args = ap.parse_args(argv)
    if not args.skip and not args.text:
        ap.error("give the answer text, or --skip")
    try:
        print(record_answer(args.id, " ".join(args.text), skip=args.skip))
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    return 0
