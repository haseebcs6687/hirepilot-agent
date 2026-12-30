"""The dashboard server. It answers only this computer and has no route that sends email.

Any website open in the same browser could try to call a local server, so requests need
a local Host header, and changes need JSON and the dashboard's own Origin.
"""

from __future__ import annotations

from collections.abc import Callable
from json import JSONDecodeError
from pathlib import Path
from typing import Any

from anyio.to_thread import run_sync
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from hirepilot.db.models import Company, Draft
from hirepilot.llm.base import LLMProvider
from hirepilot.llm.exceptions import LLMError
from hirepilot.profile import Profile
from hirepilot.writer.draft import DraftError, choose_proof_points, edit_draft, write_draft

STATIC = Path(__file__).parent / "static"
FILES = {"": ("index.html", "text/html"), "app.css": ("app.css", "text/css"), "app.js": ("app.js", "text/javascript")}
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _draft(draft: Draft) -> dict[str, Any]:
    return {
        "id": draft.id,
        "company_id": draft.company_id,
        "to": draft.recipient_email,
        "subject": draft.subject,
        "body": draft.body_plain,
        "status": draft.status,
        "problems": (draft.fact_check_notes or "").splitlines(),
    }


def _company(company: Company) -> dict[str, Any]:
    return {
        "id": company.id,
        "name": company.name,
        "email": company.contact_email,
        "matched": (company.notes or "").removeprefix("matched: ").split(", "),
        "headline": (company.description or "").split("\n", 1)[0],
        "drafts": [draft.status for draft in sorted(company.drafts, key=lambda d: d.id)],
    }


def create_app(engine: Engine, profile: Profile, get_llm: Callable[[], LLMProvider], demo: bool = False) -> Starlette:
    async def page(request: Request) -> Response:
        name, media_type = FILES.get(request.path_params.get("file", ""), ("", ""))
        if not name:
            return Response(status_code=404)
        return Response(await run_sync((STATIC / name).read_bytes), media_type=media_type, headers=HEADERS)

    def in_session(work: Callable[[Session], Any]) -> Any:
        with Session(engine) as session:
            result = work(session)
            session.commit()
            return result

    async def answer(work: Callable[[Session], Any]) -> Response:
        try:
            return JSONResponse(await run_sync(in_session, work), headers=HEADERS)
        except Refused as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status, headers=HEADERS)
        except DraftError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422, headers=HEADERS)
        except LLMError as exc:
            return JSONResponse({"error": f"The model could not be used: {exc}"}, status_code=502, headers=HEADERS)

    async def body_of(request: Request) -> dict[str, Any]:
        if request.headers.get("origin") != f"http://{request.headers.get('host')}":
            raise Refused(403, "This request did not come from the dashboard.")
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise Refused(415, "Send JSON.")
        try:
            data = await request.json()
        except (JSONDecodeError, UnicodeDecodeError) as exc:
            raise Refused(400, "The request is not valid JSON.") from exc
        if not isinstance(data, dict):
            raise Refused(400, "The request is not a JSON object.")
        return data

    def find(session: Session, company_id: int) -> Company:
        company = session.get(Company, company_id)
        if company is None:
            raise Refused(404, "This company is no longer saved.")
        return company

    async def companies(_request: Request) -> Response:
        def work(session: Session) -> Any:
            rows = session.scalars(select(Company).order_by(Company.score.desc(), Company.id))
            return {"demo": demo, "companies": [_company(row) for row in rows]}

        return await answer(work)

    async def company(request: Request) -> Response:
        def work(session: Session) -> Any:
            row = find(session, request.path_params["id"])
            post = row.description or ""
            return {
                **_company(row),
                "post": post,
                "source_url": row.source_url,
                "facts": [{"key": p.key, "claim": p.claim} for p in choose_proof_points(profile, post)],
                "draft_list": [_draft(d) for d in sorted(row.drafts, key=lambda d: -d.id)],
            }

        return await answer(work)

    async def new_draft(request: Request) -> Response:
        try:
            await body_of(request)
        except Refused as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status, headers=HEADERS)
        return await answer(
            lambda s: _draft(write_draft(s, get_llm(), profile, find(s, request.path_params["id"])).draft)
        )

    async def save_draft(request: Request) -> Response:
        try:
            data = await body_of(request)
            subject, text = data.get("subject"), data.get("body")
            if not isinstance(subject, str) or not isinstance(text, str) or not subject.strip() or not text.strip():
                raise Refused(400, "A draft needs a subject and a text.")
            if len(subject) > 255 or len(text) > 20_000:
                raise Refused(400, "The draft is too long.")
        except Refused as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status, headers=HEADERS)

        def work(session: Session) -> Any:
            draft = session.get(Draft, request.path_params["id"])
            if draft is None:
                raise Refused(404, "This draft no longer exists.")
            return _draft(edit_draft(profile, draft, subject, text))

        return await answer(work)

    return Starlette(
        routes=[
            Route("/", page),
            Route("/api/companies", companies),
            Route("/api/companies/{id:int}", company),
            Route("/api/companies/{id:int}/drafts", new_draft, methods=["POST"]),
            Route("/api/drafts/{id:int}", save_draft, methods=["PUT"]),
            Route("/{file}", page),
        ],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])],
    )
