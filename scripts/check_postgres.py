"""Fail deployment early if the real Postgres repository contract does not work.

All writes use a fresh probe-only schema, which is removed before the app starts.
No customer records, live calls or provider APIs are touched.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import psycopg
from psycopg import sql
from fastapi.testclient import TestClient
from relay.demo import SCENARIOS
from relay.engine import process
from relay.enterprise_store import EnterpriseStore
from relay.store import Conflict, Store
from relay.voice_gateway import create_gateway
from relay.voice_store import VoiceStore


def check():
    url = os.environ['DATABASE_URL']
    schema = 'relay_probe_' + uuid.uuid4().hex
    previous = {key:os.environ.get(key) for key in ('RELAY_PG_SCHEMA','VAPI_ASSISTANT_ID','VAPI_WEBHOOK_SECRET')}
    assistant = str(uuid.uuid4())
    os.environ.update(RELAY_PG_SCHEMA=schema, VAPI_ASSISTANT_ID=assistant, VAPI_WEBHOOK_SECRET='probe-only-webhook-secret-with-at-least-32-characters')
    checks = []
    with psycopg.connect(url, connect_timeout=10, sslmode='require', autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        try:
            store = Store(url); enterprise = EnterpriseStore(store); ledger = VoiceStore(store)
            assert enterprise.policy()['revision']==1
            checks.append('schema initialization and preset idempotency')
            first, duplicate = store.create(SCENARIOS[0]['text'],'Website',process(SCENARIOS[0]['text']))
            assert not duplicate and store.get(first['id'])['events']
            again, duplicate = store.create(SCENARIOS[0]['text'],'Website',process(SCENARIOS[0]['text']))
            assert duplicate and first['id']==again['id']
            checks.append('capture, grounded facts, audit and duplicate recovery')
            store.update(first['id'],first['version'],status='Reviewing')
            try:store.update(first['id'],first['version'],status='Archived')
            except Conflict:pass
            else:raise AssertionError('Stale update was accepted')
            checks.append('optimistic version conflict')
            second,_=store.create(SCENARIOS[1]['text'],'Email',process(SCENARIOS[1]['text']))
            current=store.get(first['id'])
            try:store.batch([{'id':current['id'],'version':current['version'],'status':'Archived'}, {'id':second['id'],'version':999,'status':'Archived'}])
            except Conflict:pass
            else:raise AssertionError('Stale batch was accepted')
            assert store.get(first['id'])['status']=='Reviewing'
            checks.append('atomic batch rollback')
            raw="I'm Alex Morgan. Email alex@example.com. I need a website for O'Reilly; budget INR 30000, in 4 weeks."
            result=process(raw)
            with ThreadPoolExecutor(max_workers=2) as pool:
                duplicates=list(pool.map(lambda _:store.create(raw,'Manual',result)[1],range(2)))
            assert sorted(duplicates)==[False,True]
            checks.append('concurrent duplicate inserts preserve one lead')
            current=store.get(first['id'])
            def update(_):
                try:store.update(first['id'],current['version'],status='Qualified');return True
                except Conflict:return False
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(update,range(2)))==[False,True]
            checks.append('concurrent writer lock preserves version checks')
            messages=[{'role':'assistant','message':'May I have your full name?'}, {'role':'user','message':'Alex Morgan'},
                {'role':'assistant','message':'What email address should our team use?'},{'role':'user','message':'alex at example dot com'},
                {'role':'assistant','message':'Your email is alex@example.com. Is that correct?'},{'role':'user','message':'Yes.'},
                {'role':'assistant','message':'What would you like to build?'},{'role':'user','message':'I need a website. Budget 30,000 INR, ready in 4 weeks.'}]
            payload={'message':{'type':'end-of-call-report','call':{'id':str(uuid.uuid4()),'assistantId':assistant,'type':'webCall'},'artifact':{'messages':messages},'endedReason':'customer-ended-call'}}
            with TestClient(create_gateway(url)) as client:
                headers={'Authorization':'Bearer '+os.environ['VAPI_WEBHOOK_SECRET']}
                assert client.post('/vapi/webhook',json=payload).status_code==401
                assert client.post('/vapi/webhook',json=payload,headers=headers).status_code==200
                call=ledger.list()[0];assert call['report_received'] and call['lead_id']
                captured=store.get(call['lead_id']);assert captured['facts']['name']['value']=='Alex Morgan' and captured['facts']['email']['value']=='alex@example.com'
                count=len(store.list())
                assert client.post('/vapi/webhook',json=payload,headers=headers).status_code==200
                assert len(store.list())==count and ledger.list()[0]['lead_id']==call['lead_id']
            checks.append('authenticated real-database webhook, complete auto-save and idempotent delivery')
            print(json.dumps({'postgres_preflight':'passed','checks':checks,'real_calls_placed':0}))
        finally:
            admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
            for key,value in previous.items():
                if value is None:os.environ.pop(key,None)
                else:os.environ[key]=value


if __name__=='__main__':
    try:check()
    except Exception as error:
        # Exception text can contain connection credentials or bound data.
        print('Postgres preflight failed: '+type(error).__name__,file=sys.stderr)
        sys.exit(1)
