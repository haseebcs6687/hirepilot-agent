"""Made-up companies and prewritten drafts, so the dashboard can be tried without a key.

The posts go through the real parser and matcher, and the drafts through the real rules.
Only the model is replaced: its drafts and its verdicts are written below.
"""

from __future__ import annotations

import json

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from hirepilot.db.models import Base, Company
from hirepilot.discovery import hackernews
from hirepilot.llm.base import LLMMessage
from hirepilot.llm.mock import MockLLMProvider
from hirepilot.profile import Candidate, Profile, ProofPoint, Tone
from hirepilot.writer.draft import write_draft
from hirepilot.writer.factcheck import JUDGE_PROMPT

PROFILE = Profile(
    candidate=Candidate(full_name="Jane Doe", preferred_name="Jane", email="jane@example.com"),
    target_roles=["AI Engineer", "Backend Engineer"],
    proof_points=[
        ProofPoint(
            key="scaling_backend",
            claim="Scaled a FastAPI and PostgreSQL backend from 10k to 1.2M daily users with sub-50ms latency.",
            tags=["backend", "scaling", "fastapi", "performance"],
        ),
        ProofPoint(
            key="agent_workflows",
            claim="Built multi-agent pipelines with LangGraph that automated 80% of customer ticket triage.",
            tags=["ai", "agents", "langgraph", "llm"],
        ),
        ProofPoint(
            key="cost",
            claim="Cut LLM inference costs by 65% with prompt caching and routing to open-weight models.",
            tags=["cost", "optimization", "infrastructure"],
        ),
    ],
    tone_preferences=Tone(closing="Best,\nJane"),
)

POSTS = [
    (
        "Northwind Support | AI Engineer | Remote (EU)<p>We build LLM agents that answer support tickets for online "
        "shops. Our backend is FastAPI and LangGraph.<p>You will own the agents that decide when a person should "
        "take over.<p>Write to jobs@northwind.example"
    ),
    (
        "Lumen Ledger | Backend Engineer | Berlin or remote<p>We reconcile payments for 400 small accounting firms. "
        "Python, FastAPI, PostgreSQL.<p>The next year is about scaling and performance: month-end traffic is ten "
        "times a normal day.<p>careers@lumenledger.example"
    ),
    (
        "Tidepool Robotics | Infrastructure Engineer | Lisbon<p>Our AI models run on small machines in ports. Help "
        "us bring down inference cost and keep the backend simple.<p>Apply through our site."
    ),
    (
        "Harbor Notes | Founding AI Engineer | Remote<p>A small team making an LLM notebook for nurses. "
        "Optimization work on speed and cost, with real users every day.<p>hello@harbornotes.example"
    ),
    (
        "Papertrail Legal | Backend Engineer | London<p>Search over contracts for in-house lawyers. FastAPI, LLM "
        "extraction, careful evaluation.<p>team@papertrail.example"
    ),
    (
        "Kiln Studio | AI Engineer, Tools | Remote<p>We give ceramic studios software to plan firings. Agents "
        "suggest the schedule and a person approves it.<p>Apply through our site."
    ),
]

# By company: the drafts the stand-in model gives, in order, and the claims its judge rejects.
DRAFTS: dict[str, list[tuple[str, str, list[str]]]] = {
    "Northwind Support": [
        (
            "AI Engineer: agents that know when to hand over",
            "Deciding when a person should take over is the part of support agents I find most interesting.\n\n"
            "I built multi-agent pipelines with LangGraph that automated 80% of customer ticket triage. Before that "
            "I scaled a FastAPI and PostgreSQL backend from 10k to 1.2M daily users.\n\n"
            "Would you be open to a short call about how your agents handle that decision today?",
            [],
        )
    ],
    "Lumen Ledger": [
        (
            "Backend Engineer: month-end traffic",
            "Month-end traffic at ten times a normal day is a problem I would enjoy working on.\n\n"
            "I scaled a FastAPI and PostgreSQL backend from 10k to 3M daily users with sub-50ms latency.\n\n"
            "Could we talk about where month-end hurts most?",
            [],
        )
    ],
    "Harbor Notes": [
        (
            "Founding AI Engineer: speed and cost",
            "An LLM notebook that nurses use every day has to be quick and affordable.\n\n"
            "I cut LLM inference costs by 65% with prompt caching and routing to open-weight models. I also worked "
            "at a hospital software company.\n\n"
            "Would a short call be useful?",
            ["I also worked at a hospital software company."],
        )
    ],
}
FALLBACK: tuple[str, str, list[str]] = (
    "The open role",
    "Your post describes the kind of work I am looking for.\n\n"
    "I scaled a FastAPI and PostgreSQL backend from 10k to 1.2M daily users with sub-50ms latency.\n\n"
    "Would you be open to a short call?",
    [],
)


def demo_model() -> MockLLMProvider:
    def reply(messages: list[LLMMessage]) -> str:
        text = messages[-1].content
        post = text.split("JOB POST:\n", 1)[-1]
        options = next((d for name, d in DRAFTS.items() if post.startswith(name)), [FALLBACK])
        subject, body, unsupported = options[0]
        if messages[0].content == JUDGE_PROMPT:
            return json.dumps({"unsupported": [claim for claim in unsupported if claim in text]})
        return json.dumps({"subject": subject, "body": body})

    return MockLLMProvider(name="demo", model="prewritten", response_handler=reply)


def demo_engine() -> Engine:
    """In memory: nothing is written to your database."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    items = [{"id": number, "text": text} for number, text in enumerate(POSTS, 1)]
    with Session(engine) as session:
        saved: list[Company] = hackernews.save(session, hackernews.rank(items, PROFILE))
        for company in saved:
            company.source_url = None  # there is no such post on Hacker News
            if company.name in DRAFTS:
                write_draft(session, demo_model(), PROFILE, company)
        session.commit()
    return engine
