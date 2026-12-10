"""v2 onboarding + model-backend tests. Every model call is faked; nothing reaches the network."""
import io
import json
import subprocess
import zipfile
from pathlib import Path

import pytest

from apply_engine import _entry, backends, config, work_auth
from apply_engine.onboard import addjob, doctor, paths, setup
from apply_engine.onboard.ingest import ingest


# ----------------------------------------------------------------------------- fixtures
@pytest.fixture
def home(tmp_path, monkeypatch):
    """A fresh install: one data folder holds everything personal."""
    data = tmp_path / "data"
    monkeypatch.setattr(config, "ARIA_DATA", data)
    monkeypatch.setattr(config, "HOLDING_JSON", data / "holding.json")
    monkeypatch.setattr(config, "PROFILE_JSON", data / "profile" / "applicant_profile.json")
    return tmp_path


def _docx(path: Path, text: str):
    xml = ('<?xml version="1.0"?><w:document xmlns:w="w"><w:body>'
           + "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.split("\n"))
           + "</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


FACTS = {
    "profile": {"identity": {"name": "Alex Chen", "email": "alex@example.org", "phone": "",
                             "location": "Denver, CO", "links": {}},
                "headline": "Data analyst", "summary_facts": ["Analyst"],
                "work_history": [{"company": "Acme", "role": "Analyst", "location": "Denver, CO",
                                  "start": "2021", "end": "Present",
                                  "bullets": ["Cut report time 40%."]}],
                "education": [], "skills": {"Tools": ["SQL"]}, "goals": "", "interests": "",
                "personal_thread": ""},
    "applicant": {"first_name": "Alex", "last_name": "Chen", "full_name": "Alex Chen",
                  "email": "alex@example.org", "phone": "FILL_ME", "city": "Denver",
                  "state": "CO", "country": "United States", "work_authorized": "",
                  "requires_sponsorship": ""},
    "questions": [
        {"field": "applicant.phone", "question": "Phone number?", "why": "forms ask"},
        {"field": "", "question": "What changed because of the Acme dashboard?", "why": "impact"},
    ],
}
DOCS = {"master_resume_md": "# Alex Chen\nAnalyst at Acme", "narrative_md": "# Identity narrative\nI analyze.",
        "voice_profile_md": "# Voice\nPlain.", "capabilities_md": "# Capability facts\n## Clear YES\n- SQL — YES",
        "fit_rubric_md": "# Fit rubric\n## The candidate\nAnalyst."}


# ----------------------------------------------------------------------------- ingest
def test_ingest_reads_md_docx_and_reports_skips(tmp_path):
    folder = tmp_path / "career"
    folder.mkdir()
    (folder / "resume.md").write_text("Alex Chen\nAnalyst", encoding="utf-8")
    _docx(folder / "cv.docx", "Acme\nCut report time 40%")
    (folder / "photo.png").write_bytes(b"\x89PNG")
    (folder / "empty.txt").write_text("   ", encoding="utf-8")
    got = ingest([folder])
    names = sorted(Path(p).name for p, _ in got.docs)
    assert names == ["cv.docx", "resume.md"]
    assert "Cut report time 40%" in got.combined()
    skipped = {Path(p).name: why for p, why in got.skipped}
    assert "photo.png" in skipped and "empty.txt" in skipped


def test_ingest_missing_path_is_reported_not_fatal(tmp_path):
    got = ingest([tmp_path / "nope"])
    assert not got.docs and got.skipped[0][1] == "not found"


# ----------------------------------------------------------------------------- parse / scrub
def test_parse_json_tolerates_fences_and_chatter():
    assert setup.parse_json('Sure!\n```json\n{"a": {"b": "}"}}\n```') == {"a": {"b": "}"}}
    with pytest.raises(ValueError):
        setup.parse_json("no json here")


def test_scrub_blanks_placeholders():
    assert setup._scrub({"a": "FILL_ME", "b": ["TBD", "real"], "c": "fill me in later"}) == \
        {"a": "", "b": ["", "real"], "c": "fill me in later"}


# ----------------------------------------------------------------------------- build
def test_build_writes_every_file_and_questions(home):
    seen = []

    def llm(prompt, system):
        seen.append(system)
        return json.dumps(FACTS) if len(seen) == 1 else json.dumps(DOCS)
    res = setup.build("Alex Chen resume text", llm=llm, log=lambda *_: None)
    f = paths.files()
    prof = json.loads(f["profile"].read_text(encoding="utf-8"))
    assert prof["identity"]["name"] == "Alex Chen"
    app = json.loads(f["applicant"].read_text(encoding="utf-8"))
    assert app["phone"] == ""                      # placeholder scrubbed, becomes a question
    for k in ("master_resume", "narrative", "voice_profile", "capabilities", "fit_rubric"):
        assert f[k].exists(), k
    assert [q["id"] for q in res["questions"]] == ["q1", "q2"]
    assert "STRICT JSON" in seen[0] and "master_resume_md" in seen[1]


def test_build_refuses_documents_without_a_person(home):
    empty = {"profile": {"identity": {}, "work_history": [], "education": []}, "applicant": {}}
    with pytest.raises(RuntimeError, match="no name found"):
        setup.build("grocery list", llm=lambda p, s: json.dumps(empty), log=lambda *_: None)


def test_build_retries_once_on_bad_json(home):
    replies = iter(["not json", json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(replies), log=lambda *_: None)
    assert paths.files()["profile"].exists()


def test_answers_apply_to_field_and_survive_refresh(home):
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    msg = setup.record_answer("q1", "555-0100")
    assert "applicant_profile.json" in msg
    assert json.loads(paths.files()["applicant"].read_text(encoding="utf-8"))["phone"] == "555-0100"
    assert (paths.intake() / "answers.md").read_text(encoding="utf-8").count("555-0100") == 1
    assert [q["id"] for q in setup.load_questions()] == ["q2"]
    # refresh: re-extraction still says phone is empty -> the given answer wins, no re-ask
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    res = setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    assert json.loads(paths.files()["applicant"].read_text(encoding="utf-8"))["phone"] == "555-0100"
    assert all(q["field"] != "applicant.phone" for q in res["questions"])
    assert res["questions"] == []  # q2 is still open and was not re-asked under a new id
    assert [q["id"] for q in setup.load_questions()] == ["q2"]


def test_record_answer_unknown_id(home):
    with pytest.raises(KeyError):
        setup.record_answer("q99", "x")


def test_existing_file_is_backed_up(home):
    f = paths.files()["narrative"]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("my own words", encoding="utf-8")
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    baks = list(f.parent.glob(f.name + ".*.bak"))
    assert len(baks) == 1 and baks[0].read_text(encoding="utf-8") == "my own words"


def test_init_no_llm_writes_agent_task(home, tmp_path, capsys):
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "resume.txt").write_text("Alex Chen, Analyst at Acme", encoding="utf-8")
    assert setup.init_main(["--from", str(folder), "--no-llm"]) == 0
    task = (paths.intake() / "AGENT_TASK.md").read_text(encoding="utf-8")
    assert "intake-facts.md" in task and "career-engine doctor" in task
    assert (paths.intake() / "sources.md").read_text(encoding="utf-8").count("Alex Chen") == 1
    assert (paths.data() / "jobs.json").read_text(encoding="utf-8").strip() == "[]"


def test_init_without_backend_explains_and_hands_off(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(backends, "detect", lambda: [])
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "resume.md").write_text("Alex Chen", encoding="utf-8")
    assert setup.init_main(["--from", str(folder)]) == 3
    out = capsys.readouterr().out
    assert "AGENT_TASK.md" in out and "XAI_API_KEY" in out


# ----------------------------------------------------------------------------- doctor
def test_doctor_fresh_install_not_ready(home, monkeypatch):
    monkeypatch.setattr(backends, "detect", lambda: [])
    checks = doctor.run_checks()
    assert not all(c["ok"] for c in checks if c["level"] == doctor.REQUIRED)
    assert "init" in doctor.next_step([c for c in checks if c["name"] != "AI backend" and c["name"] != "PDF browser"])
    assert any(c["name"] == "AI backend" and not c["ok"] for c in checks)


def test_doctor_ready_after_build(home, monkeypatch):
    monkeypatch.setattr(backends, "detect", lambda: ["claude"])
    import apply_engine.builder.render as render
    monkeypatch.setattr(render, "_find_browser", lambda: "/usr/bin/chromium")
    setup.seed_pipeline_files()
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    setup.record_answer("q1", "555-0100")
    checks = {c["name"]: c for c in doctor.run_checks()}
    assert checks["Profile facts"]["ok"]
    assert checks["Application details"]["ok"]
    assert not checks["Work authorization"]["ok"]   # never assumed
    assert checks["Open setup questions"]["detail"] == "1 unanswered"


def test_doctor_flags_sample_person(home, monkeypatch):
    f = paths.files()["profile"]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"identity": {"name": "Sam Rivera"}, "work_history": [{}]}), encoding="utf-8")
    c = {x["name"]: x for x in doctor.run_checks()}["Profile facts"]
    assert not c["ok"] and "sample" in c["detail"]


