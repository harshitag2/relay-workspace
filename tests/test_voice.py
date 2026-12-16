"""Phone integration boundaries: no live API calls or actual telephone recipients."""
import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from relay.app import create_app
from relay.voice_api import DEMO_MESSAGES
from relay.voice_gateway import create_gateway
from relay.voice_store import VoiceStore

SECRET = "test-secret-" + "x" * 40
NUMBER = "+919876543210"


@pytest.fixture
def phone(tmp_path, monkeypatch):
    for key, value in {"VAPI_API_KEY":"private-test-key", "VAPI_ASSISTANT_ID":"assistant-test",
                       "VAPI_PHONE_NUMBER_ID":"phone-test", "VAPI_WEBHOOK_SECRET":SECRET,
                       "RELAY_VOICE_OUTBOUND_ENABLED":"true", "RELAY_VOICE_ALLOWED_NUMBERS":NUMBER}.items():
        monkeypatch.setenv(key, value)
    path = tmp_path / "phone.db"
    with TestClient(create_app(path)) as operator, TestClient(create_gateway(path)) as gateway:
        yield operator, gateway, VoiceStore(operator.app.state.store)


def report(call_id="provider-call-1", **changes):
    msg = {"type":"end-of-call-report", "call":{"id":call_id, "assistantId":"assistant-test", "type":"inboundPhoneCall", "customer":{"number":NUMBER}},
           "artifact":{"messages":copy.deepcopy(DEMO_MESSAGES), "recordingUrl":"https://private.example/audio"},
           "startedAt":"2026-12-16T10:00:00Z", "endedAt":"2026-12-16T10:02:22Z", "cost":0.1234, "endedReason":"customer-ended-call"}
    msg.update(changes)
    return {"message":msg}


def deliver(gateway, payload=None):
    return gateway.post("/vapi/webhook", json=payload or report(), headers={"Authorization":f"Bearer {SECRET}"})


def prepare(operator, number=NUMBER):
    response = operator.post("/api/voice/prepare", json={"number":number,"consent_note":"My own number; I requested a test call."})
    assert response.status_code == 200, response.text
    return response.json()


def confirm(operator, call):
    return operator.post(f"/api/voice/calls/{call['id']}/confirm", json={"number":call["number"],"approved":True})


