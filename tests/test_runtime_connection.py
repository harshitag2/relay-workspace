import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import runtime_connection as runtime
from scripts.configure_vapi import SetupError


@pytest.mark.parametrize("name,cwd,command",[("explorer.exe","root",["python.exe","run.py"]),
    ("python.exe","elsewhere",["python.exe","run.py"]),("python.exe","root",["python.exe","another.py"])])
def test_runtime_rejects_other_processes_before_mutating(monkeypatch,name,cwd,command):
    process=SimpleNamespace(name=lambda:name,cwd=lambda:str(runtime.ROOT if cwd=="root" else runtime.ROOT.parent),cmdline=lambda:command)
    monkeypatch.setattr(runtime.psutil,"Process",lambda pid:process)
    with pytest.raises(SetupError):runtime.owned_process(123,"run.py")


def test_runtime_key_is_only_in_child_environment(tmp_path,monkeypatch):
    monkeypatch.setattr(runtime,"ROOT",tmp_path)
    data=tmp_path/"data";data.mkdir();folder=data/"phone-connection";folder.mkdir()
    (folder/"connection.json").write_text(json.dumps({"assistant_id":"assistant-test","gateway_pid":99}))
    with sqlite3.connect(data/"relay.db") as db:db.execute("CREATE TABLE example(id INTEGER)")
    stopped=[]
    operator=SimpleNamespace(environ=lambda:{},terminate=lambda:stopped.append(1),wait=lambda **kw:None)
    receiver=SimpleNamespace(environ=lambda:{"VAPI_ASSISTANT_ID":"assistant-test","VAPI_WEBHOOK_SECRET":"service-secret"})
    monkeypatch.setattr(runtime,"owned_process",lambda pid,script:operator if script=="run.py" else receiver)
    spawned=[]
    def spawn(args,**kwargs):
        spawned.append((args,kwargs));return SimpleNamespace(pid=999)
    monkeypatch.setattr(runtime.subprocess,"Popen",spawn)
    monkeypatch.setattr(runtime.httpx,"get",lambda *a,**kw:SimpleNamespace(json=lambda:{"setup":{"api_key":True,"assistant":True}}))
    assert runtime.connect_runtime(12,"private-test-key","assistant-test")==999
    args,kwargs=spawned[0]
    assert kwargs["env"]["VAPI_API_KEY"]=="private-test-key"
    assert kwargs["env"]["VAPI_WEBHOOK_SECRET"]=="service-secret"
    assert kwargs["env"]["RELAY_VOICE_OUTBOUND_ENABLED"]=="false"
    assert "private-test-key" not in str(args) and stopped==[1]
    for path in data.rglob('*.json'):
        assert "private-test-key" not in path.read_text() and "service-secret" not in path.read_text()