# ----------------------------------------------------------------------------- add-job / entry
def test_add_job_numbers_and_dedupes(home):
    a = addjob.add_job(url="https://jobs.example.com/1")
    b = addjob.add_job(company="Acme", title="Analyst")
    assert (a["id"], b["id"]) == ("HOLD-001", "HOLD-002")
    with pytest.raises(ValueError):
        addjob.add_job(url="https://jobs.example.com/1")


def test_entry_help_and_friendly_missing_file(capsys, monkeypatch):
    assert _entry.main([]) == 0
    assert "career-engine init --from" in capsys.readouterr().out

    def boom(argv):
        raise FileNotFoundError(2, "No such file", "data/ats_watchlist.json")
    import apply_engine.source.cli as scli
    monkeypatch.setattr(scli, "main", boom)
    assert _entry.main(["source", "scan"]) == 2
    err = capsys.readouterr().err
    assert "ats_watchlist.json" in err and "career-engine init" in err


# ----------------------------------------------------------------------------- work auth
@pytest.mark.real_work_auth
@pytest.mark.parametrize("auth,spons,expect_auto", [
    ("Yes", "No", True), ("yes", "no", True), ("Yes", "Yes", False), ("No", "No", False),
    ("", "", False), (None, None, False)])
def test_work_auth_follows_applicant_profile(tmp_path, monkeypatch, auth, spons, expect_auto):
    p = tmp_path / "applicant_profile.json"
    if auth is not None:
        p.write_text(json.dumps({"work_authorized": auth, "requires_sponsorship": spons}), encoding="utf-8")
    monkeypatch.setattr(config, "PROFILE_JSON", p)
    d = work_auth.classify_work_auth("Will you now or in the future require visa sponsorship?")
    assert (d == work_auth.WorkAuthDecision.SPONSORSHIP_NO) is expect_auto
    if not expect_auto:
        assert d == work_auth.WorkAuthDecision.HALT


