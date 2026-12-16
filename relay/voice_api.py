"""Local operator endpoints. Only explicit confirm can invoke the paid calling API."""
import os
from pathlib import Path

import httpx
from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .voice_intake import process_conversation
from .store import Conflict
from .voice_store import PHONE, PROVIDER_ID, VoiceStore


def settings():
    return {key: os.getenv(key, "").strip() for key in (
        "VAPI_API_KEY", "VAPI_ASSISTANT_ID", "VAPI_PHONE_NUMBER_ID", "VAPI_WEBHOOK_SECRET",
        "RELAY_VOICE_OUTBOUND_ENABLED", "RELAY_VOICE_ALLOWED_NUMBERS")}


def readiness():
    cfg = settings()
    return {"provider": "Vapi", "api_key": bool(cfg["VAPI_API_KEY"]),
            "assistant": bool(cfg["VAPI_ASSISTANT_ID"]), "phone_number": bool(cfg["VAPI_PHONE_NUMBER_ID"]),
            "webhook_secret": len(cfg["VAPI_WEBHOOK_SECRET"]) >= 32,
            "outbound_enabled": cfg["RELAY_VOICE_OUTBOUND_ENABLED"] == "true",
            "allowed_numbers": len([n for n in cfg["RELAY_VOICE_ALLOWED_NUMBERS"].split(",") if PHONE.fullmatch(n.strip())]),
            "daily_limit": 10, "live_tested": False}


def can_dial(number):
    status, cfg = readiness(), settings()
    if not all(status[k] for k in ("api_key", "assistant", "phone_number", "webhook_secret", "outbound_enabled")):
        raise HTTPException(503, "Phone provider is not connected or outbound calling is disabled. See setup instructions.")
    allowed = {n.strip() for n in cfg["RELAY_VOICE_ALLOWED_NUMBERS"].split(",") if PHONE.fullmatch(n.strip())}
    if number not in allowed:
        raise HTTPException(403, "Add this authorized test number to RELAY_VOICE_ALLOWED_NUMBERS before calling.")
    return cfg


class PrepareCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: str = Field(min_length=9, max_length=16)
    consent_note: str = Field(min_length=10, max_length=500)

    @field_validator("number")
    @classmethod
    def phone(cls, number):
        if not PHONE.fullmatch(number):
            raise ValueError("Use a full E.164 phone number, e.g. +919876543210.")
        return number

    @field_validator("consent_note")
    @classmethod
    def note(cls, note):
        if len(note.strip()) < 10:
            raise ValueError("Record how the recipient authorized this call.")
        return note.strip()


class ConfirmCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: str
    approved: bool


DEMO_MESSAGES = [
    {"role":"assistant","message":"Hi, I'm Relay's AI enquiry assistant. Is it okay to discuss your project and save a text summary for our team?"},
    {"role":"user","message":"Yes, that's fine. My name is Ananya Rao. Company: Cedar Studio."},
    {"role":"assistant","message":"What are you planning to build?"},
    {"role":"user","message":"We need an ecommerce website for our handmade furniture."},
    {"role":"assistant","message":"What budget and timeframe do you have in mind?"},
    {"role":"user","message":"Our budget is INR 80,000 and we want to launch in 6 weeks."},
    {"role":"assistant","message":"Where should our team follow up?"},
    {"role":"user","message":"Email ananya@example.com. Please have a human review the scope with me."},
    {"role":"assistant","message":"Thank you. I'll pass the request to the team for review. They will confirm the scope and availability."},
]


def customer_text(call):
    # Agent questions often mention services, budgets or suggested answers. Never extract those.
    return "\n".join(item["text"] for item in call["messages"] if item["role"] == "user")


