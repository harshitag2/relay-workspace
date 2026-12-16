"""Encrypt the local voice connection for delivery through hosted configuration.

The public endpoint accepts no writes. Only the hosting account can install an
envelope. Private transport keys are sealed with the hosting session secret.
"""
import base64
import hashlib
import json
import os
import re
import uuid

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ENVELOPE_ENV = 'RELAY_VOICE_ENVELOPE'


def encode(value):return base64.b64encode(value).decode('ascii')
def decode(value):return base64.b64decode(value, validate=True)
def oaep():return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=b'Relay voice envelope v1')


class CloudVoiceTransport:
    def __init__(self, store, session_secret, origin):
        self.origin = origin
        self.aad = ('Relay voice envelope v1|' + origin).encode()
        seal = AESGCM(hashlib.sha256(b'Relay hosting key seal v1|' + session_secret.encode()).digest())
        with store.connection() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS hosted_keys (id TEXT PRIMARY KEY, sealed TEXT NOT NULL);')
            row = db.execute('SELECT sealed FROM hosted_keys WHERE id=?',('voice-v1',)).fetchone()
            if row:
                try:
                    sealed = decode(row['sealed'])
                    pem = seal.decrypt(sealed[:12],sealed[12:],self.aad)
                    self.private = serialization.load_pem_private_key(pem,password=None)
                except Exception:
                    raise RuntimeError('Could not unlock hosted voice transport; reconnect after rotating the hosting session secret.') from None
            else:
                self.private = rsa.generate_private_key(public_exponent=65537,key_size=2048)
                pem = self.private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
                nonce = os.urandom(12)
                db.execute('INSERT INTO hosted_keys(id,sealed) VALUES(?,?)',('voice-v1',encode(nonce+seal.encrypt(nonce,pem,self.aad))))
        public = self.private.public_key()
        self.pem = public.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode('ascii')
        self.key_id = hashlib.sha256(public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()

    def public_document(self):
        return {'version':1,'origin':self.origin,'key_id':self.key_id,'public_key':self.pem}

    def apply(self, envelope):
        if not envelope:return False
        try:
            if len(envelope)>12000:raise ValueError()
            item=json.loads(envelope)
            if set(item)!={'version','key_id','wrapped_key','nonce','ciphertext'} or item['version']!=1 or item['key_id']!=self.key_id:raise ValueError()
            key=self.private.decrypt(decode(item['wrapped_key']),oaep())
            payload=json.loads(AESGCM(key).decrypt(decode(item['nonce']),decode(item['ciphertext']),self.aad))
            if set(payload)!={'vapi_api_key','assistant_id','webhook_secret'}:raise ValueError()
            if not re.fullmatch(r'[A-Za-z0-9_.-]{20,512}',payload['vapi_api_key']):raise ValueError()
            if str(uuid.UUID(payload['assistant_id']))!=payload['assistant_id']:raise ValueError()
            if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',payload['webhook_secret']):raise ValueError()
        except Exception:
            raise RuntimeError('Hosted voice credentials could not be verified; no provider request was made.') from None
        os.environ.update(VAPI_API_KEY=payload['vapi_api_key'],VAPI_ASSISTANT_ID=payload['assistant_id'],VAPI_WEBHOOK_SECRET=payload['webhook_secret'])
        return True


def pack_voice_credentials(public_document, payload, expected_origin):
    """Run locally; only the returned ciphertext may leave the credential process."""
    if public_document.get('version')!=1 or public_document.get('origin')!=expected_origin:
        raise ValueError('Unexpected cloud credential recipient')
    public=serialization.load_pem_public_key(public_document['public_key'].encode())
    if not isinstance(public,rsa.RSAPublicKey) or public.key_size<2048:raise ValueError('Invalid transport public key')
    key_id=hashlib.sha256(public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if key_id!=public_document['key_id']:raise ValueError('Cloud public key fingerprint mismatch')
    key=AESGCM.generate_key(bit_length=256);nonce=os.urandom(12)
    aad=('Relay voice envelope v1|'+expected_origin).encode()
    ciphertext=AESGCM(key).encrypt(nonce,json.dumps(payload,separators=(',',':')).encode(),aad)
    return json.dumps({'version':1,'key_id':key_id,'wrapped_key':encode(public.encrypt(key,oaep())),
                       'nonce':encode(nonce),'ciphertext':encode(ciphertext)},separators=(',',':'))
