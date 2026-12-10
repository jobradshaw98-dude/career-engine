"""Top-level CLI dispatcher — the `career-engine` command.

Setup
  career-engine init --from <folder>   build your profile from your resume / documents
  career-engine questions [--ask]      what is still missing; answer in the terminal
  career-engine answer <id> "<text>"   answer one question (handy for AI agents)
  career-engine doctor [--json]        is everything ready? what's the next step?

Pipeline
  career-engine add-job --url <url>    queue a posting you found
  career-engine source scan            scan your watchlist's public ATS boards for new postings
  career-engine qualify run            fetch the description, score fit, promote the keepers
  career-engine build --job <id>       tailored one-page resume + cover letter (PDF)
  career-engine apply --job <id>       fill the application form and STOP before submit
  career-engine engage run             the daily routine: tidy up + stage to the brink

Keeping `apply` as the default (bare `--job ...`) preserves the original invocation; the legacy
`apply-engine` command resolves here too.
"""

import sys

_HELP = __doc__.split("\n\n", 1)[1].rsplit("\n\nKeeping", 1)[0]


def _dispatch(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "init":
        from .onboard.setup import init_main
        return init_main(rest)
    if cmd == "questions":
        from .onboard.setup import questions_main
        return questions_main(rest)
    if cmd == "answer":
        from .onboard.setup import answer_main
        return answer_main(rest)
    if cmd == "doctor":
        from .onboard.doctor import main as doctor_main
        return doctor_main(rest)
    if cmd == "add-job":
        from .onboard.addjob import main as addjob_main
        return addjob_main(rest)
    if cmd == "source":
        from .source.cli import main as source_main
        return source_main(rest)
    if cmd == "qualify":
        from .qualify.cli import main as qualify_main
        return qualify_main(rest)
    if cmd == "build":
        from .builder.cli import main as build_main
        return build_main(rest)
    if cmd == "engage":
        from .engage.cli import main as engage_main
        return engage_main(rest)
    if cmd == "apply":
        from .cli import main as apply_main
        return apply_main(rest)
    from .cli import main as apply_main
    return apply_main(argv)


def main(argv=None) -> int:
    # Show progress as it happens even when output goes to a pipe (agents, CI, log files);
    # otherwise long steps look frozen and get relaunched.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print("career-engine: find roles, tailor documents, stage applications. It never submits.\n")
        print(_HELP)
        print("\nNew here? Start with: career-engine init --from <folder with your resume>")
        return 0
    try:
        return _dispatch(argv)
    except FileNotFoundError as e:
        missing = getattr(e, "filename", None) or str(e)
        print(f"career-engine: a file it needs is missing: {missing}\n"
              "If you haven't set up yet, run `career-engine init --from <folder with your resume>`.\n"
              "Run `career-engine doctor` to see what is ready and what isn't.", file=sys.stderr)
        return 2
