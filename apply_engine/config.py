"""Shared paths and constants for apply_engine."""
import os
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent
REPO_ROOT = PKG_DIR.parent
EXAMPLES_DIR = REPO_ROOT / "examples"   # bundled sample jobs.json / profile / voice — copy these to start

# Where your real data lives (jobs.json, applications.json, master_resume.md, ...).
# Override with the ARIA_CORE_DATA env var; otherwise defaults to a local, git-ignored ./data
# folder at the repo root. (It deliberately does NOT point anywhere outside the repo.)
# CAREER_ENGINE_HOME is the documented name; ARIA_CORE_DATA still works (the engine came out of ARIA).
ARIA_DATA = Path(os.environ.get("CAREER_ENGINE_HOME") or os.environ.get("ARIA_CORE_DATA")
                 or str(REPO_ROOT / "data"))
JOBS_JSON = ARIA_DATA / "jobs.json"
APPLICATIONS_JSON = ARIA_DATA / "applications.json"
STAGED_MANIFEST = ARIA_DATA / "staged_applications.json"  # the apply-queue staged-record manifest
HOLDING_JSON = ARIA_DATA / "holding.json"  # raw discovered stubs awaiting qualify (source -> qualify hand-off)

# Fit-scoring rubric the qualify pass scores each posting against. Defaults to the
# bundled generic example; point FIT_RUBRIC at your own rubric (describe the candidate
# you're scoring for) via the env var, or drop one in your ARIA_CORE_DATA folder.
# Order: FIT_RUBRIC env var, then <data>/fit_rubric.md (written by `career-engine init`), then the example.
_DATA_RUBRIC = ARIA_DATA / "fit_rubric.md"
FIT_RUBRIC = Path(os.environ.get("FIT_RUBRIC")
                  or (str(_DATA_RUBRIC) if _DATA_RUBRIC.exists() else str(EXAMPLES_DIR / "fit_rubric.example.md")))

RUNS_DIR = PKG_DIR / "runs"              # per-job run artifacts (git-ignored)
PROFILE_DIR = PKG_DIR / "profile"        # dedicated bot Chrome user-data-dir (git-ignored)
PROFILE_EXAMPLE = PKG_DIR / "applicant_profile.example.json"
# Your personal files live together in <data>/profile/ (git-ignored), so one data folder is one
# person: CAREER_ENGINE_HOME switches everything at once. Files an older install kept inside the
# package folder are still found there if the new location is empty.
USER_DIR = ARIA_DATA / "profile"


def user_file(name: str, legacy: Path) -> Path:
    new = USER_DIR / name
    if new.exists() or not Path(legacy).exists():
        return new
    return Path(legacy)


PROFILE_JSON = user_file("applicant_profile.json", PKG_DIR / "applicant_profile.json")  # real PII
