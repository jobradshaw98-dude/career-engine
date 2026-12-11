# Agensi listing draft (not submitted)

Prepared 2026-12-11 for review. Nothing here has been uploaded to Agensi.

## Package

`career-engine-skill.zip` contains:

- `career-engine/SKILL.md` (identical to `skills/career-engine/SKILL.md` on main)
- `career-engine/LICENSE` (MIT)

## Listing text

**Title:** career-engine: job search from your own resume, stops before submit

**Price:** Free

**Tags:** job-search, resume, cover-letter, career, applications

**Short description:**
Drives the career-engine CLI to build a profile from your resume folder, score job
postings, write tailored one-page resumes and cover letters, and fill application
forms up to the submit button. It never submits.

**Long description (each line is something the files or CLI do):**

1. Builds a profile from a folder of your own documents (`career-engine init --from <folder>`)
   and asks you the questions it could not answer from them.
2. Scores job postings you add or that a watchlist scan finds, 1 to 10 for fit
   (`qualify run`).
3. Writes a tailored one-page resume and cover letter as PDF for a chosen job
   (`build --job <id>`), drawing only on your documents and answers.
4. Fills a live application form and stops before submit for your review
   (`apply --job <id> --live`).

Requires Python 3.11+, a Chromium-family browser, and one AI backend (Claude Code,
Codex, Gemini CLI, or an OpenAI-compatible key or local model).

## Conflicts with Agensi's terms (read before submitting)

Checked against agensi.io/terms, /sell and /learn pages on 2026-12-11.

- **Section 6.3a:** "Listings may not send buyers outside Agensi to get, use, try or buy
  the skill or any version of it." The SKILL.md's first instruction is to clone this
  GitHub repo, so the listing would likely be rejected or have that link removed.
- **Delivery model:** Agensi skills reach buyers over an MCP connection; "nothing is
  downloaded", and the buyer licence bars saving or copying any part of a skill.
  career-engine is a local Python CLI that reads the user's files and drives their
  browser, so a buyer cannot run it from the listing alone.
- **Section 6.2:** a listing must name three things "its files actually do". The zip's
  only working file is instructions; the work happens in code that lives here.
- **"Repackaged free skills get rejected"** (/sell): the author is listing their own
  work, so this should not apply, but reviewers may read a free GitHub project as one.

Making it fit would mean rebuilding the skill around Agensi's hosted tools instead of
this CLI, which is a different product.
