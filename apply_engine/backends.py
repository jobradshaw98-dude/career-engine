"""Model backends: which AI does the drafting and scoring.

career-engine does not care which AI you use. Every model call in the engine goes through this
module, which picks a backend in this order:

  1. `CAREER_ENGINE_LLM` env var, or `llm.backend` in `<data>/settings.json`
  2. otherwise `auto`: the first of these it can find
       claude  -> Claude Code CLI on PATH (`claude -p`, runs on your Claude plan)
       codex   -> OpenAI Codex CLI on PATH (`codex exec`, runs on your ChatGPT plan)
       gemini  -> Gemini CLI on PATH (`gemini -p`)
       openai  -> any OpenAI-compatible HTTP API, if a key is set:
                  OPENAI_API_KEY, XAI_API_KEY (Grok), OPENROUTER_API_KEY, or CAREER_ENGINE_API_KEY
                  with CAREER_ENGINE_BASE_URL (Ollama, LM Studio, vLLM, Groq, ...)
  3. `command`: any CLI you like. Set `CAREER_ENGINE_LLM_CMD` (or `llm.command`) to a command that
     reads the prompt on stdin and prints the answer on stdout, e.g. `grok -p` or `llm -m gpt-4o`.

Nothing here ever falls back silently: if no backend is available, or a call fails, it raises
LLMUnavailable with a message saying how to fix it. The metered API is only used when YOU chose
it by setting an API key; CLI subscriptions are preferred when present.

Model names: the engine asks for Claude tiers ("sonnet", "opus", "haiku"). Non-Claude backends
ignore those and use `CAREER_ENGINE_MODEL` / `llm.model`, or the backend's own default.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from . import config

BACKENDS = ("claude", "codex", "gemini", "openai", "command")
_CLAUDE_TIERS = {"sonnet", "opus", "haiku"}

# OpenAI-compatible presets, checked in this order when backend is `openai`/`auto`.
# (env var holding the key, base URL, default model)
_API_PRESETS = (
    ("CAREER_ENGINE_API_KEY", None, None),          # base URL + model from your settings
    ("OPENAI_API_KEY", "https://api.openai.com/v1", "gpt-5-mini"),
    ("XAI_API_KEY", "https://api.x.ai/v1", "grok-4"),
    ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", "openai/gpt-5-mini"),
)


class LLMUnavailable(RuntimeError):
    """No usable model backend, or a model call failed. Never silently swallowed."""


# --------------------------------------------------------------------------------------------
# settings
# --------------------------------------------------------------------------------------------
def settings_path() -> Path:
    return config.ARIA_DATA / "settings.json"


def load_settings() -> dict:
    p = settings_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _llm_setting(key: str, env: str):
    v = os.environ.get(env)
    if v:
        return v
    return (load_settings().get("llm") or {}).get(key)


def _custom_base():
    return os.environ.get("CAREER_ENGINE_BASE_URL") or _llm_setting("base_url", "_unused_")


def _api_preset():
    """(key, base_url, default_model) for the first API key found, else None. A provider's key
    is only ever sent to that provider's own address; a custom base URL pairs with
    CAREER_ENGINE_API_KEY (or no key, for local servers like Ollama)."""
    for env, base, model in _API_PRESETS:
        key = os.environ.get(env)
        if key:
            if env == "CAREER_ENGINE_API_KEY":
                base = _custom_base()
                if not base:
                    raise LLMUnavailable("CAREER_ENGINE_API_KEY is set but no server address: set "
                                         "CAREER_ENGINE_BASE_URL (or llm.base_url in settings.json).")
            return key, base, model
    # Keyless local servers (Ollama etc.) — a base URL alone is enough.
    base = _custom_base()
    if base:
        return "", base, None
    return None


def _api_chosen() -> bool:
    """An API is only auto-picked when it was set up for career-engine itself. A provider key
    that happens to be in the environment (OPENAI_API_KEY for some other tool) is billed to
    someone's account, so it needs an explicit CAREER_ENGINE_LLM=openai."""
    return bool(os.environ.get("CAREER_ENGINE_API_KEY") or _custom_base())


def detect() -> list[str]:
    """Every backend usable right now, in auto-pick order."""
    found = []
    if shutil.which("claude"):
        found.append("claude")
    if shutil.which("codex"):
        found.append("codex")
    if shutil.which("gemini"):
        found.append("gemini")
    if _api_preset():
        found.append("openai")
    if _llm_setting("command", "CAREER_ENGINE_LLM_CMD"):
        found.append("command")
    return found


