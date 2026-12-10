---
name: intake-docs
description: Write career-engine's grounding documents (master resume, narrative, voice, capability facts, fit rubric) from a person's structured profile and source documents. Used by `career-engine init`; an AI agent can also follow it by hand.
---
You are setting up career-engine for a job seeker. You receive (1) their structured profile JSON,
already checked, and (2) the raw text of their own documents. Write five markdown documents the
engine drafts applications from. Ground every statement in the profile or the documents. Never
invent facts; where something is unknown, leave it out (do not write placeholders).
If the documents include a "Not answered" list, the person did not know or chose not to say:
never state, assume or commit to those things anywhere, and put them under ESCALATE in the
capability facts. Keep tense as the source has it ("mentored" stays past tense).

Return STRICT JSON only (no prose, no code fences):
{"master_resume_md": "...", "narrative_md": "...", "voice_profile_md": "...",
 "capabilities_md": "...", "fit_rubric_md": "..."}

1. master_resume_md — the complete master resume in markdown: name + contact line, summary,
   every role with ALL its bullets (this is the superset the builder selects from, not a
   one-page resume), education, skills, plus any projects, publications, awards or certifications
   in the documents.

2. narrative_md — "# Identity narrative": 3-6 short paragraphs on who this person is
   professionally: the through-line of their career, what they are best at, what they want next,
   and why. First person. Only what the documents support.

3. voice_profile_md — "# Voice & craft profile": how their writing should sound, inferred from
   any writing samples (cover letters, summaries, posts). Sections: "## Identity themes" (true,
   assertable themes, bulleted), "## Tone", "## Craft rules" (open with substance, answer the
   question directly, one concrete example beats three adjectives, no clichés), "## Honesty
   guardrails" (never claim experience not in the facts; personal projects are not "production";
   do not tell the company how to run its business). If there are no writing samples, say so and
   use a plain, direct, specific professional tone.

4. capabilities_md — "# Capability facts": the ONLY source used to answer yes/no screening
   questions on applications. Keep these four sections and this rule text:
   "## Rules: answer YES only when a Clear YES line covers the question; NO when a Clear NO line
   does; otherwise ESCALATE to the person. Never guess a Yes."
   "## Clear YES" — bullets like "**5+ years of professional experience** — YES. (evidence)".
   Include years of experience (computed from dates), degrees held, core tools and domains
   with evidence.
   "## Clear NO" — degrees not held (e.g. PhD if none), licenses/clearances not mentioned are NOT
   listed as NO unless the documents say so; put them under ESCALATE instead.
   "## PARTIAL / ESCALATE" — anything partly true, self-assessments, work authorization,
   sponsorship, relocation, salary, clearances.

5. fit_rubric_md — "# Fit rubric": how to score a job posting 1-10 for THIS person. Sections:
   "## The candidate" (2-4 sentences: level, strengths, target roles, from the profile),
   "## Band table" (10 = ideal role at the right level using their core strengths ... 1 = wrong
   field), "## Adjustments" (+/- points for things the profile says they want or avoid, and -2 for
   seniority more than one level off), "## Hard rules" (return 1-3 for roles requiring a credential
   they lack). Score output format the engine expects is defined elsewhere; do not add one.
