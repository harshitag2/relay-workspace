import copy
import json

import httpx
import pytest

from scripts.configure_vapi import SetupError, configure, template


def initial():
    return {"id":"selected-assistant", "name":"New Assistant", "updatedAt":"v1",
            "voice":{"provider":"vapi","voiceId":"existing"}, "transcriber":{"provider":"soniox"},
            "artifactPlan":{"transcriptPlan":{"enabled":False,"assistantName":"Relay"}},
            "model":{"provider":"openai","apiKey":"private-old-model-key"}}


def test_setup_targets_only_selected_assistant_and_verifies(tmp_path):
    state=initial();requests=[]
    def handler(request):
        nonlocal state
        requests.append(request)
        assert str(request.url)=="https://api.vapi.ai/assistant/selected-assistant"
        assert request.headers["authorization"]=="Bearer local-private-key"
        if request.method=="PATCH":
            patch=json.loads(request.content)
            assert "voice" not in patch and "transcriber" not in patch and "server" not in patch
            state={**state,**patch,"updatedAt":"v2"}
        return httpx.Response(200,json=state)
    result=configure("selected-assistant","local-private-key",tmp_path,httpx.MockTransport(handler))
    assert result["status"]=="verified" and result["calls_placed"]==0
    assert [r.method for r in requests]==["GET","GET","PATCH","GET"]
    assert state["artifactPlan"]["transcriptPlan"]["assistantName"]=="Relay"
    contents=" ".join(p.read_text() for p in tmp_path.iterdir())
    assert "local-private-key" not in contents and "private-old-model-key" not in contents
    assert "[redacted]" in contents


def test_invalid_or_empty_key_never_contacts_provider(tmp_path):
    transport=httpx.MockTransport(lambda r:pytest.fail("Must not contact provider"))
    for assistant,key in (("../other","key"),("selected-assistant","")):
        with pytest.raises(SetupError):
            configure(assistant,key,tmp_path,transport)


def test_access_error_redacts_provider_response(tmp_path):
    with pytest.raises(SetupError,match="rejected access"):
        configure("selected-assistant","local-private-key",tmp_path,httpx.MockTransport(lambda r:httpx.Response(401,text="local-private-key")))
    assert "local-private-key" not in " ".join(p.read_text() for p in tmp_path.iterdir())


def test_concurrent_edit_blocks_patch(tmp_path):
    count=0
    def handler(request):
        nonlocal count
        count+=1
        assert request.method=="GET"
        return httpx.Response(200,json={**initial(),"updatedAt":str(count)})
    with pytest.raises(SetupError,match="changed while loading"):
        configure("selected-assistant","key",tmp_path,httpx.MockTransport(handler))


def test_ambiguous_patch_not_retried(tmp_path):
    patches=0
    def handler(request):
        nonlocal patches
        if request.method=="PATCH":
            patches+=1
            raise httpx.ReadTimeout("raw details never logged")
        return httpx.Response(200,json=initial())
    with pytest.raises(SetupError,match="may have succeeded"):
        configure("selected-assistant","key",tmp_path,httpx.MockTransport(handler))
    assert patches==1
    receipt=json.loads(next(tmp_path.glob('*receipt.json')).read_text())
    assert receipt["status"]=="needs_dashboard_check"


def test_missing_saved_fields_cannot_claim_success(tmp_path):
    def handler(request):
        return httpx.Response(200,json=initial())
    with pytest.raises(SetupError,match="could not be verified"):
        configure("selected-assistant","key",tmp_path,httpx.MockTransport(handler))
