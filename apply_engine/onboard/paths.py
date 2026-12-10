"""Where each of the person's setup files lives. One place, so init, doctor and the docs agree."""
from __future__ import annotations

from pathlib import Path

from .. import config


def data() -> Path:
    return Path(config.ARIA_DATA)


def intake() -> Path:
    return data() / "intake"


def files() -> dict:
    """name -> path for every personal file the engine reads (all git-ignored)."""
    pkg = config.PKG_DIR
    return {
        "profile": pkg / "builder" / "profile.json",          # structured facts (build)
        "applicant": config.PROFILE_JSON,                       # form-fill identity (apply)
        "master_resume": data() / "master_resume.md",           # full fact base (drafting)
        "narrative": pkg / "narrative.md",
        "voice_profile": pkg / "voice_profile.md",
        "capabilities": pkg / "capabilities.md",                # yes/no screening facts
        "fit_rubric": data() / "fit_rubric.md",                 # qualify scoring
    }


def pipeline_files() -> dict:
    """name -> (path, default content or example to copy) for the non-personal working files."""
    ex = config.EXAMPLES_DIR
    return {
        "jobs": (data() / "jobs.json", "[]\n"),
        "holding": (data() / "holding.json", "[]\n"),
        "contacts": (data() / "contacts.json", "[]\n"),
        "applications": (data() / "applications.json", "[]\n"),
        "watchlist": (data() / "ats_watchlist.json", ex / "watchlist.example.json"),
        "engage_config": (data() / "engage_config.json", ex / "engage_config.example.json"),
        "settings": (data() / "settings.json",
                     '{\n  "llm": {"backend": "auto", "model": null, "command": null, "base_url": null}\n}\n'),
    }
