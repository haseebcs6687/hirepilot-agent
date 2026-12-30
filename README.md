# HirePilot

[![CI](https://github.com/haseebcs6687/hirepilot-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/haseebcs6687/hirepilot-agent/actions/workflows/ci.yml)

A local assistant for job outreach: it is meant to find companies that are hiring and **draft** an
email for each, using only facts from your profile, for you to read and send yourself.

> **Work in progress.** Discovery works from the command line; drafting works there and in a local
> dashboard. There is no sending code: you read each draft and send it yourself.

![Dashboard: a draft rejected because it contains a number that is not in the profile](docs/dashboard.png)

*Demo data. The companies and the draft are made up; the rule that rejected it is the real one.*

## What works

- **Discovery** from the monthly Hacker News "Who is hiring?" thread (public API). Posts are matched
  to the roles and proof point tags in your profile. A contact address is used only if the company
  wrote it in the post; none is guessed.
- **Drafts** built from at most two proof points from your profile, then a **fact check**. A draft
  that fails is stored as rejected, with the reasons.
- **Dashboard** on your own computer: search the saved companies, write, edit and copy drafts, and see
  why a draft was rejected.
- A provider layer (Gemini, a lighter Gemini model, then Groq if you give it a key) with retries and
  a per-minute rate limiter, settings from `.env`, SQLite storage and a pre-commit secret check.

Not built: finding people, verifying addresses, sending, follow-ups, reply tracking.

## Use

```bash
cp -r private.example private      # then edit private/profile.yaml with your real facts
hirepilot discover --remote        # no key needed
hirepilot companies
hirepilot draft 1                  # calls a model
hirepilot drafts
hirepilot show 1
hirepilot dashboard                # http://127.0.0.1:8000
```

To try the dashboard without a key or a profile, run `hirepilot dashboard --demo`. It uses made-up
companies and prewritten drafts, calls no model and does not touch your database.

Saving an edit runs the rules again, but not the judge. The dashboard listens on `127.0.0.1` only and
refuses changes that come from other websites. It has no login, so any program or person using your
computer can open it while it runs.

One run on 30 December 2026 with the example profile (`--limit 500`, without `--remote`): the December 2026 thread had 224 posts, 101
matched, 92 new companies were saved and 44 of those had a contact address in the post. Matching is
keyword counting, so expect loose matches.

## What is sent to the model

| Sent | Never sent |
|---|---|
| The two chosen proof points, target role titles, tone rules | Name, email, links, sign-off |
| The job post, with email addresses removed | Your CV and writing samples (they are not read) |

A draft is refused before any call if a proof point or tone rule contains your name, email or links.
Your proof points are still facts about you, and Google may use content sent to the free Gemini API
to improve its products, with human reviewers reading it ([terms](https://ai.google.dev/gemini-api/terms)).

## Fact check

1. **Rules** (no model): numbers and their units must appear in the proof points or the job post;
   no links, placeholders or over-long text.
2. **Judge** (second model call, only for drafts that pass the rules): lists claims that neither
   source supports. An unreadable answer rejects the draft.

Measured on 30 synthetic drafts in [`eval/`](eval/), 10 accurate and 20 with a planted false claim,
written and committed before the checker:

| Layer | False claims caught | Accurate drafts wrongly rejected |
|---|---|---|
| Rules only | 9 / 20 | 1 / 10 |

The rules miss invented employers, skills and company news entirely; that is what the judge is for,
and **the judge has not been measured on the full set**. A run on 30 December 2026 stopped after 17
of the 30 cases at the free-tier daily limit ([partial record](eval/results/judge_partial.json)). In
those cases it rejected 7 of 7 planted claims and 1 of 10 accurate drafts, but 6 of the 7 were wrong
numbers or units, which the rules already catch. Of the 14 planted claims about employers, skills,
experience, company news and the like, only 1 was judged.
The one false rejection was a proposed "15-minute chat". The same person wrote the cases and the
checker, and 30 cases is a small set. **A passed draft can still be wrong. Read it.**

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

`.env`, `private/` and the database are git-ignored. See "What is sent to the model" above.

## Limitations

- One source of companies, English-language keyword matching, no deduplication across renamed companies.
- A database from an earlier version must be deleted (no migrations).
- No call to a real model is made by the tests; they use stand-ins. No draft written by a real model
  has been reviewed yet.
- A draft takes two model calls. The free tier allowed 20 requests a day on `gemini-3.8-flash` when
  tried; after that the lighter model is used.
- The secret check looks for common key shapes. It is a safety net, not a guarantee.

## Documentation

[docs/PROGRESS.md](docs/PROGRESS.md) (status), [docs/CONTEXT.md](docs/CONTEXT.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (design notes for work that is mostly not built),
[docs/DECISIONS.md](docs/DECISIONS.md), [AGENTS.md](AGENTS.md).

## License

MIT. See [LICENSE](LICENSE).
