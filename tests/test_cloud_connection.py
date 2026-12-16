import copy
import json
from pathlib import Path

import httpx
import pytest

import scripts.cloud_voice_connection as connection


@pytest.fixture
def setup(tmp_path,monkeypatch):
    template=json.loads((Path(__file__).resolve().parents[1]/'docs/voice-assistant.json').read_text(encoding='utf-8'))
    (tmp_path/'docs').mkdir();(tmp_path/'data/hosting').mkdir(parents=True)
    (tmp_path/'docs/voice-assistant.json').write_text(json.dumps(template),encoding='utf-8')
    local={'assistant_id':'11111111-1111-4111-8111-111111111111','credential_id':'existing-bearer-credential',
           'webhook_url':'https://previous.example/vapi/webhook'}
    state={'assistant':{**template,'id':local['assistant_id'],'updatedAt':'unchanged',
                       'server':{'url':local['webhook_url'],'credentialId':local['credential_id'],'timeoutSeconds':20},
                       'voice':{'provider':'fixture'},'transcriber':{'provider':'fixture'}},
           'requests':[],'active':False,'cloud_status':200}
    monkeypatch.setattr(connection,'ROOT',tmp_path)
    monkeypatch.setattr(connection,'runtime',lambda:(local,'https://host.example','fixture-api-key-never-written','fixture_webhook_secret_never_written_32chars'))
    original=httpx.Client
    def handle(request):
        state['requests'].append(request)
        if request.url.host=='host.example':
            if request.method=='GET':return httpx.Response(200,json={'status':'ok'})
            if not request.headers.get('authorization'):return httpx.Response(401,json={})
            return httpx.Response(state['cloud_status'],json={'accepted':True,'ignored':True})
        assert request.url.host=='api.vapi.ai'
        if request.url.path=='/call':return httpx.Response(200,json=[{'assistantId':local['assistant_id'],'status':'in-progress'}] if state['active'] else [])
        if request.method=='PATCH':state['assistant'].update(json.loads(request.content))
        return httpx.Response(200,json=copy.deepcopy(state['assistant']))
    monkeypatch.setattr(connection.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    return state,tmp_path


def test_cutover_reuses_credential_preserves_agent_and_verifies_cloud(setup,capsys):
    state,root=setup;prior=copy.deepcopy(state['assistant']);connection.cutover()
    patches=[r for r in state['requests'] if r.method=='PATCH']
    assert len(patches)==1 and json.loads(patches[0].content)['server']['credentialId']=='existing-bearer-credential'
    assert state['assistant']['server']['url']=='https://host.example/vapi/webhook'
    assert all(state['assistant'].get(k)==prior.get(k) for k in ('model','voice','transcriber','firstMessage','artifactPlan'))
    saved=(root/'data/hosting/cloud-voice-connection.json').read_text()
    output=capsys.readouterr().out
    assert 'fixture-api-key-never-written' not in saved+output
    assert 'fixture_webhook_secret_never_written_32chars' not in saved+output
    assert json.loads(saved)['real_calls_placed']==0
    connection.cutover()
    assert sum(r.method=='PATCH' for r in state['requests'])==1


@pytest.mark.parametrize('failure',['active','prompt','cloud','changed_receiver'])
def test_incomplete_readiness_stops_before_provider_mutation(setup,failure):
    state,_=setup
    if failure=='active':state['active']=True
    if failure=='prompt':state['assistant']['firstMessage']='Hello.'
    if failure=='cloud':state['cloud_status']=401
    if failure=='changed_receiver':state['assistant']['server']['url']='https://another.example/vapi/webhook'
    with pytest.raises(RuntimeError):connection.cutover()
    assert not any(r.method=='PATCH' for r in state['requests'])
