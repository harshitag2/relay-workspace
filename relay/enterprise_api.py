"""Typed routes for the local enterprise feature set."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enterprise_store import EnterpriseStore
from .intelligence import OWNERS
from .policies import PolicySpec, SERVICE_NAMES
from .resolution import duplicate_candidates
from .retrieval import hybrid_search, ranked_queue
from .store import Conflict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchBody(Strict):
    query: str = Field(max_length=500)
    limit: int = Field(default=25, ge=1, le=50)


class PolicyBody(Strict):
    spec: PolicySpec
    expected_revision: int = Field(ge=1)


class RecordVersion(Strict):
    id: str = Field(min_length=1, max_length=32)
    version: int = Field(ge=1)


class RecomputeBody(Strict):
    revision: int = Field(ge=1)
    items: list[RecordVersion] = Field(min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def unique(cls, items):
        if len({item.id for item in items}) != len(items):
            raise ValueError("Choose each record only once.")
        return items


class WorkflowActions(Strict):
    owner: str | None = None
    status: Literal["New", "Reviewing", "Qualified", "Archived"] | None = None
    tag: str | None = Field(default=None, min_length=1, max_length=32)
    followup_hours: float | None = Field(default=None, ge=0.25, le=720)
    next_step: str | None = Field(default=None, max_length=500)

    @field_validator("owner")
    @classmethod
    def known_owner(cls, value):
        if value is not None and value not in OWNERS:
            raise ValueError("Choose a workspace owner.")
        return value

    @model_validator(mode="after")
    def action_required(self):
        if not any(v is not None for v in self.model_dump().values()):
            raise ValueError("Add at least one action.")
        if self.tag is not None and not self.tag.strip():
            raise ValueError("Tag cannot be blank.")
        return self


class WorkflowSpec(Strict):
    name: str = Field(min_length=1, max_length=80)
    service: str | None = None
    min_score: int = Field(default=0, ge=0, le=100)
    stage: Literal["New", "Reviewing", "Qualified", "Archived"] | None = "New"
    source: Literal["Website", "Email", "Manual"] | None = None
    needs_review: bool | None = None
    actions: WorkflowActions

    @field_validator("service")
    @classmethod
    def known_service(cls, value):
        if value is not None and value not in SERVICE_NAMES:
            raise ValueError("Choose a supported service.")
        return value

    @field_validator("name")
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError("Name cannot be blank.")
        return value.strip()


class WorkflowUpdate(Strict):
    version: int = Field(ge=1)
    spec: WorkflowSpec


class RunBody(Strict):
    token: str = Field(min_length=32, max_length=32, pattern=r"^[a-f0-9]{32}$")


class IdentityBody(Strict):
    left_id: str = Field(min_length=1, max_length=32)
    right_id: str = Field(min_length=1, max_length=32)
    left_version: int = Field(ge=1)
    right_version: int = Field(ge=1)
    decision: Literal["linked", "distinct"]


class SequenceStep(Strict):
    title: str = Field(min_length=1, max_length=160)
    wait_hours: float = Field(ge=0, le=720)

    @field_validator("title")
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError("Task title cannot be blank.")
        return value.strip()


class SequenceTemplate(Strict):
    name: str = Field(min_length=1, max_length=80)
    steps: list[SequenceStep] = Field(min_length=1, max_length=8)

    @field_validator("name")
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError("Sequence name cannot be blank.")
        return value.strip()


class EnrollBody(Strict):
    template_id: str = Field(min_length=1, max_length=32)
    lead_id: str = Field(min_length=1, max_length=32)
    lead_version: int = Field(ge=1)


class SequenceAction(Strict):
    version: int = Field(ge=1)
    action: Literal["pause", "resume", "stop", "complete_step"]


def register_enterprise(app):
    router = APIRouter(prefix="/api")

    def service(request):
        return request.app.state.enterprise

    def operation(fn):
        try:
            return fn()
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc).strip("'")) from exc

    @router.post("/search")
    def search(request: Request, body: SearchBody):
        try:
            return hybrid_search(request.app.state.store.list(), body.query, body.limit)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get("/intelligence")
    def intelligence(request: Request):
        leads = request.app.state.store.list()
        return {"queue": ranked_queue(leads), "resolution": duplicate_candidates(leads, service(request).decisions()), "policy": service(request).policy()}

    @router.post("/identities/decision")
    def identity_decision(request: Request, body: IdentityBody):
        return operation(lambda: service(request).decide_identity(**body.model_dump()))

    @router.get("/policies")
    def policies(request: Request):
        return {"current": service(request).policy(), "history": service(request).policies()}

    @router.post("/policies/preview")
    def preview_policy(request: Request, body: PolicyBody):
        return service(request).preview_policy(body.spec.model_dump())

    @router.get("/policies/impact")
    def saved_policy_impact(request: Request):
        current = service(request).policy()
        return service(request).preview_policy(current, saved=True)

    @router.post("/policies/publish")
    def publish_policy(request: Request, body: PolicyBody):
        return operation(lambda: service(request).publish_policy(body.expected_revision, body.spec.model_dump()))

    @router.post("/policies/recompute")
    def recompute_policy(request: Request, body: RecomputeBody):
        return operation(lambda: service(request).recompute(body.revision, [item.model_dump() for item in body.items]))

    @router.get("/workflows")
    def workflows(request: Request):
        return {"workflows": service(request).workflows(), "runs": service(request).workflow_runs()}

    @router.post("/workflows", status_code=201)
    def create_workflow(request: Request, body: WorkflowSpec):
        return service(request).save_workflow(body.model_dump())

    @router.patch("/workflows/{workflow_id}")
    def update_workflow(request: Request, workflow_id: str, body: WorkflowUpdate):
        return operation(lambda: service(request).save_workflow(body.spec.model_dump(), workflow_id, body.version))

    @router.post("/workflows/{workflow_id}/preview")
    def preview_workflow(request: Request, workflow_id: str):
        return operation(lambda: service(request).preview_workflow(workflow_id))

    @router.post("/workflow-runs")
    def run_workflow(request: Request, body: RunBody):
        return operation(lambda: service(request).run_workflow(body.token))

    @router.get("/sequences")
    def sequences(request: Request):
        return {"templates": service(request).templates(), "enrollments": service(request).enrollments()}

    @router.post("/sequences/templates", status_code=201)
    def create_template(request: Request, body: SequenceTemplate):
        return service(request).create_template(body.name, [step.model_dump() for step in body.steps])

    @router.post("/sequences/enroll")
    def enroll_sequence(request: Request, body: EnrollBody):
        return operation(lambda: service(request).enroll(**body.model_dump()))

    @router.post("/sequences/{enrollment_id}/transition")
    def transition(request: Request, enrollment_id: str, body: SequenceAction):
        return operation(lambda: service(request).transition_sequence(enrollment_id, body.version, body.action))

    app.include_router(router)
