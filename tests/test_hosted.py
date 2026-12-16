import hashlib
import hmac
import time

import pytest
from fastapi.testclient import TestClient

from relay.hosted import COOKIE, LIFETIME, create_hosted_app

ORIGIN = 'https://relay.example.com'
PASSWORD = 'hosted-test-password-with-32-characters'
SECRET = 'hosted-test-signing-secret-with-40-characters'
ASSISTANT = '11111111-1111-4111-8111-111111111111'


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv('VAPI_ASSISTANT_ID', ASSISTANT)
    monkeypatch.setenv('VAPI_WEBHOOK_SECRET', 'w' * 40)
    app = create_hosted_app(tmp_path/'hosted.db', ORIGIN, PASSWORD, SECRET)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        yield client


def signin(client, password=PASSWORD, origin=ORIGIN):
    return client.post('/login', data={'password':password}, headers={} if origin is None else {'Origin':origin})


def test_hosted_fails_closed_without_required_settings(tmp_path, monkeypatch):
    for key in ('RELAY_PUBLIC_URL','RENDER_EXTERNAL_URL','RELAY_DB','RELAY_OPERATOR_PASSWORD','RELAY_SESSION_SECRET'):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(RuntimeError):
        create_hosted_app()
    with pytest.raises(RuntimeError):
        create_hosted_app(tmp_path/'db', 'http://relay.example.com', PASSWORD, SECRET)
    with pytest.raises(RuntimeError):
        create_hosted_app(tmp_path/'db', ORIGIN, 'short', SECRET)


def test_anonymous_workspace_and_sensitive_assets_are_private(hosted):
    assert hosted.get('/').headers['location'] == '/login'
    assert hosted.get('/voice-test').status_code == 303
    assert hosted.get('/api/leads').status_code == 401
    assert hosted.get('/api/voice').status_code == 401
    assert hosted.get('/static/browser-voice.js').status_code == 303
    assert hosted.get('/login').status_code == 200
    assert hosted.get('/static/login.css').status_code == 200
    assert hosted.get('/health').json() == {'status':'ok'}


def test_login_cookie_and_workspace_security(hosted):
    response = signin(hosted)
    assert response.status_code == 303 and response.headers['location'] == '/'
    cookie = response.headers['set-cookie']
    assert all(item in cookie for item in ('HttpOnly','Secure','SameSite=strict','Path=/','Max-Age=43200'))
    assert PASSWORD not in cookie
    assert hosted.get('/').status_code == 200
    assert hosted.get('/api/voice').status_code == 200
    response = hosted.get('/voice-test')
    assert response.status_code == 200 and 'https://api.vapi.ai' in response.headers['content-security-policy']
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['referrer-policy'] == 'same-origin'
    assert response.headers['strict-transport-security'] == 'max-age=31536000'
    assert PASSWORD not in response.text and SECRET not in response.text


@pytest.mark.parametrize('origin', [None, 'https://evil.example', 'http://relay.example.com'])
def test_login_and_mutations_require_exact_https_origin(hosted, origin):
    assert signin(hosted, origin=origin).status_code == 403
    signin(hosted)
    assert hosted.post('/api/demo', headers={} if origin is None else {'Origin':origin}).status_code == 403


def test_wrong_password_is_not_reflected_and_login_is_rate_limited(hosted):
    for _ in range(10):
        response = signin(hosted, '<script>secret</script>')
        assert response.status_code == 401 and '<script>secret</script>' not in response.text
    assert signin(hosted).status_code == 429


def test_logout_revokes_browser_cookie(hosted):
    signin(hosted)
    assert hosted.post('/logout', headers={'Origin':ORIGIN}).status_code == 303
    assert hosted.get('/api/voice').status_code == 401


@pytest.mark.parametrize('kind', ['tampered','expired','future'])
def test_invalid_session_does_not_authenticate(hosted, kind):
    expiry = int(time.time()) + (-1 if kind=='expired' else LIFETIME+500 if kind=='future' else 1000)
    value = str(expiry)+'.'+'a'*32
    key = hmac.digest(SECRET.encode(), PASSWORD.encode(), 'sha256')
    mac = hmac.new(key, value.encode(), hashlib.sha256).hexdigest()
    if kind=='tampered':mac='0'*64
    hosted.cookies.set(COOKIE, value+'.'+mac, domain='relay.example.com',path='/')
    assert hosted.get('/api/voice').status_code == 401


def test_webhook_has_separate_auth_and_shares_the_operator_database(hosted):
    payload = {'message':{'type':'status-update','status':'in-progress',
               'call':{'id':'11111111-2222-4333-8444-555555555555','assistantId':ASSISTANT,'type':'webCall'}}}
    assert hosted.post('/vapi/webhook', json=payload).status_code == 401
    response = hosted.post('/vapi/webhook', json=payload, headers={'Authorization':'Bearer '+'w'*40})
    assert response.status_code == 200
    signin(hosted)
    calls = hosted.get('/api/voice').json()['calls']
    assert len(calls)==1 and calls[0]['provider_id']==payload['message']['call']['id']


def test_host_header_is_not_trusted(hosted):
    assert hosted.get('/login',headers={'Host':'evil.example'}).status_code == 400


def test_login_size_and_content_type_limits(hosted):
    assert hosted.post('/login',json={'password':PASSWORD},headers={'Origin':ORIGIN}).status_code == 415
    assert hosted.post('/login',data={'password':'a'*3000},headers={'Origin':ORIGIN}).status_code == 413