# ----------------------------------------------------------------------------- backends
def test_backend_auto_order_and_errors(monkeypatch):
    monkeypatch.setattr(backends.shutil, "which", lambda n: None)
    with pytest.raises(backends.LLMUnavailable, match="CAREER_ENGINE_LLM_CMD"):
        backends.active()
    monkeypatch.setenv("XAI_API_KEY", "k")
    with pytest.raises(backends.LLMUnavailable, match="won't spend an API key"):
        backends.active()                       # a stray provider key is never auto-picked
    monkeypatch.setenv("CAREER_ENGINE_LLM", "openai")
    assert backends.active() == "openai"        # ...only when chosen explicitly
    monkeypatch.delenv("CAREER_ENGINE_LLM")
    monkeypatch.setattr(backends.shutil, "which", lambda n: f"/bin/{n}" if n == "codex" else None)
    assert backends.active() == "codex"
    monkeypatch.setenv("CAREER_ENGINE_LLM", "gemini")
    with pytest.raises(backends.LLMUnavailable, match="not available"):
        backends.active()


def test_backend_settings_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ARIA_DATA", tmp_path)
    (tmp_path / "settings.json").write_text(json.dumps({"llm": {"backend": "command", "command": "mycli -p"}}))
    monkeypatch.setattr(backends.shutil, "which", lambda n: None)
    assert backends.active() == "command"


def test_openai_backend_request_shape(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "secret")
    monkeypatch.setenv("CAREER_ENGINE_LLM", "openai")
    monkeypatch.setattr(backends.shutil, "which", lambda n: None)
    sent = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout):
        sent["url"], sent["auth"] = req.full_url, req.headers.get("Authorization")
        sent["body"] = json.loads(req.data)
        return Resp(json.dumps({"choices": [{"message": {"content": " hi "}}]}).encode())
    monkeypatch.setattr(backends.urllib.request, "urlopen", fake_urlopen)
    assert backends.complete("hello", model="sonnet", system="be brief") == "hi"
    assert sent["url"] == "https://api.x.ai/v1/chat/completions"
    assert sent["auth"] == "Bearer secret"
    assert sent["body"]["model"] == "grok-4"          # Claude tier name ignored
    assert sent["body"]["messages"][0] == {"role": "system", "content": "be brief"}


