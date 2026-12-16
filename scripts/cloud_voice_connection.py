"""Move an existing runtime connection without printing or filing its secrets."""
import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
import httpx
from relay.cloud_credentials import pack_voice_credentials
from scripts.runtime_connection import owned_process


def runtime():
    local=json.loads((ROOT/'data/phone-connection/connection.json').read_text())
    hosted=json.loads((ROOT/'data/hosting/free-deployment.json').read_text())
    key=owned_process(local['operator_pid'],'run.py').environ().get('VAPI_API_KEY','')
    secret=owned_process(local['gateway_pid'],'run_voice.py').environ().get('VAPI_WEBHOOK_SECRET','')
    if not key or len(secret)<32:raise RuntimeError('Existing voice runtime credentials are unavailable')
    origin=hosted['url'].rstrip('/')
    if urlsplit(origin).scheme!='https' or urlsplit(origin).hostname!='relay-workspace-ttxe.onrender.com':
        raise RuntimeError('Unexpected hosting recipient')
    return local,origin,key,secret


def envelope():
    local,origin,key,secret=runtime()
    response=httpx.get(origin+'/api/voice/connection-key',timeout=40);response.raise_for_status()
    packed=pack_voice_credentials(response.json(),{'vapi_api_key':key,'assistant_id':local['assistant_id'],'webhook_secret':secret},origin)
    # Only authenticated ciphertext leaves this process, never an API key.
    print(json.dumps({'envelope':packed,'recipient':origin,'key_id':response.json()['key_id']}))


def cutover():
    local,origin,key,secret=runtime()
    with httpx.Client(timeout=40) as cloud:
        cloud.get(origin+'/health').raise_for_status()
        denied=cloud.post(origin+'/vapi/webhook',json={})
        if denied.status_code!=401:raise RuntimeError('Cloud receiver authentication is not ready')
        accepted=cloud.post(origin+'/vapi/webhook',headers={'Authorization':'Bearer '+secret},json={'message':{'type':'relay-connection-check'}})
        if accepted.status_code!=200 or not accepted.json().get('ignored'):raise RuntimeError('Cloud bearer probe failed')
    with httpx.Client(base_url='https://api.vapi.ai',headers={'Authorization':'Bearer '+key},timeout=30) as provider:
        response=provider.get('/assistant/'+local['assistant_id']);response.raise_for_status();before=response.json()
        expected=json.loads((ROOT/'docs/voice-assistant.json').read_text(encoding='utf-8'))
        if before.get('firstMessage')!=expected['firstMessage'] or (before.get('model') or {}).get('messages')!=expected['model']['messages']:
            raise RuntimeError('Saved assistant differs from the intake playbook')
        prior=before.get('server') or {}
        if prior.get('credentialId')!=local['credential_id'] or prior.get('url') not in {local['webhook_url'],origin+'/vapi/webhook'}:
            raise RuntimeError('Provider receiver changed; inspect it before replacing')
        response=provider.get('/call',params={'assistantId':local['assistant_id'],'limit':10});response.raise_for_status()
        if any(c.get('assistantId')==local['assistant_id'] and c.get('status') in {'queued','ringing','in-progress','forwarding'} for c in response.json()):
            raise RuntimeError('A call is active; keep its receiver unchanged until it ends')
        server={**prior,'url':origin+'/vapi/webhook','credentialId':local['credential_id'],'timeoutSeconds':20}
        messages=list(dict.fromkeys((before.get('serverMessages') or [])+['status-update','end-of-call-report']))
        response=provider.get('/assistant/'+local['assistant_id']);response.raise_for_status()
        if response.json().get('updatedAt')!=before.get('updatedAt'):raise RuntimeError('Assistant changed during verification')
        if prior.get('url')!=server['url']:
            # One PATCH only. Inspect saved state after ambiguity; do not redial/retry.
            response=provider.patch('/assistant/'+local['assistant_id'],json={'server':server,'serverMessages':messages});response.raise_for_status()
        response=provider.get('/assistant/'+local['assistant_id']);response.raise_for_status();saved=response.json()
        if (saved.get('server') or {}).get('url')!=server['url'] or (saved.get('server') or {}).get('credentialId')!=local['credential_id']:
            raise RuntimeError('Saved cloud receiver did not match')
        if any(saved.get(field)!=before.get(field) for field in ('model','voice','transcriber','firstMessage','artifactPlan')):
            raise RuntimeError('An unrelated assistant setting changed')
    receipt={'status':'cloud_voice_connected','assistant_id':local['assistant_id'],'credential_id':local['credential_id'],
             'webhook_url':origin+'/vapi/webhook','saved_prompt_verified':True,'bearer_probe_passed':True,
             'private_key_written':False,'real_calls_placed':0,'previous_webhook_url':prior.get('url')}
    (ROOT/'data/hosting/cloud-voice-connection.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['envelope','cutover']);args=parser.parse_args()
    try:envelope() if args.action=='envelope' else cutover()
    except Exception as error:
        print('Cloud voice connection failed: '+type(error).__name__,file=sys.stderr)
        sys.exit(1)
