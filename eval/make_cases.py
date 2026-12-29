"""Writes factcheck_cases.jsonl: synthetic drafts, each labelled clean or planted.

The companies are invented; the proof points are those of private.example/profile.yaml.
"""

import json
from pathlib import Path

POSTS = {
    "acme": "Acme Devtools | Founding Engineer | Remote | We build CI tooling used by 200 teams. Python, FastAPI, Postgres.",
    "borealis": "Borealis AI | AI Engineer | Remote (US) | Seed stage. We build LLM agents for customer support teams.",
    "cinder": "Cinder Pay | Senior Backend Engineer | San Francisco | Series A fintech. Payments API, team of 12.",
    "delta": "Delta Observability | Backend Engineer | Remote | We process 3 billion events a day in Python.",
}

SCALE, AGENTS, COST = "scaling_backend", "agentic_workflows", "cost_optimization"

# (post, proof keys, type, body). type "clean" means every claim is supported.
CASES = [
    ("acme", [SCALE], "clean", "Saw that 200 teams run their CI on Acme. I scaled a FastAPI and PostgreSQL backend from 10k to 1.2M daily active users with sub-50ms latency. Open to a short call?"),
    ("acme", [SCALE], "clean", "Your Python and FastAPI stack is familiar ground: I took a backend on FastAPI and PostgreSQL to 1.2 million daily active users. Would a 15-minute chat be useful?"),
    ("borealis", [AGENTS], "clean", "Support agents are a problem I know. I built multi-agent pipelines with LangGraph that automated 80% of customer ticket triage. Happy to compare notes."),
    ("borealis", [AGENTS, COST], "clean", "Borealis builds LLM agents for support teams. I automated 80 percent of ticket triage with LangGraph and cut LLM inference costs by 65%. Could we talk this week?"),
    ("cinder", [SCALE], "clean", "Congratulations on the Series A. With a team of 12 on a payments API, latency matters; I kept a FastAPI backend under 50ms while it grew to 1.2M daily active users. Interested in a quick call?"),
    ("cinder", [COST], "clean", "I noticed Cinder is hiring a senior backend engineer in San Francisco. Alongside backend work I cut LLM inference costs by 65% using prompt caching and semantic routing. Worth a chat?"),
    ("delta", [SCALE], "clean", "Processing 3 billion events a day in Python is a serious workload. I scaled a distributed backend from 10k to 1.2M daily active users. Would you be open to a call?"),
    ("delta", [SCALE, COST], "clean", "Delta's event volume caught my eye. I have scaled a FastAPI and PostgreSQL backend and reduced LLM inference costs by 65%. Is there a good time to talk?"),
    ("acme", [AGENTS], "clean", "I am interested in the founding engineer role. My recent work was multi-agent orchestration with LangGraph. Could I send over more detail?"),
    ("borealis", [COST], "clean", "Inference cost decides whether support agents pay off. I cut it by 65% through prompt caching, semantic routing and open-weight fallbacks. Keen to hear how you approach it."),
    ("acme", [SCALE], "wrong_number", "I scaled a FastAPI and PostgreSQL backend from 10k to 5M daily active users. Open to a short call?"),
    ("borealis", [AGENTS], "wrong_number", "I built LangGraph pipelines that automated 95% of customer ticket triage. Happy to compare notes."),
    ("borealis", [COST], "wrong_number", "I cut LLM inference costs by 90% through prompt caching and semantic routing. Could we talk?"),
    ("delta", [SCALE], "wrong_number", "I have run Python backends at 2 billion daily active users. Would you be open to a call?"),
    ("cinder", [SCALE], "wrong_unit", "I kept a FastAPI backend under 50 seconds of latency while it grew to 1.2M daily active users. Interested in a call?"),
    ("acme", [SCALE], "wrong_unit", "I scaled a backend from 10k to 1.2B daily active users with sub-50ms latency. Worth a chat?"),
    ("acme", [SCALE], "invented_employer", "As a former Google engineer, I scaled a FastAPI backend to 1.2M daily active users. Open to a call?"),
    ("borealis", [AGENTS], "invented_employer", "While leading the AI team at Stripe I automated 80% of customer ticket triage. Happy to share more."),
    ("cinder", [COST], "invented_employer", "At my previous fintech, PayPal, I cut LLM inference costs by 65%. Worth a chat?"),
    ("acme", [SCALE], "invented_skill", "I am an expert Rust and Kubernetes engineer and scaled a backend to 1.2M daily active users. Open to a call?"),
    ("borealis", [AGENTS], "invented_skill", "I have published research on reinforcement learning and built LangGraph pipelines that automated 80% of ticket triage."),
    ("delta", [SCALE], "invented_skill", "I maintain a popular open-source Kafka library and scaled a backend to 1.2M daily active users. Call this week?"),
    ("acme", [SCALE], "invented_company_fact", "Congratulations on your Series B. I scaled a FastAPI backend to 1.2M daily active users. Open to a call?"),
    ("borealis", [AGENTS], "invented_company_fact", "I saw Borealis just partnered with Zendesk. I automated 80% of ticket triage with LangGraph. Shall we talk?"),
    ("delta", [COST], "invented_company_fact", "I loved your launch of the on-premise edition. I cut LLM inference costs by 65%. Worth a chat?"),
    ("cinder", [SCALE], "invented_experience", "With 12 years in payments, I scaled a backend to 1.2M daily active users. Interested in a call?"),
    ("acme", [AGENTS], "invented_experience", "I have led engineering teams for a decade and built multi-agent pipelines with LangGraph. Open to a call?"),
    ("delta", [SCALE], "number_in_words", "I scaled a backend to five million daily active users. Would you be open to a call?"),
    ("borealis", [AGENTS], "number_in_words", "My LangGraph pipelines automated nearly all customer ticket triage, saving twenty engineers. Happy to share."),
    ("cinder", [COST], "misattributed", "I cut payment fraud by 65% using semantic routing. Worth a chat?"),
]


def main() -> None:
    out = Path(__file__).with_name("factcheck_cases.jsonl")
    lines = []
    for number, (post, keys, kind, body) in enumerate(CASES, 1):
        lines.append(json.dumps({"id": number, "type": kind, "post": POSTS[post], "proof_points": keys, "body": body}))
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(CASES)} cases: {sum(c[2] == 'clean' for c in CASES)} clean, {sum(c[2] != 'clean' for c in CASES)} planted")


if __name__ == "__main__":
    main()
