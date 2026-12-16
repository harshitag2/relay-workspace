import json

import httpx
import pytest

from scripts.connect_vapi_phone import Connection, SetupError


def fixture_client(tmp_path,numbers=None):
    state={"assistant":{"id":"relay-assistant","serverMessages":[],"server":{}},"requests":[]}
    numbers=numbers if numbers is not None else [{"id":"carrier-number","provider":"twilio","status":"active","number":"+14155550123"}]
    def handler(request):
        state["requests"].append((request.method,request.url.path))
        assert request.headers["authorization"]=="Bearer private-key"
        path=request.url.path
        if path=="/phone-number" and request.method=="GET":return httpx.Response(200,json=numbers)
        if path=="/credential":
            body=json.loads(request.content)
            assert body["provider"]=="custom-credential"
            assert body["authenticationPlan"]["type"]=="bearer"
            assert body["authenticationPlan"]["bearerPrefixEnabled"] is True
            return httpx.Response(201,json={"id":"webhook-credential"})
        if path=="/assistant/relay-assistant":
            if request.method=="PATCH":state["assistant"].update(json.loads(request.content))
            return httpx.Response(200,json=state["assistant"])
        if path=="/phone-number/carrier-number":
            if request.method=="PATCH":numbers[0].update(json.loads(request.content))
            return httpx.Response(200,json=numbers[0])
        pytest.fail(f"Unexpected provider operation: {request.method} {path}")
    return Connection("relay-assistant","private-key",tmp_path,httpx.MockTransport(handler)),state


def test_inventory_and_authenticated_webhook_verified_without_dial(tmp_path):
    connection,state=fixture_client(tmp_path)
    connection.inventory();connection.wire_webhook("https://example-tunnel.trycloudflare.com","webhook-secret-"+"a"*40)
    assert connection.receipt["status"]=="webhook_verified"
    assert connection.receipt["webhook_saved"] and connection.receipt["calls_placed"]==0
    text=" ".join(p.read_text() for p in tmp_path.iterdir())
    assert "private-key" not in text and "webhook-secret-" not in text
    assert ("POST","/call") not in state["requests"]
    assert ("POST","/phone-number") not in state["requests"]


def test_empty_account_never_provisions_or_purchases(tmp_path):
    connection,state=fixture_client(tmp_path,[])
    connection.inventory()
    assert connection.numbers==[] and connection.receipt["numbers"]==[]
    assert all(method=="GET" for method,path in state["requests"])


def test_free_vapi_number_cannot_be_used_for_outgoing(tmp_path):
    connection,state=fixture_client(tmp_path,[{"id":"free-number","provider":"vapi","number":"+14155550123","status":"active"}])
    connection.inventory()
    with pytest.raises(SetupError,match="inbound-only"):
        connection.route_number("free-number")
    assert all(method=="GET" for method,path in state["requests"])


def test_selected_imported_number_route_is_read_back(tmp_path):
    connection,state=fixture_client(tmp_path)
    connection.inventory();number=connection.route_number("carrier-number")
    assert number["provider"]=="twilio"
    assert connection.receipt["status"]=="number_routed"
    assert state["requests"][-2:]==[("PATCH","/phone-number/carrier-number"),("GET","/phone-number/carrier-number")]


def test_unselected_phone_id_is_rejected(tmp_path):
    connection,state=fixture_client(tmp_path);connection.inventory()
    with pytest.raises(SetupError):connection.route_number("unlisted-number")
    assert all(method=="GET" for method,path in state["requests"])


def test_unverified_url_is_never_given_a_credential(tmp_path):
    connection,state=fixture_client(tmp_path)
    with pytest.raises(SetupError):connection.wire_webhook("http://localhost:8000","s"*48)
    assert state["requests"]==[]


def test_credential_creation_timeout_is_not_retried(tmp_path):
    calls=[]
    def handler(request):
        calls.append(request.method);raise httpx.ReadTimeout("sensitive response must not be printed")
    connection=Connection("relay-assistant","private-key",tmp_path,httpx.MockTransport(handler))
    with pytest.raises(SetupError,match="No automatic retry"):
        connection.wire_webhook("https://example-tunnel.trycloudflare.com","s"*48)
    assert calls==["POST"]
    assert connection.receipt["status"]=="needs_provider_check"


