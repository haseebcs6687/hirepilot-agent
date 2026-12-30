"""Command line: discover companies, write drafts, read them. There is no command that sends."""

from __future__ import annotations

import argparse
import sys

import httpx
from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from hirepilot.config import get_settings
from hirepilot.db.init_db import init_db
from hirepilot.db.models import Company, Draft
from hirepilot.db.session import create_db_engine
from hirepilot.discovery import hackernews
from hirepilot.llm.base import LLMProvider
from hirepilot.llm.exceptions import LLMError
from hirepilot.llm.factory import get_llm_provider
from hirepilot.profile import ProfileError, load_profile
from hirepilot.writer.draft import EDITED, DraftError, write_draft


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hirepilot", description="Find hiring companies and draft emails for review.")
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("discover", help="save matching companies from the latest HN hiring thread")
    discover.add_argument("--limit", type=int, default=20)
    discover.add_argument("--min-score", type=int, default=2, help="distinct profile terms a post must mention")
    discover.add_argument("--remote", action="store_true", help="only posts that mention remote work")
    commands.add_parser("companies", help="list saved companies")
    draft = commands.add_parser("draft", help="write a draft for one company (calls a model)")
    draft.add_argument("company_id", type=int)
    commands.add_parser("drafts", help="list drafts")
    dashboard = commands.add_parser("dashboard", help="open the dashboard on this computer")
    dashboard.add_argument("--port", type=int, default=8000)
    dashboard.add_argument("--demo", action="store_true", help="made-up companies and prewritten drafts, no key needed")
    show = commands.add_parser("show", help="print one draft")
    show.add_argument("draft_id", type=int)
    return parser


def _ready_engine() -> Engine:
    engine = create_db_engine()
    tables = inspect(engine)
    if tables.has_table("companies") and "contact_email" not in {c["name"] for c in tables.get_columns("companies")}:
        raise SystemExit("This database has an older layout. Delete the .db file and run the command again.")
    init_db(engine)
    return engine


def _print_draft(draft: Draft) -> None:
    print(f"Draft {draft.id} [{draft.status}]")
    print(f"To: {draft.recipient_email or '(no address in the post; apply through its link)'}")
    print(f"Subject: {draft.subject}\n\n{draft.body_plain}\n")
    if draft.fact_check_notes:
        print("Fact check failed. Do not use as it is:\n" + draft.fact_check_notes)
    elif draft.status == EDITED:
        print("Edited after the fact check; only the rules were run again. Nothing has been sent.")
    else:
        print("Fact check passed. Read it yourself before using it; nothing has been sent.")


def run(args: argparse.Namespace, session: Session, llm: LLMProvider | None, http: httpx.Client) -> int:
    if args.command == "discover":
        profile = load_profile(get_settings().profile_file)
        thread_id, title = hackernews.latest_thread(http)
        items = hackernews.fetch_posts(http, thread_id)
        matches = hackernews.rank(items, profile, args.min_score, args.remote)
        added = hackernews.save(session, matches, args.limit)
        print(f"{title}: {len(items)} posts, {len(matches)} match your profile, {len(added)} new companies saved.")
        for company in added:
            print(f"  {company.id:>4}  {company.name}  ({company.notes}){'  [email]' if company.contact_email else ''}")
    elif args.command == "companies":
        for company in session.scalars(select(Company).order_by(Company.score.desc(), Company.id)):
            print(f"{company.id:>4}  {company.name}  {company.contact_email or '-'}  {company.source_url}")
    elif args.command == "draft":
        profile = load_profile(get_settings().profile_file)
        target = session.get(Company, args.company_id)
        if target is None:
            raise DraftError(f"No company with id {args.company_id}. See: hirepilot companies")
        written = write_draft(session, llm or _model(), profile, target)
        _print_draft(written.draft)
        return 1 if written.problems else 0
    elif args.command == "drafts":
        for draft in session.scalars(select(Draft).order_by(Draft.id)):
            print(f"{draft.id:>4}  {draft.status:<20} {draft.recipient_name}: {draft.subject}")
    elif args.command == "show":
        found = session.get(Draft, args.draft_id)
        if found is None:
            raise DraftError(f"No draft with id {args.draft_id}.")
        _print_draft(found)
    return 0


def _model() -> LLMProvider:
    settings = get_settings()
    if not (settings.gemini_api_key or settings.groq_api_key):
        raise DraftError("Drafting needs a model: set GEMINI_API_KEY (or GROQ_API_KEY) in .env.")
    return get_llm_provider()


def serve_dashboard(port: int, demo: bool) -> int:
    import uvicorn  # only this command needs a web server

    from hirepilot.dashboard import demo as sample
    from hirepilot.dashboard.app import create_app

    if demo:
        app = create_app(sample.demo_engine(), sample.PROFILE, sample.demo_model, demo=True)
    else:
        app = create_app(_ready_engine(), load_profile(get_settings().profile_file), _model)
    print(f"Dashboard: http://127.0.0.1:{port}  (stop with Ctrl+C)", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    return 0


def main(argv: list[str] | None = None, llm: LLMProvider | None = None, http: httpx.Client | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # job posts contain characters a Windows console may lack
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = _parser().parse_args(argv)
    if args.command == "dashboard":
        try:
            return serve_dashboard(args.port, args.demo)
        except ProfileError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
    client = http or httpx.Client(timeout=60, headers={"User-Agent": "hirepilot"})
    try:
        with Session(_ready_engine()) as session:
            code = run(args, session, llm, client)
            session.commit()
        return code
    except (ProfileError, DraftError, LLMError, LookupError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except httpx.HTTPError as exc:
        print(f"Error: could not reach Hacker News ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 2
    finally:
        if http is None:
            client.close()


if __name__ == "__main__":
    sys.exit(main())