_HOW_TO_FIX = (
    "career-engine needs an AI to draft with. Any ONE of these works:\n"
    "  - Claude Code CLI (`claude`) installed and logged in\n"
    "  - OpenAI Codex CLI (`codex`) installed and logged in\n"
    "  - Gemini CLI (`gemini`) installed and logged in\n"
    "  - an API key: OPENAI_API_KEY, XAI_API_KEY (Grok) or OPENROUTER_API_KEY\n"
    "  - a local/other OpenAI-compatible server: CAREER_ENGINE_BASE_URL (+ CAREER_ENGINE_MODEL)\n"
    "  - any CLI that reads a prompt on stdin: CAREER_ENGINE_LLM_CMD=\"your-cli -p\"\n"
    "Run `career-engine doctor` to see what was found.")


def active() -> str:
    """The backend that will be used. Raises LLMUnavailable if none is usable."""
    choice = (_llm_setting("backend", "CAREER_ENGINE_LLM") or "auto").strip().lower()
    if choice == "auto":
        found = [b for b in detect() if b != "openai" or _api_chosen()]
        if not found:
            keys = [e for e, _b, _m in _API_PRESETS[1:] if os.environ.get(e)]
            if keys:
                raise LLMUnavailable(
                    f"Found {', '.join(keys)} in your environment, but career-engine won't spend an API "
                    "key you didn't pick for it. To use it (billed to that account), set "
                    "CAREER_ENGINE_LLM=openai, or llm.backend in data/settings.json.")
            raise LLMUnavailable(_HOW_TO_FIX)
        return found[0]
    if choice not in BACKENDS:
        raise LLMUnavailable(f"Unknown backend {choice!r}; choose one of {', '.join(BACKENDS)} or 'auto'.")
    if choice not in detect():
        raise LLMUnavailable(f"Backend {choice!r} was selected but is not available here.\n" + _HOW_TO_FIX)
    return choice


def require() -> str:
    """Construction-time check used by the engine's factories (fail early, not mid-run)."""
    return active()


def _model_for(backend: str, requested: str | None) -> str | None:
    configured = _llm_setting("model", "CAREER_ENGINE_MODEL")
    if backend == "claude":
        return configured if (configured and requested in (None, "sonnet")) else (requested or "sonnet")
    if configured:
        return configured
    if requested and requested not in _CLAUDE_TIERS:
        return requested
    return None


# --------------------------------------------------------------------------------------------
# runners
# --------------------------------------------------------------------------------------------
def _run(args, prompt: str, timeout: int, cwd=None, label: str = "") -> subprocess.CompletedProcess:
    last = None
    for _ in range(2):  # one retry on timeout (cold starts), nothing else
        try:
            return subprocess.run(args, input=prompt, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=timeout,
                                  cwd=str(cwd) if cwd else None)
        except subprocess.TimeoutExpired as e:
            last = e
            if _ == 0:
                print(f"  {label} gave no answer in {timeout // 60} min; trying once more.",
                      file=sys.stderr, flush=True)
        except Exception as e:  # noqa: BLE001
            raise LLMUnavailable(f"{label} call failed ({type(e).__name__}: {e}).") from e
    raise LLMUnavailable(f"{label} timed out twice ({last}).") from last


def _need_text(out: str, r, label: str) -> str:
    out = (out or "").strip()
    if not out:
        raise LLMUnavailable(f"{label} returned no text (exit {r.returncode}). "
                             f"stderr: {(r.stderr or '').strip()[:300]}")
    return out


_warned = set()


def _warn_anthropic_key():
    if os.environ.get("ANTHROPIC_API_KEY") and "anthropic" not in _warned:
        _warned.add("anthropic")
        print("  note: ANTHROPIC_API_KEY is set, so `claude -p` bills that API key rather than your "
              "Claude subscription. Unset it to use the subscription.", file=sys.stderr, flush=True)


def _call_claude(prompt: str, model, system: str, timeout: int) -> str:
    # Lean launch: no tools, no MCP servers, and none of the user's own Claude Code settings or
    # hooks (those would add their personal instructions to every draft and slow each call).
    # The instructions go on stdin with the prompt, never as a command-line argument: on Windows
    # `claude` is often npm's claude.cmd, and cmd.exe treats < > & | in an argument as redirects.
    args = [shutil.which("claude") or "claude", "-p", "--output-format", "text",
            "--model", model or "sonnet", "--strict-mcp-config", "--tools", "",
            "--setting-sources", ""]
    full = f"{system}\n\n{prompt}" if system else prompt
    _warn_anthropic_key()
    r = _run(args, full, timeout, label="claude -p")
    return _need_text(r.stdout, r, "claude -p")


def _call_codex(prompt: str, model, system: str, timeout: int) -> str:
    full = f"{system}\n\n{prompt}" if system else prompt
    with tempfile.TemporaryDirectory() as td:
        out_file = Path(td) / "last.txt"
        args = [shutil.which("codex") or "codex", "exec", "--skip-git-repo-check",
                "--sandbox", "read-only", "--output-last-message", str(out_file)]
        if model:
            args += ["--model", model]
        args.append("-")  # prompt on stdin
        r = _run(args, full, timeout, cwd=td, label="codex exec")
        text = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else r.stdout
        return _need_text(text, r, "codex exec")