def test_twilio_import_preserves_sms_and_does_not_purchase(tmp_path):
    numbers=[];requests=[]
    def handler(request):
        requests.append((request.method,request.url.path))
        if request.url.path=="/assistant/relay-assistant":return httpx.Response(200,json={"id":"relay-assistant"})
        if request.method=="POST":
            body=json.loads(request.content)
            assert body["provider"]=="twilio" and body["smsEnabled"] is False
            assert body["twilioAccountSid"]=="AC"+"a"*32 and body["twilioAuthToken"]=="twilio-secret"
            numbers.append({"id":"twilio-imported","provider":"twilio","number":body["number"],"assistantId":"relay-assistant","status":"active"})
            return httpx.Response(201,json=numbers[0])
        return httpx.Response(200,json=numbers)
    connection=Connection("relay-assistant","private-key",tmp_path,httpx.MockTransport(handler))
    connection.inventory()
    first=connection.import_twilio("+14155550123","AC"+"a"*32,"twilio-secret")
    second=connection.import_twilio("+14155550123","AC"+"a"*32,"twilio-secret")
    assert first["id"]==second["id"] and requests.count(("POST","/phone-number"))==1
    assert "twilio-secret" not in " ".join(p.read_text() for p in tmp_path.iterdir())


def test_incomplete_twilio_credentials_cannot_import(tmp_path):
    connection,state=fixture_client(tmp_path)
    with pytest.raises(SetupError):connection.import_twilio("+14155550123","not-account-sid","")
    assert state["requests"]==[]


def test_public_probe_checks_real_auth_boundary_and_redacts_secret(tmp_path,monkeypatch):
    from scripts.connect_vapi_phone import Runtime
    runtime=Runtime("relay-assistant",tmp_path);runtime.url="https://example-tunnel.trycloudflare.com"
    original=httpx.Client
    def handler(request):
        if request.url.path=="/health":return httpx.Response(200,json={"status":"ok"})
        if request.headers.get("authorization")=="Bearer "+runtime.secret:
            return httpx.Response(200,json={"accepted":True,"ignored":True})
        return httpx.Response(401,json={"detail":"unauthorized"})
    monkeypatch.setattr("scripts.connect_vapi_phone.httpx.Client",lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    assert runtime.verify_public(lambda s:None,attempts=1)==runtime.url
    saved=(tmp_path/"public-probe.json").read_text()
    assert json.loads(saved)["status"]=="verified" and runtime.secret not in saved


def test_public_probe_rejection_is_recorded_without_provider_changes(tmp_path,monkeypatch):
    from scripts.connect_vapi_phone import Runtime
    runtime=Runtime("relay-assistant",tmp_path);runtime.url="https://example-tunnel.trycloudflare.com"
    original=httpx.Client
    monkeypatch.setattr("scripts.connect_vapi_phone.httpx.Client",lambda **kw:original(transport=httpx.MockTransport(lambda r:httpx.Response(403)),**kw))
    monkeypatch.setattr("scripts.connect_vapi_phone.time.sleep",lambda s:None)
    with pytest.raises(SetupError,match="no provider webhook was changed"):
        runtime.verify_public(lambda s:None,attempts=1)
    assert json.loads((tmp_path/"public-probe.json").read_text())["authenticated"]==403


def test_receipt_retries_only_temporary_filesystem_lock(tmp_path,monkeypatch):
    from pathlib import Path
    original=Path.replace;attempts=[]
    def replace(path,target):
        attempts.append(1)
        if len(attempts)<3:raise PermissionError("temporary reader lock")
        return original(path,target)
    monkeypatch.setattr(Path,"replace",replace)
    monkeypatch.setattr("scripts.connect_vapi_phone.time.sleep",lambda _:None)
    connection,_=fixture_client(tmp_path)
    assert len(attempts)==3 and json.loads((tmp_path/'connection.json').read_text())['status']=='starting'
