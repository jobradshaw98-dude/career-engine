"""Read a person's career documents (a folder or single files) into plain text.

Handles .pdf (PyMuPDF), .docx (stdlib zip/XML, no extra dependency), .md/.txt/.rtf, .json,
.html/.htm, and .pptx (python-pptx). Images, archives and anything over the size cap are listed as
skipped so the user can see what was not read. Nothing is sent anywhere: this only reads files.
"""
from __future__ import annotations

import html
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

TEXT_EXT = {".md", ".txt", ".markdown", ".rst"}
SUPPORTED = TEXT_EXT | {".pdf", ".docx", ".json", ".html", ".htm", ".rtf", ".pptx"}
MAX_BYTES = 15 * 1024 * 1024
MAX_CHARS_PER_FILE = 120_000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}


@dataclass
class Intake:
    docs: list = field(default_factory=list)      # [(path, text)]
    skipped: list = field(default_factory=list)   # [(path, reason)]

    def combined(self) -> str:
        parts = []
        for p, t in self.docs:
            parts.append(f"\n\n===== FILE: {Path(p).name} =====\n{t.strip()}")
        return "".join(parts).strip()


def _docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    xml = re.sub(r"<w:br/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(text)


def _pdf_text(path: Path) -> str:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # older PyMuPDF
    with fitz.open(str(path)) as doc:
        return "\n".join(page.get_text() for page in doc)


def _pptx_text(path: Path) -> str:
    from pptx import Presentation
    out = []
    for i, slide in enumerate(Presentation(str(path)).slides, 1):
        bits = [sh.text_frame.text for sh in slide.shapes if getattr(sh, "has_text_frame", False)]
        if bits:
            out.append(f"[slide {i}]\n" + "\n".join(bits))
    return "\n\n".join(out)


def _html_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", "", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", raw)
    return html.unescape(re.sub(r"<[^>]+>", "", raw))


def _rtf_text(raw: str) -> str:
    raw = re.sub(r"\\par[d]?", "\n", raw)
    raw = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", raw)
    return raw


def read_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in TEXT_EXT:
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".pdf":
        return _pdf_text(path)
    if ext == ".docx":
        return _docx_text(path)
    if ext == ".pptx":
        return _pptx_text(path)
    if ext == ".json":
        return json.dumps(json.loads(path.read_text(encoding="utf-8", errors="replace")), indent=2)
    if ext in {".html", ".htm"}:
        return _html_text(path.read_text(encoding="utf-8", errors="replace"))
    if ext == ".rtf":
        return _rtf_text(path.read_text(encoding="utf-8", errors="replace"))
    raise ValueError(f"unsupported file type {ext}")


def _walk(target: Path):
    if target.is_file():
        yield target
        return
    for p in sorted(target.rglob("*")):
        if p.is_file() and not any(part in SKIP_DIRS for part in p.parts):
            yield p


def ingest(paths) -> Intake:
    """Read every supported file under each path. Unreadable files are reported, never fatal."""
    intake = Intake()
    for raw in paths:
        target = Path(raw).expanduser()
        if not target.exists():
            intake.skipped.append((str(target), "not found"))
            continue
        for p in _walk(target):
            ext = p.suffix.lower()
            if ext not in SUPPORTED:
                intake.skipped.append((str(p), f"unsupported type ({ext or 'no extension'})"))
                continue
            if p.stat().st_size > MAX_BYTES:
                intake.skipped.append((str(p), "larger than 15 MB"))
                continue
            try:
                text = read_file(p)
            except Exception as e:  # noqa: BLE001 - one bad file must not stop the intake
                intake.skipped.append((str(p), f"could not read ({type(e).__name__})"))
                continue
            text = re.sub(r"[ \t]+\n", "\n", text)
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            if not text:
                intake.skipped.append((str(p), "no text found (scanned image?)"))
                continue
            intake.docs.append((str(p), text[:MAX_CHARS_PER_FILE]))
    return intake