def _call_gemini(prompt: str, model, system: str, timeout: int) -> str:
    full = f"{system}\n\n{prompt}" if system else prompt
    args = [shutil.which("gemini") or "gemini"]
    if model:
        args += ["--model", model]
    args += ["-p", "Follow the instructions given on stdin exactly."]
    r = _run(args, full, timeout, label="gemini -p")
    return _need_text(r.stdout, r, "gemini -p")


def _call_command(prompt: str, model, system: str, timeout: int) -> str:
    cmd = _llm_setting("command", "CAREER_ENGINE_LLM_CMD")
    if not cmd:
        raise LLMUnavailable("Backend 'command' needs CAREER_ENGINE_LLM_CMD (or llm.command in settings.json).")
    full = f"{system}\n\n{prompt}" if system else prompt
    args = shlex.split(cmd, posix=(os.name != "nt"))
    exe = shutil.which(args[0])
    if exe:
        args[0] = exe
    r = _run(args, full, timeout, label=f"command `{cmd}`")
    return _need_text(r.stdout, r, f"command `{cmd}`")


def _call_openai(prompt: str, model, system: str, timeout: int) -> str:
    preset = _api_preset()
    if not preset:
        raise LLMUnavailable("Backend 'openai' needs an API key or CAREER_ENGINE_BASE_URL.\n" + _HOW_TO_FIX)
    key, base, default_model = preset
    model = model or default_model
    if not model:
        raise LLMUnavailable("Set CAREER_ENGINE_MODEL (or llm.model) to the model your server should use.")
    messages = ([{"role": "system", "content": system}] if system else []) + \
               [{"role": "user", "content": prompt}]
    body = json.dumps({"model": model, "messages": messages}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (user-chosen URL)
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300] if hasattr(e, "read") else ""
        raise LLMUnavailable(f"API call to {base} failed: HTTP {e.code} {detail}") from e
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        raise LLMUnavailable(f"API call to {base} failed ({type(e).__name__}: {e}).") from e
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMUnavailable(f"API at {base} returned an unexpected shape: {str(data)[:300]}") from e
    if not (text or "").strip():
        raise LLMUnavailable(f"API at {base} returned no text.")
    return text.strip()


_CALLERS = {"claude": _call_claude, "codex": _call_codex, "gemini": _call_gemini,
            "openai": _call_openai, "command": _call_command}


def complete(prompt: str, *, model: str | None = None, system: str = "", timeout: int = 420,
             backend: str | None = None) -> str:
    """One prompt in, text out, on whichever backend is active."""
    b = backend or active()
    return _CALLERS[b](prompt, _model_for(b, model), system, timeout)


def text_fn(model: str | None = None, timeout: int = 420):
    """A callable(prompt) -> text bound to the active backend (checked now, not mid-run)."""
    b = require()

    def _fn(prompt: str) -> str:
        return complete(prompt, model=model, timeout=timeout, backend=b)
    return _fn


# --------------------------------------------------------------------------------------------
# "agent" calls for non-Claude backends
# --------------------------------------------------------------------------------------------
_INLINE_LIMIT = 60000


def inline_dirs(dirs) -> str:
    """Read the optional corpus folders into the prompt (bounded), for backends that can't be
    handed scoped read-only file tools the way Claude Code can."""
    parts, used = [], 0
    for d in dirs or ():
        d = Path(d)
        if not d.exists():
            continue
        for f in sorted(d.rglob("*")):
            if f.suffix.lower() not in {".md", ".txt", ".json"} or not f.is_file():
                continue
            try:
                t = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            chunk = f"\n\n## {f.name}\n{t}"
            if used + len(chunk) > _INLINE_LIMIT:
                return "".join(parts) + "\n\n(corpus truncated)"
            parts.append(chunk)
            used += len(chunk)
    return "".join(parts)


def agent_complete(prompt: str, *, model=None, system: str = "", add_dirs=(), allow_web=False,
                   timeout: int = 600, backend: str | None = None) -> str:
    """Agentic call on a non-Claude backend: the corpus is inlined instead of tool-read, and web
    research is not available (the prompt says so, so the model doesn't pretend)."""
    b = backend or active()
    extra = inline_dirs(add_dirs)
    if extra:
        prompt = f"{prompt}\n\n# REFERENCE MATERIAL (the applicant's own files)\n{extra}"
    if allow_web:
        system = (system + "\n\nNote: web browsing is NOT available in this run. Work only from "
                  "the posting and material provided; say what you could not verify.").strip()
    return complete(prompt, model=model, system=system, timeout=timeout, backend=b)
