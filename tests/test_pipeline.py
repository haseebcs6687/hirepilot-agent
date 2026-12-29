"""Discovery, drafting, fact check and command line, with a stand-in for HN and the model."""

import json
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from hirepilot.cli import main
from hirepilot.config import get_settings
from hirepilot.db.models import Base, Company, Draft
from hirepilot.discovery import hackernews
from hirepilot.llm.mock import MockLLMProvider
from hirepilot.profile import ProfileError, load_profile
from hirepilot.writer import factcheck
from hirepilot.writer.draft import PrivacyError, build_prompt, choose_proof_points, write_draft

EXAMPLE = Path(__file__).resolve().parents[1] / "private.example" / "profile.yaml"


def post(post_id, markup):
    return {"id": post_id, "text": markup}


ACME = post(
    1,
    "Acme Devtools (YC W24) | Backend Engineer | Remote<p>We scale FastAPI services and build LLM agents."
    ' Mail jobs [at] acme [dot] dev<p><a href="https:&#x2F;&#x2F;www.acme.dev&#x2F;jobs">site</a>',
)
NO_PIPE = post(2, "We are hiring a backend person to scale our FastAPI agents.")
UNRELATED = post(3, "Bakery Co | Pastry chef | Onsite<p>Bread.")


@pytest.fixture
def profile():
    return load_profile(EXAMPLE)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as active:
        yield active


def test_a_missing_profile_says_what_to_do(tmp_path):
    with pytest.raises(ProfileError, match="private.example"):
        load_profile(tmp_path / "profile.yaml")


def test_a_post_is_parsed_without_guessing_an_address():
    parsed = hackernews.parse_post(ACME)
    assert (parsed.company, parsed.email, parsed.website) == ("Acme Devtools", "jobs@acme.dev", "https://www.acme.dev/jobs")
    assert hackernews.parse_post(NO_PIPE) is None
    assert hackernews.find_email("We are at example dot com") is None
    assert hackernews.find_email("write to firstname.lastname@acme.dev") is None


def test_only_matching_companies_are_saved_once(session, profile):
    matches = hackernews.rank([ACME, NO_PIPE, UNRELATED], profile)
    assert [m.company for m in matches] == ["Acme Devtools"]
    assert len(hackernews.save(session, matches)) == 1
    assert hackernews.save(session, matches) == []
    stored = session.scalar(select(Company))
    assert (stored.domain, stored.contact_email) == ("acme.dev", "jobs@acme.dev")


def test_the_prompt_holds_no_name_contact_or_address(profile):
    text = hackernews.parse_post(ACME).text + "\nhr@acme.dev"
    prompt = "\n".join(m.content for m in build_prompt(profile, text, choose_proof_points(profile, text)))
    who = profile.candidate
    for secret in (who.full_name, who.preferred_name, who.email, who.portfolio_url, who.github_url):
        assert secret not in prompt
    assert "hr@acme.dev" not in prompt


def test_a_proof_point_naming_the_candidate_is_never_sent(profile):
    profile.proof_points[0].claim = "Jane built the billing system."
    with pytest.raises(PrivacyError):
        build_prompt(profile, "post", profile.proof_points[:1])


@pytest.mark.parametrize(
    "body, flagged",
    [
        ("I grew it to 1.2 million users.", False),
        ("I grew it to 1.2B users.", True),
        ("I cut costs by 65 percent.", False),
        ("I cut costs by 90%.", True),
        ("I grew it to five million users.", True),
        ("See https://example.com", True),
        ("I admire [Company].", True),
        ("word " * 130, True),
    ],
)
def test_rules(body, flagged):
    claims = ["Grew a service to 1.2M users.", "Cut costs by 65%."]
    assert bool(factcheck.check_rules(body, claims, "Acme is hiring.")) is flagged


@pytest.mark.parametrize("answer", ["not json", '{"unsupported": "none"}', "{}"])
def test_an_unreadable_judge_answer_does_not_approve(answer):
    assert factcheck.judge(MockLLMProvider(default_response=answer), "body", ["claim"], "post")


def model(body, unsupported=()):
    """A stand-in model: writes `body`, then answers as the judge."""

    def reply(messages):
        if messages[0].content == factcheck.JUDGE_PROMPT:
            return json.dumps({"unsupported": list(unsupported)})
        return "```json\n" + json.dumps({"subject": "Backend role", "body": body}) + "\n```"

    return MockLLMProvider(response_handler=reply)


def test_name_and_sign_off_are_added_locally(session, profile):
    company = hackernews.save(session, hackernews.rank([ACME], profile))[0]
    written = write_draft(session, model("I scaled a FastAPI backend."), profile, company)
    assert written.problems == []
    assert written.draft.status == "pending_review" and written.draft.recipient_email == "jobs@acme.dev"
    assert written.draft.body_plain.startswith("Hi Acme Devtools team,")
    assert written.draft.body_plain.endswith("Jane")


@pytest.mark.parametrize(
    "body, unsupported",
    [("I grew it to 9M users.", ()), ("I worked at Initech.", ("I worked at Initech.",))],
)
def test_an_unsupported_claim_rejects_the_draft(session, profile, body, unsupported):
    company = hackernews.save(session, hackernews.rank([ACME], profile))[0]
    written = write_draft(session, model(body, unsupported), profile, company)
    stored = session.scalar(select(Draft))
    assert written.problems and stored.status == "rejected_fact_check" and not stored.fact_check_passed


def hn(request):
    if request.url.path.endswith("search_by_date"):
        hits = [{"objectID": "9", "title": "Ask HN: Who wants to be hired?"},
                {"objectID": "10", "title": "Ask HN: Who is hiring? (Test)"}]
        return httpx.Response(200, json={"hits": hits})
    assert request.url.path.endswith("items/10")
    return httpx.Response(200, json={"children": [ACME, NO_PIPE, UNRELATED]})


def test_command_line_from_discovery_to_draft(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    monkeypatch.setenv("PROFILE_FILE", str(EXAMPLE))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()
    web = httpx.Client(transport=httpx.MockTransport(hn))
    try:
        assert main(["discover"], http=web) == 0
        assert "3 posts, 1 match your profile, 1 new companies saved" in capsys.readouterr().out
        assert main(["draft", "1"], http=web) == 2
        assert "set GEMINI_API_KEY" in capsys.readouterr().err
        assert main(["draft", "1"], llm=model("I scaled a FastAPI backend."), http=web) == 0
        assert "nothing has been sent" in capsys.readouterr().out
        assert main(["show", "1"], http=web) == 0
        assert main(["draft", "99"], llm=model("x"), http=web) == 2
        assert "No company with id 99" in capsys.readouterr().err
    finally:
        get_settings.cache_clear()
