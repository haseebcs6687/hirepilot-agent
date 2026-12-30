"""Draft one email for one company. Drafts are stored for review; nothing is sent.

The model receives the chosen proof points, the target role, the tone rules and the job
post with addresses removed. Name, contact details and sign-off are added here, locally.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from hirepilot.db.models import Company, Draft
from hirepilot.discovery.hackernews import match_terms
from hirepilot.llm.base import LLMMessage, LLMProvider
from hirepilot.profile import Profile, ProofPoint
from hirepilot.writer.factcheck import check_rules, judge, parse_json

PENDING = "pending_review"
REJECTED = "rejected_fact_check"
EDITED = "edited"  # changed by the user: only the rules were run again
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

SYSTEM_PROMPT = """You draft a short cold email from a job applicant to a company that posted a job.
Use ONLY the facts in PROOF POINTS about the applicant and ONLY the JOB POST about the company.
Never add numbers, employers, titles, years of experience, skills or news. Do not suggest how long a call should be.
Write the body only: no greeting, no sign-off, no name, no links, no placeholders.
Answer with JSON only: {"subject": "...", "body": "..."}"""


class DraftError(Exception):
    """A draft could not be produced."""


class PrivacyError(DraftError):
    """The text about to be sent to a model contains the candidate's identity."""


@dataclass(frozen=True)
class Written:
    draft: Draft
    problems: list[str]


def choose_proof_points(profile: Profile, post: str, limit: int = 2) -> list[ProofPoint]:
    """The proof points whose tags appear most in the job post."""
    return sorted(
        profile.proof_points,
        key=lambda p: -len(match_terms(post, [t.lower() for t in p.tags])),
    )[:limit]


def ensure_no_identity(profile: Profile, candidate_text: str) -> None:
    """Refuse to send profile-derived text that names the candidate or how to reach them."""
    who = profile.candidate
    secrets = [who.full_name, who.preferred_name, who.email, who.portfolio_url, who.github_url]
    for value in filter(None, secrets):
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(value)}(?![A-Za-z0-9])", candidate_text, re.IGNORECASE):
            raise PrivacyError(
                f"A proof point or tone rule contains '{value}'. Remove it: names and contact "
                "details are added locally and never sent to the model."
            )


def build_prompt(profile: Profile, post: str, proofs: list[ProofPoint]) -> list[LLMMessage]:
    tone = profile.tone_preferences
    candidate_text = "\n".join(
        [f"TARGET ROLES: {', '.join(profile.target_roles)}", "PROOF POINTS:"]
        + [f"- {p.claim}" for p in proofs]
        + [f"TONE: {tone.formality}, at most {tone.length_words_max} words"]
        + [f"- {rule}" for rule in tone.rules]
    )
    ensure_no_identity(profile, candidate_text)
    post_text = _EMAIL.sub("(address removed)", post)
    return [
        LLMMessage(role="system", content=SYSTEM_PROMPT),
        LLMMessage(role="user", content=f"{candidate_text}\n\nJOB POST:\n{post_text}"),
    ]


def assemble(profile: Profile, company: str, body: str) -> str:
    """Add the greeting and sign-off the model never sees."""
    tone = profile.tone_preferences
    greeting = tone.include_salutation.replace("{first_name}", f"{company} team")
    return f"{greeting}\n\n{body.strip()}\n\n{tone.closing.strip()}"


def _without_frame(profile: Profile, draft: Draft, text: str) -> str:
    """The text without the greeting and sign-off, which are not claims."""
    greeting, closing = assemble(profile, draft.company.name, "\0").split("\0")
    return text.strip().removeprefix(greeting.strip()).removesuffix(closing.strip()).strip()


def edit_draft(profile: Profile, draft: Draft, subject: str, body: str) -> Draft:
    """Store the user's version and run the rules on it. The judge's verdict no longer applies."""
    subject, body = subject.strip(), body.replace("\r\n", "\n").strip()
    if (subject, body) == (draft.subject, draft.body_plain):
        return draft
    used = set((draft.proof_point_used or "").split(", "))
    claims = [p.claim for p in profile.proof_points if p.key in used]
    max_words = profile.tone_preferences.length_words_max + len(subject.split())
    text = f"{subject}\n{_without_frame(profile, draft, body)}"
    problems = check_rules(text, claims, draft.company.description or "", max_words)
    draft.subject, draft.body_plain = subject, body
    draft.fact_check_passed = False
    draft.fact_check_notes = "\n".join(problems) or None
    draft.status = REJECTED if problems else EDITED
    return draft


def write_draft(session: Session, llm: LLMProvider, profile: Profile, company: Company) -> Written:
    post = company.description or ""
    if not post:
        raise DraftError(f"No job post stored for {company.name}.")
    proofs = choose_proof_points(profile, post)
    response = llm.complete(build_prompt(profile, post, proofs), temperature=0.7, max_tokens=4096)
    try:
        answer = parse_json(response.content)
        subject, body = str(answer["subject"]).strip(), str(answer["body"]).strip()
        if not subject or not body:
            raise ValueError("empty subject or body")
    except (ValueError, KeyError, TypeError) as exc:
        raise DraftError(f"The model's answer was not a usable draft: {exc}") from exc

    claims = [p.claim for p in proofs]
    max_words = profile.tone_preferences.length_words_max
    problems = check_rules(f"{subject}\n{body}", claims, post, max_words + len(subject.split()))
    if not problems:  # ask the judge only about drafts the rules accept
        problems = judge(llm, body, claims, _EMAIL.sub("(address removed)", post))

    draft = Draft(
        company_id=company.id,
        recipient_email=company.contact_email or "",
        recipient_name=f"{company.name} team",
        subject=subject[:255],
        body_plain=assemble(profile, company.name, body),
        proof_point_used=", ".join(p.key for p in proofs),
        fact_check_passed=not problems,
        fact_check_notes="\n".join(problems) or None,
        status=REJECTED if problems else PENDING,
    )
    session.add(draft)
    session.flush()
    return Written(draft, problems)
