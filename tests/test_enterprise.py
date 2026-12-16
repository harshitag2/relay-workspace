from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from relay.app import create_app
from relay.demo import SCENARIOS
from relay.policies import DEFAULT_POLICY
from relay.resolution import jaro_winkler, phone_key
from relay.retrieval import levenshtein, within_one_edit


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "enterprise.db")) as client:
        yield client


def capture(client, text=None):
    response = client.post("/api/leads", json={"text": text or SCENARIOS[0]["text"]})
    assert response.status_code == 201, response.text
    return response.json()["lead"]


def spec():
    policy = deepcopy(DEFAULT_POLICY)
    policy.pop("revision")
    return policy


def test_search_handles_typos_identity_fields_and_filters(client):
    lead = capture(client)
    capture(client, SCENARIOS[1]["text"])
    result = client.post("/api/search", json={"query": "Studo Bloom"}).json()
    assert result["results"][0]["lead"]["id"] == lead["id"]
    assert any(t["typo"] for t in result["results"][0]["explanation"]["matched_terms"])
    assert result["results"][0]["explanation"]["bm25"] > 0
    assert client.post("/api/search", json={"query": 'stage:New service:Ecommerce min:50000'}).json()["total"] == 1
    assert client.post("/api/search", json={"query": 'stage:Qualified'}).json()["total"] == 0
    assert client.post("/api/search", json={"query": 'stage:New min:999999'}).json()["total"] == 0
    assert client.post("/api/search", json={"query": "ENQ-" + lead["id"][:6]}).json()["results"][0]["lead"]["id"] == lead["id"]
    assert client.post("/api/search", json={"query": "ANANYA@example.com"}).json()["total"] == 1
    assert client.post("/api/search", json={"query": "unknown@example.com"}).json()["total"] == 0
    for query in ['unknown:value', 'min:many', 'due:tomorrow', 'owner:"unfinished']:
        assert client.post("/api/search", json={"query": query}).status_code == 422


@pytest.mark.parametrize("a,b,distance", [("kitten", "sitting", 3), ("studio", "studo", 1), ("", "a", 1), ("same", "same", 0), ("form", "from", 2)])
def test_edit_distance_and_bounded_variant(a, b, distance):
    assert levenshtein(a, b) == distance
    assert within_one_edit(a, b) == (distance <= 1)


def test_known_jaro_winkler_value_and_phone_normalisation():
    assert jaro_winkler("MARTHA", "MARHTA") == pytest.approx(0.961111, abs=0.00001)
    assert jaro_winkler("", "Name") == 0
    assert phone_key("+91 98765 43210") == phone_key("9876543210")


def test_rank_queue_explains_urgency_and_excludes_archived(client):
    one = capture(client)
    two = capture(client, SCENARIOS[1]["text"])
    due = (datetime.now(timezone.utc)-timedelta(hours=10)).isoformat()
    client.patch(f"/api/leads/{two['id']}", json={"version": 1, "workspace": {"due_at": due}})
    rows = client.get("/api/intelligence").json()["queue"]["results"]
    assert rows[0]["lead"]["id"] == two["id"]
    assert rows[0]["components"]["Follow-up urgency"] > 0
    assert rows[0]["work_score"] == pytest.approx(sum(rows[0]["components"].values()), abs=0.1)
    client.patch(f"/api/leads/{one['id']}", json={"version": 1, "status": "Archived"})
    assert len(client.get("/api/intelligence").json()["queue"]["results"]) == 1


def test_identity_suggestions_and_decisions_never_merge_sources(client):
    one = capture(client)
    two = capture(client, SCENARIOS[0]["text"] + "\nA second enquiry about the same project.")
    result = client.get("/api/intelligence").json()["resolution"]
    assert result["candidates"][0]["strength"] >= 0.9
    assert "Exact email match" in result["candidates"][0]["evidence"]
    decision = {"left_id": one["id"], "right_id": two["id"], "left_version": 1, "right_version": 1, "decision": "linked"}
    assert client.post("/api/identities/decision", json=decision).status_code == 200
    assert client.get(f"/api/leads/{one['id']}").json()["relationships"][0]["other_id"] == two["id"]
    assert client.post("/api/identities/decision", json=decision).status_code == 409
    saved = client.get("/api/leads").json()
    assert len(saved) == 2 and {l["raw"] for l in saved} == {one["raw"], two["raw"]}
    assert client.get("/api/intelligence").json()["resolution"]["candidates"][0]["decision"] == "linked"