def test_codex_and_command_backends_build_args(monkeypatch):
    monkeypatch.setattr(backends.shutil, "which", lambda n: f"/bin/{n}")
    seen = []

    def fake_run(args, prompt, timeout, cwd=None, label=""):
        seen.append((args, prompt))
        if "--output-last-message" in args:
            Path(args[args.index("--output-last-message") + 1]).write_text("codex says hi", encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, stdout="cli says hi", stderr="")
    monkeypatch.setattr(backends, "_run", fake_run)
    assert backends.complete("p", system="s", backend="codex") == "codex says hi"
    args, prompt = seen[-1]
    assert args[1] == "exec" and "--sandbox" in args and args[-1] == "-"
    assert prompt.startswith("s\n\np")
    monkeypatch.setenv("CAREER_ENGINE_LLM_CMD", "grok -p")
    assert backends.complete("p", backend="command") == "cli says hi"
    assert seen[-1][0][:2] == ["/bin/grok", "-p"]


def test_agent_complete_inlines_corpus_and_flags_no_web(monkeypatch, tmp_path):
    (tmp_path / "letter.md").write_text("my past letter", encoding="utf-8")
    got = {}
    monkeypatch.setattr(backends, "complete",
                        lambda prompt, **k: got.update(prompt=prompt, **k) or "ok")
    backends.agent_complete("draft", add_dirs=[tmp_path], allow_web=True, backend="openai")
    assert "my past letter" in got["prompt"]
    assert "web browsing is NOT available" in got["system"]


def test_empty_reply_raises(monkeypatch):
    monkeypatch.setattr(backends.shutil, "which", lambda n: f"/bin/{n}")
    monkeypatch.setattr(backends, "_run", lambda *a, **k: subprocess.CompletedProcess([], 1, stdout="", stderr="auth"))
    with pytest.raises(backends.LLMUnavailable, match="no text"):
        backends.complete("p", backend="gemini")


# ----------------------------------------------------------------------------- agent docs
def test_skill_copies_match_and_playbooks_exist():
    root = config.REPO_ROOT
    canon = (root / "skills" / "career-engine" / "SKILL.md").read_text(encoding="utf-8")
    assert (root / ".claude" / "skills" / "career-engine" / "SKILL.md").read_text(encoding="utf-8") == canon
    agents = (root / "AGENTS.md").read_text(encoding="utf-8")
    for name in ("setup", "find-jobs", "tailor", "apply", "daily"):
        assert (root / "playbooks" / f"{name}.md").exists()
        assert f"playbooks/{name}.md" in agents or f"({name}.md" in agents or f"{name}.md" in agents
    for cmd in ("init", "questions", "answer", "doctor", "add-job"):
        assert cmd in _entry._HELP


def test_init_refuses_while_another_run_holds_the_lock(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(backends, "detect", lambda: ["claude"])
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "resume.md").write_text("Alex Chen", encoding="utf-8")
    paths.intake().mkdir(parents=True, exist_ok=True)
    (paths.intake() / ".init.lock").write_text("123", encoding="utf-8")
    called = []
    monkeypatch.setattr(setup, "build", lambda *a, **k: called.append(1))
    assert setup.init_main(["--from", str(folder)]) == 4
    assert not called and "still building" in capsys.readouterr().out


def test_heartbeat_prints_while_waiting(capsys):
    import time
    with setup._Heartbeat("testing", every=0.05):
        time.sleep(0.2)
    assert "still testing" in capsys.readouterr().out



