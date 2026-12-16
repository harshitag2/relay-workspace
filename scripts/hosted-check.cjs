/* Isolated HTTPS acceptance check; never uses live credentials or places calls. */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const {spawn,spawnSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'docs/screenshots/v4/hosted');
const base='https://127.0.0.1:8001',password='browser-fixture-password-not-a-real-secret';
const folder=path.join(root,'data','hosted-browser-'+Date.now());fs.mkdirSync(folder,{recursive:true});fs.mkdirSync(out,{recursive:true});
const certScript=`from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from datetime import datetime,timedelta,timezone
from pathlib import Path
import ipaddress,sys
p=Path(sys.argv[1]); k=rsa.generate_private_key(public_exponent=65537,key_size=2048); n=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Relay local QA')]); now=datetime.now(timezone.utc)
c=x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),critical=False).sign(k,hashes.SHA256())
(p/'key.pem').write_bytes(k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())); (p/'cert.pem').write_bytes(c.public_bytes(serialization.Encoding.PEM))`;
const generated=spawnSync(process.env.PYTHON||'python',['-c',certScript,folder],{cwd:root,windowsHide:true});assert.equal(generated.status,0,generated.stderr.toString());
let server,browser,page,logs='';const checks=[],pause=ms=>new Promise(r=>setTimeout(r,ms));
function launch(){server=spawn(process.env.PYTHON||'python',['-m','uvicorn','relay.hosted:create_hosted_app','--factory','--host','127.0.0.1','--port','8001','--ssl-keyfile',path.join(folder,'key.pem'),'--ssl-certfile',path.join(folder,'cert.pem')],{cwd:root,windowsHide:true,env:{...process.env,RELAY_PUBLIC_URL:base,RELAY_DB:path.join(folder,'relay.db'),RELAY_OPERATOR_PASSWORD:password,RELAY_SESSION_SECRET:'fixture-signing-secret-with-at-least-32-characters',VAPI_API_KEY:'',VAPI_ASSISTANT_ID:''},stdio:'pipe'});server.stderr.on('data',b=>logs+=b);server.stdout.on('data',b=>logs+=b)}
(async()=>{
 launch();browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1440,height:1000}});page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
 let ready=false;for(let i=0;i<60;i++){try{const response=await context.request.get(base+'/health');if(response.ok()){ready=true;break}}catch{}await pause(150)}assert(ready,logs);
 assert.equal((await context.request.get(base+'/api/leads')).status(),401);await page.goto(base);await page.getByRole('heading',{name:'Welcome back.'}).waitFor();await page.screenshot({path:path.join(out,'login.png'),fullPage:true});checks.push('Anonymous dashboard redirects to sign-in and lead API rejects access');
 await page.locator('#password').fill('incorrect-password');await page.getByRole('button',{name:'Open workspace'}).click();await page.getByRole('alert').waitFor();checks.push('Incorrect password shows a clear error');
 await page.locator('#password').fill(password);await page.getByRole('button',{name:'Open workspace'}).click();await page.waitForURL(base+'/');assert.equal((await context.request.get(base+'/api/leads')).status(),200);const cookies=await context.cookies();assert(cookies.some(c=>c.name==='__Host-relay_session'&&c.secure&&c.httpOnly&&c.sameSite==='Strict'));checks.push('Real HTTPS sign-in issues a Secure HttpOnly Strict session and opens the workspace');
 const capture=await context.request.post(base+'/api/leads',{headers:{Origin:base},data:{text:'My name is Alex Morgan. Email alex@example.com. I need a website, budget INR 30000, in 4 weeks.',source:'Manual',mode:'offline'}});assert.equal(capture.status(),201);const lead=(await capture.json()).lead;assert(lead?.id);checks.push('Authenticated operator can capture an enquiry');
 assert.equal((await context.request.post(base+'/api/demo',{headers:{Origin:'https://elsewhere.example'}})).status(),403);checks.push('Foreign-origin authenticated writes are rejected');
 await page.goto(base+'/voice-test');await page.getByText('Connection needed',{exact:true}).waitFor();assert(await page.getByRole('button',{name:'Start voice conversation'}).isDisabled());checks.push('Unconfigured hosted voice stays disabled and starts no call');
 const exited=new Promise(resolve=>server.once('exit',resolve));server.kill();await exited;launch();ready=false;for(let i=0;i<60;i++){try{const response=await context.request.get(base+'/api/leads/'+lead.id);if(response.ok()){const saved=await response.json();assert.equal(saved.id,lead.id);ready=true;break}}catch{}await pause(150)}assert(ready,logs);checks.push('Captured enquiry survives a process restart on the same database');
 await page.goto(base+'/login');await page.getByRole('button',{name:'Sign out of this browser'}).click();assert.equal((await context.request.get(base+'/api/leads')).status(),401);checks.push('Sign out clears access');await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});checks.push('Sign-in fits a 390px mobile viewport');assert.deepEqual(errors,[]);
 const report={passed:checks.length,checks,errors,real_calls_placed:0,transport:'local HTTPS with isolated database; no provider credentials'};fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
})().catch(async error=>{if(page)await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});console.error(error.stack);process.exitCode=1}).finally(async()=>{if(browser)await browser.close();if(server)server.kill()});
