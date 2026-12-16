"""Keep the entered key in the identified local Relay process, never in a file."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import httpx
import psutil

from scripts.configure_vapi import ROOT, SetupError


def owned_process(pid, script):
    process = psutil.Process(pid)
    if process.name().lower() not in {"python.exe","pythonw.exe"} or Path(process.cwd()).resolve()!=ROOT.resolve() or not any(Path(arg).name==script for arg in process.cmdline()[1:]):
        raise SetupError("The expected Relay process could not be identified safely.")
    return process


def connect_runtime(pid, key, assistant_id):
    process=owned_process(pid,"run.py")
    env=process.environ()
    env.update(VAPI_API_KEY=key,VAPI_ASSISTANT_ID=assistant_id,RELAY_DB=str(ROOT/"data/relay.db"))
    receipt_path=ROOT/"data/phone-connection/connection.json"
    receipt=json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
    if receipt.get("assistant_id")==assistant_id and receipt.get("gateway_pid"):
        receiver=owned_process(receipt["gateway_pid"],"run_voice.py")
        receiver_env=receiver.environ()
        if receiver_env.get("VAPI_ASSISTANT_ID")==assistant_id:
            env["VAPI_WEBHOOK_SECRET"]=receiver_env.get("VAPI_WEBHOOK_SECRET","")
    if not env.get("VAPI_PHONE_NUMBER_ID"):
        env["RELAY_VOICE_OUTBOUND_ENABLED"]="false"
    output=ROOT/"data/vapi-setup";output.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(ROOT/"data/relay.db") as source,sqlite3.connect(output/("pre-runtime-"+str(int(time.time()))+".db")) as backup:
        source.backup(backup)
    process.terminate();process.wait(timeout=8)
    child=subprocess.Popen([sys.executable,str(ROOT/"run.py")],cwd=ROOT,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
        stdout=(ROOT/"data/server.out.log").open("a"),stderr=(ROOT/"data/server.err.log").open("a"))
    for _ in range(50):
        try:
            setup=httpx.get("http://127.0.0.1:8000/api/voice",timeout=2).json()["setup"]
            if setup["api_key"] and setup["assistant"]:
                if receipt:
                    receipt.update(operator_pid=child.pid)
                    receipt_path.write_text(json.dumps(receipt,indent=2))
                return child.pid
        except (httpx.HTTPError,ValueError,KeyError):pass
        time.sleep(.2)
    raise SetupError("The prompt was saved, but the local runtime did not become ready. No call was placed.")
