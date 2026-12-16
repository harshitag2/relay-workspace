"""HTTPS deployment with a private operator workspace and shared database."""
from collections import deque
from contextlib import asynccontextmanager
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import time
from urllib.parse import parse_qs, urlsplit

from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Mount, Route

from .app import create_app
from .voice_gateway import create_gateway
from .cloud_credentials import CloudVoiceTransport, ENVELOPE_ENV

ROOT = Path(__file__).resolve().parent.parent
COOKIE = '__Host-relay_session'
LIFETIME = 12 * 60 * 60


def create_hosted_app(db_path=None, public_url=None, password=None, session_secret=None):
    origin = (public_url or os.getenv('RELAY_PUBLIC_URL') or os.getenv('RENDER_EXTERNAL_URL', '')).rstrip('/')
    parsed = urlsplit(origin)
    password = password or os.getenv('RELAY_OPERATOR_PASSWORD', '')
    secret = session_secret or os.getenv('RELAY_SESSION_SECRET', '')
    db_path = db_path or os.getenv('DATABASE_URL') or os.getenv('RELAY_DB')
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
        raise RuntimeError('Set a canonical HTTPS RELAY_PUBLIC_URL (or RENDER_EXTERNAL_URL).')
    if len(password) < 24 or len(secret) < 32 or not db_path:
        raise RuntimeError('Hosted Relay requires DATABASE_URL or persistent RELAY_DB and strong operator/session secrets.')
    # Changing either secret also revokes previously issued sessions.
    signing_key = hmac.digest(secret.encode(), password.encode(), 'sha256')
    password_digest = hashlib.sha256(password.encode()).digest()
    operator = create_app(db_path, allowed_hosts=[parsed.hostname])
    gateway = create_gateway(db_path)
    attempts = deque(maxlen=20)

    def signature(value):
        return hmac.new(signing_key, value.encode(), hashlib.sha256).hexdigest()

    def authenticated(request):
        token = request.cookies.get(COOKIE, '')
        if len(token) > 250:
            return False
        try:
            expiry, nonce, mac = token.split('.')
            seconds_left = int(expiry) - int(time.time())
            return 0 < seconds_left <= LIFETIME and len(nonce) == 32 and hmac.compare_digest(mac, signature(expiry + '.' + nonce))
        except (ValueError, TypeError):
            return False

    def login_page(error='', status=200):
        # Error strings are fixed server messages, never reflected input.
        html = (ROOT / 'static/login.html').read_text(encoding='utf-8').replace('<!--ERROR-->', '<p role="alert" class="login-error">' + error + '</p>' if error else '')
        return HTMLResponse(html, status_code=status)

    async def login(request):
        if request.method == 'GET':
            return login_page()
        now = time.monotonic()
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 10:
            response = login_page('Too many attempts. Please wait one minute.', 429)
            response.headers['Retry-After'] = '60'
            return response
        attempts.append(now)
        if request.headers.get('content-type', '').split(';')[0] != 'application/x-www-form-urlencoded':
            return login_page('Please use the sign-in form.', 415)
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 2048:
                return login_page('The sign-in request is too large.', 413)
        try:
            fields = parse_qs(raw.decode('utf-8'), max_num_fields=4)
            supplied = fields.get('password', [''])[0]
        except (ValueError, UnicodeDecodeError):
            return login_page('Please use the sign-in form.', 400)
        if not hmac.compare_digest(hashlib.sha256(supplied.encode()).digest(), password_digest):
            return login_page('That password did not match. Please try again.', 401)
        value = str(int(time.time()) + LIFETIME) + '.' + secrets.token_hex(16)
        response = RedirectResponse('/', status_code=303)
        response.set_cookie(COOKIE, value + '.' + signature(value), max_age=LIFETIME, secure=True, httponly=True, samesite='strict', path='/')
        return response

    async def logout(request):
        response = RedirectResponse('/login', status_code=303)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite='strict', path='/')
        return response

    async def health(request):
        with operator.state.store.connection() as db:
            db.execute('SELECT 1 FROM leads LIMIT 1').fetchone()
        return JSONResponse({'status': 'ok'})

    async def login_css(request):
        return FileResponse(ROOT / 'static/login.css', media_type='text/css')

    async def logo(request):
        return FileResponse(ROOT / 'static/relay-mark.svg', media_type='image/svg+xml')

    async def connection_key(request):
        return JSONResponse(hosted.state.voice_transport.public_document())

    @asynccontextmanager
    async def lifespan(app):
        async with operator.router.lifespan_context(operator):
            hosted.state.voice_transport = CloudVoiceTransport(operator.state.store,secret,origin)
            hosted.state.voice_transport.apply(os.getenv(ENVELOPE_ENV,''))
            async with gateway.router.lifespan_context(gateway):
                yield

    hosted = Starlette(lifespan=lifespan, routes=[
        Route('/health', health), Route('/login', login, methods=['GET', 'POST']),
        Route('/logout', logout, methods=['POST']),
        Route('/static/login.css', login_css), Route('/static/relay-mark.svg', logo),
        Route('/api/voice/connection-key', connection_key, methods=['GET']),
        Route('/vapi/webhook', gateway, methods=['POST']), Mount('/', operator),
    ])

    async def protect(request, call_next):
        path = request.url.path
        webhook = path == '/vapi/webhook' and request.method == 'POST'
        if request.url.scheme != 'https':
            return RedirectResponse(origin + path, status_code=307)
        if request.method not in {'GET', 'HEAD', 'OPTIONS'} and not webhook and request.headers.get('origin') != origin:
            return JSONResponse({'detail': 'Use this Relay site to make changes.'}, status_code=403)
        public = path in {'/login', '/health', '/static/login.css', '/static/relay-mark.svg'} or (path=='/api/voice/connection-key' and request.method=='GET') or webhook
        if not public and not authenticated(request):
            response = JSONResponse({'detail': 'Sign in to Relay.'}, status_code=401) if path.startswith('/api') else RedirectResponse('/login', status_code=303)
        else:
            response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        # Chrome serializes form POST Origin as null under no-referrer.
        # same-origin preserves our CSRF check without leaking URLs off-site.
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        response.headers.setdefault('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        return response

    hosted.add_middleware(BaseHTTPMiddleware, dispatch=protect)
    hosted.add_middleware(TrustedHostMiddleware, allowed_hosts=[parsed.hostname])
    return hosted
