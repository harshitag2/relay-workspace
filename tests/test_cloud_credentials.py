import json
import os

import pytest
from fastapi.testclient import TestClient

from relay.cloud_credentials import CloudVoiceTransport, ENVELOPE_ENV, pack_voice_credentials
from relay.hosted import create_hosted_app
from relay.store import Store

ORIGIN='https://relay.example.com'
SECRET='fixture-session-secret-of-at-least-32-characters'
PAYLOAD={'vapi_api_key':'fixture-private-api-key-with-enough-characters',
         'assistant_id':'11111111-1111-4111-8111-111111111111','webhook_secret':'fixture_webhook_secret_with_at_least_32_characters'}


@pytest.fixture
def transport(tmp_path,monkeypatch):
    for key in ('VAPI_API_KEY','VAPI_ASSISTANT_ID','VAPI_WEBHOOK_SECRET'):
        monkeypatch.setenv(key,'')
    monkeypatch.delenv(ENVELOPE_ENV,raising=False)
    store=Store(tmp_path/'keys.db')
    return CloudVoiceTransport(store,SECRET,ORIGIN),store


def test_ciphertext_handoff_unlocks_only_in_the_hosted_runtime(transport):
    target,store=transport
    envelope=pack_voice_credentials(target.public_document(),PAYLOAD,ORIGIN)
    assert all(value not in envelope for value in PAYLOAD.values())
    assert target.apply(envelope)
    assert os.environ['VAPI_API_KEY']==PAYLOAD['vapi_api_key']
    assert os.environ['VAPI_ASSISTANT_ID']==PAYLOAD['assistant_id']
    with store.connection() as db:
        sealed=db.execute('SELECT sealed FROM hosted_keys').fetchone()['sealed']
    assert 'PRIVATE KEY' not in sealed and all(value not in sealed for value in PAYLOAD.values())


def test_key_survives_restart_without_storing_plaintext(transport):
    target,store=transport
    restarted=CloudVoiceTransport(store,SECRET,ORIGIN)
    assert restarted.public_document()==target.public_document()
    assert restarted.apply(pack_voice_credentials(target.public_document(),PAYLOAD,ORIGIN))


@pytest.mark.parametrize('field',['ciphertext','wrapped_key','key_id','nonce'])
def test_tampering_is_rejected_without_partial_configuration(transport,field):
    target,_=transport
    item=json.loads(pack_voice_credentials(target.public_document(),PAYLOAD,ORIGIN));item[field]='invalid'
    with pytest.raises(RuntimeError) as error:target.apply(json.dumps(item))
    assert not os.environ['VAPI_API_KEY'] and all(value not in str(error.value) for value in PAYLOAD.values())


def test_transport_is_bound_to_recipient_and_origin(transport):
    target,_=transport
    with pytest.raises(ValueError):pack_voice_credentials(target.public_document(),PAYLOAD,'https://elsewhere.example')
    public=target.public_document();public['key_id']='incorrect'
    with pytest.raises(ValueError):pack_voice_credentials(public,PAYLOAD,ORIGIN)


def test_invalid_credentials_and_secret_rotation_fail_closed(transport):
    target,store=transport
    payload={**PAYLOAD,'assistant_id':'incorrect'}
    with pytest.raises(RuntimeError):target.apply(pack_voice_credentials(target.public_document(),payload,ORIGIN))
    assert not os.environ['VAPI_API_KEY']
    with pytest.raises(RuntimeError):CloudVoiceTransport(store,'rotated-session-secret-not-the-same',ORIGIN)


def test_public_key_endpoint_is_read_only_and_never_returns_credentials(tmp_path,monkeypatch):
    monkeypatch.delenv(ENVELOPE_ENV,raising=False)
    app=create_hosted_app(tmp_path/'host.db',ORIGIN,'fixture-password-that-is-at-least-24-characters',SECRET)
    with TestClient(app,base_url=ORIGIN,follow_redirects=False) as client:
        response=client.get('/api/voice/connection-key')
        assert response.status_code==200 and response.json()['origin']==ORIGIN
        assert 'PUBLIC KEY' in response.text and 'PRIVATE KEY' not in response.text
        assert set(response.json())=={'version','origin','key_id','public_key'}
        assert response.headers['cache-control']=='no-store'
        assert client.post('/api/voice/connection-key',json={},headers={'Origin':ORIGIN}).status_code==401
        assert client.get('/api/voice').status_code==401
