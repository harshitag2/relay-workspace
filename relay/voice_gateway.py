"""Expose this narrow app, never the unauthenticated local operator workspace."""
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .store import Store
from .voice_store import PROVIDER_ID, VoiceStore
from .enterprise_store import EnterpriseStore
from .voice_intake import auto_capture_complete


def create_gateway(db_path=None):
    @asynccontextmanager
    async def lifespan(app):
        path = db_path or os.getenv("DATABASE_URL") or os.getenv("RELAY_DB", str(Path(__file__).resolve().parent.parent / "data" / "relay.db"))
        store = Store(path)
        app.state.ledger = VoiceStore(store)
        app.state.enterprise = EnterpriseStore(store)
        yield

    app = FastAPI(title="Relay voice receiver", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/vapi/webhook")
    async def webhook(request: Request):
        secret = os.getenv("VAPI_WEBHOOK_SECRET", "").strip()
        assistant = os.getenv("VAPI_ASSISTANT_ID", "").strip()
        if len(secret) < 32 or not assistant:
            raise HTTPException(503, "Voice receiver is not configured")
        auth = request.headers.get("authorization", "")
        if not hmac.compare_digest(auth.encode(), f"Bearer {secret}".encode()):
            raise HTTPException(401, "Invalid webhook credentials")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 262144:
                raise HTTPException(413, "Call event exceeds 256 KB")
        try:
            payload = json.loads(raw)
            message = payload["message"]
            if not isinstance(message, dict):
                raise ValueError()
            if message.get("type") not in {"status-update", "end-of-call-report"}:
                return {"accepted": True, "ignored": True}
            call = message["call"]
            if not isinstance(call, dict) or not isinstance(call.get("id"), str) or not PROVIDER_ID.fullmatch(call["id"]):
                raise ValueError()
            assistant_id = call.get("assistantId") or (message.get("assistant") or {}).get("id")
            if assistant_id != assistant:
                raise HTTPException(403, "Assistant not authorized")
            if call.get("type") not in {"inboundPhoneCall", "outboundPhoneCall", "webCall"}:
                raise ValueError()
            if call.get("customer") is None:
                call["customer"] = {}
            if call.get("metadata") is None:
                call["metadata"] = {}
            if not isinstance(call.get("customer", {}), dict) or not isinstance(call.get("metadata", {}), dict):
                raise ValueError()
            if not call.get("customer") and isinstance(message.get("customer"), dict):
                call["customer"] = message["customer"]
            artifact = message.get("artifact") or call.get("artifact") or {}
            if not isinstance(artifact, dict):
                raise ValueError()
            for key in ("messages", "messagesOpenAIFormatted"):
                if key in artifact and not isinstance(artifact[key], list):
                    raise ValueError()
            if message.get("type") == "status-update" and message.get("status") not in {"queued", "ringing", "in-progress", "forwarding", "ended"}:
                raise ValueError()
        except (ValueError, KeyError, TypeError, UnicodeDecodeError, AttributeError):
            raise HTTPException(422, "Malformed phone event")
        # Local SQLite persistence happens before ACK. No model or network work on delivery.
        call_id, duplicate = app.state.ledger.ingest(message)
        if message["type"] == "end-of-call-report":
            auto_capture_complete(app.state.ledger,app.state.enterprise.policy(),call_id)
        return JSONResponse({"accepted": True, "duplicate": duplicate})

    return app


app = create_gateway()
