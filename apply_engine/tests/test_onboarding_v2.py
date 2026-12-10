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
    """A fresh install: data folder + package-level personal files all under tmp."""
    data = tmp_path / "data"
    pkg = tmp_path / "pkg"
    (pkg / "builder").mkdir(parents=True)
    monkeypatch.setattr(config, "ARIA_DATA", data)
    monkeypatch.setattr(config, "HOLDING_JSON", data / "holding.json")
    monkeypatch.setattr(config, "PROFILE_JSON", pkg / "applicant_profile.json")
    real_files = paths.files

    def _files():
        f = real_files()
        for k in ("profile", "narrative", "voice_profile", "capabilities"):
            f[k] = pkg / Path(f[k]).relative_to(config.PKG_DIR)
        return f
    monkeypatch.setattr(paths, "files", _files)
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
    assert len({q["id"] for q in res["questions"]} | {"q1"}) == len(res["questions"]) + 1  # no id reuse


def test_record_answer_unknown_id(home):
    with pytest.raises(KeyError):
        setup.record_answer("q99", "x")


def test_existing_file_is_backed_up(home):
    f = paths.files()["narrative"]
    f.write_text("my own words", encoding="utf-8")
    seq = iter([json.dumps(FACTS), json.dumps(DOCS)])
    setup.build("x", llm=lambda p, s: next(seq), log=lambda *_: None)
    assert f.with_name(f.name + ".bak").read_text(encoding="utf-8") == "my own words"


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
    assert backends.active() == "openai"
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
