"""Reject drafts that claim things the profile and the job post do not support.

Two layers. `check_rules` is deterministic: numbers, links, placeholders and length.
`judge` asks a model about claims in words (employers, skills, news about the company),
and fails closed when its answer cannot be read. Neither layer is a guarantee.
"""

from __future__ import annotations

import json
import re

from hirepilot.llm.base import LLMMessage, LLMProvider

_SCALES = {"k": "k", "thousand": "k", "m": "m", "million": "m", "b": "b", "bn": "b", "billion": "b"}
_UNITS = {"%": "%", "percent": "%", "ms": "ms", "seconds": "s", "second": "s", "s": "s", "x": "x"}
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9.])(\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(%|percent\b|thousand\b|million\b|billion\b|bn\b|seconds?\b|ms\b|[kKmMbBsx](?![A-Za-z]))?"
)
_NUMBER_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
    r"hundred|thousand|million|billion|dozens?|decades?)\b",
    re.IGNORECASE,
)
_LINK = re.compile(r"https?://|www\.|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
_PLACEHOLDER = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>")


def numbers(text: str) -> set[tuple[str, str]]:
    """(value, unit) pairs, so "1.2M" equals "1.2 million" but not "1.2B" or "50 seconds"."""
    found = set()
    for value, suffix in _NUMBER.findall(text):
        suffix = suffix.lower()
        found.add((value.replace(",", ""), _SCALES.get(suffix) or _UNITS.get(suffix, "")))
    return found


def check_rules(body: str, claims: list[str], post: str, max_words: int = 120) -> list[str]:
    """Problems a program can prove. `claims` are the proof points the draft may use."""
    problems = []
    source = " ".join(claims) + " " + post
    allowed = numbers(source)
    # A bare number may repeat a supported one; a different unit may not.
    allowed_bare = {value for value, _ in allowed}
    for value, unit in sorted(numbers(body)):
        if (value, unit) not in allowed and not (unit == "" and value in allowed_bare):
            problems.append(f"number not in the profile or job post: {value}{unit}")
    known_words = {w.lower() for w in _NUMBER_WORDS.findall(source)}
    for word in sorted({w.lower() for w in _NUMBER_WORDS.findall(body)} - known_words):
        # "5 million" is handled above; a scale word after a digit is not a number in words.
        if not re.search(rf"\d\s*{word}\b", body, re.IGNORECASE):
            problems.append(f"quantity in words that is not supported: {word}")
    if _LINK.search(body):
        problems.append("contains a link or an address")
    if _PLACEHOLDER.search(body):
        problems.append("contains an unfilled placeholder")
    words = len(body.split())
    if words > max_words:
        problems.append(f"too long: {words} words, limit {max_words}")
    return problems


JUDGE_PROMPT = """You check a job outreach email for claims that are not supported.
PROOF POINTS are the only true facts about the sender. JOB POST is the only source about the company.
List every statement in EMAIL that asserts a fact found in neither: a number, employer, title, years of
experience, skill, achievement, or company news. Rewording a supported fact is fine. Interest,
questions and requests for a call are not factual claims.
Answer with JSON only: {"unsupported": ["quoted claim", ...]}"""


def parse_json(text: str) -> dict:
    """The JSON object in a model answer, tolerating a code fence around it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the answer")
    return json.loads(text[start : end + 1])


def judge(llm: LLMProvider, body: str, claims: list[str], post: str) -> list[str]:
    facts = "\n".join(f"- {claim}" for claim in claims)
    response = llm.complete(
        [
            LLMMessage(role="system", content=JUDGE_PROMPT),
            LLMMessage(role="user", content=f"PROOF POINTS:\n{facts}\n\nJOB POST:\n{post}\n\nEMAIL:\n{body}"),
        ],
        temperature=0.0,
        max_tokens=4096,
    )
    try:
        unsupported = parse_json(response.content)["unsupported"]
        if not isinstance(unsupported, list):
            raise ValueError("'unsupported' is not a list")
    except (ValueError, KeyError, TypeError) as exc:
        return [f"the judge's answer could not be read, so the draft is not approved ({exc})"]
    return [f"judge: unsupported claim: {claim}" for claim in unsupported]
