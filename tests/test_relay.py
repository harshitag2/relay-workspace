import csv
import io
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from relay.app import create_app
from relay.demo import SCENARIOS
from relay.engine import ai_extract, budget_amount, offline_extract, process, validate_grounding
from relay.store import Store


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.db")) as client:
        yield client


def capture(client, key="complete", **kwargs):
    item = next(s for s in SCENARIOS if s["key"] == key)
    response = client.post("/api/leads", json={"text": item["text"], "source": item["source"], **kwargs})
    assert response.status_code in (200, 201), response.text
    return response.json()["lead"]


def test_complete_enquiry_has_grounded_facts_and_explained_score(client):
    lead = capture(client)
    assert lead["facts"]["name"]["value"] == "Ananya Shah"
    assert lead["facts"]["company"]["value"] == "Studio Bloom"
    assert lead["qualification"]["score"] == 100
    assert lead["qualification"]["priority"] == "High"
    assert sum(r["points"] for r in lead["qualification"]["reasons"]) == 100
    assert not lead["qualification"]["needs_review"]
    for item in lead["facts"].values():
        if item:
            assert item["evidence"] in lead["raw"]


def test_ambiguous_enquiry_asks_for_missing_information(client):
    lead = capture(client, "missing")
    assert lead["qualification"]["score"] == 30
    assert lead["qualification"]["needs_review"]
    assert lead["facts"]["budget"] is None
    assert "budget range in INR" in lead["draft"]
    assert "best email or phone" in lead["draft"]


def test_duplicate_whitespace_and_case_do_not_create_new_record(client):
    lead = capture(client)
    result = client.post("/api/leads", json={"text": "  " + lead["raw"].upper().replace(" ", "  ") + "  "})
    assert result.status_code == 200
    assert result.json()["duplicate"]
    assert result.json()["lead"]["id"] == lead["id"]
    assert len(client.get("/api/leads").json()) == 1


def test_concurrent_duplicate_capture_is_atomic(tmp_path):
    store = Store(tmp_path / "race.db")
    raw = SCENARIOS[0]["text"]
    result = process(raw)
    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(lambda _: store.create(raw, "Website", result), range(12)))
    assert sum(not duplicate for _, duplicate in outcomes) == 1
    assert len(store.list()) == 1
    assert len(store.get(store.list()[0]["id"])["events"]) == 2


def test_outage_preserves_message_and_retry_recovers_same_record(client):
    lead = capture(client, "outage", simulate_failure=True)
    assert lead["engine"] == "Fallback"
    assert lead["processing_error"]
    assert lead["qualification"]["needs_review"]
    assert any(e["kind"] == "fallback" for e in lead["events"])
    recovered = client.post(f"/api/leads/{lead['id']}/retry", json={"version": lead["version"], "mode": "offline"})
    assert recovered.status_code == 200
    recovered = recovered.json()
    assert recovered["engine"] == "Rules"
    assert recovered["raw"] == lead["raw"]
    assert recovered["processing_error"] is None
    assert recovered["approved_at"] is None
    assert len(client.get("/api/leads").json()) == 1


def test_ai_http_failure_uses_fallback_without_leaking_secrets(monkeypatch):
    def fail(_):
        raise httpx.ConnectTimeout("sensitive-provider-details")
    monkeypatch.setattr("relay.engine.ai_extract", fail)
    result = process(SCENARIOS[0]["text"], "ai")
    assert result["engine"] == "Fallback"
    assert "sensitive" not in result["processing_error"]


