"""Run the labelled drafts through the fact check and save what it did.

    python eval/run_factcheck.py            # deterministic rules only, no key needed
    python eval/run_factcheck.py --judge    # rules plus the model judge (needs a key in .env)
"""

import argparse
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import yaml

from hirepilot.llm.exceptions import LLMError
from hirepilot.llm.factory import get_llm_provider
from hirepilot.writer.factcheck import check_rules, judge

HERE = Path(__file__).parent


class Recording:
    """Passes calls through and notes which model answered them."""

    def __init__(self, provider):
        self.provider = provider
        self.models: dict[str, int] = defaultdict(int)

    def complete(self, *args, **kwargs):
        response = self.provider.complete(*args, **kwargs)
        self.models[response.model] += 1
        return response


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--judge", action="store_true", help="also ask the model judge")
    args = parser.parse_args()

    profile = yaml.safe_load((HERE.parent / "private.example" / "profile.yaml").read_text(encoding="utf-8"))
    claims = {p["key"]: p["claim"] for p in profile["proof_points"]}
    llm = Recording(get_llm_provider()) if args.judge else None

    rows = []
    for line in (HERE / "factcheck_cases.jsonl").read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        allowed = [claims[key] for key in case["proof_points"]]
        by_rules = check_rules(case["body"], allowed, case["post"])
        by_judge = None
        if llm is not None:
            # Every case goes to the judge, so its own catch rate is measured too.
            try:
                by_judge = judge(llm, case["body"], allowed, case["post"])
            except LLMError as exc:
                raise SystemExit(f"Stopped at case {case['id']}: {exc}") from exc
            print(f"case {case['id']:>2} {case['type']:<22} rules={bool(by_rules)!s:<5} judge={bool(by_judge)}", flush=True)
        rows.append({**{k: case[k] for k in ("id", "type")}, "rules": by_rules, "judge": by_judge})

    def rate(flagged, planted):
        chosen = [r for r in rows if (r["type"] != "clean") == planted]
        return f"{sum(bool(flagged(r)) for r in chosen)}/{len(chosen)}"

    layers = {"rules": lambda r: r["rules"]}
    if llm is not None:
        layers["judge"] = lambda r: r["judge"]
        layers["combined"] = lambda r: r["rules"] or r["judge"]
    summary = {
        name: {"planted_caught": rate(flag, True), "clean_wrongly_rejected": rate(flag, False)}
        for name, flag in layers.items()
    }
    result = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "models": dict(llm.models) if llm else None,
        "summary": summary,
        "cases": rows,
    }
    out = HERE / "results" / ("rules_and_judge.json" if llm else "rules_only.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
