"""Durable call ledger. Provider delivery and operator approval are separate steps."""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from .store import Conflict, now

PHONE = re.compile(r"\+[1-9]\d{7,14}\Z")
PROVIDER_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
TERMINAL = {"ended", "completed", "failed", "unknown"}
STATUSES = {"queued", "ringing", "in-progress", "forwarding", "ended"}


class VoiceStore:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS voice_calls (
                    id TEXT PRIMARY KEY, provider_id TEXT UNIQUE, direction TEXT NOT NULL,
                    number TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, expires_at TEXT, report_received INTEGER DEFAULT 0,
                    messages TEXT NOT NULL DEFAULT '[]', ended_reason TEXT DEFAULT '',
                    duration REAL, cost REAL, error TEXT DEFAULT '', lead_id TEXT,
                    is_demo INTEGER NOT NULL DEFAULT 0, consent_note TEXT DEFAULT '',
                    FOREIGN KEY(lead_id) REFERENCES leads(id)
                );
                CREATE INDEX IF NOT EXISTS voice_created ON voice_calls(created_at DESC);
            """)
            if "attempted_at" not in {row["name"] for row in db.execute("PRAGMA table_info(voice_calls)")}:
                db.execute("ALTER TABLE voice_calls ADD COLUMN attempted_at TEXT")
            if "transcript_truncated" not in {row["name"] for row in db.execute("PRAGMA table_info(voice_calls)")}:
                db.execute("ALTER TABLE voice_calls ADD COLUMN transcript_truncated INTEGER NOT NULL DEFAULT 0")

    @staticmethod
    def decode(row):
        if row is None:
            return None
        item = dict(row)
        item["messages"] = json.loads(item["messages"])
        item["is_demo"] = bool(item["is_demo"])
        item["report_received"] = bool(item["report_received"])
        return item

    def get(self, call_id):
        with self.store.connection() as db:
            return self.decode(db.execute("SELECT * FROM voice_calls WHERE id=?", (call_id,)).fetchone())

    def list(self):
        with self.store.connection() as db:
            rows = db.execute("SELECT * FROM voice_calls ORDER BY created_at DESC,id DESC LIMIT 100").fetchall()
        return [self.decode(row) for row in rows]

    def prepare(self, number, note):
        call_id = uuid.uuid4().hex
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        with self.store.connection() as db:
            db.execute("INSERT INTO voice_calls(id,direction,number,status,created_at,updated_at,expires_at,consent_note) VALUES(?,?,?,'prepared',?,?,?,?)",
                       (call_id, "outbound", number, now(), now(), expiry, note))
        return self.get(call_id)

    def claim(self, call_id, daily_limit):
        """Consume an approval once, before any network side effect. Never retry ambiguity."""
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM voice_calls WHERE id=?", (call_id,)).fetchone()
            if row is None or row["status"] != "prepared":
                raise Conflict("This request was already used. Refresh the call ledger; do not redial blindly.")
            if row["expires_at"] < now():
                raise Conflict("Call approval expired. Prepare a new request.")
            day = datetime.now(timezone.utc).date().isoformat()
            attempts = db.execute("SELECT COUNT(*) FROM voice_calls WHERE direction='outbound' AND is_demo=0 AND attempted_at>=?", (day,)).fetchone()[0]
            if attempts >= daily_limit:
                raise Conflict("Daily outbound attempt limit reached (UTC day).")
            recent = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
            if db.execute("SELECT 1 FROM voice_calls WHERE number=? AND id!=? AND direction='outbound' AND is_demo=0 AND attempted_at>?", (row["number"], call_id, recent)).fetchone():
                raise Conflict("A call to this number was attempted recently. Check its outcome first.")
            db.execute("UPDATE voice_calls SET status='submitting',updated_at=?,attempted_at=? WHERE id=?", (now(), now(), call_id))
        return self.get(call_id)

    def finish_attempt(self, call_id, provider_id=None, error=""):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM voice_calls WHERE id=?", (call_id,)).fetchone()
            # A report can beat the API response. Preserve the report and its terminal state.
            status = row["status"] if row["status"] != "submitting" else ("queued" if provider_id else "unknown")
            db.execute("UPDATE voice_calls SET provider_id=COALESCE(provider_id,?),status=?,error=?,updated_at=? WHERE id=?",
                       (provider_id, status, error, now(), call_id))
        return self.get(call_id)

    def ingest(self, message, demo=False):
        """Authenticated payload is normalized before storage; duplicate reports are no-ops."""
        call = message["call"]
        provider_id = call["id"]
        report = message["type"] == "end-of-call-report"
        artifact = message.get("artifact") or call.get("artifact") or {}
        artifact = artifact if isinstance(artifact, dict) else {}
        incoming = artifact.get("messages") or artifact.get("messagesOpenAIFormatted") or []
        incoming = incoming if isinstance(incoming, list) else []
        messages = []
        truncated = len(incoming) > 300
        total = 0
        for item in incoming[:300]:
            if not isinstance(item, dict):
                continue
            source_role = item.get("role")
            role = {"bot": "assistant", "assistant": "assistant", "user": "user"}.get(source_role) if isinstance(source_role, str) else None
            text = item.get("message", item.get("content", ""))
            if role and isinstance(text, str) and text.strip():
                truncated = truncated or len(text.strip()) > 4000
                text = text.strip()[:4000]
                total += len(text)
                if total > 24000:
                    truncated = True
                    break
                messages.append({"role": role, "text": text})
        status = "completed" if report else message.get("status", "queued")
        if status not in STATUSES | {"completed"}:
            status = "queued"
        customer = call.get("customer") or {}
        customer = customer if isinstance(customer, dict) else {}
        number = customer.get("number", "")
        number = number if isinstance(number, str) and PHONE.fullmatch(number) else "Withheld"
        direction = "browser" if call.get("type") == "webCall" else "outbound" if call.get("type") == "outboundPhoneCall" else "inbound"
        reason = str(message.get("endedReason", call.get("endedReason", "")))[:240]
        def metric(key):
            val = message.get(key, call.get(key))
            return float(val) if isinstance(val, (int, float)) and 0 <= val <= 100000 else None
        duration = metric("durationSeconds")
        if duration is None:
            try:
                start = datetime.fromisoformat(message.get("startedAt", call.get("startedAt", "" )).replace("Z", "+00:00"))
                end = datetime.fromisoformat(message.get("endedAt", call.get("endedAt", "" )).replace("Z", "+00:00"))
                elapsed = (end - start).total_seconds()
                duration = elapsed if 0 <= elapsed <= 100000 else None
            except (ValueError, TypeError, AttributeError):
                pass
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM voice_calls WHERE provider_id=?", (provider_id,)).fetchone()
            metadata = call.get("metadata") or {}
            relay_id = metadata.get("relayCallId") if isinstance(metadata, dict) else None
            if row is None and isinstance(relay_id, str):
                row = db.execute("SELECT * FROM voice_calls WHERE id=? AND provider_id IS NULL AND direction='outbound' AND status IN ('submitting','unknown')", (relay_id,)).fetchone()
            if row and row["report_received"]:
                return row["id"], True
            call_id = row["id"] if row else uuid.uuid4().hex
            if row is None:
                db.execute("INSERT INTO voice_calls(id,provider_id,direction,number,status,created_at,updated_at,is_demo) VALUES(?,?,?,?,?,?,?,?)",
                           (call_id, provider_id, direction, number, status, now(), now(), int(demo)))
            elif not report and (row["status"] in TERMINAL or ["queued","ringing","in-progress","forwarding","ended"].index(status) < ["queued","ringing","in-progress","forwarding","ended"].index(row["status"] if row["status"] in STATUSES else "queued")):
                return call_id, True
            if report:
                db.execute("UPDATE voice_calls SET provider_id=?,status='completed',report_received=1,messages=?,ended_reason=?,duration=?,cost=?,updated_at=?,transcript_truncated=? WHERE id=?",
                           (provider_id, json.dumps(messages), reason, duration, metric("cost"), now(), int(truncated), call_id))
            else:
                db.execute("UPDATE voice_calls SET provider_id=?,status=?,updated_at=? WHERE id=?", (provider_id, status, now(), call_id))
        return call_id, False

    def link(self, call_id, lead_id):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT lead_id,is_demo FROM voice_calls WHERE id=?", (call_id,)).fetchone()
            if not row["lead_id"]:
                db.execute("UPDATE voice_calls SET lead_id=?,updated_at=? WHERE id=?", (lead_id, now(), call_id))
                self.store.event(db, lead_id, "phone_call_reviewed", f"Operator reviewed {'demo ' if row['is_demo'] else ''}call {call_id[:8]}; customer speech saved as source evidence.")
        return self.get(call_id)
