"""Local credential entry; public readiness is checked before requesting keys."""
import json
from pathlib import Path
import queue
import threading

from scripts.connect_vapi_phone import Connection, Runtime, SetupError, ROOT


def open_window(assistant_id, operator_pid, target_file, reuse_url=None, reuse_pid=None):
    import tkinter as tk
    from tkinter import ttk

    target=json.loads(Path(target_file).read_text())["number"]
    runtime=Runtime(assistant_id,reuse_url=reuse_url,reuse_pid=reuse_pid)
    events=queue.Queue();context={"connection":None,"ready":False,"busy":False,"wired":False}
    window=tk.Tk();window.title("Relay · Webhook & Twilio setup");window.geometry("730x810");window.minsize(680,760)
    frame=ttk.Frame(window,padding=24);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="Connect Relay to Vapi and Twilio",font=("Segoe UI",18,"bold")).pack(anchor="w")
    status=tk.StringVar(value="Checking public HTTPS first. No API key is needed for this check…")
    ttk.Label(frame,textvariable=status,wraplength=665).pack(anchor="w",pady=15)
    fields={}
    def field(name,label,masked=False):
        ttk.Label(frame,text=label).pack(anchor="w",pady=(9,5))
        entry=ttk.Entry(frame,show="•" if masked else "",font=("Segoe UI",11));entry.pack(fill="x");fields[name]=entry
        return entry
    key=field("key","1. Vapi private API key",True);key.configure(state="disabled")
    ttk.Label(frame,text="Keys are kept in runtime memory, not local files or chat.",wraplength=665).pack(anchor="w",pady=(6,10))
    ttk.Separator(frame).pack(fill="x",pady=12)
    ttk.Label(frame,text="2. Import your existing Twilio phone line",font=("Segoe UI",12,"bold")).pack(anchor="w")
    field("sid","Twilio Account SID (starts with AC)")
    field("token","Twilio Auth Token",True)
    field("caller","Your Twilio phone number (with country code, e.g. +1…)")
    ttk.Label(frame,text="Import sends these Twilio credentials to Vapi to connect the existing line.\nIt changes voice routing to Relay, preserves SMS routing and purchases no number.\nAuthorized outgoing test destination: …"+target[-4:],wraplength=665).pack(anchor="w",pady=13)
    detail=tk.StringVar(value="HTTPS readiness check is running.")
    ttk.Label(frame,textvariable=detail,wraplength=665).pack(anchor="w",pady=10)

    def state_file(status_value,**extra):
        (runtime.output/"connection-window.json").write_text(json.dumps({"assistant_id":assistant_id,"status":status_value,**extra},indent=2),encoding="utf-8")

    def threaded(action):
        if context["busy"]:return
        api_key=key.get().strip() if action=="webhook" else ""
        sid=fields["sid"].get().strip();token=fields["token"].get().strip();caller=fields["caller"].get().strip()
        if action=="webhook" and not api_key:
            detail.set("Paste your private Vapi API key first.");return
        if action=="phone" and (not sid or not token or not caller):
            detail.set("Enter the Twilio Account SID, Auth Token and existing Twilio phone number.");return
        context["busy"]=True
        for button in (retry,connect,phone):button.configure(state="disabled")
        if action=="webhook":key.delete(0,tk.END);key.configure(state="disabled")
        if action=="phone":fields["token"].delete(0,tk.END)
        def run():
            try:
                if action=="preflight":
                    state_file("checking_https")
                    if runtime.url:runtime.verify_public(lambda s:events.put(("progress",s)))
                    else:runtime.start(lambda s:events.put(("progress",s)))
                    state_file("https_ready",public_url=runtime.url,gateway_pid=runtime.gateway.pid,tunnel_pid=runtime.tunnel.pid)
                    events.put(("ready",None))
                elif action=="webhook":
                    connection=Connection(assistant_id,api_key);context["connection"]=connection
                    connection.inventory()
                    connection.save(public_receiver_verified=True,gateway_pid=runtime.gateway.pid,tunnel_pid=runtime.tunnel.pid)
                    events.put(("progress","Creating the bearer credential and saving the Vapi webhook…"))
                    connection.wire_webhook(runtime.url,runtime.secret)
                    state_file("webhook_verified",public_url=runtime.url)
                    events.put(("wired",None))
                else:
                    connection=context["connection"]
                    events.put(("progress","Importing your existing Twilio line into Vapi…"))
                    selected=connection.import_twilio(caller,sid,token)
                    connection.route_number(selected["id"])
                    new_pid=runtime.restart_operator(operator_pid,connection.key,selected["id"],target)
                    connection.save(status="connected",operator_pid=new_pid,outbound_configured=True,target_ending=target[-4:])
                    state_file("connected",operator_pid=new_pid)
                    events.put(("connected",None))
            except SetupError as error:
                state_file("needs_attention",action=action,message=str(error))
                events.put(("error",(action,str(error))))
            except Exception as error:
                # Type only: no exception message may accidentally reveal a credential.
                state_file("needs_attention",action=action,error_type=type(error).__name__)
                events.put(("error",(action,"Setup could not finish ("+type(error).__name__+"). No call was placed. Check the dashboard before retrying a provider change.")))
            events.put(("done",None))
        threading.Thread(target=run,daemon=True).start()

    retry=ttk.Button(frame,text="Retry HTTPS check",state="disabled",command=lambda:threaded("preflight"));retry.pack(anchor="w",pady=5)
    connect=ttk.Button(frame,text="Connect webhook",state="disabled",command=lambda:threaded("webhook"));connect.pack(anchor="w",pady=6)
    phone=ttk.Button(frame,text="Import Twilio & connect phone",state="disabled",command=lambda:threaded("phone"));phone.pack(anchor="w",pady=6)
    def poll():
        while not events.empty():
            kind,value=events.get()
            if kind=="progress":status.set(value)
            elif kind=="ready":
                context["ready"]=True;key.configure(state="normal");connect.configure(state="normal")
                status.set("HTTPS verified: health 200, unauthorized request rejected, authenticated check accepted.")
                detail.set("Now paste your Vapi private key and choose Connect webhook. Then enter Twilio details below.")
            elif kind=="wired":
                context["wired"]=True;phone.configure(state="normal")
                status.set("Vapi webhook saved and verified. Next: import your existing Twilio phone line.")
                detail.set("Fill the Twilio fields and choose Import Twilio & connect phone. No call will be placed by this button.")
            elif kind=="connected":
                status.set("Webhook and Twilio line connected and verified.")
                detail.set("Relay is ready for the one outgoing test to …"+target[-4:]+". No call has been placed by setup.")
            elif kind=="error":
                action,message=value;status.set(message)
                if action=="preflight":retry.configure(state="normal")
                elif action=="webhook":detail.set("Check Vapi's saved server settings before retrying. The key remains in this window's runtime for diagnostics.")
            elif kind=="done":context["busy"]=False
        window.after(200,poll)
    poll();window.after(100,lambda:threaded("preflight"));window.mainloop()
