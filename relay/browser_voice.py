"""Short-lived public Web SDK credentials restricted to the saved assistant."""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import time
import uuid

import httpx
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict


class BrowserSession(BaseModel):
    model_config = ConfigDict(extra="forbid")


def public_token(key, org_id, assistant_id, origin, issued=None):
    issued = int(time.time()) if issued is None else issued
    def encode(value):
        return base64.urlsafe_b64encode(json.dumps(value,separators=(",",":")).encode()).rstrip(b"=").decode()
    payload={"orgId":org_id,"iat":issued,"exp":issued+120,"token":{"tag":"public","name":"Relay saved-agent test",
        "restrictions":{"allowedOrigins":[origin],"allowedAssistantIds":[assistant_id]}}}
    message=encode({"alg":"HS256","typ":"JWT"})+"."+encode(payload)
    signature=base64.urlsafe_b64encode(hmac.new(key.encode(),message.encode(),hashlib.sha256).digest()).rstrip(b"=").decode()
    return message+"."+signature


def register_browser_voice(app):
    @app.get("/api/voice/browser-config")
    def browser_config():
        return {"configured":bool(os.getenv("VAPI_API_KEY") and os.getenv("VAPI_ASSISTANT_ID")),
                "first_message":json.loads((Path(__file__).resolve().parent.parent/"docs/voice-assistant.json").read_text(encoding="utf-8"))["firstMessage"]}

    @app.post("/api/voice/browser-session")
    async def browser_session(body:BrowserSession,request:Request):
        origin=request.headers.get("origin")
        expected_origin=f"{request.url.scheme}://{request.headers.get('host','')}"
        if origin!=expected_origin:
            raise HTTPException(403,"Start the test from this Relay page.")
        key=os.getenv("VAPI_API_KEY","").strip();assistant_id=os.getenv("VAPI_ASSISTANT_ID","").strip()
        if not key or not assistant_id:
            raise HTTPException(503,"Connect your saved Vapi assistant in the local runtime first.")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response=await client.get("https://api.vapi.ai/assistant/"+assistant_id,headers={"Authorization":"Bearer "+key})
            response.raise_for_status();assistant=response.json()
            expected=json.loads((Path(__file__).resolve().parent.parent/"docs/voice-assistant.json").read_text(encoding="utf-8"))
            if not isinstance(assistant,dict) or assistant.get("id")!=assistant_id or not assistant.get("orgId"):
                raise ValueError()
            uuid.UUID(assistant["orgId"])
        except (httpx.HTTPError,ValueError,TypeError):
            raise HTTPException(502,"Could not verify the saved assistant. No browser call was started.")
        if (assistant.get("model") or {}).get("messages")!=expected["model"]["messages"] or assistant.get("firstMessage")!=expected["firstMessage"]:
            raise HTTPException(409,"The saved agent differs from Relay's intake playbook. Update it before testing.")
        # allowedAssistantIds rejects transient assistants and system/first-message
        # overrides at Vapi, preventing the dashboard draft bug on this test page.
        return {"token":public_token(key,assistant["orgId"],assistant_id,origin),"assistant_id":assistant_id,
                "assistant_name":assistant.get("name","Relay"),"assistant_version":assistant.get("latestVersion"),
                "expires_in":120,"first_message":assistant["firstMessage"]}
