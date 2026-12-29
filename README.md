# HirePilot

[![CI](https://github.com/haseebcs6687/hirepilot-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/haseebcs6687/hirepilot-agent/actions/workflows/ci.yml)

A local assistant for job outreach: it is meant to find companies that are hiring and **draft** an
email for each, using only facts from your profile, for you to read and send yourself.

> **Work in progress.** Only the foundation exists today. It does not find companies, write emails
> or send anything yet.

## What exists

- A provider layer for LLM calls: Gemini, a lighter Gemini model as fallback, then Groq if you give
  it a key, with retries and a per-minute rate limiter.
- A SQLite schema for companies, people, drafts and outreach records (`hirepilot.db.models`).
- Settings loaded from `.env`, and a pre-commit check that blocks keys and private files.

## Planned, not built

Company discovery, profile loading, draft writing with a fact check, and a command line are next.
Finding people, verifying email addresses, sending, reply tracking and a dashboard are ideas in
[docs/PROGRESS.md](docs/PROGRESS.md), not features.

## Setup

Python 3.11 or newer (CI runs 3.11 and 3.13 on Linux and Windows).

```bash
git clone https://github.com/haseebcs6687/hirepilot-agent.git
cd hirepilot-agent
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python scripts/setup_hooks.py      # pre-commit secret check
cp .env.example .env               # then add your keys
python -m hirepilot.db.init_db
pytest
```

## Privacy

`.env`, `private/` and the database are git-ignored. Nothing in the current code sends your profile
anywhere. Writing drafts will need a model, and what gets sent to it will be documented with that
feature; note that Google may use content sent to the free Gemini API to improve its products, and
reviewers may read it ([terms](https://ai.google.dev/gemini-api/terms)).

## Limitations

- No end-user feature yet.
- No call to a real model is made by the tests; the providers are checked against stand-ins.
- The secret check looks for common key shapes. It is a safety net, not a guarantee.

## Documentation

[docs/PROGRESS.md](docs/PROGRESS.md) (status), [docs/CONTEXT.md](docs/CONTEXT.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (design notes for work that is mostly not built),
[docs/DECISIONS.md](docs/DECISIONS.md), [AGENTS.md](AGENTS.md).

## License

MIT. See [LICENSE](LICENSE).