def test_fuzzy_identity_exposes_conflicting_email(client):
    capture(client, "My name is Ananya Shah. Company: Studio Bloom\nNeed ecommerce. Email ananya@example.com")
    capture(client, "My name is Anaya Shah. Company: Studio Blooom\nNeed ecommerce. Email another@example.com")
    candidates = client.get("/api/intelligence").json()["resolution"]["candidates"]
    assert len(candidates) == 1
    assert candidates[0]["conflicts"]
    assert not candidates[0]["components"]["exact_email"]


def test_policy_preview_publish_and_explicit_recompute(client):
    lead = capture(client)
    approved = client.patch(f"/api/leads/{lead['id']}", json={"version": 1, "draft": "Reviewed reply.", "approve": True}).json()
    policy = spec()
    policy["minimums"]["Ecommerce"] = 200000
    preview = client.post("/api/policies/preview", json={"expected_revision": 1, "spec": policy}).json()
    assert preview["records"][0]["after"]["priority"] == "Medium"
    assert client.get(f"/api/leads/{lead['id']}").json()["qualification"]["score"] == 100
    published = client.post("/api/policies/publish", json={"expected_revision": 1, "spec": policy})
    assert published.status_code == 200 and published.json()["revision"] == 2
    assert client.post("/api/policies/publish", json={"expected_revision": 1, "spec": policy}).status_code == 409
    assert client.get(f"/api/leads/{lead['id']}").json()["qualification"]["score"] == 100
    fresh = capture(client, lead["raw"]+" Please include analytics setup.")
    assert fresh["qualification"]["policy_revision"] == 2 and fresh["qualification"]["priority"] == "Medium"
    updated = client.post("/api/policies/recompute", json={"revision": 2, "items": [{"id": lead["id"], "version": 2}]})
    assert updated.status_code == 200
    current = client.get(f"/api/leads/{lead['id']}").json()
    assert current["qualification"]["rule_version"] == "policy-v2"
    assert current["approved_at"] == approved["approved_at"] and current["draft"] == "Reviewed reply."
    assert client.get("/api/config").json()["minimums"]["Ecommerce"] == 200000
    again = client.post("/api/policies/recompute", json={"revision": 2, "items": [{"id": lead["id"], "version": current["version"]}]})
    assert again.json()["updated"] == 0
    assert client.get(f"/api/leads/{lead['id']}").json()["version"] == current["version"]


def test_invalid_policy_and_stale_recompute_are_rejected_atomically(client):
    one = capture(client)
    two = capture(client, SCENARIOS[1]["text"])
    bad = spec()
    bad["weights"]["service"] = 99
    assert client.post("/api/policies/publish", json={"expected_revision": 1, "spec": bad}).status_code == 422
    response = client.post("/api/policies/recompute", json={"revision": 1, "items": [{"id": one["id"], "version": 1}, {"id": two["id"], "version": 99}]})
    assert response.status_code == 409
    assert client.get(f"/api/leads/{one['id']}").json()["version"] == 1


def test_workflow_preview_is_readonly_and_run_is_idempotent(client):
    lead = capture(client)
    preview = client.post("/api/workflows/route-ecommerce/preview").json()
    assert len(preview["records"]) == 1
    assert client.get(f"/api/leads/{lead['id']}").json()["version"] == 1
    run = client.post("/api/workflow-runs", json={"token": preview["token"]})
    assert run.status_code == 200 and run.json()["applied"] == 1
    replay = client.post("/api/workflow-runs", json={"token": preview["token"]}).json()
    assert replay["replayed"] and replay["id"] == run.json()["id"]
    current = client.get(f"/api/leads/{lead['id']}").json()
    assert current["version"] == 2
    assert current["workspace"]["owner"] == "Design"
    assert current["status"] == "Reviewing"
    assert len([e for e in current["events"] if e["kind"] == "workflow_applied"]) == 1


def test_stale_workflow_snapshot_rolls_back_entire_batch(client):
    one = capture(client)
    two = capture(client, one["raw"]+" Additional requirements follow.")
    preview = client.post("/api/workflows/route-ecommerce/preview").json()
    client.patch(f"/api/leads/{two['id']}", json={"version": 1, "note": "New context"})
    response = client.post("/api/workflow-runs", json={"token": preview["token"]})
    assert response.status_code == 409
    assert client.get(f"/api/leads/{one['id']}").json()["version"] == 1
    assert client.get("/api/workflows").json()["runs"] == []


