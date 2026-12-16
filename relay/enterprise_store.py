"""Transactional policy revisions, workflow snapshots, identity decisions, and tasks.

Automation is local and explicitly run. No arbitrary code or message sending exists.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

from .engine import qualify
from .intelligence import enrich
from .policies import DEFAULT_POLICY, rule_version
from .store import Conflict, now


WORKFLOW_PRESETS = [
    {"id": "route-ecommerce", "name": "Route ecommerce enquiries", "service": "Ecommerce", "min_score": 80, "stage": "New", "source": None, "needs_review": None, "actions": {"owner": "Design", "status": "Reviewing", "tag": "discovery", "followup_hours": 24, "next_step": "Review catalogue and arrange discovery call"}},
    {"id": "review-incomplete", "name": "Review incomplete enquiries", "service": None, "min_score": 0, "stage": "New", "source": None, "needs_review": True, "actions": {"owner": "Me", "status": "Reviewing", "tag": "clarify", "followup_hours": 4, "next_step": "Confirm missing details with the customer"}},
]
SEQUENCE_PRESETS = [
    {"id": "discovery", "name": "Discovery follow-through", "steps": [{"title": "Review the source and prepare questions", "wait_hours": 0}, {"title": "Record discovery call outcome", "wait_hours": 24}, {"title": "Confirm scope and next decision", "wait_hours": 48}]},
    {"id": "missing-details", "name": "Missing information", "steps": [{"title": "Review and copy the clarification draft", "wait_hours": 0}, {"title": "Check whether missing details arrived", "wait_hours": 24}, {"title": "Record outcome or archive the enquiry", "wait_hours": 72}]},
]


def matches_workflow(lead, spec):
    reasons = []
    tests = [("Service", not spec.get("service") or (lead["facts"].get("service") or {}).get("value") == spec["service"]),
             ("Minimum score", lead["qualification"]["score"] >= spec["min_score"]),
             ("Stage", lead["status"] == spec["stage"] if spec.get("stage") else lead["status"] != "Archived"),
             ("Source", not spec.get("source") or lead["source"] == spec["source"])]
    if spec.get("needs_review") is not None:
        review = lead["qualification"]["needs_review"] or any(r["level"] == "warning" for r in lead["intelligence"]["risks"])
        tests.append(("Review state", review == spec["needs_review"]))
    for label, passed in tests:
        if not passed:
            return False, []
        reasons.append(label + " matched")
    return True, reasons


class EnterpriseStore:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS policies (revision INTEGER PRIMARY KEY, spec TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workflows (id TEXT PRIMARY KEY, name TEXT NOT NULL, version INTEGER NOT NULL, spec TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workflow_previews (id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, workflow_version INTEGER NOT NULL, snapshot TEXT NOT NULL, expires_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workflow_runs (id TEXT PRIMARY KEY, preview_id TEXT UNIQUE NOT NULL, workflow_id TEXT NOT NULL, result TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS identity_decisions (left_id TEXT NOT NULL, right_id TEXT NOT NULL, decision TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(left_id,right_id), FOREIGN KEY(left_id) REFERENCES leads(id), FOREIGN KEY(right_id) REFERENCES leads(id));
                CREATE TABLE IF NOT EXISTS sequence_templates (id TEXT PRIMARY KEY, name TEXT NOT NULL, steps TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS enrollments (id TEXT PRIMARY KEY, template_id TEXT NOT NULL, lead_id TEXT NOT NULL, template_name TEXT NOT NULL, steps TEXT NOT NULL, step_index INTEGER NOT NULL, status TEXT NOT NULL, due_at TEXT, version INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(template_id,lead_id), FOREIGN KEY(lead_id) REFERENCES leads(id));
            """)
            db.execute("INSERT OR IGNORE INTO policies VALUES(?,?,?)", (1, json.dumps(DEFAULT_POLICY), now()))
            for preset in WORKFLOW_PRESETS:
                spec = {k: v for k, v in preset.items() if k != "id"}
                db.execute("INSERT OR IGNORE INTO workflows VALUES(?,?,?,?,?,?)", (preset["id"], spec["name"], 1, json.dumps(spec), now(), now()))
            for preset in SEQUENCE_PRESETS:
                db.execute("INSERT OR IGNORE INTO sequence_templates VALUES(?,?,?,?)", (preset["id"], preset["name"], json.dumps(preset["steps"]), now()))

    @staticmethod
    def policy_in(db):
        return json.loads(db.execute("SELECT spec FROM policies ORDER BY revision DESC LIMIT 1").fetchone()[0])

    def policy(self):
        with self.store.connection() as db:
            return self.policy_in(db)

    def policies(self):
        with self.store.connection() as db:
            return [{"revision": r["revision"], "created_at": r["created_at"], "spec": json.loads(r["spec"])} for r in db.execute("SELECT * FROM policies ORDER BY revision DESC LIMIT 30")]

    def publish_policy(self, expected_revision, spec):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = self.policy_in(db)
            if previous["revision"] != expected_revision:
                raise Conflict("The policy changed. Reload before publishing your draft.")
            policy = {**spec, "revision": previous["revision"] + 1}
            db.execute("INSERT INTO policies VALUES(?,?,?)", (policy["revision"], json.dumps(policy), now()))
        return policy

    def preview_policy(self, spec, saved=False):
        current = self.policy()
        if saved:
            spec = current
        policy = {**spec, "revision": current["revision"] if saved else current["revision"] + 1}
        records = []
        for lead in self.store.list()[:500]:
            if lead["status"] == "Archived":
                continue
            result = qualify(lead["facts"], bool(lead.get("processing_error")), policy)
            records.append({"id": lead["id"], "version": lead["version"], "lead": enrich(lead), "before": lead["qualification"], "after": result, "delta": result["score"]-lead["qualification"]["score"]})
        return {"base_revision": current["revision"], "target_revision": policy["revision"], "mode": "saved" if saved else "draft", "records": records, "priority_changes": sum(r["before"]["priority"] != r["after"]["priority"] for r in records)}

    def recompute(self, revision, items):
        updated = 0
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            policy = self.policy_in(db)
            if revision != policy["revision"]:
                raise Conflict("The active policy changed. Preview again before applying scores.")
            rows = []
            for item in items:
                row = db.execute("SELECT * FROM leads WHERE id=?", (item["id"],)).fetchone()
                if row is None or row["version"] != item["version"]:
                    raise Conflict("An enquiry changed since preview. No scores were updated.")
                rows.append(row)
            for row in rows:
                result = json.loads(row["result"])
                previous = result["qualification"]
                result["qualification"] = qualify(result["facts"], bool(result.get("processing_error")), policy)
                if result["qualification"] == previous:
                    continue
                db.execute("UPDATE leads SET result=?, version=version+1, updated_at=? WHERE id=?", (json.dumps(result), now(), row["id"]))
                self.store.event(db, row["id"], "score_recomputed", f"{previous['rule_version']} → {rule_version(policy)}; score {previous['score']} → {result['qualification']['score']}. Reply and approval unchanged.")
                updated += 1
        return {"updated": updated, "revision": revision}

    @staticmethod
    def workflow_row(row):
        return {"id": row["id"], "version": row["version"], "created_at": row["created_at"], "updated_at": row["updated_at"], **json.loads(row["spec"])} if row else None

    def workflows(self):
        with self.store.connection() as db:
            return [self.workflow_row(r) for r in db.execute("SELECT * FROM workflows ORDER BY created_at,id")]

    def save_workflow(self, spec, workflow_id=None, version=None):
        workflow_id = workflow_id or uuid.uuid4().hex[:12]
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM workflows WHERE id=?", (workflow_id,)).fetchone()
            if row:
                if row["version"] != version:
                    raise Conflict("This workflow changed. Reload before saving.")
                db.execute("UPDATE workflows SET name=?, version=version+1, spec=?, updated_at=? WHERE id=?", (spec["name"], json.dumps(spec), now(), workflow_id))
            elif version is not None:
                raise Conflict("Workflow not found.")
            else:
                db.execute("INSERT INTO workflows VALUES(?,?,?,?,?,?)", (workflow_id, spec["name"], 1, json.dumps(spec), now(), now()))
        return next(w for w in self.workflows() if w["id"] == workflow_id)

    def preview_workflow(self, workflow_id):
        workflow = next((w for w in self.workflows() if w["id"] == workflow_id), None)
        if not workflow:
            raise KeyError("Workflow not found")
        records, blocked, matched = [], [], 0
        timestamp = datetime.now(timezone.utc)
        for lead in self.store.list():
            lead = enrich(lead)
            match, reasons = matches_workflow(lead, workflow)
            if not match:
                continue
            matched += 1
            if len(records) >= 100:
                continue
            meta, action, changes = dict(lead["workspace"]), workflow["actions"], {}
            for key in ("owner", "next_step"):
                if action.get(key) is not None and action[key] != meta.get(key):
                    changes[key] = {"before": meta.get(key), "after": action[key]}
                    meta[key] = action[key]
            if action.get("tag") and action["tag"] not in meta["tags"]:
                if len(meta["tags"]) >= 8:
                    blocked.append({"id": lead["id"], "reason": "Record already has the maximum eight tags."})
                    continue
                changes["tags"] = {"before": list(meta["tags"]), "after": meta["tags"] + [action["tag"]]}
                meta["tags"] = meta["tags"] + [action["tag"]]
            if action.get("followup_hours") is not None:
                due = (timestamp+timedelta(hours=action["followup_hours"])).isoformat()
                changes["due_at"] = {"before": meta["due_at"], "after": due}
                meta["due_at"] = due
            status = action.get("status") or lead["status"]
            if status != lead["status"]:
                changes["status"] = {"before": lead["status"], "after": status}
            if changes:
                records.append({"id": lead["id"], "version": lead["version"], "status": status, "workspace": meta, "changes": changes, "lead": lead, "reasons": reasons})
        token = uuid.uuid4().hex
        expiry = (timestamp+timedelta(minutes=10)).isoformat()
        snapshot = {"workflow": workflow, "records": records, "blocked": blocked}
        with self.store.connection() as db:
            db.execute("INSERT INTO workflow_previews VALUES(?,?,?,?,?)", (token, workflow_id, workflow["version"], json.dumps(snapshot), expiry))
        return {"token": token, "workflow": workflow, "records": records, "blocked": blocked, "matched": matched, "limited": matched > 100, "expires_at": expiry}

    def run_workflow(self, token):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT result FROM workflow_runs WHERE preview_id=?", (token,)).fetchone()
            if prior:
                return {**json.loads(prior["result"]), "replayed": True}
            preview = db.execute("SELECT * FROM workflow_previews WHERE id=?", (token,)).fetchone()
            if not preview:
                raise KeyError("Preview not found")
            if datetime.fromisoformat(preview["expires_at"]) < datetime.now(timezone.utc):
                raise Conflict("This preview expired. Run a fresh preview.")
            workflow = db.execute("SELECT version FROM workflows WHERE id=?", (preview["workflow_id"],)).fetchone()
            if not workflow or workflow[0] != preview["workflow_version"]:
                raise Conflict("The workflow changed after preview. No records were updated.")
            snapshot = json.loads(preview["snapshot"])
            if snapshot["blocked"]:
                raise Conflict("Resolve blocked records before applying this workflow.")
            for item in snapshot["records"]:
                current = db.execute("SELECT version FROM leads WHERE id=?", (item["id"],)).fetchone()
                if not current or current[0] != item["version"]:
                    raise Conflict("An enquiry changed after preview. No records were updated.")
            for item in snapshot["records"]:
                db.execute("UPDATE leads SET status=?, metadata=?, version=version+1, updated_at=? WHERE id=?", (item["status"], json.dumps(item["workspace"]), now(), item["id"]))
                self.store.event(db, item["id"], "workflow_applied", f"{snapshot['workflow']['name']} v{preview['workflow_version']}: " + ", ".join(item["changes"]))
            result = {"id": uuid.uuid4().hex[:12], "workflow_id": preview["workflow_id"], "workflow_name": snapshot["workflow"]["name"], "workflow_version": preview["workflow_version"], "applied": len(snapshot["records"]), "ids": [r["id"] for r in snapshot["records"]], "created_at": now(), "replayed": False}
            db.execute("INSERT INTO workflow_runs VALUES(?,?,?,?,?)", (result["id"], token, preview["workflow_id"], json.dumps(result), result["created_at"]))
        return result

    def workflow_runs(self):
        with self.store.connection() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT result FROM workflow_runs ORDER BY created_at DESC LIMIT 30")]

    def decisions(self):
        with self.store.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM identity_decisions")]

    def relationships(self, lead_id):
        with self.store.connection() as db:
            rows = db.execute("SELECT * FROM identity_decisions WHERE left_id=? OR right_id=?", (lead_id, lead_id))
            return [{"other_id": r["right_id"] if r["left_id"] == lead_id else r["left_id"], "decision": r["decision"], "updated_at": r["updated_at"]} for r in rows]

    def decide_identity(self, left_id, right_id, left_version, right_version, decision):
        if left_id == right_id:
            raise Conflict("Choose two different records.")
        versions = {left_id: left_version, right_id: right_version}
        left_id, right_id = sorted((left_id, right_id))
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for lead_id in (left_id, right_id):
                row = db.execute("SELECT version FROM leads WHERE id=?", (lead_id,)).fetchone()
                if not row or row[0] != versions[lead_id]:
                    raise Conflict("A record changed. Reload the comparison before recording a decision.")
            db.execute("INSERT INTO identity_decisions VALUES(?,?,?,?) ON CONFLICT(left_id,right_id) DO UPDATE SET decision=excluded.decision,updated_at=excluded.updated_at", (left_id, right_id, decision, now()))
            for lead_id, other_id in ((left_id, right_id), (right_id, left_id)):
                db.execute("UPDATE leads SET version=version+1,updated_at=? WHERE id=?", (now(), lead_id))
                self.store.event(db, lead_id, "identity_reviewed", f"{decision}: record {other_id}. Source records were kept separate.")
        return {"left_id": left_id, "right_id": right_id, "decision": decision}

    def templates(self):
        with self.store.connection() as db:
            return [{"id": r["id"], "name": r["name"], "steps": json.loads(r["steps"])} for r in db.execute("SELECT * FROM sequence_templates ORDER BY created_at,id")]

    def create_template(self, name, steps):
        template_id = uuid.uuid4().hex[:12]
        with self.store.connection() as db:
            db.execute("INSERT INTO sequence_templates VALUES(?,?,?,?)", (template_id, name, json.dumps(steps), now()))
        return {"id": template_id, "name": name, "steps": steps}

    @staticmethod
    def enrollment_row(row):
        data = dict(row)
        data["steps"] = json.loads(data["steps"])
        return data

    def enrollments(self):
        with self.store.connection() as db:
            return [self.enrollment_row(r) for r in db.execute("SELECT * FROM enrollments ORDER BY updated_at DESC")]

    def enroll(self, template_id, lead_id, lead_version):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM enrollments WHERE template_id=? AND lead_id=?", (template_id, lead_id)).fetchone()
            if existing:
                return {"enrollment": self.enrollment_row(existing), "duplicate": True}
            template = db.execute("SELECT * FROM sequence_templates WHERE id=?", (template_id,)).fetchone()
            lead = db.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
            if not template or not lead:
                raise KeyError("Sequence or enquiry not found")
            if lead["version"] != lead_version or lead["status"] == "Archived":
                raise Conflict("Refresh this enquiry; archived records cannot be enrolled.")
            steps = json.loads(template["steps"])
            enrollment_id = uuid.uuid4().hex[:12]
            due = (datetime.now(timezone.utc)+timedelta(hours=steps[0]["wait_hours"])).isoformat()
            db.execute("INSERT INTO enrollments(id,template_id,lead_id,template_name,steps,step_index,status,due_at,version,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (enrollment_id, template_id, lead_id, template["name"], template["steps"], 0, "active", due, 1, now(), now()))
            db.execute("UPDATE leads SET version=version+1,updated_at=? WHERE id=?", (now(), lead_id))
            self.store.event(db, lead_id, "sequence_enrolled", f"Enrolled in {template['name']}. Tasks only; nothing will be sent.")
            row = db.execute("SELECT * FROM enrollments WHERE id=?", (enrollment_id,)).fetchone()
        return {"enrollment": self.enrollment_row(row), "duplicate": False}

    def transition_sequence(self, enrollment_id, version, action):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM enrollments WHERE id=?", (enrollment_id,)).fetchone()
            if not row:
                raise KeyError("Enrollment not found")
            if row["version"] != version:
                raise Conflict("This sequence changed. Reload before taking another action.")
            data = self.enrollment_row(row)
            lead_status = db.execute("SELECT status FROM leads WHERE id=?", (row["lead_id"],)).fetchone()[0]
            if lead_status == "Archived" and action != "stop":
                raise Conflict("This enquiry is archived. Stop the sequence or restore the record first.")
            if action == "pause" and data["status"] == "active":
                data["status"] = "paused"
            elif action == "resume" and data["status"] == "paused":
                data["status"] = "active"
            elif action == "stop" and data["status"] in {"active", "paused"}:
                data["status"], data["due_at"] = "stopped", None
            elif action == "complete_step" and data["status"] == "active":
                if datetime.fromisoformat(data["due_at"]) > datetime.now(timezone.utc):
                    raise Conflict("This task is scheduled for later. It cannot be advanced yet.")
                data["step_index"] += 1
                if data["step_index"] >= len(data["steps"]):
                    data["status"], data["due_at"] = "completed", None
                else:
                    data["due_at"] = (datetime.now(timezone.utc)+timedelta(hours=data["steps"][data["step_index"]]["wait_hours"])).isoformat()
            else:
                raise Conflict("That transition is not valid for the current sequence state.")
            db.execute("UPDATE enrollments SET step_index=?,status=?,due_at=?,version=version+1,updated_at=? WHERE id=?", (data["step_index"], data["status"], data["due_at"], now(), enrollment_id))
            db.execute("UPDATE leads SET version=version+1,updated_at=? WHERE id=?", (now(), row["lead_id"]))
            self.store.event(db, row["lead_id"], "sequence_updated", f"{row['template_name']}: {action.replace('_', ' ')}; state {data['status']}.")
            return self.enrollment_row(db.execute("SELECT * FROM enrollments WHERE id=?", (enrollment_id,)).fetchone())