def register_voice(app):
    def ledger():
        return VoiceStore(app.state.store)

    def get(call_id):
        call = ledger().get(call_id)
        if not call:
            raise HTTPException(404, "Call not found")
        return call

    @app.get("/api/voice/assistant-template")
    def assistant_template():
        return FileResponse(Path(__file__).resolve().parent.parent / "docs" / "voice-assistant.json", filename="relay-voice-assistant.json")

    @app.get("/api/voice/setup-guide")
    def setup_guide():
        return FileResponse(Path(__file__).resolve().parent.parent / "docs" / "VOICE_SETUP.md", media_type="text/plain; charset=utf-8")

    @app.get("/api/voice")
    def overview():
        return {"setup": readiness(), "calls": ledger().list()}

    @app.post("/api/voice/demo")
    def demo():
        call_id, _ = ledger().ingest({"type":"end-of-call-report", "call":{"id":"relay-demo-enquiry-v1", "type":"inboundPhoneCall", "customer":{"number":""}},
                                    "artifact":{"messages":DEMO_MESSAGES}, "endedReason":"customer-ended-call", "durationSeconds":142}, demo=True)
        return get(call_id)

    @app.get("/api/voice/calls/{call_id}")
    def detail(call_id: str):
        call = get(call_id)
        text = customer_text(call)
        incomplete = call["transcript_truncated"] or len(text) > 12000
        result = process_conversation(call["messages"], policy=app.state.enterprise.policy()) if 10 <= len(text) <= 12000 and not incomplete else None
        return {**call, "customer_text": text, "extraction": result,
                "extraction_note": "Transcript exceeds review limits. Create a manual enquiry from a reviewed excerpt; automatic intake is disabled." if incomplete else ""}

    @app.post("/api/voice/calls/{call_id}/intake")
    def intake(call_id: str):
        call = get(call_id)
        if call["lead_id"]:
            return {"lead_id": call["lead_id"], "duplicate": True}
        text = customer_text(call)
        if not call["report_received"] or not 10 <= len(text) <= 12000 or call["transcript_truncated"]:
            raise HTTPException(409, "A completed report with customer speech is required. Unattributed transcripts cannot become enquiries.")
        result = process_conversation(call["messages"], policy=app.state.enterprise.policy())
        source = "Phone demo" if call["is_demo"] else "Browser voice" if call["direction"] == "browser" else "Phone"
        lead, duplicate = app.state.store.create(text, source, result)
        linked = ledger().link(call_id, lead["id"])
        return {"lead_id": linked["lead_id"], "duplicate": duplicate}

    @app.post("/api/voice/prepare")
    def prepare(body: PrepareCall):
        can_dial(body.number)
        return ledger().prepare(body.number, body.consent_note)

    @app.post("/api/voice/calls/{call_id}/confirm")
    async def confirm(call_id: str, body: ConfirmCall):
        call = get(call_id)
        if body.approved is not True or body.number != call["number"]:
            raise HTTPException(422, "Explicit approval for this exact number is required.")
        cfg = can_dial(call["number"])
        try:
            call = ledger().claim(call_id, 10)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        payload = {"assistantId": cfg["VAPI_ASSISTANT_ID"], "phoneNumberId": cfg["VAPI_PHONE_NUMBER_ID"],
                   "customer": {"number": call["number"]}, "metadata": {"relayCallId": call_id}}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post("https://api.vapi.ai/call", headers={"Authorization": f"Bearer {cfg['VAPI_API_KEY']}"}, json=payload)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid call response")
            provider_id = data.get("id")
            if not isinstance(provider_id, str) or not PROVIDER_ID.fullmatch(provider_id):
                raise ValueError("Missing provider call ID")
            return ledger().finish_attempt(call_id, provider_id)
        except (httpx.HTTPError, ValueError, TypeError):
            # Even an HTTP error can be ambiguous at an upstream proxy. Do not retry POST.
            return ledger().finish_attempt(call_id, error="Provider outcome unknown. Check Vapi's call log before preparing another call. Relay will not retry this request.")

    @app.post("/api/voice/calls/{call_id}/sync")
    async def sync(call_id: str):
        call = get(call_id)
        cfg = settings()
        if call["is_demo"] or not call["provider_id"] or not PROVIDER_ID.fullmatch(call["provider_id"]) or not cfg["VAPI_API_KEY"]:
            raise HTTPException(409, "A real provider call ID and API key are required to reconcile.")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(f"https://api.vapi.ai/call/{call['provider_id']}", headers={"Authorization": f"Bearer {cfg['VAPI_API_KEY']}"})
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or data.get("status") not in {"queued", "ringing", "in-progress", "forwarding", "ended"}:
                raise ValueError("Invalid call status")
            if data.get("id") != call["provider_id"]:
                raise ValueError("Call ID mismatch")
            artifact = data.get("artifact") or {}
            has_messages = isinstance(artifact, dict) and bool(artifact.get("messages") or artifact.get("messagesOpenAIFormatted"))
            kind = "end-of-call-report" if data.get("status") == "ended" and has_messages else "status-update"
            ledger().ingest({"type": kind, "call": data, "status": data.get("status"), "artifact": data.get("artifact", {}), "endedReason":data.get("endedReason", "")})
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(502, "Could not reconcile this call. Local data was kept; retry this read later.")
        return get(call_id)
