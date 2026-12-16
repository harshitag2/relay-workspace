"""Small SQLite repository. All mutations and their audit events commit together."""
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


class Conflict(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.postgres = self.path.startswith(('postgres://', 'postgresql://'))
        if not self.postgres:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS leads (
                    id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
                    raw TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'New',
                    version INTEGER NOT NULL DEFAULT 1, result TEXT NOT NULL,
                    draft TEXT NOT NULL, approved_at TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id TEXT NOT NULL,
                    kind TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL,
                    FOREIGN KEY(lead_id) REFERENCES leads(id)
                );
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(leads)")}
            if "metadata" not in columns:
                db.execute("ALTER TABLE leads ADD COLUMN metadata TEXT NOT NULL DEFAULT '{}'")
            db.execute("CREATE INDEX IF NOT EXISTS events_lead_idx ON events(lead_id, id DESC)")
            db.execute("CREATE INDEX IF NOT EXISTS leads_status_idx ON leads(status)")

    @contextmanager
    def connection(self):
        if self.postgres:
            from .postgres import connection
            with connection(self.path) as db:
                yield db
            return
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def fingerprint(raw):
        return hashlib.sha256(" ".join(raw.casefold().split()).encode()).hexdigest()

    def event(self, db, lead_id, kind, detail):
        db.execute("INSERT INTO events(lead_id,kind,detail,created_at) VALUES (?,?,?,?)", (lead_id, kind, detail, now()))

    @staticmethod
    def decode(row):
        if row is None:
            return None
        data = dict(row)
        result = json.loads(data.pop("result"))
        result.pop("draft", None)
        data.update(result)
        metadata = json.loads(data.pop("metadata", "{}"))
        data["workspace"] = {"owner": "Unassigned", "due_at": None, "next_step": "", "tags": [], **metadata}
        return data

    def find_duplicate(self, raw):
        with self.connection() as db:
            return self.decode(db.execute("SELECT * FROM leads WHERE fingerprint=?", (self.fingerprint(raw),)).fetchone())

    def create(self, raw, source, result):
        lead_id = uuid.uuid4().hex[:12]
        timestamp = now()
        with self.connection() as db:
            try:
                db.execute("INSERT INTO leads(id,fingerprint,raw,source,created_at,updated_at,result,draft) VALUES(?,?,?,?,?,?,?,?)", (lead_id, self.fingerprint(raw), raw, source, timestamp, timestamp, json.dumps(result), result["draft"]))
                self.event(db, lead_id, "captured", f"Enquiry captured from {source}.")
                self.event(db, lead_id, "processed", f"{result['engine']} extraction. Priority {result['qualification']['priority']}; score {result['qualification']['score']}/100.")
                if result["processing_error"]:
                    self.event(db, lead_id, "fallback", result["processing_error"])
            except sqlite3.IntegrityError:
                duplicate = db.execute("SELECT * FROM leads WHERE fingerprint=?", (self.fingerprint(raw),)).fetchone()
                if duplicate is None:
                    raise
                return self.decode(duplicate), True
        return self.get(lead_id), False

    def get(self, lead_id):
        with self.connection() as db:
            result = self.decode(db.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())
            if result:
                result["events"] = [dict(row) for row in db.execute("SELECT * FROM events WHERE lead_id=? ORDER BY id DESC", (lead_id,))]
            return result

    def list(self):
        with self.connection() as db:
            return [self.decode(row) for row in db.execute("SELECT * FROM leads ORDER BY created_at DESC, id DESC")]

    def update(self, lead_id, version, *, status=None, draft=None, result=None, approve=False, workspace=None, note=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
            if row is None:
                return None
            if row["version"] != version:
                raise Conflict("This enquiry changed in another tab. Refresh it before saving.")
            if row["status"] in ("Qualified", "Archived") and result is not None:
                raise Conflict("Move the enquiry back to Reviewing before reprocessing.")
            final_draft = draft if draft is not None else row["draft"]
            final_status = status or row["status"]
            approved_at = row["approved_at"]
            if result is not None:
                final_draft = result["draft"]
                approved_at = None
                final_status = "Reviewing"
                kind = "facts_corrected" if result["engine"] == "Human reviewed" else "reprocessed"
                self.event(db, lead_id, kind, f"Processed using {result['engine']}; generated a new draft for review.")
                if result["processing_error"]:
                    self.event(db, lead_id, "fallback", result["processing_error"])
            if draft is not None and draft != row["draft"]:
                approved_at = None
                self.event(db, lead_id, "draft_edited", "Reply draft edited. Approval reset.")
            if approve:
                if not final_draft.strip():
                    raise Conflict("Write a reply before approving it.")
                approved_at = now()
                self.event(db, lead_id, "approved", "Reply approved for manual use. No message was sent.")
            if final_status != row["status"]:
                self.event(db, lead_id, "status_changed", f"{row['status']} → {final_status}")
            metadata = json.loads(row["metadata"])
            if workspace is not None:
                for key, new_value in workspace.items():
                    if metadata.get(key) != new_value:
                        labels = {"owner": "Owner", "due_at": "Follow-up", "next_step": "Next step", "tags": "Tags"}
                        self.event(db, lead_id, "workspace_updated", f"{labels[key]}: {new_value or 'cleared'}")
                metadata.update(workspace)
            if note:
                self.event(db, lead_id, "note_added", note)
            db.execute("UPDATE leads SET status=?, draft=?, result=?, approved_at=?, metadata=?, version=version+1, updated_at=? WHERE id=?", (final_status, final_draft, json.dumps(result) if result else row["result"], approved_at, json.dumps(metadata), now(), lead_id))
        return self.get(lead_id)

    def batch(self, items):
        """Check every version before writing; one stale record rolls back everything."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = {}
            for item in items:
                row = db.execute("SELECT * FROM leads WHERE id=?", (item["id"],)).fetchone()
                if row is None or row["version"] != item["version"]:
                    raise Conflict("One or more selected enquiries changed. Refresh and try again; no records were updated.")
                rows[item["id"]] = row
            for item in items:
                row = rows[item["id"]]
                status = item.get("status") or row["status"]
                metadata = json.loads(row["metadata"])
                if item.get("owner") is not None:
                    metadata["owner"] = item["owner"]
                db.execute("UPDATE leads SET status=?, metadata=?, version=version+1, updated_at=? WHERE id=?", (status, json.dumps(metadata), now(), item["id"]))
                self.event(db, item["id"], "bulk_updated", f"Stage: {row['status']} → {status}; owner: {metadata.get('owner', 'Unassigned')}.")
        return [self.get(item["id"]) for item in items]

    def activity(self, limit=60):
        with self.connection() as db:
            return [dict(row) for row in db.execute("SELECT events.*, leads.source FROM events JOIN leads ON leads.id=events.lead_id ORDER BY events.id DESC LIMIT ?", (limit,))]

    def import_many(self, items):
        created, duplicates = [], 0
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            for item in items:
                raw, source, result = item["text"], item["source"], item["result"]
                fingerprint = self.fingerprint(raw)
                if db.execute("SELECT id FROM leads WHERE fingerprint=?", (fingerprint,)).fetchone():
                    duplicates += 1
                    continue
                lead_id, timestamp = uuid.uuid4().hex[:12], now()
                db.execute("INSERT INTO leads(id,fingerprint,raw,source,created_at,updated_at,result,draft) VALUES(?,?,?,?,?,?,?,?)", (lead_id, fingerprint, raw, source, timestamp, timestamp, json.dumps(result), result["draft"]))
                self.event(db, lead_id, "captured", f"Enquiry imported from CSV; source: {source}.")
                self.event(db, lead_id, "processed", f"Local extraction; score {result['qualification']['score']}/100.")
                created.append(lead_id)
        return {"created": len(created), "duplicates": duplicates, "ids": created}
