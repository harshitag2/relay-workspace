import csv
import io
import os
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .demo import SCENARIOS
from .engine import Extraction, MINIMUMS, draft_reply, process, qualify, validate_grounding, value
from .store import Conflict, Store
from .intelligence import OWNERS, enrich
from .imports import preview_csv
from .evaluation import run_evaluation
from .enterprise_store import EnterpriseStore
from .enterprise_api import register_enterprise
from .policies import rule_version
from .voice_api import register_voice
from .voice_store import VoiceStore
from .browser_voice import register_browser_voice

ROOT = Path(__file__).resolve().parent.parent
Status = Literal["New", "Reviewing", "Qualified", "Archived"]


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=10, max_length=12000)
    source: Literal["Website", "Email", "Manual"] = "Manual"
    mode: Literal["offline", "ai"] = "offline"
    simulate_failure: bool = False

    @field_validator("text")
    @classmethod
    def meaningful(cls, text):
        text = text.strip()
        if len(text) < 10:
            raise ValueError("Please enter at least 10 non-whitespace characters.")
        return text


class WorkspaceChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: Literal["Unassigned", "Me", "Design", "Engineering"] | None = None
    due_at: datetime | None = None
    next_step: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = Field(default=None, max_length=8)

    @field_validator("due_at")
    @classmethod
    def timezone_required(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("Follow-up dates must include a timezone.")
        return value

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags):
        if tags is not None:
            tags = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
            if any(len(t) > 32 for t in tags):
                raise ValueError("Tags may contain at most 32 characters.")
        return tags


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    status: Status | None = None
    draft: str | None = Field(default=None, max_length=12000)
    approve: bool = False
    facts: Extraction | None = None
    workspace: WorkspaceChange | None = None
    note: str | None = Field(default=None, min_length=1, max_length=4000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, text):
        if text is not None and not text.strip():
            raise ValueError("A note cannot be blank.")
        return text.strip() if text else text


class BatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=32)
    version: int = Field(ge=1)
    status: Status | None = None
    owner: Literal["Unassigned", "Me", "Design", "Engineering"] | None = None


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BatchItem] = Field(min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def unique_ids(cls, items):
        if len({item.id for item in items}) != len(items):
            raise ValueError("Select each enquiry only once.")
        return items


class CSVBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=1000000)


class Retry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    mode: Literal["offline", "ai"] = "offline"


