"""Companies from the monthly Hacker News "Who is hiring?" thread (public Algolia API).

Posts are written by the companies themselves and often include a contact address, so no
address is ever guessed or probed.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hirepilot.db.models import Company
from hirepilot.profile import Profile

API = "https://hn.algolia.com/api/v1"
SOURCE = "hackernews"

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# Only bracketed forms such as "jobs [at] acme [dot] com": a bare " at " is ordinary English.
_BRACKET_AT = re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.IGNORECASE)
_BRACKET_DOT = re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.IGNORECASE)
_PLACEHOLDER_LOCALS = {"firstname", "first", "first.last", "firstname.lastname", "name", "you", "yourname"}
_FREE_MAIL = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "proton.me", "protonmail.com"}
_HREF = re.compile(r'<a\s[^>]*href="([^"]+)"', re.IGNORECASE)
# Words in a role title that match almost every post and so say nothing.
_GENERIC_ROLE_WORDS = {"engineer", "engineering", "senior", "staff", "software", "developer", "lead"}


@dataclass(frozen=True)
class JobPost:
    post_id: int
    company: str
    headline: str
    text: str
    email: str | None
    website: str | None
    url: str
    matched: tuple[str, ...] = field(default=())


def html_to_text(markup: str) -> str:
    text = re.sub(r"<\s*(p|br)\s*/?>", "\n", markup, flags=re.IGNORECASE)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


def find_email(text: str) -> str | None:
    """The first real-looking address the poster wrote, or None."""
    deobfuscated = _BRACKET_DOT.sub(".", _BRACKET_AT.sub("@", text))
    for match in _EMAIL.findall(deobfuscated):
        address = match.rstrip(".").lower()
        if address.split("@")[0] not in _PLACEHOLDER_LOCALS:
            return address
    return None


def parse_post(item: dict) -> JobPost | None:
    """None when the post does not follow the "Company | Role | ..." convention."""
    markup = item.get("text") or ""
    text = html_to_text(markup)
    headline = text.split("\n", 1)[0].strip()
    if "|" not in headline:
        return None
    name = headline.split("|", 1)[0]
    name = re.sub(r"\(.*?\)|\[.*?\]|https?://\S+", "", name).strip(" -–—:,")
    if not name or len(name) > 80:
        return None
    links = [html.unescape(link) for link in _HREF.findall(markup)]
    website = next((u for u in links if u.startswith("http") and "ycombinator.com" not in u), None)
    return JobPost(
        post_id=item["id"],
        company=name,
        headline=headline,
        text=text,
        email=find_email(text),
        website=website,
        url=f"https://news.ycombinator.com/item?id={item['id']}",
    )


def search_terms(profile: Profile) -> list[str]:
    """Distinctive words from the target roles and proof point tags."""
    words: set[str] = set()
    for role in profile.target_roles:
        words.update(w for w in re.findall(r"[a-z]+", role.lower()) if w not in _GENERIC_ROLE_WORDS)
    for proof in profile.proof_points:
        words.update(tag.lower() for tag in proof.tags)
    return sorted(words)


def match_terms(text: str, terms: list[str]) -> tuple[str, ...]:
    lowered = text.lower()
    return tuple(t for t in terms if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", lowered))


def latest_thread(client: httpx.Client) -> tuple[int, str]:
    response = client.get(f"{API}/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 20})
    response.raise_for_status()
    for hit in response.json()["hits"]:
        if hit["title"].startswith("Ask HN: Who is hiring?"):
            return int(hit["objectID"]), hit["title"]
    raise LookupError("No 'Who is hiring?' thread found")


def fetch_posts(client: httpx.Client, thread_id: int) -> list[dict]:
    """Top-level comments of the thread; replies are not job posts."""
    response = client.get(f"{API}/items/{thread_id}")
    response.raise_for_status()
    return [child for child in response.json().get("children", []) if child.get("text")]


def rank(items: list[dict], profile: Profile, min_score: int = 2, remote_only: bool = False) -> list[JobPost]:
    """Parsed posts that match the profile, best first."""
    terms = search_terms(profile)
    ranked = []
    for item in items:
        post = parse_post(item)
        if post is None or (remote_only and "remote" not in post.text.lower()):
            continue
        matched = match_terms(post.text, terms)
        if len(matched) >= min_score:
            ranked.append(JobPost(**{**post.__dict__, "matched": matched}))
    # Posts with a contact address come first among equal matches.
    return sorted(ranked, key=lambda p: (-len(p.matched), p.email is None, p.post_id))


def _domain(post: JobPost) -> str | None:
    if post.email:
        domain = post.email.split("@")[1]
        if domain not in _FREE_MAIL:
            return domain
    if post.website:
        return urlparse(post.website).netloc.lower().removeprefix("www.") or None
    return None


def save(session: Session, posts: list[JobPost], limit: int = 20) -> list[Company]:
    """Store up to `limit` companies not seen before."""
    added: list[Company] = []
    for post in posts:
        if len(added) >= limit:
            break
        domain = _domain(post)
        same = func.lower(Company.name) == post.company.lower()
        if domain:
            same = same | (Company.domain == domain)
        if session.scalar(select(Company.id).where(same | (Company.source_url == post.url)).limit(1)):
            continue
        company = Company(
            name=post.company,
            domain=domain,
            website_url=post.website,
            contact_email=post.email,
            description=post.text,
            source=SOURCE,
            source_url=post.url,
            score=float(len(post.matched)),
            notes="matched: " + ", ".join(post.matched),
        )
        session.add(company)
        session.flush()
        added.append(company)
    return added
