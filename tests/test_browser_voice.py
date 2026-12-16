import base64
import copy
import hashlib
import hmac
import json
from pathlib import Path
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from relay.app import create_app

ASSISTANT="11111111-1111-4111-8111-111111111111"
ORG="22222222-2222-4222-8222-222222222222"
KEY="private-session-test-key"


@pytest.fixture
def browser_setup(tmp_path,monkeypatch):
    monkeypatch.setenv("VAPI_API_KEY",KEY);monkeypatch.setenv("VAPI_ASSISTANT_ID",ASSISTANT)
    template=json.loads((Path(__file__).resolve().parent.parent/'docs/voice-assistant.json').read_text(encoding='utf-8'))
    state={"requests":[],"assistant":{**template,"id":ASSISTANT,"orgId":ORG,"latestVersion":"v5"},"status":200}
    original=httpx.AsyncClient
    def handler(request):
        state['requests'].append(request)
        assert request.method=='GET' and str(request.url)=='https://api.vapi.ai/assistant/'+ASSISTANT
        assert request.headers['authorization']=='Bearer '+KEY
        return httpx.Response(state['status'],json=state['assistant'])
    monkeypatch.setattr('relay.browser_voice.httpx.AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with TestClient(create_app(tmp_path/'browser.db')) as client:yield client,state


def start(client,body=None,origin='http://testserver'):
    return client.post('/api/voice/browser-session',json={} if body is None else body,headers={} if origin is None else {'Origin':origin})


def decode(part):
    return json.loads(base64.urlsafe_b64decode(part+'='*((-len(part))%4)))


def test_public_token_expires_and_cannot_override_the_saved_assistant(browser_setup):
    client,state=browser_setup
    response=start(client);assert response.status_code==200
    data=response.json();head,payload,signature=data['token'].split('.')
    claims=decode(payload)
    assert decode(head)=={'alg':'HS256','typ':'JWT'}
    assert claims['token']['tag']=='public' and claims['orgId']==ORG
    assert claims['token']['restrictions']=={'allowedOrigins':['http://testserver'],'allowedAssistantIds':[ASSISTANT]}
    assert claims['exp']-claims['iat']==120 and abs(claims['iat']-time.time())<5
    expected=base64.urlsafe_b64encode(hmac.new(KEY.encode(),(head+'.'+payload).encode(),hashlib.sha256).digest()).rstrip(b'=').decode()
    assert hmac.compare_digest(signature,expected)
    assert KEY not in response.text and data['assistant_id']==ASSISTANT and data['assistant_version']=='v5'
    assert len(state['requests'])==1
    assert response.headers['cache-control']=='no-store'


@pytest.mark.parametrize('origin',[None,'https://testserver','https://unrelated.example'])
def test_session_requires_the_actual_relay_origin(browser_setup,origin):
    client,state=browser_setup
    assert start(client,origin=origin).status_code==403
    assert not state['requests']


def test_client_cannot_supply_a_draft_or_transient_assistant(browser_setup):
    client,state=browser_setup
    assert start(client,{'assistant':{'model':{'messages':[]}},'assistantId':'other'}).status_code==422
    assert not state['requests']


def test_mismatched_saved_prompt_prevents_test_session(browser_setup):
    client,state=browser_setup
    state['assistant']['model']=copy.deepcopy(state['assistant']['model'])
    state['assistant']['model']['messages']=[{'role':'system','content':'blank template'}]
    response=start(client);assert response.status_code==409 and 'token' not in response.json()


@pytest.mark.parametrize('field,value',[('id','wrong-assistant'),('orgId','not-a-uuid')])
def test_invalid_provider_identity_does_not_mint_a_token(browser_setup,field,value):
    client,state=browser_setup;state['assistant'][field]=value
    assert start(client).status_code==502


def test_provider_failure_does_not_expose_key_or_retry(browser_setup):
    client,state=browser_setup;state['status']=401;state['assistant']={'message':KEY}
    response=start(client);assert response.status_code==502 and KEY not in response.text
    assert len(state['requests'])==1


def test_unconfigured_runtime_does_not_contact_provider(browser_setup,monkeypatch):
    client,state=browser_setup;monkeypatch.delenv('VAPI_API_KEY')
    assert start(client).status_code==503 and not state['requests']


def test_page_configuration_does_not_start_or_authenticate_a_call(browser_setup):
    client,state=browser_setup
    response=client.get('/api/voice/browser-config');assert response.status_code==200
    assert response.json()['configured'] and 'token' not in response.json() and KEY not in response.text
    assert not state['requests']
    page=client.get('/voice-test');assert page.status_code==200
    assert 'https://api.vapi.ai' in page.headers['content-security-policy']
    assert 'https://api.vapi.ai' not in client.get('/').headers['content-security-policy']
    assert client.get('/api/voice/browser-session').status_code==405
