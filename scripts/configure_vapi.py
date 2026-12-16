"""Configure an existing Vapi assistant using a locally entered, masked API key.

No phone-number provisioning or calls. Does not persist the supplied API key.
"""
import argparse
from datetime import datetime, timezone
import getpass
import hashlib
import json
from pathlib import Path
import re
import threading
import sys

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
FIELDS = ("name", "firstMessage", "firstMessageMode", "maxDurationSeconds", "serverMessages", "artifactPlan", "model")


class SetupError(Exception):
    """A safe, user-visible error. Never include raw provider bodies or credentials."""


def template():
    return json.loads((ROOT / "docs" / "voice-assistant.json").read_text(encoding="utf-8"))


def redact(value):
    if isinstance(value, dict):
        return {k: ("[redacted]" if any(part in k.lower() for part in ("key", "secret", "token", "authorization", "password", "credential", "headers")) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def configure(assistant_id, api_key, output_dir=None, transport=None):
    if not ID.fullmatch(assistant_id):
        raise SetupError("Invalid assistant ID.")
    if not api_key.strip():
        raise SetupError("Enter your private Vapi API key.")
    output = Path(output_dir) if output_dir else ROOT / "data" / "vapi-setup"
    output.mkdir(parents=True, exist_ok=True)
    url = f"https://api.vapi.ai/assistant/{assistant_id}"
    patch = template()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    receipt_path = output / f"{timestamp}-receipt.json"
    receipt = {"assistant_id": assistant_id, "status": "pending", "calls_placed": 0,
               "voice_and_transcriber": "existing settings preserved", "api_key_stored": False,
               "prompt_sha256":hashlib.sha256(patch["model"]["messages"][0]["content"].encode()).hexdigest()}

    def save():
        receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    def decode(response, expected_id):
        if response.status_code in (401, 403):
            raise SetupError("Vapi rejected access. Check that this is a private API key from the assistant's organization.")
        if not response.is_success:
            raise SetupError(f"Vapi returned HTTP {response.status_code}. Check the assistant in the dashboard before retrying.")
        try:
            body = response.json()
            if not isinstance(body, dict) or body.get("id") != expected_id:
                raise ValueError()
            return body
        except (ValueError, TypeError):
            raise SetupError("Vapi returned an unexpected assistant response. Check the dashboard before retrying.")

    try:
        with httpx.Client(timeout=25, transport=transport, headers={"Authorization": f"Bearer {api_key.strip()}"}) as client:
            before = decode(client.get(url), assistant_id)
            snapshot = {key: before.get(key) for key in FIELDS}
            (output / f"{timestamp}-previous-settings-redacted.json").write_text(json.dumps(redact(snapshot), indent=2), encoding="utf-8")
            # Preserve unrelated artifact settings; do not enable audio recording.
            prior_artifacts = before.get("artifactPlan") if isinstance(before.get("artifactPlan"), dict) else {}
            prior_transcript = prior_artifacts.get("transcriptPlan") if isinstance(prior_artifacts.get("transcriptPlan"), dict) else {}
            patch["artifactPlan"] = {**prior_artifacts, "recordingEnabled": False,
                                     "transcriptPlan": {**prior_transcript, "enabled": True}}
            current = decode(client.get(url), assistant_id)
            if current.get("updatedAt") != before.get("updatedAt"):
                raise SetupError("Assistant changed while loading. Close other edits and run setup again.")
            receipt["status"] = "applying"
            save()
            # Exactly one PATCH. A network failure may mean it saved; no automatic retry.
            decode(client.patch(url, json=patch), assistant_id)
            saved = decode(client.get(url), assistant_id)
            for key in ("name", "firstMessage", "firstMessageMode", "maxDurationSeconds", "serverMessages"):
                if saved.get(key) != patch[key]:
                    raise SetupError("Saved settings could not be verified. Inspect the assistant in Vapi before retrying.")
            for key in ("provider", "model", "messages"):
                if (saved.get("model") or {}).get(key) != patch["model"][key]:
                    raise SetupError("Saved model or instructions differ. Inspect the assistant in Vapi before retrying.")
            artifacts = saved.get("artifactPlan") or {}
            if artifacts.get("recordingEnabled") is not False or (artifacts.get("transcriptPlan") or {}).get("enabled") is not True:
                raise SetupError("Transcript/recording settings could not be verified. Inspect Vapi before retrying.")
            if any(saved.get(key) != before.get(key) for key in ("voice", "transcriber", "server")):
                raise SetupError("An unrelated setting changed while configuring. Inspect the assistant in Vapi.")
            receipt.update(status="verified", assistant_name=saved["name"], model=patch["model"]["model"],
                           first_message=saved["firstMessage"], max_duration_seconds=300,
                           recording_enabled=False, transcript_enabled=True,
                           dashboard_url=f"https://dashboard.vapi.ai/assistants/{assistant_id}")
            save()
            return {**receipt, "receipt_path": str(receipt_path)}
    except (httpx.HTTPError, UnicodeError):
        receipt["status"] = "needs_dashboard_check" if receipt["status"] == "applying" else "connection_failed"
        save()
        raise SetupError("Connection failed. If saving had started, the update may have succeeded. Check Vapi before retrying; setup did not retry automatically.")
    except SetupError:
        receipt["status"] = "needs_dashboard_check" if receipt["status"] == "applying" else "not_applied"
        save()
        raise


def gui(assistant_id, operator_pid=None):
    import tkinter as tk
    from tkinter import ttk

    window = tk.Tk()
    window.title("Relay · Update voice intake" if operator_pid else "Relay · Connect Vapi assistant")
    window.geometry("620x510")
    window.minsize(580, 490)
    window.configure(bg="#f7f7f3")
    frame = ttk.Frame(window, padding=26)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Update name & contact collection", font=("Segoe UI", 17, "bold")).pack(anchor="w")
    ttk.Label(frame, text=f"Assistant: {assistant_id}", font=("Segoe UI", 9)).pack(anchor="w", pady=(12, 8))
    ttk.Label(frame, text="Enter a private Vapi API key here, on your computer.\nThe key is masked and is not written to a file or chat.", wraplength=530).pack(anchor="w", pady=(0, 17))
    ttk.Label(frame, text="Private Vapi API key").pack(anchor="w")
    entry = ttk.Entry(frame, show="•", font=("Segoe UI", 12))
    entry.pack(fill="x", pady=(7, 16))
    ttk.Label(frame, text="Collects name and one confirmed email or phone before the project brief.\nKeeps the current voice, transcriber and webhook. Does not place a call.", wraplength=550).pack(anchor="w")
    keep_connected=tk.BooleanVar(value=bool(operator_pid))
    if operator_pid:
        ttk.Checkbutton(frame,text="Keep Relay connected until it closes (key in memory only)",variable=keep_connected).pack(anchor="w",pady=(12,0))
    status = tk.StringVar(value="Ready. Paste your key, then configure.")
    ttk.Label(frame, textvariable=status, wraplength=530).pack(anchor="w", pady=(18, 12))
    pending = []
    busy = False

    def apply():
        nonlocal busy
        if busy:
            return
        key = entry.get().strip()
        if not key:
            status.set("Please enter your private Vapi API key.")
            return
        busy = True
        entry.delete(0, tk.END)
        entry.configure(state="disabled")
        button.configure(state="disabled")
        connect_session=bool(operator_pid and keep_connected.get())
        status.set("Connecting to Vapi, applying settings, and verifying…")
        def worker():
            try:
                result = configure(assistant_id, key)
                if connect_session:
                    from scripts.runtime_connection import connect_runtime
                    new_pid=connect_runtime(operator_pid,key,assistant_id)
                    result.update(runtime_connected=True,operator_pid=new_pid,runtime_key_storage="process_environment_only")
                    Path(result["receipt_path"]).write_text(json.dumps({k:v for k,v in result.items() if k!="receipt_path"},indent=2),encoding="utf-8")
                pending.append((True, result))
            except SetupError as error:
                pending.append((False, str(error)))
            except Exception:
                pending.append((False, "Setup could not finish. Check the assistant in Vapi before retrying."))
        threading.Thread(target=worker, daemon=True).start()

    def poll():
        nonlocal busy
        if pending:
            ok, value = pending.pop(0)
            busy = False
            if ok:
                status.set("Saved and verified in Vapi. Refresh the assistant tab before testing.\nThe new call should collect name and one follow-up contact.")
                button.configure(text="Configured ✓", state="disabled")
            else:
                status.set(value)
                entry.configure(state="normal")
                button.configure(state="normal")
        window.after(250, poll)

    button = ttk.Button(frame, text="Configure assistant", command=apply)
    button.pack(anchor="w", pady=(3, 0))
    entry.focus_set()
    poll()
    window.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assistant-id", required=True)
    parser.add_argument("--gui", action="store_true", help="Show a local masked-key setup window")
    parser.add_argument("--plan", action="store_true", help="Print configuration without credentials or network requests")
    parser.add_argument("--operator-pid",type=int,help="Offer memory-only connection to the identified local Relay process")
    args = parser.parse_args()
    if not ID.fullmatch(args.assistant_id):
        parser.error("Invalid assistant ID")
    if args.plan:
        print(json.dumps(template(), indent=2))
    elif args.gui:
        gui(args.assistant_id,args.operator_pid)
    else:
        key = getpass.getpass("Private Vapi API key (hidden; not saved): ")
        try:
            result = configure(args.assistant_id, key)
        except SetupError as error:
            parser.exit(1, str(error) + "\n")
        print(f"Assistant saved and verified. Receipt: {result['receipt_path']}")


if __name__ == "__main__":
    main()