def test_workflow_edits_and_expiry_invalidate_previews(client):
    capture(client)
    preview = client.post("/api/workflows/route-ecommerce/preview").json()
    workflow = preview["workflow"]
    workflow_spec = {k: v for k, v in workflow.items() if k not in {"id", "version", "created_at", "updated_at"}}
    workflow_spec["name"] = "Changed rule"
    assert client.patch("/api/workflows/route-ecommerce", json={"version": 1, "spec": workflow_spec}).status_code == 200
    assert client.post("/api/workflow-runs", json={"token": preview["token"]}).status_code == 409
    current = client.post("/api/workflows/route-ecommerce/preview").json()
    with client.app.state.store.connection() as db:
        db.execute("UPDATE workflow_previews SET expires_at=? WHERE id=?", ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(), current["token"]))
    assert client.post("/api/workflow-runs", json={"token": current["token"]}).status_code == 409


def test_workflows_block_overflow_tags_and_reject_arbitrary_actions(client):
    lead = capture(client)
    client.patch(f"/api/leads/{lead['id']}", json={"version": 1, "workspace": {"tags": [str(n) for n in range(8)]}})
    preview = client.post("/api/workflows/route-ecommerce/preview").json()
    assert preview["blocked"]
    assert client.post("/api/workflow-runs", json={"token": preview["token"]}).status_code == 409
    assert client.post("/api/workflows", json={"name": "Unsafe", "actions": {"execute": "arbitrary code"}}).status_code == 422


def test_sequence_state_machine_snapshot_and_duplicate_enrollment(client):
    lead = capture(client)
    template = client.post("/api/sequences/templates", json={"name": "Fast review", "steps": [{"title": "Review message", "wait_hours": 0}, {"title": "Record outcome", "wait_hours": 0}]}).json()
    payload = {"template_id": template["id"], "lead_id": lead["id"], "lead_version": 1}
    first = client.post("/api/sequences/enroll", json=payload).json()
    enrollment = first["enrollment"]
    assert not first["duplicate"]
    assert client.post("/api/sequences/enroll", json=payload).json()["duplicate"]
    path = f"/api/sequences/{enrollment['id']}/transition"
    assert client.post(path, json={"version": 1, "action": "pause"}).json()["status"] == "paused"
    assert client.post(path, json={"version": 1, "action": "complete_step"}).status_code == 409
    assert client.post(path, json={"version": 2, "action": "complete_step"}).status_code == 409
    assert client.post(path, json={"version": 2, "action": "resume"}).json()["status"] == "active"
    step = client.post(path, json={"version": 3, "action": "complete_step"}).json()
    assert step["step_index"] == 1
    assert client.post(path, json={"version": 3, "action": "complete_step"}).status_code == 409
    assert client.post(path, json={"version": 4, "action": "complete_step"}).json()["status"] == "completed"
    assert client.post(path, json={"version": 5, "action": "resume"}).status_code == 409
    assert client.get(f"/api/leads/{lead['id']}").json()["raw"] == lead["raw"]


def test_sequences_respect_delays_and_archived_records(client):
    lead = capture(client)
    enrolled = client.post("/api/sequences/enroll", json={"template_id": "discovery", "lead_id": lead["id"], "lead_version": 1}).json()["enrollment"]
    path = f"/api/sequences/{enrolled['id']}/transition"
    assert client.post(path, json={"version": 1, "action": "complete_step"}).status_code == 200
    assert client.post(path, json={"version": 2, "action": "complete_step"}).status_code == 409
    current = client.get(f"/api/leads/{lead['id']}").json()
    client.patch(f"/api/leads/{lead['id']}", json={"version": current["version"], "status": "Archived"})
    assert client.post(path, json={"version": 2, "action": "pause"}).status_code == 409
    assert client.post(path, json={"version": 2, "action": "stop"}).json()["status"] == "stopped"


def test_api_explorer_is_self_hosted_and_uses_the_live_schema(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "api-explorer.js" in response.text and "cdn" not in response.text
    assert client.get("/static/api-explorer.js").status_code == 200
    assert "/api/workflow-runs" in client.get("/openapi.json").json()["paths"]
