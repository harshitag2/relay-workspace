/* Headless phone-desk QA. Outbound UI responses are intercepted; no real calls. */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const {spawn,execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(root,'docs','screenshots','v4'),base='http://127.0.0.1:8001';
fs.mkdirSync(out,{recursive:true});fs.mkdirSync(path.join(root,'data'),{recursive:true});
const qaDb=path.join(root,'data',`voice-${Date.now()}.db`);
const server=spawn(process.env.PYTHON||'python',['-m','uvicorn','relay.app:app','--host','127.0.0.1','--port','8001'],{cwd:root,windowsHide:true,env:{...process.env,RELAY_DB:qaDb,VAPI_API_KEY:'',VAPI_ASSISTANT_ID:'',VAPI_PHONE_NUMBER_ID:'',VAPI_WEBHOOK_SECRET:'',RELAY_VOICE_OUTBOUND_ENABLED:'false',RELAY_VOICE_ALLOWED_NUMBERS:''},stdio:'pipe'});
let log='',browser,page;server.stderr.on('data',d=>log+=d);server.stdout.on('data',d=>log+=d);
const checks=[],checked=text=>checks.push(text),pause=ms=>new Promise(r=>setTimeout(r,ms));
async function request(url,method='GET',body){const response=await fetch(base+url,{method,headers:{'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});assert(response.ok,await response.clone().text());return response.json()}
async function shot(name){await page.locator('#toast').waitFor({state:'hidden'});await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:path.join(out,name),fullPage:true})}
(async()=>{
  let ready=false;for(let i=0;i<80;i++){if(server.exitCode!==null)throw new Error(log);try{if((await fetch(base+'/api/health')).ok){ready=true;break}}catch{}await pause(150)}assert(ready,log);
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});
  page=await browser.newPage({viewport:{width:1512,height:1080},deviceScaleFactor:1});
  const errors=[],httpErrors=[];page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});page.on('response',r=>{if(r.status()>=400)httpErrors.push(`${r.status()} ${r.url()}`)});
  await page.goto(base+'/#voice');await page.getByRole('heading',{name:'Phone desk',exact:true}).waitFor();await page.getByRole('heading',{name:/From a phone call/}).waitFor();
  assert(await page.getByRole('button',{name:'New phone call',exact:true}).isDisabled());assert.equal((await request('/api/voice')).calls.length,0);checked('Direct phone route loads; no call or demo created on page load; outbound disabled');
  await shot('phone-empty.png');
  await page.getByRole('button',{name:'Explore a demo report',exact:true}).click();await page.getByRole('heading',{name:'Ananya at Cedar Studio',exact:true}).waitFor();
  assert.equal((await request('/api/voice')).calls.length,1);assert.equal((await request('/api/leads')).length,0);assert(await page.getByText('Fictional call report for exploring the workflow.',{exact:false}).isVisible());checked('Explicit fictional report is loaded without dialing or automatically creating a lead');
  assert.equal(await page.locator('.voice-turn').count(),9);assert(await page.locator('.voice-facts').getByText('INR 80,000',{exact:true}).isVisible());assert(await page.locator('.voice-fit').getByText('100',{exact:false}).isVisible());checked('Attributed transcript, grounded budget, local score and source evidence rendered');
  await shot('phone-review.png');
  await page.getByRole('button',{name:'Load demo report',exact:true}).click();await page.getByRole('heading',{name:'Ananya at Cedar Studio',exact:true}).waitFor();assert.equal((await request('/api/voice')).calls.length,1);checked('Loading the sample twice is idempotent');
  await page.getByRole('button',{name:'Review complete · Save enquiry',exact:true}).click();await page.locator('#lead-dialog').waitFor({state:'visible'});
  const leads=await request('/api/leads');assert.equal(leads.length,1);assert.equal(leads[0].source,'Phone demo');assert(!leads[0].raw.includes('What budget'));assert.equal(leads[0].status,'New');
  await page.getByRole('button',{name:'Close enquiry',exact:true}).click();await page.getByRole('button',{name:'Open saved enquiry ↗',exact:true}).waitFor();checked('Human review creates one Phone demo enquiry, preserves customer speech, and opens the existing drawer');
  await page.reload();await page.getByRole('button',{name:'Open saved enquiry ↗',exact:true}).waitFor();checked('Call and linked enquiry survive a page reload');
  await page.getByRole('tab',{name:'Connection & agent',exact:true}).click();await page.getByRole('heading',{name:'Give Relay a phone line.',exact:true}).waitFor();
  const template=await request('/api/voice/assistant-template');assert.equal(template.artifactPlan.recordingEnabled,false);assert.equal(template.maxDurationSeconds,300);
  assert(await page.getByText('Live audio and telephony have not been tested in this build.',{exact:false}).isVisible());await shot('phone-setup.png');checked('Connection checklist distinguishes configuration from live verification; setup guide and assistant template available');
  await page.getByRole('button',{name:'Toggle colour theme',exact:true}).click();await shot('phone-setup-dark.png');await page.getByRole('button',{name:'Toggle colour theme',exact:true}).click();checked('Phone settings use existing light and dark themes');
  await page.setViewportSize({width:390,height:844});await page.getByRole('tab',{name:'Call journal',exact:true}).click();await page.getByRole('heading',{name:'Ananya at Cedar Studio',exact:true}).waitFor();
  assert(await page.getByRole('button',{name:'Phone desk',exact:true}).isVisible());assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await shot('phone-mobile.png');
  await page.getByRole('tab',{name:'Connection & agent',exact:true}).click();assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));checked('390px journal and connection views fit without page overflow; mobile navigation remains labelled');
  await page.setViewportSize({width:1512,height:1080});
  const demoCall=(await request('/api/voice')).calls[0];const demoDetail=await request('/api/voice/calls/'+demoCall.id);
  await page.route('**/api/voice/calls/'+demoCall.id,route=>route.fulfill({json:{...demoDetail,messages:[{role:'user',text:'<img src=x onerror="window.voiceXss=1">'}]}}));
  await page.getByRole('tab',{name:'Call journal',exact:true}).click();await page.getByRole('button',{name:'Refresh workspace',exact:true}).click();await page.getByText('<img src=x onerror="window.voiceXss=1">',{exact:true}).waitFor();assert.equal(await page.evaluate(()=>window.voiceXss),undefined);assert.equal(await page.locator('.voice-transcript img').count(),0);checked('Transcript text is escaped rather than interpreted as HTML');
  await page.unroute('**/api/voice/calls/'+demoCall.id);
  const fixture=JSON.parse(execFileSync(process.env.PYTHON||'python',['-c',String.raw`
import os,sys,json
from fastapi.testclient import TestClient
from relay.voice_gateway import create_gateway
from relay.store import Store
from relay.voice_store import VoiceStore
os.environ['VAPI_WEBHOOK_SECRET']='qa-secret-'+('x'*40)
os.environ['VAPI_ASSISTANT_ID']='qa-assistant'
messages=[{'role':'bot','message':'What is your full name?'},{'role':'user','message':'Alex Morgan'},
{'role':'bot','message':'What email should our team use?'},{'role':'user','message':'alex at example dot com'},
{'role':'bot','message':'Your email is alex@example.com. Is that correct?'},{'role':'user','message':'Yes.'},
{'role':'bot','message':'What would you like to build?'},{'role':'user','message':'A website, budget 30,000 INR, in 4 weeks.'}]
with TestClient(create_gateway(sys.argv[1])) as client:
    payload={'message':{'type':'end-of-call-report','call':{'id':'qa-confirmed-browser','assistantId':'qa-assistant','type':'webCall'},'artifact':{'messages':messages}}}
    response=client.post('/vapi/webhook',json=payload,headers={'Authorization':'Bearer '+os.environ['VAPI_WEBHOOK_SECRET']})
    assert response.status_code==200
ledger=VoiceStore(Store(sys.argv[1]))
call=next(c for c in ledger.list() if c['provider_id']=='qa-confirmed-browser')
assert call['lead_id']
print(json.dumps({'call_id':call['id'],'lead_id':call['lead_id']}))
`,qaDb],{cwd:root,windowsHide:true,encoding:'utf8'}));
  await page.getByRole('button',{name:'Refresh workspace',exact:true}).click();
  await page.locator(`[data-voice-call="${fixture.call_id}"]`).waitFor();await page.locator(`[data-voice-call="${fixture.call_id}"]`).click();
  await page.locator('.voice-brief .tiny-tag').filter({hasText:'Ready for review'}).waitFor();
  assert(await page.locator('.voice-facts dd').filter({hasText:'Alex Morgan'}).isVisible());
  assert(await page.locator('.voice-facts dd').filter({hasText:'alex@example.com'}).isVisible());
  await page.getByRole('button',{name:'Open saved enquiry ↗',exact:true}).click();await page.locator('#lead-dialog .lead-title').waitFor();
  const autoLead=await request('/api/leads/'+fixture.lead_id);assert(autoLead.voice_intake.complete&&autoLead.voice_intake.contact_confirmed);assert.equal(autoLead.source,'Browser voice');assert.equal(autoLead.qualification.score,100);
  checked('Confirmed name and spoken email automatically create a New enquiry from an authenticated fixture report');
  await page.screenshot({path:path.join(out,'complete-browser-intake.png'),fullPage:true});
  await page.getByRole('button',{name:'Close enquiry',exact:true}).click();
  assert.equal((await request('/api/leads')).filter(l=>l.id===fixture.lead_id).length,1);checked('Complete brief and normalized contact are visible in the linked enquiry drawer');
  // Enable only mocked UI readiness. Provider credentials remain blank in the QA server.
  let submitted=0,prepared=0;const fake={...demoCall,id:'ui-only-request',is_demo:false,direction:'outbound',number:'+919876543210',provider_id:null,status:'prepared',messages:[],report_received:false,lead_id:null,error:'',expires_at:new Date(Date.now()+300000).toISOString()};
  await page.route('**/api/voice',async route=>route.fulfill({json:{setup:{api_key:true,assistant:true,phone_number:true,webhook_secret:true,outbound_enabled:true,allowed_numbers:1},calls:submitted?[{...fake,status:'unknown',error:'Provider outcome unknown. Check the provider log.'},demoCall]:[demoCall]}}));
  await page.route('**/api/voice/prepare',async route=>{prepared++;assert.equal(route.request().postDataJSON().number,fake.number);await route.fulfill({json:fake})});
  await page.route('**/api/voice/calls/ui-only-request/confirm',async route=>{submitted++;assert.deepEqual(route.request().postDataJSON(),{number:fake.number,approved:true});await route.fulfill({json:{...fake,status:'unknown'}})});
  await page.route('**/api/voice/calls/ui-only-request',async route=>route.fulfill({json:{...fake,status:'unknown',error:'Provider outcome unknown. Check the provider log.',extraction:null,customer_text:''}}));
  await page.getByRole('button',{name:'Refresh workspace',exact:true}).click();await page.waitForFunction(()=>!document.querySelector('[data-voice-action="outbound"]')?.disabled);assert(await page.getByRole('button',{name:'New phone call',exact:true}).isEnabled());
  await page.getByRole('button',{name:'New phone call',exact:true}).click();await page.getByLabel('Customer number · E.164',{exact:true}).fill(fake.number);await page.getByLabel('How was this call authorized?',{exact:true}).fill('My own phone; I requested a test call.');
  await page.getByRole('button',{name:'Review call request →',exact:true}).click();await page.getByRole('heading',{name:'Place this phone call?',exact:true}).waitFor();assert.equal(prepared,1);assert.equal(submitted,0);checked('Preparing a call only opens a separate confirmation with the exact number');
  await page.getByRole('button',{name:'Place phone call',exact:true}).click();assert.equal(submitted,0);await page.getByLabel('I authorize a real call',{exact:false}).check();await shot('phone-confirm.png');
  await page.getByRole('button',{name:'Place phone call',exact:true}).click();await page.getByText('Provider outcome unknown. Check the provider log.',{exact:true}).waitFor();assert.equal(submitted,1);assert.equal(await page.getByRole('button',{name:'Review complete · Save enquiry',exact:true}).isDisabled(),true);checked('Explicit checkbox gates the mocked dial action; unknown outcome is visible and cannot become a lead');
  assert.deepEqual(errors,[]);assert.deepEqual(httpErrors,[]);checked('No browser exceptions, console errors or failed HTTP responses');
  fs.writeFileSync(path.join(out,'voice-browser-results.json'),JSON.stringify({passed:checks.length,checks,real_calls_placed:0,provider_requests:'mocked',errors,httpErrors},null,2));console.log(JSON.stringify({passed:checks.length,checks},null,2));
})().catch(async error=>{if(page)await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});console.error(error.stack);process.exitCode=1}).finally(async()=>{if(browser)await browser.close();server.kill();});