def create_app(db_path=None, allowed_hosts=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.store = Store(db_path or os.getenv("DATABASE_URL") or os.getenv("RELAY_DB", str(ROOT / "data" / "relay.db")))
        app.state.enterprise = EnterpriseStore(app.state.store)
        VoiceStore(app.state.store)
        yield

    app = FastAPI(title="Relay", version="4.0.0", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts or ["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method in {"POST", "PATCH", "DELETE"} and origin:
            if urlsplit(origin).netloc != request.headers.get("host"):
                return Response("Cross-origin writes are disabled", status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if request.url.path == "/voice-test":
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' https://api.vapi.ai https://*.daily.co wss://*.daily.co https://*.daily-js.com wss://*.daily-js.com; frame-src https://*.daily.co; media-src 'self' blob: https://*.daily.co; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def represent(lead):
        lead = enrich(lead)
        if lead:
            lead["relationships"] = app.state.enterprise.relationships(lead["id"])
        return lead

    def get_or_404(lead_id):
        lead = app.state.store.get(lead_id)
        if lead is None:
            raise HTTPException(404, "Enquiry not found")
        return represent(lead)

    @app.get("/api/health")
    def health():
        app.state.store.list()
        return {"status": "ok"}

    @app.get("/api/config")
    def config():
        policy = app.state.enterprise.policy()
        return {"ai_available": bool(os.getenv("OPENAI_API_KEY")), "ai_model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                "rule_version": rule_version(policy), "minimums": policy["minimums"], "local_only": True, "owners": OWNERS, "version": "4.0.0", "policy": policy}

    @app.get("/api/scenarios")
    def scenarios():
        return SCENARIOS

    @app.get("/api/leads")
    def leads():
        return [enrich(lead) for lead in app.state.store.list()]

    @app.post("/api/leads")
    def capture(body: Capture, response: Response):
        duplicate = app.state.store.find_duplicate(body.text)
        if duplicate:
            return {"lead": enrich(app.state.store.get(duplicate["id"])), "duplicate": True}
        result = process(body.text, body.mode, body.simulate_failure, app.state.enterprise.policy())
        lead, duplicate = app.state.store.create(body.text, body.source, result)
        response.status_code = 200 if duplicate else 201
        return {"lead": enrich(lead), "duplicate": duplicate}

    @app.post("/api/leads/batch")
    def batch(body: Batch):
        try:
            return {"leads": [enrich(lead) for lead in app.state.store.batch([item.model_dump(exclude_none=True) for item in body.items])]}
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/import/preview")
    def preview(body: CSVBody):
        try:
            return preview_csv(body.content, app.state.store, app.state.enterprise.policy())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/import/commit")
    def commit(body: CSVBody):
        policy = app.state.enterprise.policy()
        try:
            preview = preview_csv(body.content, app.state.store, policy)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if preview["invalid"]:
            raise HTTPException(422, "Fix all invalid rows before importing. No enquiries were imported.")
        items = [{**row, "result": process(row["text"], policy=policy)} for row in preview["rows"] if not row["duplicate"]]
        result = app.state.store.import_many(items)
        result["duplicates"] += preview["duplicates"]
        return result

    @app.get("/api/import/template")
    def import_template():
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(["text", "source"])
        writer.writerow(["Hi, I'm Sam Roy. Company: Kettle Studio\nNeed a website. Budget ₹40k. Timeline 4 weeks. sam@example.com", "Website"])
        return Response("\ufeff" + buffer.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="relay-import-template.csv"'})

    @app.get("/api/activity")
    def activity():
        return app.state.store.activity()

    @app.post("/api/evaluation")
    def evaluation():
        return run_evaluation()

    @app.post("/api/demo")
    def demo():
        created = 0
        for index, item in enumerate(SCENARIOS):
            if app.state.store.find_duplicate(item["text"]):
                continue
            result = process(item["text"], simulate_failure=item.get("simulate_failure", False), policy=app.state.enterprise.policy())
            record, duplicate = app.state.store.create(item["text"], item["source"], result)
            if not duplicate:
                owners = ["Design", "Engineering", "Me", "Me", "Engineering", "Unassigned", "Me", "Design"]
                stages = ["Qualified", "Reviewing", "New", "Reviewing", "New", "New", "New", "New"]
                hours = [24, 3, 1, -2, 48, None, 72, 96]
                due = (datetime.now(timezone.utc) + timedelta(hours=hours[index])).isoformat() if hours[index] is not None else None
                app.state.store.update(record["id"], record["version"], status=stages[index], workspace={"owner": owners[index], "due_at": due, "next_step": "Review scope and confirm next steps", "tags": ["sample"]}, note="Fictional sample record. Assignment and follow-up are demonstration data.")
            created += not duplicate
        return {"created": created, "total": len(app.state.store.list())}

    @app.get("/api/leads/{lead_id}")
    def lead(lead_id: str):
        return get_or_404(lead_id)

    @app.patch("/api/leads/{lead_id}")
    def change(lead_id: str, body: Change):
        existing = get_or_404(lead_id)
        result = None
        if body.facts is not None:
            if body.draft is not None or body.approve or body.status is not None or body.workspace is not None or body.note is not None:
                raise HTTPException(422, "Save fact corrections separately from other changes.")
            try:
                facts = validate_grounding(body.facts.model_dump(), existing["raw"])
            except ValueError as exc:
                raise HTTPException(422, "Each value needs an exact supporting quote. Check service labels, email, and Indian phone format.") from exc
            qualification = qualify(facts, policy=app.state.enterprise.policy())
            result = {"facts": facts, "qualification": qualification, "draft": draft_reply(facts, qualification), "engine": "Human reviewed", "processing_error": None}
        try:
            workspace = body.workspace.model_dump(exclude_unset=True, mode="json") if body.workspace else None
            if workspace:
                workspace = {k: v for k, v in workspace.items() if v is not None or k == "due_at"}
            return represent(app.state.store.update(lead_id, body.version, status=body.status, draft=body.draft, approve=body.approve, result=result, workspace=workspace, note=body.note))
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/leads/{lead_id}/retry")
    def retry(lead_id: str, body: Retry):
        lead = get_or_404(lead_id)
        if lead["version"] != body.version or lead["status"] in ("Qualified", "Archived"):
            raise HTTPException(409, "Refresh this enquiry and move it to Reviewing before reprocessing.")
        result = process(lead["raw"], body.mode, policy=app.state.enterprise.policy())
        try:
            return represent(app.state.store.update(lead_id, body.version, result=result))
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/export")
    def export():
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(["id", "name", "company", "email", "phone", "service", "budget", "timeline", "score", "priority", "status", "source", "engine", "created_at"])
        def safe(cell):
            raw = str(cell) if cell is not None else ""
            return "'" + raw if raw.lstrip().startswith(("=", "+", "-", "@")) else raw
        for lead in app.state.store.list():
            q = lead["qualification"]
            writer.writerow([safe(c) for c in [lead["id"], *[value(lead["facts"], key) for key in ["name", "company", "email", "phone", "service", "budget", "timeline"]], q["score"], q["priority"], lead["status"], lead["source"], lead["engine"], lead["created_at"]]])
        return Response("\ufeff" + buffer.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="relay-leads.csv"'})

    register_enterprise(app)
    register_voice(app)
    register_browser_voice(app)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/docs", include_in_schema=False)
    def api_explorer():
        return FileResponse(ROOT / "static" / "api.html")

    @app.get("/voice-test",include_in_schema=False)
    def browser_voice_test():
        return FileResponse(ROOT / "static" / "voice-test.html")

    @app.get("/")
    def index():
        return FileResponse(ROOT / "static" / "enterprise.html")

    @app.get("/v2")
    def version_two():
        return FileResponse(ROOT / "static" / "workspace.html")

    @app.get("/legacy")
    def legacy_workspace():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/preview")
    def preview_workspace():
        return FileResponse(ROOT / "static" / "enterprise.html")

    @app.get("/next")
    def enterprise_preview():
        return FileResponse(ROOT / "static" / "enterprise.html")

    return app


app = create_app()