# ----------------------------------------------------------------------------- v2.1 fixes
def test_answer_never_overwrites_a_group_field(home):
    facts = json.loads(json.dumps(FACTS))
    facts["applicant"]["self_id"] = {"gender": "Decline to self-identify"}
    facts["questions"].append({"field": "applicant.self_id", "question": "Change self-ID answers?"})
    seq = iter([json.dumps(facts), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    qid = [q["id"] for q in setup.load_questions() if q["field"] == "applicant.self_id"][0]
    msg = setup.record_answer(qid, "Keep prefer not to say.")
    assert "refresh" in msg
    app = json.loads(paths.files()["applicant"].read_text(encoding="utf-8"))
    assert app["self_id"] == {"gender": "Decline to self-identify"}


def test_skip_is_permanent_and_refresh_converges(home):
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    assert "won't be asked" in setup.record_answer("q2", "", skip=True)
    assert [q["id"] for q in setup.load_questions()] == ["q1"]
    seen = []

    def llm(prompt, system):
        seen.append(prompt)
        return json.dumps(FACTS) if len(seen) == 1 else json.dumps(DOCS)
    res = setup.build("x", llm=llm, log=lambda *_: None)
    assert "QUESTIONS ALREADY ASKED" in seen[0] and "Acme dashboard" in seen[0]
    assert res["questions"] == []                       # the same two questions are not re-added
    md = (paths.intake() / "answers.md").read_text(encoding="utf-8")
    assert "**A:**" not in md and "Not answered" in md   # a skip is listed as unknown, never as an answer


def test_questions_skip_all(home, capsys):
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    assert setup.questions_main(["--skip-all"]) == 0
    assert setup.load_questions() == []


def test_doctor_ready_message_has_no_required_rerun(home, monkeypatch):
    checks = [{"name": "x", "ok": True, "level": doctor.REQUIRED, "detail": "", "fix": ""},
              {"name": "Open setup questions", "ok": False, "level": doctor.RECOMMENDED,
               "detail": "1", "fix": "answer or skip them"}]
    msg = doctor.next_step(checks)
    assert msg.startswith("add a job") and "Optional improvements: answer or skip them" in msg


def test_one_data_folder_is_one_person(home):
    f = paths.files()
    for k in ("profile", "applicant", "narrative", "voice_profile", "capabilities"):
        assert paths.data() in f[k].parents, k


def test_user_file_prefers_new_location_then_legacy(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "USER_DIR", tmp_path / "profile")
    legacy = tmp_path / "legacy.md"
    assert config.user_file("x.md", legacy) == tmp_path / "profile" / "x.md"
    legacy.write_text("old", encoding="utf-8")
    assert config.user_file("x.md", legacy) == legacy
    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "x.md").write_text("new", encoding="utf-8")
    assert config.user_file("x.md", legacy) == tmp_path / "profile" / "x.md"


def test_qualify_trusts_a_pasted_description_and_explains_holds(home, capsys):
    from apply_engine.qualify import qualify as Q
    jd = "Senior analyst role. " * 60          # ~1,260 chars but no URL
    addjob.add_job(company="Lumen", title="Analyst", jd_file="")
    stubs = json.loads(config.HOLDING_JSON.read_text(encoding="utf-8"))
    stubs[0].update(jd_text=jd[:1000], jd_supplied=True)
    stubs.append({"id": "HOLD-009", "company": "Thin", "title": "X", "url": "", "jd_text": "short"})
    config.HOLDING_JSON.write_text(json.dumps(stubs), encoding="utf-8")
    jobs_path = paths.data() / "jobs.json"
    out = Q.run_qualify(resolve_url=lambda h: "", fetch_jd=lambda u: "",
                        score=lambda h: {"fit_score": 8, "reason": "good"}, jobs_path=jobs_path)
    assert out["promoted"] == 1 and out["held"] == 1
    text = capsys.readouterr().out
    assert "promoted JOB-" in text and "fit 8" in text
    assert "held     HOLD-009" in text and "--jd-file" in text


# ----------------------------------------------------------------------------- v2.2 fixes (round-2 test)
WORDS = ("Mentoring", "Budget ownership", "Travel tolerance", "Team size", "Patents", "Publications",
         "Languages spoken", "Clearance", "Startup appetite", "Hardware exposure", "Vendor management",
         "Public speaking", "Hiring experience", "Customer calls", "Open source", "Teaching", "Awards",
         "Volunteering", "Board roles", "Visa history")
WORDS2 = ("Kayaking", "Chess", "Pottery", "Sailing", "Baking", "Climbing", "Running", "Painting")


def test_reworded_duplicates_are_dropped_and_new_questions_capped(home):
    facts = json.loads(json.dumps(FACTS))
    facts["questions"] = [
        {"field": "", "question": "What salary range are you targeting?"},
        {"field": "", "question": "What is your target salary range?"},          # same, reworded
        {"field": "", "question": "Which locations and how many office days work for you?"},
        {"field": "", "question": "Which locations work, and how many office days would you accept?"},
    ] + [{"field": "", "question": f"{w}?"} for w in WORDS]
    seq = iter([json.dumps(facts), json.dumps(DOCS)])
    res = setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    texts = [q["question"] for q in res["questions"]]
    assert len(texts) == setup.MAX_NEW_QUESTIONS
    assert sum("salary" in t for t in texts) == 1 and sum("office days" in t for t in texts) == 1
    facts2 = json.loads(json.dumps(facts))
    facts2["questions"] = [{"field": "", "question": f"{w} again?"} for w in WORDS2]
    seq = iter([json.dumps(facts2), json.dumps(DOCS)])
    res2 = setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    assert len(res2["questions"]) == setup.MAX_NEW_QUESTIONS_REFRESH


def test_skipped_questions_are_listed_as_unknown_for_the_model(home):
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    setup.record_answer("q2", "", skip=True)
    md = (paths.intake() / "answers.md").read_text(encoding="utf-8")
    assert "Not answered" in md and "UNKNOWN" in md and "Acme dashboard" in md


def test_add_job_reads_location_from_a_pasted_posting(home, tmp_path):
    jd = tmp_path / "jd.txt"
    jd.write_text("Lumen - Senior Analyst (Hybrid, Columbus OH)\nWe plan networks.", encoding="utf-8")
    assert addjob.add_job(company="Lumen", title="Analyst", jd_file=str(jd))["location"] == "Hybrid, Columbus OH"
    jd.write_text("Senior Analyst\nLocation: Austin, TX\n", encoding="utf-8")
    assert addjob.add_job(company="B", title="A", jd_file=str(jd))["location"] == "Austin, TX"
    assert addjob.add_job(company="C", title="A", jd_file=str(jd), location="Remote")["location"] == "Remote"


def test_claude_call_keeps_instructions_off_the_command_line(monkeypatch):
    """On Windows `claude` is often claude.cmd, and cmd.exe turns < > & | in an argument into
    redirects (a real failure: '<one sentence' became 'read from a file named one')."""
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "ok", ""

    def fake_run(args, prompt, timeout, cwd=None, label=""):
        seen["args"], seen["stdin"] = args, prompt
        return R()
    monkeypatch.setattr(backends, "_run", fake_run)
    backends._call_claude("PROMPT", "sonnet", 'Return {"reason": "<one sentence> & x | y"}', 60)
    joined = " ".join(seen["args"])
    assert "<one" not in joined and "&" not in joined and "--append-system-prompt" not in joined
    assert seen["stdin"].startswith('Return {"reason"') and seen["stdin"].endswith("PROMPT")
    assert "--setting-sources" in seen["args"] and "--tools" in seen["args"]


def test_resume_bullets_are_not_positioned_boxes():
    """Chromium's PDF output writes position:relative/absolute boxes after all other text, which
    detached every bullet from its role in the PDF's text layer (what screening software reads)."""
    css = (config.PKG_DIR / "builder" / "templates" / "resume_template.html").read_text(encoding="utf-8")
    block = css[css.index("ul.bl li {"):css.index("/* ── EDUCATION")]
    assert "position:" not in block.replace("position: relative/absolute", "")


def test_provider_key_is_never_sent_to_a_custom_server(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-real")
    monkeypatch.setenv("CAREER_ENGINE_BASE_URL", "https://example.invalid/v1")
    key, base, _m = backends._api_preset()
    assert base == "https://api.openai.com/v1" and key == "sk-real"
    monkeypatch.delenv("CAREER_ENGINE_BASE_URL")
    monkeypatch.setenv("CAREER_ENGINE_API_KEY", "ck")
    with pytest.raises(backends.LLMUnavailable, match="CAREER_ENGINE_BASE_URL"):
        backends._api_preset()


def test_submit_needs_a_person_at_a_terminal(monkeypatch):
    from apply_engine import finish_cli

    class NoTTY(io.StringIO):
        def isatty(self):
            return False
    assert finish_cli._person_confirms("JOB-1", stdin=NoTTY("SUBMIT JOB-1\n")) is False
    called = []
    monkeypatch.setattr(finish_cli, "finish_job", lambda *a, **k: called.append(1) or {"ok": True})
    monkeypatch.setattr(finish_cli, "_person_confirms", lambda job_id, stdin=None: False)
    assert finish_cli.main(["JOB-1", "--submit"]) == 3 and not called
