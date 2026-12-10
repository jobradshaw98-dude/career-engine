"""`career-engine add-job` — queue a posting you found for `qualify run` to fetch, score and promote."""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re

from .. import config


_LOC = re.compile(r"^\s*(?:location|based in|office)\s*[:\-]\s*(.{2,80})$", re.I | re.M)


def _guess_location(jd: str) -> str:
    """A 'Location: ...' line in a pasted posting, or a '(Hybrid, City ST)' at the end of its
    first line. Empty when there is neither; never a guess beyond that."""
    m = _LOC.search(jd or "")
    if m:
        return m.group(1).strip()
    first = (jd or "").strip().splitlines()[0] if (jd or "").strip() else ""
    m = re.search(r"\(([^()]{2,80})\)\s*$", first)
    return m.group(1).strip() if m else ""


def add_job(url: str = "", company: str = "", title: str = "", jd_file: str = "", location: str = "") -> dict:
    path = config.HOLDING_JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    stubs = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if not isinstance(stubs, list):
        raise ValueError(f"{path} should hold a JSON list")
    if url and any(s.get("url") == url for s in stubs):
        raise ValueError("that posting is already queued")
    nums = [int(m.group(1)) for s in stubs if (m := re.fullmatch(r"HOLD-(\d+)", str(s.get("id", ""))))]
    jd = ""
    if jd_file:
        with open(jd_file, encoding="utf-8", errors="replace") as fh:
            jd = fh.read()
    stub = {"id": f"HOLD-{max(nums, default=0) + 1:03d}", "title": title, "company": company,
            "url": url, "jd_text": jd, "jd_supplied": bool(jd.strip()), "location": location or _guess_location(jd), "source": "manual",
            "date_added": _dt.date.today().isoformat(), "attempts": 0, "notes": ""}
    stubs.append(stub)
    path.write_text(json.dumps(stubs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return stub


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="career-engine add-job",
                                 description="Queue a job posting. `career-engine qualify run` then "
                                             "fetches the description, scores your fit and promotes it.")
    ap.add_argument("--url", default="", help="the posting's URL")
    ap.add_argument("--company", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--jd-file", default="", help="a text file with the job description, if you have it")
    ap.add_argument("--location", default="", help="where the job is (read from the description if omitted)")
    a = ap.parse_args(argv)
    if not (a.url or (a.company and a.title)):
        ap.error("give --url, or --company and --title")
    try:
        stub = add_job(a.url, a.company, a.title, a.jd_file, a.location)
    except (ValueError, OSError) as e:
        print(f"Not added: {e}")
        return 2
    print(f"Queued {stub['id']}. Next: `career-engine qualify run` to fetch, score and promote it.")
    return 0
