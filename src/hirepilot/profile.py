"""Load the candidate profile from the git-ignored private/ folder."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ProfileError(Exception):
    """The profile is missing or not in the expected shape."""


class Candidate(BaseModel):
    model_config = ConfigDict(extra="allow")

    full_name: str
    preferred_name: str | None = None
    email: str | None = None
    location: str | None = None
    portfolio_url: str | None = None
    github_url: str | None = None


class ProofPoint(BaseModel):
    """One verified fact about the candidate. Drafts may use nothing else."""

    key: str
    claim: str
    tags: list[str] = Field(default_factory=list)


class Tone(BaseModel):
    model_config = ConfigDict(extra="ignore")

    length_words_max: int = 120
    formality: str = "casual_professional"
    include_salutation: str = "Hi {first_name},"
    closing: str = "Best,"
    rules: list[str] = Field(default_factory=list)


class Profile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    candidate: Candidate
    target_roles: list[str] = Field(min_length=1)
    proof_points: list[ProofPoint] = Field(min_length=1)
    tone_preferences: Tone = Field(default_factory=Tone)


def load_profile(path: Path) -> Profile:
    if not path.is_file():
        raise ProfileError(f"No profile at {path}. Copy private.example/ to private/ and edit it.")
    try:
        return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError) as exc:
        raise ProfileError(f"{path} is not a valid profile: {exc}") from exc