def test_ai_response_schema_and_grounding(monkeypatch):
    raw = SCENARIOS[0]["text"]
    data = offline_extract(raw)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    def handler(request):
        import json
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["strict"] is True
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(data)}}]})
    original_client = httpx.Client
    monkeypatch.setattr("relay.engine.httpx.Client", lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    assert ai_extract(raw) == data


def test_ungrounded_ai_response_is_rejected(monkeypatch):
    raw = SCENARIOS[0]["text"]
    data = offline_extract(raw)
    data["budget"] = {"value": "₹900,000", "evidence": "₹900,000"}
    with pytest.raises(ValueError):
        validate_grounding(data, raw)
    data = offline_extract(raw)
    data["service"] = {"value": "SEO", "evidence": "Shopify"}
    with pytest.raises(ValueError):
        validate_grounding(data, raw)


def test_draft_edit_persists_and_resets_approval(client):
    lead = capture(client)
    path = f"/api/leads/{lead['id']}"
    updated = client.patch(path, json={"version": 1, "draft": "A carefully reviewed reply.", "approve": True}).json()
    assert updated["draft"] == "A carefully reviewed reply."
    assert updated["approved_at"]
    assert client.get(path).json()["draft"] == updated["draft"]
    edited = client.patch(path, json={"version": 2, "draft": "A revised reply."}).json()
    assert edited["approved_at"] is None
    assert edited["draft"] == "A revised reply."
    assert any(e["kind"] == "draft_edited" for e in edited["events"])


def test_stale_updates_cannot_overwrite_newer_work(client):
    lead = capture(client)
    path = f"/api/leads/{lead['id']}"
    assert client.patch(path, json={"version": 1, "status": "Qualified"}).status_code == 200
    assert client.patch(path, json={"version": 1, "status": "Archived"}).status_code == 409
    assert client.post(path + "/retry", json={"version": 2}).status_code == 409
    assert client.get(path).json()["status"] == "Qualified"


def test_fact_correction_is_grounded_audited_and_recalculates(client):
    lead = capture(client)
    path = f"/api/leads/{lead['id']}"
    facts = lead["facts"]
    facts["budget"] = {"value": "₹1,000,000", "evidence": "₹1,000,000"}
    assert client.patch(path, json={"version": 1, "facts": facts}).status_code == 422
    facts["budget"] = None
    updated = client.patch(path, json={"version": 1, "facts": facts}).json()
    assert updated["qualification"]["score"] == 70
    assert updated["engine"] == "Human reviewed"
    assert updated["status"] == "Reviewing"
    assert "budget range in INR" in updated["draft"]
    assert any(e["kind"] == "facts_corrected" for e in updated["events"])


@pytest.mark.parametrize("raw,expected", [("₹40k", 40000), ("INR 1.5 lakh", 150000), ("₹30-50k", 30000), ("₹30,000-₹50k", 30000), ("Rs. 8,000", 8000), ("$1,000", None)])
def test_indian_currency_and_ranges(raw, expected):
    assert budget_amount(raw) == expected


def test_phone_number_is_not_mistaken_for_budget():
    result = process("Need a website. Please contact +91 9876543210 for details.")
    assert result["facts"]["phone"]["value"] == "+91 9876543210"
    assert result["facts"]["budget"] is None


@pytest.mark.parametrize("raw,expected", [
    ("30,000 INR",30000), ("30000 inr",30000), ("30k INR",30000),
    ("30,000 rupees",30000), ("30000 Rs.",30000), ("30 thousand rupees",30000),
    ("1.5 lakh INR",150000), ("30-50k INR",30000),
    ("30k to 50k rupees",30000), ("30,000–50,000 INR",30000),
    ("Rs.30000",30000), ("INR30000",30000),
])
def test_suffix_currency_extraction_and_qualification_agree(raw,expected):
    text=f"I need a website. My budget is {raw}, and the timeline is 4 weeks."
    result=process(text)
    budget=result["facts"]["budget"]
    assert budget and budget["value"]==raw and budget["evidence"]==raw
    assert validate_grounding(result["facts"],text)["budget"]==budget
    assert budget_amount(raw)==expected
    assert result["qualification"]["budget_inr"]==expected
    assert "INR budget" not in result["qualification"]["missing"]


@pytest.mark.parametrize("raw", ["30,000", "30000 users", "30 years", "30000 dollars", "USD 30000", "$30,000", "thirty thousand rupees", "workers30000", "INR30kinds"])
def test_budget_does_not_infer_currency_or_match_inside_words(raw):
    assert offline_extract(raw)["budget"] is None
    assert budget_amount(raw) is None


def test_below_minimum_budget_cannot_be_high_priority(client):
    lead = capture(client, "budget")
    assert lead["qualification"]["score"] == 80
    assert lead["qualification"]["priority"] == "Medium"


def test_demo_seed_is_idempotent(client):
    assert client.post("/api/demo").json()["created"] == 8
    assert client.post("/api/demo").json()["created"] == 0
    assert len(client.get("/api/leads").json()) == 8


def test_export_has_real_rows_and_neutralises_formulas(client):
    response = client.post("/api/leads", json={"text": "Company: =HYPERLINK(test)\nI need a website. email test@example.com"})
    assert response.status_code == 201
    exported = client.get("/api/export")
    assert exported.status_code == 200
    rows = list(csv.reader(io.StringIO(exported.text.lstrip("\ufeff"))))
    assert len(rows) == 2
    assert rows[1][2].startswith("'=HYPERLINK")


def test_data_persists_across_app_restarts(tmp_path):
    path = tmp_path / "persistent.db"
    with TestClient(create_app(path)) as first:
        lead = capture(first)
    with TestClient(create_app(path)) as second:
        assert second.get(f"/api/leads/{lead['id']}").json()["raw"] == lead["raw"]


def test_validation_not_found_and_cross_origin_writes(client):
    assert client.post("/api/leads", json={"text": "          "}).status_code == 422
    assert client.post("/api/leads", json={"text": "x" * 12001}).status_code == 422
    assert client.get("/api/leads/no-such-lead").status_code == 404
    assert client.post("/api/demo", headers={"Origin": "https://other.example"}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    response = client.get("/")
    assert response.status_code == 200
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/api/health").json() == {"status": "ok"}
