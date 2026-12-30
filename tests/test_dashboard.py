"""The dashboard server, on made-up companies and with a stand-in model."""

import pytest
from starlette.testclient import TestClient

from hirepilot.dashboard import demo
from hirepilot.dashboard.app import create_app
from hirepilot.writer.draft import DraftError

ORIGIN = "http://127.0.0.1"


@pytest.fixture
def client():
    app = create_app(demo.demo_engine(), demo.PROFILE, demo.demo_model, demo=True)
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})


def by_name(client, name):
    listed = {c["name"]: c for c in client.get("/api/companies").json()["companies"]}
    return client.get(f"/api/companies/{listed[name]['id']}").json()


def test_the_demo_shows_a_passed_draft_and_both_kinds_of_rejection(client):
    assert by_name(client, "Northwind Support")["draft_list"][0]["status"] == "pending_review"
    numbers = by_name(client, "Lumen Ledger")["draft_list"][0]
    assert numbers["status"] == "rejected_fact_check" and "3m" in numbers["problems"][0]
    judged = by_name(client, "Harbor Notes")["draft_list"][0]
    assert judged["status"] == "rejected_fact_check" and judged["problems"][0].startswith("judge:")


def test_a_draft_is_written_for_a_company_without_one(client):
    company = by_name(client, "Papertrail Legal")
    assert company["draft_list"] == [] and len(company["facts"]) == 2
    written = client.post(f"/api/companies/{company['id']}/drafts", json={})
    assert written.status_code == 200 and written.json()["body"].startswith("Hi Papertrail Legal team,")
    assert len(by_name(client, "Papertrail Legal")["draft_list"]) == 1


def test_an_edit_runs_the_rules_again(client):
    draft = by_name(client, "Lumen Ledger")["draft_list"][0]
    url = f"/api/drafts/{draft['id']}"
    fixed = client.put(url, json={"subject": draft["subject"], "body": draft["body"].replace("3M", "1.2M")}).json()
    assert (fixed["status"], fixed["problems"]) == ("edited", [])
    broken = client.put(url, json={"subject": "Raised 7 million", "body": fixed["body"]}).json()
    assert broken["status"] == "rejected_fact_check" and "7m" in broken["problems"][0]


def test_saving_without_a_change_keeps_the_verdict(client):
    draft = by_name(client, "Northwind Support")["draft_list"][0]
    same = client.put(f"/api/drafts/{draft['id']}", json={"subject": draft["subject"], "body": draft["body"]})
    assert same.json()["status"] == "pending_review"


@pytest.mark.parametrize("data", [{}, {"subject": " ", "body": "x"}, {"subject": "x", "body": 5}, [], {"subject": "x" * 256, "body": "x"}])
def test_an_unusable_edit_is_refused(client, data):
    assert client.put("/api/drafts/1", json=data).status_code == 400


def test_other_websites_cannot_use_the_server(client):
    for origin in ("https://evil.example", "null", "http://127.0.0.1:9999"):
        assert client.post("/api/companies/1/drafts", json={}, headers={"Origin": origin}).status_code == 403
    plain = client.post("/api/companies/1/drafts", content="{}", headers={"Content-Type": "text/plain"})
    assert plain.status_code == 415
    assert client.get("/api/companies", headers={"Host": "evil.example"}).status_code == 400


def test_there_is_no_way_to_send(client):
    for path in ("/api/drafts/1/send", "/api/send", "/send"):
        assert client.post(path, json={}).status_code in (404, 405)


def test_missing_things_and_a_missing_key_are_explained(client):
    assert client.get("/api/companies/999").status_code == 404
    assert client.put("/api/drafts/999", json={"subject": "x", "body": "x"}).status_code == 404

    def no_key():
        raise DraftError("Drafting needs a model: set GEMINI_API_KEY")

    keyless = TestClient(create_app(demo.demo_engine(), demo.PROFILE, no_key), base_url=ORIGIN, headers={"Origin": ORIGIN})
    answer = keyless.post("/api/companies/1/drafts", json={})
    assert answer.status_code == 422 and "GEMINI_API_KEY" in answer.json()["error"]


def test_the_page_allows_only_its_own_files(client):
    for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/app.css", "text/css")):
        page = client.get(path)
        assert page.status_code == 200 and page.headers["content-type"].startswith(kind)
        assert "default-src 'none'" in page.headers["content-security-policy"]
    assert client.get("/app.py").status_code == 404
