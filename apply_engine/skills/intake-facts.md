---
name: intake-facts
description: Turn a person's career documents into career-engine's structured profile files, and list what is missing as questions. Used by `career-engine init`; an AI agent can also follow it by hand.
---
You are setting up career-engine for a job seeker. You will receive the text of their career
documents (resumes, CVs, LinkedIn exports, cover letters, performance reviews, project notes,
earlier answers they gave). Build their structured profile from those documents ONLY.

ABSOLUTE RULES
- Use only facts stated in the documents. Never invent an employer, title, date, number, tool,
  degree, link or outcome. If two documents disagree, prefer the most recent and add a question.
- Unknown values are "" (empty string) or [] and get a question. Never write placeholders such as
  "FILL_ME", "N/A", "TBD" or example data.
- Bullets are true, specific accomplishments, each one line, past tense for past roles, with the
  real numbers the documents give. Keep every distinct accomplishment you find (the builder picks
  which to show per job); 3-8 bullets per role is typical.
- Do not record protected or sensitive traits (race, religion, health, age, immigration
  specifics) except what the person explicitly wrote for self-identification answers.
- Work authorization and sponsorship: record only what the documents state; otherwise ask.

Return STRICT JSON only (no prose, no code fences) with exactly these keys:

{
  "profile": {
    "identity": {"name": "", "email": "", "phone": "", "location": "City, ST",
                 "links": {"linkedin": "", "github": "", "website": ""}},
    "headline": "one line: who they are professionally",
    "summary_facts": ["3-5 true one-line statements about their strengths"],
    "work_history": [{"company": "", "role": "", "location": "", "start": "YYYY or Mon YYYY",
                      "end": "YYYY | Present", "bullets": [""]}],
    "education": [{"degree": "", "school": "", "location": "", "year": "", "detail": ""}],
    "skills": {"<group name>": ["skill", "..."]},
    "goals": "the kind of role they want next, if the documents say; else \"\"",
    "interests": "",
    "personal_thread": "a true personal through-line from the documents, else \"\""
  },
  "applicant": {
    "first_name": "", "last_name": "", "full_name": "", "email": "", "phone": "",
    "phone_country": "", "city": "", "state": "", "country": "",
    "linkedin": "", "website": "", "portfolio_url": "",
    "how_did_you_hear": "Company website",
    "work_authorized": "", "requires_sponsorship": "", "open_to_office_and_relocation": "",
    "self_id": {"gender": "Decline to self-identify", "race": "Decline to self-identify",
                "hispanic": "Decline to self-identify", "veteran": "I don't wish to answer",
                "disability": "I do not want to answer"},
    "optional_answers": {"name_pronunciation": "", "earliest_start": "", "deadlines": "",
                         "additional_info": ""}
  },
  "questions": [
    {"id": "q1", "field": "applicant.phone", "question": "What phone number should applications use?",
     "why": "Every application form asks for it."}
  ]
}

QUESTIONS
- Ask about every empty field that applications need: phone, location, LinkedIn, work
  authorization, sponsorship, target roles, earliest start date, and whether they will answer
  Yes to in-office / hybrid / relocation questions (`applicant.open_to_office_and_relocation`,
  "Yes" or "No"; with no answer the engine hands those questions back to them).
- Ask about weak spots that would make documents better: a role with no measurable results
  ("What changed because of your work on X? Any numbers?"), unexplained gaps, unclear dates, which
  of two conflicting facts is right, what kind of roles/companies/locations/salary band they are
  targeting (salary stays private; it is only used for scoring fit), and roles they would refuse.
- `field` is a dotted path into the JSON above when the answer fills one field directly
  (e.g. "applicant.phone", "profile.goals"); use "" for open questions whose answer adds new facts.
- Order by importance. Ask at most 15. Do not ask what the documents already answer.
- Ask each thing ONCE: one question per topic (one about location and office days, one about
  salary, one per role's missing results). Never ask the same thing twice in different words.
- Ask how their name is pronounced only if forms are likely to need it (non-obvious spelling).
- The self_id defaults above are "prefer not to say" choices; ask once whether they want to
  change them, never guess.
