"""`career-engine doctor` — is this install ready, and if not, what is the next step?

Prints a checklist (or JSON with --json, for agents). Exit code 0 when every REQUIRED check passes.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from .. import backends, config
from . import paths

REQUIRED, RECOMMENDED, OPTIONAL = "required", "recommended", "optional"
_EXAMPLE_MARKERS = ("Sam Rivera", "EXAMPLE", "FILL_ME", "sam.rivera@example.com")


def _check(name, ok, level, detail="", fix=""):
    return {"name": name, "ok": bool(ok), "level": level, "detail": detail, "fix": fix}


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _still_example(text: str) -> bool:
    return any(m in text for m in _EXAMPLE_MARKERS)


def run_checks() -> list:
    checks = []
    init_fix = "run `career-engine init --from <folder with your resume>`"

    # 1. AI backend
    try:
        b = backends.active()
        checks.append(_check("AI backend", True, REQUIRED, f"using {b} (found: {', '.join(backends.detect())})"))
    except backends.LLMUnavailable as e:
        checks.append(_check("AI backend", False, REQUIRED, "none found", str(e)))

    # 2. browser for PDFs
    try:
        from ..builder.render import _find_browser
        checks.append(_check("PDF browser", True, REQUIRED, _find_browser()))
    except FileNotFoundError as e:
        checks.append(_check("PDF browser", False, REQUIRED, "none found", str(e)))

    # 3. Playwright browsers (only for filling live forms)
    pw_dir = Path.home() / ("AppData/Local/ms-playwright" if os.name == "nt" else ".cache/ms-playwright")
    mac_dir = Path.home() / "Library/Caches/ms-playwright"
    has_pw = any(d.exists() and any(d.glob("chromium*")) for d in (pw_dir, mac_dir))
    checks.append(_check("Form-filling browser (Playwright)", has_pw, OPTIONAL,
                         "installed" if has_pw else "not installed (only needed for `apply --live`)",
                         "run `playwright install chromium`"))

    f = paths.files()
    # 4. structured profile
    prof_text = _read(f["profile"])
    try:
        prof = json.loads(prof_text) if prof_text else {}
    except json.JSONDecodeError:
        prof = None
    if prof is None:
        checks.append(_check("Profile facts", False, REQUIRED, f"{f['profile']} is not valid JSON",
                             "fix the JSON or re-run init"))
    elif not prof:
        checks.append(_check("Profile facts", False, REQUIRED, "missing", init_fix))
    elif _still_example(prof_text):
        checks.append(_check("Profile facts", False, REQUIRED, "still the sample person", init_fix))
    else:
        name = (prof.get("identity") or {}).get("name", "")
        n = len(prof.get("work_history") or [])
        ok = bool(name) and (n > 0 or prof.get("education"))
        checks.append(_check("Profile facts", ok, REQUIRED, f"{name or '(no name)'}, {n} role(s)",
                             "" if ok else "add your name and at least one role"))

    # 5. applicant (form-fill) profile
    app_text = _read(f["applicant"])
    try:
        app = json.loads(app_text) if app_text else {}
    except json.JSONDecodeError:
        app = None
    if not app:
        checks.append(_check("Application details", False, REQUIRED, "missing or invalid", init_fix))
    else:
        missing = [k for k in ("full_name", "email", "phone", "city", "country") if not str(app.get(k, "")).strip()]
        if "self_id" in app and not isinstance(app.get("self_id"), dict):
            missing.append("self_id is not a set of answers (restore it from the newest applicant_profile.json.*.bak or re-run init)")
        if _still_example(app_text):
            missing.insert(0, "still the sample person")
        checks.append(_check("Application details", not missing, REQUIRED,
                             "complete" if not missing else "missing: " + ", ".join(missing),
                             "answer the open questions (`career-engine questions --ask`), or edit the file"))
        wa, sp = str(app.get("work_authorized", "")).strip(), str(app.get("requires_sponsorship", "")).strip()
        checks.append(_check("Work authorization", bool(wa and sp), RECOMMENDED,
                             f"authorized={wa or '?'}, needs sponsorship={sp or '?'}",
                             "set work_authorized and requires_sponsorship (Yes/No) in "
                             f"{f['applicant'].name}; until then every work-auth question is left for you"))

    # 6. grounding documents
    for key, label, level in (("master_resume", "Master resume", REQUIRED),
                              ("narrative", "Narrative", RECOMMENDED),
                              ("voice_profile", "Voice profile", RECOMMENDED),
                              ("capabilities", "Capability facts (yes/no screening)", RECOMMENDED),
                              ("fit_rubric", "Fit rubric", RECOMMENDED)):
        text = _read(f[key])
        ok = bool(text.strip()) and not _still_example(text)
        detail = str(f[key]) if ok else ("still the example" if text.strip() else "missing")
        checks.append(_check(label, ok, level, detail, "" if ok else init_fix))

    # 7. working files
    for name, (path, _default) in paths.pipeline_files().items():
        if name in ("settings", "applications"):
            continue
        ok = path.exists()
        detail = str(path)
        if ok and name == "watchlist" and _read(path) == _read(config.EXAMPLES_DIR / "watchlist.example.json"):
            detail += " (still the example companies: edit it to the companies you want)"
        checks.append(_check(f"Working file: {path.name}", ok, REQUIRED, detail, "" if ok else init_fix))

    # 8. open questions
    try:
        from .setup import load_questions
        open_q = load_questions()
    except Exception:  # noqa: BLE001
        open_q = []
    checks.append(_check("Open setup questions", not open_q, RECOMMENDED,
                         f"{len(open_q)} unanswered" if open_q else "none",
                         "answer or skip them (`career-engine questions --ask`, `career-engine answer <id> --skip`), "
                         "then `career-engine init --refresh`"))
    return checks


def next_step(checks) -> str:
    for c in checks:
        if not c["ok"] and c["level"] == REQUIRED:
            return c["fix"] or f"fix: {c['name']}"
    nxt = ("add a job (`career-engine add-job --url <posting>`, or `--company/--title --jd-file jd.txt`), "
           "then `career-engine qualify run` and `career-engine build --job <id>`.")
    optional = [c["fix"] for c in checks if not c["ok"] and c["level"] == RECOMMENDED and c["fix"]]
    if optional:
        return nxt + " Optional improvements: " + "; ".join(dict.fromkeys(optional))
    return nxt


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="career-engine doctor")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    checks = run_checks()
    ready = all(c["ok"] for c in checks if c["level"] == REQUIRED)
    if args.json:
        print(json.dumps({"ready": ready, "checks": checks, "next_step": next_step(checks)}, indent=2))
        return 0 if ready else 1
    mark = {True: "OK  ", False: "--  "}
    for c in checks:
        tag = "" if c["ok"] or c["level"] == REQUIRED else f" ({c['level']})"
        print(f"{mark[c['ok']]}{c['name']}{tag}: {c['detail']}")
    print(f"\n{'READY' if ready else 'NOT READY'}. Next step: {next_step(checks)}")
    return 0 if ready else 1