def mock_provider(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr("relay.voice_api.httpx.AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))


def test_gateway_is_narrow_and_authenticated(phone, monkeypatch):
    operator, gateway, _ = phone
    assert gateway.get("/health").status_code == 200
    for path in ("/api/leads","/api/voice","/docs","/openapi.json","/static/voice.js"):
        assert gateway.get(path).status_code == 404
    assert operator.post("/vapi/webhook",json=report()).status_code == 404
    assert gateway.post("/vapi/webhook",json=report()).status_code == 401
    assert gateway.post("/vapi/webhook",json=report(),headers={"Authorization":"Bearer wrong"}).status_code == 401
    monkeypatch.setenv("VAPI_WEBHOOK_SECRET","short")
    assert deliver(gateway).status_code == 503


def test_report_delivery_review_and_duplicate_intake(phone):
    operator, gateway, ledger = phone
    assert deliver(gateway).json() == {"accepted":True,"duplicate":False}
    assert operator.get("/api/leads").json() == []  # Never auto-create a lead.
    call = ledger.list()[0]
    assert call["duration"] == 142 and call["cost"] == 0.1234
    assert "private.example" not in str(call) and "recordingUrl" not in str(call)
    assert deliver(gateway).json()["duplicate"] is True
    detail = operator.get(f"/api/voice/calls/{call['id']}").json()
    assert "Is it okay" not in detail["customer_text"]
    assert detail["extraction"]["facts"]["budget"]["value"]
    endpoint = f"/api/voice/calls/{call['id']}/intake"
    first = operator.post(endpoint).json()
    second = operator.post(endpoint).json()
    assert first["lead_id"] == second["lead_id"] and second["duplicate"]
    lead = operator.get("/api/leads").json()[0]
    assert lead["source"] == "Phone" and lead["status"] == "New" and not lead["approved_at"]
    assert lead["raw"] == detail["customer_text"]
    assert len([e for e in operator.get(f"/api/leads/{lead['id']}").json()["events"] if e["kind"] == "phone_call_reviewed"]) == 1


def test_agent_suggestions_never_become_facts(phone):
    operator, gateway, ledger = phone
    payload = report(artifact={"messages":[{"role":"bot","message":"You need a website with INR 90,000 budget in 3 weeks?"},{"role":"user","message":"I would prefer to speak with a person please."}]})
    assert deliver(gateway,payload).status_code == 200
    result = operator.get(f"/api/voice/calls/{ledger.list()[0]['id']}").json()["extraction"]
    for key in ("budget","service","timeline"):
        assert result["facts"][key] is None


def test_demo_no_network_idempotent_and_labelled(phone, monkeypatch):
    operator, _, ledger = phone
    def forbidden(**kwargs):
        raise AssertionError("Demo must not contact a provider")
    monkeypatch.setattr("relay.voice_api.httpx.AsyncClient",forbidden)
    a = operator.post("/api/voice/demo").json()
    b = operator.post("/api/voice/demo").json()
    assert a["id"] == b["id"] and a["is_demo"] and len(ledger.list()) == 1
    operator.post(f"/api/voice/calls/{a['id']}/intake")
    assert operator.get("/api/leads").json()[0]["source"] == "Phone demo"


def test_status_order_and_final_report_immutable(phone):
    _, gateway, ledger = phone
    base = report()
    def status(value):
        msg=copy.deepcopy(base);msg["message"].update(type="status-update",status=value);return msg
    deliver(gateway,status("in-progress"))
    deliver(gateway,status("ringing"))
    assert ledger.list()[0]["status"] == "in-progress"
    deliver(gateway,status("ended"))
    deliver(gateway,base)
    deliver(gateway,status("queued"))
    deliver(gateway,report(artifact={"messages":[]}))
    call=ledger.list()[0]
    assert call["status"] == "completed" and call["messages"]


@pytest.mark.parametrize("mutation", [
    lambda p: p["message"]["call"].update(assistantId="other-assistant"),
    lambda p: p["message"]["call"].update(type="unsupportedCall"),
    lambda p: p["message"].update(artifact={"messages":"bad"}),
    lambda p: p["message"].update(call="bad"),
    lambda p: p["message"]["call"].update(metadata=[]),
    lambda p: p["message"]["call"].update(id="../assistant/unexpected"),
])
def test_malformed_or_other_assistant_rejected(phone, mutation):
    _, gateway, ledger=phone
    payload=report();mutation(payload)
    assert deliver(gateway,payload).status_code in (403,422)
    assert not ledger.list()


def test_size_and_missing_attribution(phone):
    operator,gateway,ledger=phone
    response=gateway.post("/vapi/webhook",content=b"x"*262145,headers={"Authorization":f"Bearer {SECRET}"})
    assert response.status_code == 413
    deliver(gateway,report(artifact={"transcript":"AI: INR 90000 website\nUser: hello"}))
    call=ledger.list()[0]
    assert operator.post(f"/api/voice/calls/{call['id']}/intake").status_code == 409


def test_top_level_customer_and_assistant_supported(phone):
    _,gateway,ledger=phone
    payload=report();msg=payload["message"]
    msg["assistant"]={"id":msg["call"].pop("assistantId")}
    msg["customer"]=msg["call"].pop("customer")
    assert deliver(gateway,payload).status_code == 200
    assert ledger.list()[0]["number"] == NUMBER


def test_prepare_is_side_effect_free_and_exact_approval_required(phone, monkeypatch):
    operator,_,ledger=phone
    monkeypatch.setattr("relay.voice_api.httpx.AsyncClient",lambda **kw:pytest.fail("Must not contact provider"))
    call=prepare(operator)
    assert call["status"] == "prepared" and not call["provider_id"]
    for body in ({"number":NUMBER,"approved":False},{"number":"+14155550123","approved":True}):
        assert operator.post(f"/api/voice/calls/{call['id']}/confirm",json=body).status_code == 422
    assert ledger.get(call["id"])["status"] == "prepared"


def test_outbound_configuration_and_allowlist(phone, monkeypatch):
    operator,_,_=phone
    assert operator.post("/api/voice/prepare",json={"number":"+14155550123","consent_note":"Authorized test call"}).status_code == 403
    monkeypatch.setenv("RELAY_VOICE_OUTBOUND_ENABLED","false")
    assert operator.post("/api/voice/prepare",json={"number":NUMBER,"consent_note":"Authorized test call"}).status_code == 503
    config=operator.get("/api/voice").json()["setup"]
    assert "private-test-key" not in str(config) and SECRET not in str(config)
    assert config["live_tested"] is False


def test_single_provider_post_and_replay_rejected(phone, monkeypatch):
    operator,_,ledger=phone
    requests=[]
    def handler(request):
        requests.append(request)
        assert request.url == "https://api.vapi.ai/call"
        assert request.headers["authorization"] == "Bearer private-test-key"
        assert b'"assistantId":"assistant-test"' in request.content
        assert b'"server"' not in request.content  # Saved URL retains configured auth.
        return httpx.Response(201,json={"id":"real-provider-id"})
    mock_provider(monkeypatch,handler)
    call=prepare(operator)
    response=confirm(operator,call)
    assert response.status_code == 200 and response.json()["status"] == "queued"
    assert confirm(operator,call).status_code == 409 and len(requests) == 1
    assert ledger.get(call["id"])["attempted_at"]


def test_ambiguous_timeout_not_retried_and_later_report_reconciles(phone, monkeypatch):
    operator,gateway,ledger=phone
    requests=[]
    def timeout(request):
        requests.append(request);raise httpx.ReadTimeout("sensitive upstream details must not leak")
    mock_provider(monkeypatch,timeout)
    call=prepare(operator)
    result=confirm(operator,call).json()
    assert result["status"] == "unknown" and "sensitive" not in result["error"]
    assert confirm(operator,call).status_code == 409 and len(requests)==1
    payload=report();payload["message"]["call"].update(type="outboundPhoneCall",metadata={"relayCallId":call["id"]})
    assert deliver(gateway,payload).status_code == 200
    assert len(ledger.list()) == 1 and ledger.get(call["id"])["report_received"]


def test_report_can_arrive_before_create_response(phone, monkeypatch):
    operator,gateway,ledger=phone
    call=prepare(operator)
    def handler(request):
        payload=report();payload["message"]["call"].update(type="outboundPhoneCall",metadata={"relayCallId":call["id"]})
        deliver(gateway,payload)
        return httpx.Response(201,json={"id":"provider-call-1"})
    mock_provider(monkeypatch,handler)
    assert confirm(operator,call).json()["status"] == "completed"
    assert len(ledger.list()) == 1


def test_expiry_cooldown_daily_limit(phone, monkeypatch):
    operator,_,ledger=phone
    mock_provider(monkeypatch,lambda r:httpx.Response(201,json={"id":"provider-one"}))
    expired=prepare(operator)
    with ledger.store.connection() as db:
        db.execute("UPDATE voice_calls SET expires_at='2000-01-01' WHERE id=?",(expired["id"],))
    assert confirm(operator,expired).status_code == 409
    first=prepare(operator);assert confirm(operator,first).status_code == 200
    assert confirm(operator,prepare(operator)).status_code == 409
    with ledger.store.connection() as db:
        db.execute("UPDATE voice_calls SET attempted_at='2000-01-01'")
    for _ in range(10):
        item=ledger.prepare(NUMBER,"authorized test call")
        with ledger.store.connection() as db:
            db.execute("UPDATE voice_calls SET status='unknown',attempted_at=? WHERE id=?",(datetime.now(timezone.utc).isoformat(),item["id"]))
    assert confirm(operator,prepare(operator)).status_code == 409


def test_sync_without_messages_does_not_swallow_later_report(phone, monkeypatch):
    operator,gateway,ledger=phone
    call=prepare(operator)
    ledger.claim(call["id"],10);ledger.finish_attempt(call["id"],"provider-call-1")
    mock_provider(monkeypatch,lambda r:httpx.Response(200,json={"id":"provider-call-1","status":"ended","type":"outboundPhoneCall"}))
    response=operator.post(f"/api/voice/calls/{call['id']}/sync")
    assert response.status_code == 200 and not response.json()["report_received"]
    assert deliver(gateway).status_code == 200
    assert ledger.get(call["id"])["report_received"]


def test_concurrent_intake_is_idempotent(phone):
    operator,gateway,ledger=phone
    deliver(gateway)
    call=ledger.list()[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(lambda _:operator.post(f"/api/voice/calls/{call['id']}/intake"),range(2)))
    assert all(r.status_code==200 for r in replies)
    assert len(operator.get("/api/leads").json()) == 1


def test_template_docs_and_cross_origin_block(phone):
    operator,_,_=phone
    template=operator.get("/api/voice/assistant-template").json()
    assert template["maxDurationSeconds"] == 300
    assert template["artifactPlan"]["recordingEnabled"] is False
    assert operator.get("/api/voice/setup-guide").status_code==200
    assert operator.post("/api/voice/demo",headers={"Origin":"https://evil.example"}).status_code==403


def test_bounded_transcript_cannot_silently_create_partial_lead(phone):
    operator,gateway,ledger=phone
    payload=report(artifact={"messages":[{"role":["bad"],"message":"ignore malformed role"},{"role":"user","message":"My name is Ananya. " + "project " * 700}]})
    assert deliver(gateway,payload).status_code == 200
    call=ledger.list()[0]
    assert call["transcript_truncated"]
    detail=operator.get(f"/api/voice/calls/{call['id']}").json()
    assert detail["extraction"] is None and detail["extraction_note"]
    assert operator.post(f"/api/voice/calls/{call['id']}/intake").status_code==409
    assert operator.get("/api/leads").json()==[]


@pytest.mark.parametrize("response", [httpx.Response(502,text="private upstream error"), httpx.Response(201,json={"id":"../unexpected/path"}), httpx.Response(201,json=[])])
def test_bad_provider_create_response_stays_unknown(phone,monkeypatch,response):
    operator,_,_=phone
    requests=[]
    def handler(request):
        requests.append(request);return response
    mock_provider(monkeypatch,handler)
    call=prepare(operator)
    result=confirm(operator,call)
    assert result.status_code==200 and result.json()["status"]=="unknown"
    assert "private upstream error" not in result.text
    assert confirm(operator,call).status_code==409 and len(requests)==1


def test_sync_recovers_retained_report_without_dialing(phone,monkeypatch):
    operator,_,ledger=phone
    call=prepare(operator);ledger.claim(call["id"],10);ledger.finish_attempt(call["id"],"provider-call-1")
    requests=[]
    def handler(request):
        requests.append(request)
        assert request.method=="GET"
        payload=report()["message"]
        return httpx.Response(200,json={**payload["call"],"status":"ended","artifact":payload["artifact"]})
    mock_provider(monkeypatch,handler)
    result=operator.post(f"/api/voice/calls/{call['id']}/sync").json()
    assert result["report_received"] and result["messages"] and len(requests)==1
    assert not operator.get("/api/leads").json()


def test_concurrent_confirmation_has_one_network_side_effect(phone,monkeypatch):
    operator,_,_=phone
    requests=[]
    def handler(request):
        requests.append(request);return httpx.Response(201,json={"id":"only-one-call"})
    mock_provider(monkeypatch,handler)
    call=prepare(operator)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies=list(pool.map(lambda _:confirm(operator,call),range(2)))
    assert sorted(r.status_code for r in replies)==[200,409]
    assert len(requests)==1


def test_authenticated_browser_report_and_review_without_phone_number(phone):
    operator,gateway,ledger=phone
    payload=report("browser-session")
    payload["message"]["call"].update(type="webCall",customer=None,metadata=None)
    assert deliver(gateway,payload).status_code==200
    assert deliver(gateway,payload).json()["duplicate"] is True
    call=ledger.list()[0]
    assert call["direction"]=="browser" and call["number"]=="Withheld"
    assert not operator.get("/api/leads").json()
    response=operator.post(f"/api/voice/calls/{call['id']}/intake")
    assert response.status_code==200
    lead=operator.get("/api/leads").json()[0]
    assert lead["source"]=="Browser voice" and lead["status"]=="New"
    assert "What budget" not in lead["raw"]


def test_browser_call_cannot_bypass_assistant_or_secret_validation(phone):
    _,gateway,ledger=phone
    payload=report("browser-session")
    payload["message"]["call"].update(type="webCall",assistantId="other-assistant")
    assert deliver(gateway,payload).status_code==403
    assert gateway.post("/vapi/webhook",json=payload).status_code==401
    assert not ledger.list()


def test_browser_suffix_budget_flows_to_reviewed_enquiry_and_reply(phone):
    operator,gateway,ledger=phone
    customer="Yes, I need a website. My budget is 30,000 INR, and my timeline is 4 weeks."
    payload=report("suffix-budget-browser",artifact={"messages":[
        {"role":"assistant","message":"Would your budget be INR 90,000?"},
        {"role":"user","message":"Hello."},{"role":"user","message":customer}]})
    payload["message"]["call"].update(type="webCall",customer=None)
    assert deliver(gateway,payload).status_code==200
    call=ledger.list()[0]
    preview=operator.get(f"/api/voice/calls/{call['id']}").json()
    assert preview["extraction"]["facts"]["budget"]=={"value":"30,000 INR","evidence":"30,000 INR"}
    endpoint=f"/api/voice/calls/{call['id']}/intake"
    saved=operator.post(endpoint).json()
    lead=operator.get(f"/api/leads/{saved['lead_id']}").json()
    assert lead["source"]=="Browser voice" and lead["raw"]=="Hello.\n"+customer
    assert lead["qualification"]["budget_inr"]==30000
    assert lead["qualification"]["score"]==80 and lead["qualification"]["priority"]=="High"
    assert lead["qualification"]["needs_review"] and lead["qualification"]["missing"]==["name","contact details"]
    assert "budget range in INR" not in lead["draft"] and "email or phone" in lead["draft"]
    assert lead["status"]=="New" and lead["approved_at"] is None
    assert any(event["kind"]=="phone_call_reviewed" for event in lead["events"])
    assert operator.post(endpoint).json()["lead_id"]==lead["id"]
    assert len(operator.get("/api/leads").json())==1
    assert operator.get(f"/api/voice/calls/{call['id']}").json()["lead_id"]==lead["id"]
