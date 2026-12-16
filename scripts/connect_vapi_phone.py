"""One-session phone/webhook connector. Credentials stay in process memory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.configure_vapi import SetupError

TOKEN = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
PUBLIC = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\Z")
IMPORTED = {"twilio", "telnyx", "vonage", "byo-phone-number"}
TUNNEL_SHA = "d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba"


class Connection:
    def __init__(self, assistant_id, key, output=None, transport=None):
        if not TOKEN.fullmatch(assistant_id) or not key.strip():
            raise SetupError("A valid assistant ID and private key are required.")
        self.assistant_id, self.key = assistant_id, key.strip()
        self.output = Path(output) if output else ROOT / "data" / "phone-connection"
        self.output.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(base_url="https://api.vapi.ai", timeout=25, transport=transport,
                                   headers={"Authorization": f"Bearer {self.key}"})
        self.receipt = {"assistant_id":assistant_id,"status":"starting","calls_placed":0,"api_key_stored":False}
        self.numbers = []
        self.save()

    def save(self, **values):
        self.receipt.update(values)
        path = self.output / "connection.json"
        temporary = self.output / "connection.tmp"
        temporary.write_text(json.dumps(self.receipt, indent=2), encoding="utf-8")
        for attempt in range(6):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if attempt==5:raise
                time.sleep(.04*(attempt+1))

    def api(self, method, route, body=None):
        try:
            response = self.client.request(method, route, json=body) if body is not None else self.client.request(method, route)
        except httpx.HTTPError:
            self.save(status="needs_provider_check",stage=route.split('/')[1])
            raise SetupError("Provider request failed. No automatic retry was made. Check Vapi before retrying a change.")
        if not response.is_success:
            self.save(status="provider_error",http_status=response.status_code,stage=route.split('/')[1])
            raise SetupError(f"Vapi returned HTTP {response.status_code}. Check the account/key and retry only after reviewing Vapi.")
        try:
            return response.json()
        except ValueError:
            raise SetupError("Unexpected provider response. Check Vapi before retrying.")

    def inventory(self):
        assistant = self.api("GET", f"/assistant/{self.assistant_id}")
        if not isinstance(assistant, dict) or assistant.get("id") != self.assistant_id:
            raise SetupError("Assistant does not match this account.")
        if not (self.output/"previous-webhook.json").exists():
            prior=assistant.get("server") or {}
            (self.output/"previous-webhook.json").write_text(json.dumps({"server":{k:prior.get(k) for k in ("url","credentialId","timeoutSeconds")},"serverMessages":assistant.get("serverMessages")},indent=2),encoding="utf-8")
        result = self.api("GET", "/phone-number")
        if not isinstance(result, list):
            raise SetupError("Unexpected phone-number list.")
        self.numbers = [n for n in result if isinstance(n, dict) and isinstance(n.get("id"), str) and TOKEN.fullmatch(n["id"])]
        self.save(status="inventory_loaded",numbers=[{"id":n["id"],"provider":n.get("provider"),"status":n.get("status"),
                  "number_ending":str(n.get("number", ""))[-4:],"assigned_to_relay":n.get("assistantId")==self.assistant_id,
                  "outbound_candidate":n.get("provider") in IMPORTED and n.get("status") in (None,"active")} for n in self.numbers])
        return assistant

    def wire_webhook(self, public_url, secret):
        if not PUBLIC.fullmatch(public_url) or len(secret) < 32:
            raise SetupError("Invalid verified tunnel URL or webhook secret.")
        self.save(status="creating_webhook_credential",webhook_url=public_url+"/vapi/webhook")
        credential = self.api("POST", "/credential", {"provider":"custom-credential", "name":"Relay webhook "+self.assistant_id[:8]+" "+secrets.token_hex(3),
            "authenticationPlan":{"type":"bearer","token":secret,"headerName":"Authorization","bearerPrefixEnabled":True}})
        credential_id = credential.get("id") if isinstance(credential, dict) else None
        if not isinstance(credential_id, str) or not TOKEN.fullmatch(credential_id):
            raise SetupError("Credential creation was not verified. Check Vapi; do not create duplicates blindly.")
        self.save(credential_id=credential_id,status="saving_webhook")
        server = {"url":public_url+"/vapi/webhook","credentialId":credential_id,"timeoutSeconds":20}
        self.api("PATCH", f"/assistant/{self.assistant_id}", {"server":server,"serverMessages":["status-update","end-of-call-report"]})
        saved = self.api("GET", f"/assistant/{self.assistant_id}")
        actual = saved.get("server", {}) if isinstance(saved, dict) else {}
        if actual.get("url")!=server["url"] or actual.get("credentialId")!=credential_id or not {"status-update","end-of-call-report"}.issubset(set(saved.get("serverMessages", []))):
            raise SetupError("Saved webhook could not be verified. Check Vapi before making a call.")
        self.save(status="webhook_verified",webhook_saved=True)

    def route_number(self, number_id):
        selected = next((n for n in self.numbers if n["id"]==number_id), None)
        if not selected or selected.get("provider") not in IMPORTED or selected.get("status") not in (None,"active"):
            raise SetupError("Outgoing testing needs an active imported carrier number. Free Vapi numbers are inbound-only.")
        self.api("PATCH", f"/phone-number/{number_id}", {"assistantId":self.assistant_id})
        saved = self.api("GET", f"/phone-number/{number_id}")
        if not isinstance(saved, dict) or saved.get("assistantId")!=self.assistant_id or saved.get("id")!=number_id:
            raise SetupError("Phone routing could not be verified.")
        self.save(status="number_routed",phone_number_id=number_id,caller_number_ending=str(selected.get("number", ""))[-4:])
        return selected

    def import_twilio(self, number, account_sid, auth_token):
        from relay.voice_store import PHONE
        if not PHONE.fullmatch(number) or not re.fullmatch(r"AC[0-9a-fA-F]{32}",account_sid) or not auth_token.strip():
            raise SetupError("Enter the existing Twilio phone number, Account SID (AC…) and Auth Token.")
        existing=next((n for n in self.numbers if n.get("number")==number),None)
        if existing:
            return existing
        self.save(status="importing_existing_twilio_number")
        imported=self.api("POST","/phone-number",{"provider":"twilio","number":number,"twilioAccountSid":account_sid,
            "twilioAuthToken":auth_token.strip(),"assistantId":self.assistant_id,"name":"Relay phone line","smsEnabled":False})
        if not isinstance(imported,dict) or not isinstance(imported.get("id"),str) or not TOKEN.fullmatch(imported["id"]):
            raise SetupError("Twilio import could not be verified. Check Vapi before retrying; no call was placed.")
        self.inventory()
        selected=next((n for n in self.numbers if n.get("id")==imported["id"] and n.get("number")==number and n.get("provider")=="twilio"),None)
        if not selected:
            raise SetupError("The imported Twilio phone number was not found on read-back.")
        return selected


class Runtime:
    def __init__(self, assistant_id, output=None, reuse_url=None, reuse_pid=None):
        self.output = Path(output) if output else ROOT / "data" / "phone-connection"
        self.output.mkdir(parents=True, exist_ok=True)
        self.secret = secrets.token_urlsafe(48)
        self.assistant_id = assistant_id
        self.gateway = self.tunnel = None
        self.url = None
        self.reuse_url,self.reuse_pid=reuse_url,reuse_pid

    def start(self, progress):
        import psutil
        if any(connection.status==psutil.CONN_LISTEN and connection.laddr.port==8002 for connection in psutil.net_connections(kind="tcp") if connection.laddr):
            raise SetupError("Port 8002 is already in use. Do not replace an unknown receiver.")
        env = {**os.environ,"VAPI_ASSISTANT_ID":self.assistant_id,"VAPI_WEBHOOK_SECRET":self.secret,"RELAY_DB":str(ROOT/"data"/"relay.db")}
        env.pop("VAPI_API_KEY",None)
        binary = ROOT / "data" / "bin" / "cloudflared.exe"
        if not binary.is_file() or hashlib.sha256(binary.read_bytes()).hexdigest()!=TUNNEL_SHA:
            raise SetupError("The verified Cloudflare tunnel executable is unavailable.")
        self.gateway = subprocess.Popen([sys.executable,str(ROOT/"run_voice.py")],cwd=ROOT,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
            stdout=(self.output/"receiver.out.log").open("w"),stderr=(self.output/"receiver.err.log").open("w"))
        for _ in range(50):
            try:
                if httpx.get("http://127.0.0.1:8002/health",timeout=2).status_code==200:
                    break
            except httpx.HTTPError:
                pass
            if self.gateway.poll() is not None:
                raise SetupError("The local receiver did not start.")
            time.sleep(.2)
        else:
            raise SetupError("The local receiver did not become ready.")
        progress("Starting a temporary HTTPS tunnel to the restricted receiver…")
        if self.reuse_url:
            import psutil
            candidate=psutil.Process(self.reuse_pid)
            command=candidate.cmdline()
            if not PUBLIC.fullmatch(self.reuse_url) or candidate.name().lower()!="cloudflared.exe" or "http://127.0.0.1:8002" not in command:
                raise SetupError("Existing tunnel identity could not be verified.")
            self.tunnel=candidate
            self.url=self.reuse_url
            return self.verify_public(progress)
        log = self.output / "tunnel.log"
        self.tunnel = subprocess.Popen([str(binary),"tunnel","--url","http://127.0.0.1:8002","--no-autoupdate","--protocol","http2"],cwd=ROOT,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),stdout=log.open("w"),stderr=subprocess.STDOUT)
        for _ in range(100):
            text=log.read_text(encoding="utf-8",errors="replace") if log.exists() else ""
            match=re.search(r"https://[a-z0-9-]+\.trycloudflare\.com",text)
            if match:
                self.url=match[0]
                break
            if self.tunnel.poll() is not None:
                raise SetupError("The temporary HTTPS tunnel could not start.")
            time.sleep(.4)
        if not self.url:
            raise SetupError("The temporary HTTPS URL was not received.")
        return self.verify_public(progress)

    def verify_public(self, progress, attempts=120):
        progress("Verifying public HTTPS reachability and authentication…")
        probe={"public_url":self.url,"status":"checking"}
        for attempt in range(attempts):
            try:
                with httpx.Client(timeout=8) as client:
                    health=client.get(self.url+"/health")
                    denied=client.post(self.url+"/vapi/webhook",json={})
                    accepted=client.post(self.url+"/vapi/webhook",headers={"Authorization":f"Bearer {self.secret}"},json={"message":{"type":"relay-connection-check"}})
                probe.update(attempt=attempt+1,health=health.status_code,unauthenticated=denied.status_code,authenticated=accepted.status_code)
                if health.status_code==200 and denied.status_code==401 and accepted.status_code==200 and accepted.json().get("ignored") is True:
                    probe["status"]="verified"
                    (self.output/"public-probe.json").write_text(json.dumps(probe,indent=2),encoding="utf-8")
                    return self.url
            except (httpx.HTTPError,ValueError) as error:
                probe.update(attempt=attempt+1,error_type=type(error).__name__)
            (self.output/"public-probe.json").write_text(json.dumps(probe,indent=2),encoding="utf-8")
            if attempt%5==0:progress(f"Waiting for public HTTPS/DNS readiness… check {attempt+1}/{attempts}")
            time.sleep(1)
        raise SetupError("The public receiver could not be verified; no provider webhook was changed.")

    def restart_operator(self, pid, key, number_id, target):
        import psutil
        from relay.voice_store import PHONE
        if not PHONE.fullmatch(target):
            raise SetupError("A valid authorized E.164 test destination is required.")
        process=psutil.Process(pid)
        command=process.cmdline()
        if process.name().lower() not in {"python.exe","pythonw.exe"} or Path(process.cwd()).resolve()!=ROOT.resolve() or not any(Path(arg).name=="run.py" for arg in command[1:]):
            raise SetupError("The current Relay process could not be identified safely.")
        with sqlite3.connect(ROOT/"data"/"relay.db") as source, sqlite3.connect(self.output/("pre-connect-"+str(int(time.time()))+".db")) as backup:
            source.backup(backup)
        process.terminate()
        process.wait(timeout=8)
        env={**os.environ,"VAPI_API_KEY":key,"VAPI_ASSISTANT_ID":self.assistant_id,"VAPI_PHONE_NUMBER_ID":number_id,
             "VAPI_WEBHOOK_SECRET":self.secret,"RELAY_VOICE_OUTBOUND_ENABLED":"true","RELAY_VOICE_ALLOWED_NUMBERS":target,
             "RELAY_DB":str(ROOT/"data"/"relay.db")}
        child=subprocess.Popen([sys.executable,str(ROOT/"run.py")],cwd=ROOT,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
            stdout=(ROOT/"data"/"server.out.log").open("w"),stderr=(ROOT/"data"/"server.err.log").open("w"))
        for _ in range(50):
            try:
                cfg=httpx.get("http://127.0.0.1:8000/api/voice",timeout=2).json()["setup"]
                if cfg["api_key"] and cfg["assistant"] and cfg["phone_number"] and cfg["webhook_secret"] and cfg["outbound_enabled"]:
                    return child.pid
            except (httpx.HTTPError,ValueError,KeyError):
                pass
            time.sleep(.2)
        raise SetupError("Relay restarted but did not pass the connection check. No call was placed.")


def gui(assistant_id, operator_pid, target_file):
    import tkinter as tk
    from tkinter import ttk
    target=json.loads(Path(target_file).read_text())["number"]
    window=tk.Tk();window.title("Relay · Phone & webhook connection");window.geometry("710x680");window.minsize(650,650)
    frame=ttk.Frame(window,padding=25);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="Connect your phone line and Relay",font=("Segoe UI",18,"bold")).pack(anchor="w")
    ttk.Label(frame,text="Private key stays in runtime memory. It is not written to a file.\nOnly the authenticated receiver will be exposed over HTTPS.",wraplength=650).pack(anchor="w",pady=14)
    ttk.Label(frame,text="Private Vapi API key").pack(anchor="w")
    key_entry=ttk.Entry(frame,show="•",font=("Segoe UI",12));key_entry.pack(fill="x",pady=(8,12))
    status=tk.StringVar(value="Enter the key again; the previous setup intentionally did not save it.")
    ttk.Label(frame,textvariable=status,wraplength=650).pack(anchor="w",pady=12)
    updates=queue.Queue();context={"connection":None,"runtime":None,"busy":False};choices={}
    ttk.Label(frame,text="Outgoing caller number (must be an imported carrier number)").pack(anchor="w",pady=(15,6))
    choice=ttk.Combobox(frame,state="disabled");choice.pack(fill="x")
    ttk.Label(frame,text="Authorized test destination: …"+target[-4:]+"\nThis setup step does not place a call. No phone numbers are purchased.",wraplength=650).pack(anchor="w",pady=14)

    def worker(action):
        if context["busy"]:return
        key=key_entry.get().strip()
        if action=="connect" and not key:
            status.set("Please enter the private Vapi API key.");return
        context["busy"]=True;connect_button.configure(state="disabled");route_button.configure(state="disabled")
        if action=="connect":key_entry.delete(0,tk.END);key_entry.configure(state="disabled")
        selected=choices.get(choice.get())
        def run():
            try:
                if action=="connect":
                    connection=Connection(assistant_id,key);context["connection"]=connection
                    updates.put(("status","Checking the account and its phone-number inventory…"))
                    connection.inventory()
                    runtime=Runtime(assistant_id);context["runtime"]=runtime
                    url=runtime.start(lambda text:updates.put(("status",text)))
                    connection.save(public_receiver_verified=True,gateway_pid=runtime.gateway.pid,tunnel_pid=runtime.tunnel.pid)
                    updates.put(("status","Saving authenticated webhook configuration in Vapi…"))
                    connection.wire_webhook(url,runtime.secret)
                    updates.put(("numbers",connection.numbers))
                elif action=="refresh":
                    connection=context["connection"]
                    connection.inventory()
                    updates.put(("numbers",connection.numbers))
                else:
                    if not selected:raise SetupError("Choose an imported phone number first.")
                    connection=context["connection"];runtime=context["runtime"]
                    connection.route_number(selected["id"])
                    new_pid=runtime.restart_operator(operator_pid,connection.key,selected["id"],target)
                    connection.save(status="connected",operator_pid=new_pid,outbound_configured=True,target_ending=target[-4:])
                    updates.put(("status","Phone route and webhook verified. Relay is ready for the authorized outgoing test. No call has been placed yet."))
                updates.put(("done",None))
            except SetupError as error:
                updates.put(("error",str(error)))
            except Exception:
                updates.put(("error","Connection could not finish. Check the connection status before retrying; no call was placed."))
        threading.Thread(target=run,daemon=True).start()

    connect_button=ttk.Button(frame,text="Connect account & webhook",command=lambda:worker("connect"));connect_button.pack(anchor="w",pady=8)
    refresh_button=ttk.Button(frame,text="Reload phone numbers",state="disabled",command=lambda:worker("refresh"));refresh_button.pack(anchor="w",pady=4)
    route_button=ttk.Button(frame,text="Connect selected phone line",state="disabled",command=lambda:worker("route"));route_button.pack(anchor="w",pady=8)
    def poll():
        while not updates.empty():
            kind,value=updates.get()
            if kind in ("status","error"):status.set(value)
            if kind=="numbers":
                refresh_button.configure(state="normal");choices.clear()
                eligible=[n for n in value if n.get("provider") in IMPORTED and n.get("status") in (None,"active")]
                for number in eligible:
                    label=f"{number.get('number','Unknown')} · {number.get('provider')} · {'Relay' if number.get('assistantId')==assistant_id else 'unassigned' if not number.get('assistantId') else 'assigned to another assistant'}"
                    choices[label]=number
                choice.configure(values=list(choices),state="readonly" if eligible else "disabled")
                if eligible:
                    choice.current(0);route_button.configure(state="normal")
                    status.set("Webhook saved and verified. Select the imported caller number, then connect the phone line.")
                else:
                    context["connection"].save(status="webhook_connected_no_outbound_number",outbound_configured=False)
                    status.set("Webhook connected and verified. No active imported outgoing number exists in this account. Import a Twilio/Telnyx number in Vapi, then load the list again. Free Vapi numbers are inbound-only.")
            if kind in ("done","error"):
                context["busy"]=False
                if kind=="error" and context["connection"] is None:
                    key_entry.configure(state="normal");connect_button.configure(state="normal")
        window.after(200,poll)
    poll();key_entry.focus_set();window.mainloop()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assistant-id",required=True);parser.add_argument("--operator-pid",type=int,required=True);parser.add_argument("--target-file",required=True)
    parser.add_argument("--reuse-tunnel-url");parser.add_argument("--reuse-tunnel-pid",type=int)
    args=parser.parse_args()
    from scripts.phone_connection_window import open_window
    open_window(args.assistant_id,args.operator_pid,args.target_file,args.reuse_tunnel_url,args.reuse_tunnel_pid)
