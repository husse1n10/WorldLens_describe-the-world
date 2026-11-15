// Controller/privacy races for saved photos; never opens a real camera or microphone.
const test = require('node:test');
const assert = require('node:assert/strict');
const {client} = require('./support/web_client.cjs');
const ok = value => ({ok:true,status:200,json:async()=>value,blob:async()=>new Blob(['covered-image'])});
const frame = {id:'uploaded-frame',captured_at:'2026-11-08T10:00:00Z',expires_at:'2099-01-01T00:00:00Z',
  status:'completed',request_options:{language:'en',mode:'read'},
  result:{description:'Visible text.',readable_text:['Translation from Arabic: Pharmacy.']}};

test('image results expose measured object positions and enhancement while omitting caption-only object claims',()=>{
  const app=client();app.state.imageJob={id:frame.id,session:app.state.session};
  app.showImageResult([{...frame,result:{description:'A scene.',objects:[
    {source:'yolox',label:'bottle',position:'left'},
    {source:'unverified_caption',label:'imaginary dragon',position:'right'}],
    image_processing:{steps:['gamma']}}}]);
  const text=app.get('image-result').textContent;
  assert.match(text,/Possible objects: bottle \(left\)/);
  assert.match(text,/original protected image is retained/);
  assert.doesNotMatch(text,/dragon|confidence|100%/);
});

test('unchanged images do not display an invented enhancement claim',()=>{
  const app=client();app.state.imageJob={id:frame.id,session:app.state.session};
  app.showImageResult([{...frame,result:{description:'A scene.',objects:[],image_processing:{steps:[]}}}]);
  assert.doesNotMatch(app.get('image-result').textContent,/enhanced|Possible objects/);
});

test('unavailable object checks are not presented as an empty verified scene',()=>{
  const app=client();app.state.imageJob={id:frame.id,session:app.state.session};
  app.showImageResult([{...frame,result:{description:'Visible text.',object_detection_status:'unavailable',objects:[]}}]);
  assert.match(app.get('image-result').textContent,/Object checks were unavailable/);
});

test('object inference exposes real loading and busy states',()=>{
  const app=client();
  app.showInference({stages:{objects:{state:'loading'}}});
  assert.match(app.get('inference-status').textContent,/Checking objects.*loading/);
  app.showInference({stages:{objects:{state:'busy'}}});
  assert.equal(app.get('inference-status').textContent,'Checking objects…');
});
function photo(app,name='private-name.png') {
  const blob=Object.assign(new Blob(['synthetic pixels'],{type:'image/png'}),{name});
  app.get('image-file').files=[blob]; app.get('image-file').onchange(); return blob;
}
function setup() {
  const app=client(); app.state.caps={privacy_ready:true,cloud_processing:false,consent_text:'Camera consent',consent_version:'2026-10-v1'};
  app.state.polling=true;
  app.context.navigator.mediaDevices={getUserMedia:()=>{throw new Error('Camera/microphone was requested');}};
  app.context.RTCPeerConnection=class {constructor(){throw new Error('WebRTC was requested');}};
  const sent=[];
  app.context.fetch=async(url,options)=>{
    sent.push({url,options});
    if(url==='/sessions') return ok({id:'image-session'});
    if(url.endsWith('/consent')) return ok({consent:'allowed'});
    if(url==='/analyses') return ok({...frame,status:'queued'});
    return ok({files_pending_cleanup:0});
  };
  photo(app); return {app,sent};
}
async function agree(app) {
  const pending=app.uploadImage();
  app.get('everyone').checked=true; app.get('allow').onclick();
  await pending;
}

test('uploads are blocked without connection/face protection, during live capture, and in dashboard mode',()=>{
  const {app}=setup();
  for(const blocked of ['connection','protection','stream','viewer','pending']) {
    const caps=app.state.caps; const old={...caps};
    if(blocked==='connection') app.state.caps=null;
    if(blocked==='protection') caps.privacy_ready=false;
    if(blocked==='stream') app.state.pc={};
    if(blocked==='viewer') app.get('role').value='viewer';
    if(blocked==='pending') app.state.imageJob={id:'queued'};
    app.controls(); assert.equal(app.get('analyse-image').disabled,true,blocked);
    app.state.caps=old;app.state.pc=null;app.state.imageJob=null;app.get('role').value='publisher';
  }
  app.controls();assert.equal(app.get('analyse-image').disabled,false);
});

test('no image or session request occurs before image-specific agreement; cancel preserves existing memory',async()=>{
  const {app,sent}=setup();app.selectFrame(frame);
  const pending=app.uploadImage();
  assert.equal(sent.length,0);assert.match(app.get('permission-copy').textContent,/without using your camera/);
  app.get('allow').onclick();assert.equal(sent.length,0);assert.equal(app.get('permission-error').hidden,false);
  app.get('deny').onclick();await pending;
  assert.equal(sent.length,0);assert.equal(app.state.session,'session-1');assert.equal(app.state.selected,frame.id);
  assert.equal(app.get('image-file').files.length,0);
  assert.match(app.get('image-status').textContent,/cancelled/);
});

test('keyboard upload restores context when disabling the button lost focus to the body',async()=>{
  const {app}=setup();app.get('analyse-image').focus();
  const pending=app.uploadImage();app.document.activeElement=app.document.body;
  app.get('everyone').checked=true;app.get('allow').onclick();await pending;
  assert.equal(app.document.activeElement,app.get('image-status'));
});

test('cloud image processing requires the separate cloud agreement',async()=>{
  const {app,sent}=setup();app.state.caps.cloud_processing=true;
  const pending=app.uploadImage();app.get('everyone').checked=true;app.get('allow').onclick();
  assert.equal(sent.length,0);assert.equal(app.document.activeElement,app.get('cloud'));
  assert.match(app.get('permission-copy').textContent,/cloud provider/);
  app.get('cloud').checked=true;app.get('allow').onclick();await pending;
  assert.equal(JSON.parse(sent.find(c=>c.url.endsWith('/consent')).options.body).cloud_allowed,true);
});

test('a consented photo uses the protected upload endpoint with selected options and no device capture',async()=>{
  const {app,sent}=setup();app.get('mode').value='read';app.get('language').value='fr';
  await agree(app);
  assert.deepEqual(sent.map(c=>c.url),['/sessions','/sessions/image-session/consent','/analyses']);
  const upload=sent[2].options;
  assert.equal(upload.body.get('language'),'fr');assert.equal(upload.body.get('scan_mode'),'read');
  assert.equal(upload.body.get('session_id'),'image-session');assert.equal(upload.body.get('sequence'),'1');
  assert.match(upload.body.get('request_id'),/^[0-9a-f-]{36}$/);
  assert.ok(Math.abs(Date.parse(upload.body.get('captured_at'))-app.retentionNow())<1000);
  assert.equal(upload.body.get('image').name,'uploaded-image.png');
  assert.equal(upload.headers['Content-Type'],undefined);assert.equal(upload.headers.Authorization,'Bearer test');
  assert.equal(app.state.pc,null);assert.equal(app.state.media,null);assert.equal(app.state.audio,null);
  assert.equal(app.get('image-file').files.length,0);assert.equal(app.revoked.length,0);
  assert.equal(app.state.imageJob.id,frame.id);assert.equal(app.get('start').disabled,true);
});

test('successive images reuse only an image session with unique request IDs and increasing sequence',async()=>{
  const {app,sent}=setup();await agree(app);app.showImageResult([frame]);
  photo(app,'another.webp');await agree(app);
  assert.equal(sent.filter(c=>c.url==='/sessions').length,1);
  const forms=sent.filter(c=>c.url==='/analyses').map(c=>c.options.body);
  assert.deepEqual(forms.map(f=>f.get('sequence')),['1','2']);
  assert.notEqual(forms[0].get('request_id'),forms[1].get('request_id'));
  assert.equal(app.state.imageSession,true);
});

test('invalid sizes/formats and missing Find target are rejected before any request',async()=>{
  const {app,sent}=setup();
  for(const [name,bytes,pattern] of [['empty.png',0,/1 byte/],['huge.jpg',6*1024*1024+1,/6 MB/],['notes.pdf',10,/JPEG/]]) {
    app.get('image-file').files=[Object.assign(new Blob([new Uint8Array(bytes)]),{name})];app.controls();
    await app.uploadImage();assert.match(app.get('error').textContent,pattern);
  }
  photo(app);app.get('mode').value='find';app.get('target').value='';await app.uploadImage();
  assert.match(app.get('error').textContent,/object to find/);assert.equal(sent.length,0);
});

test('Find target and language are taken from the shared controls',async()=>{
  const {app,sent}=setup();app.get('mode').value='find';app.get('target').value=' red cup ';await agree(app);
  const body=sent.find(c=>c.url==='/analyses').options.body;
  assert.equal(body.get('scan_mode'),'find');assert.equal(body.get('target'),'red cup');
});

test('Find to Read or Describe never submits the remembered hidden target',async()=>{
  for(const mode of ['read','describe']) {
    const {app,sent}=setup();
    app.get('mode').value='find';app.get('target').value='red cup';app.get('mode').onchange();
    app.get('mode').value=mode;app.get('mode').onchange();
    assert.equal(app.get('target-label').hidden,true);
    await agree(app);
    const body=sent.find(c=>c.url==='/analyses').options.body;
    assert.equal(body.get('scan_mode'),mode);assert.equal(body.get('target'),'');
    assert.equal(app.get('target').value,'red cup'); // Available when returning to Find.
  }
});

test('stream negotiation also omits a remembered target outside Find',async()=>{
  const {app,sent}=setup();
  app.get('role').value='viewer';app.get('sessions').value='camera-session';
  app.get('target').value='red cup';app.get('mode').value='read';
  app.context.RTCPeerConnection=class {
    constructor(){this.iceGatheringState='complete';}
    addTransceiver(){}
    async createOffer(){return {type:'offer',sdp:'test-offer'};}
    async setLocalDescription(value){this.localDescription=value;}
    async setRemoteDescription(){}
    close(){}
  };
  app.context.fetch=async(url,options)=>{
    sent.push({url,options});
    return ok(url.endsWith('/webrtc')?{type:'answer',sdp:'test-answer'}:{consent:'allowed',streaming:true});
  };
  app.controls();await app.start();
  const offer=sent.find(c=>c.url.endsWith('/webrtc'));
  assert.ok(offer);assert.deepEqual(JSON.parse(offer.options.body).options,{mode:'read',language:'en',target:''});
});

test('ready image result stays literal, preserves navigation, and can target a sourced question',async()=>{
  const {app}=setup();await agree(app);app.showView('settings');
  app.showImageResult([{...frame,result:{description:'<img onerror=bad>',readable_text:['Pharmacy.']}}]);app.controls();
  assert.equal(app.state.view,'settings');assert.equal(app.get('image-result').textContent,'<img onerror=bad>\nPharmacy.');
  assert.equal(app.get('image-result').children.length,0);assert.equal(app.get('ask-image').hidden,false);
  app.get('ask-image').onclick();assert.equal(app.state.view,'live');assert.equal(app.state.selected,frame.id);
  app.get('question').value='Read the sign';let body;
  app.context.fetch=async(_url,options)=>{body=JSON.parse(options.body);return ok({id:'q',answer:'Pharmacy.',language:'en',expires_at:frame.expires_at,sources:[]});};
  await app.ask();assert.equal(body.analysis_id,frame.id);assert.equal(body.session_id,undefined);
});

test('analysis failure explains the error and permits choosing another image',async()=>{
  const {app}=setup();await agree(app);app.showImageResult([{...frame,status:'failed',error:'Local model missing.'}]);
  assert.match(app.get('image-status').textContent,/Local model missing/);assert.equal(app.state.imageJob,null);
  assert.equal(app.get('image-result').hidden,true);photo(app);assert.equal(app.get('analyse-image').disabled,false);
});

test('uploaded result clears at expiry even offline and outside the recent thumbnail window',async()=>{
  const {app}=setup();await agree(app);app.showImageResult([{...frame,expires_at:new Date(app.retentionNow()+1000).toISOString()}]);
  app.advance(1000);app.expireMemory();assert.equal(app.state.imageResult,null);assert.equal(app.get('image-result').textContent,'');
  assert.equal(app.get('ask-image').hidden,true);assert.match(app.get('image-status').textContent,/expired/);
});

test('a late upload response after revocation cannot restore a result or session',async()=>{
  const {app}=setup();let finish,started;
  const ready=new Promise(resolve=>started=resolve);
  app.context.fetch=async(url,options)=>{
    if(url==='/sessions') return ok({id:'image-session'});
    if(url.endsWith('/consent')) return ok({consent:'allowed'});
    if(url==='/analyses') {started();return new Promise(resolve=>finish=resolve);}
    return ok({files_pending_cleanup:0});
  };
  const pending=agree(app);await ready;await app.revoke();finish(ok({...frame,status:'queued'}));await pending;
  assert.equal(app.state.session,null);assert.equal(app.state.allowed,false);assert.equal(app.state.imageJob,null);
  assert.equal(app.state.imageResult,null);assert.equal(app.get('image-result').textContent,'');
});

test('a detached session created after a generation change is cleaned up without submitting pixels',async()=>{
  const {app,sent}=setup();let finish,started;const ready=new Promise(resolve=>started=resolve);
  app.context.fetch=async(url,options)=>{
    sent.push({url,options});
    if(url==='/sessions') {started();return new Promise(resolve=>finish=resolve);}
    return ok({files_pending_cleanup:0});
  };
  const pending=agree(app);await ready;app.state.generation++;finish(ok({id:'detached'}));await pending;
  assert.deepEqual(sent.map(c=>c.url),['/sessions','/sessions/detached']);
  assert.equal(sent[1].options.method,'DELETE');assert.equal(app.state.session,'session-1');
});

test('hiding the page before confirming an image cannot later submit it',async()=>{
  const {app,sent}=setup();const pending=app.uploadImage();
  app.document.hidden=true;app.listeners.visibilitychange();app.document.hidden=false;
  app.get('everyone').checked=true;app.get('allow').onclick();await pending;
  assert.equal(sent.some(c=>c.url==='/analyses'),false);
});

test('revocation clears uploaded text and a stopped image session is not reused for another upload',async()=>{
  const {app,sent}=setup();await agree(app);app.showImageResult([frame]);await app.stopStream();
  assert.equal(app.state.imageSession,false);photo(app);await agree(app);
  assert.equal(sent.filter(c=>c.url==='/sessions').length,2);await app.revoke();
  assert.equal(app.state.imageResult,null);assert.equal(app.get('image-result').textContent,'');
});

test('connection status exposes the Arabic configuration without claiming models are loaded',async()=>{
  const {app}=setup();app.state.polling=true;app.get('token').value='test';
  app.context.fetch=async()=>ok({mode:'local',model:'test',privacy_ready:true,languages:['en','fr'],arabic_text_enabled:true});
  await app.get('connect-form').onsubmit({preventDefault(){}});assert.match(app.get('arabic-status').textContent,/models load when needed/);
});

for (const provider of ['azure', 'local_fallback']) {
  test(`explicit Azure image consent reads only the completed frame and labels ${provider}`, async () => {
    const {app, sent} = setup();
    assert.equal(app.get('azure-image').hidden, true);
    app.state.caps.azure_read_consent_version = '2026-11-azure-read-v1';
    app.get('language').value = 'fr';
    app.controls();
    assert.equal(app.get('azure-image').hidden, false);
    assert.equal(app.get('azure-image').disabled, false);

    const originalFetch = app.context.fetch;
    app.context.fetch = async (url, options) => {
      if (!url.endsWith('/azure-read')) return originalFetch(url, options);
      sent.push({url, options});
      return ok({answer:'Sortie', language:'fr', expires_at:frame.expires_at, read_provider:provider});
    };
    const pending = app.get('azure-image').onclick();
    app.get('everyone').checked = true;
    app.get('allow').onclick();
    assert.equal(sent.length, 0);
    assert.match(app.get('cloud-copy').textContent, /one face-covered image to Microsoft Azure/);
    app.get('cloud').checked = true;
    app.get('allow').onclick();
    await pending;

    assert.deepEqual(JSON.parse(sent[1].options.body), {
      decision:'allow', cloud_allowed:true, version:'2026-11-azure-read-v1'
    });
    assert.equal(sent[2].options.body.get('scan_mode'), 'read');
    await app.showImageResult([{...frame, status:'queued'}]);
    assert.equal(sent.length, 3);

    await app.showImageResult([frame]);
    await app.showImageResult([frame]);
    assert.equal(sent.length, 4);
    assert.equal(sent[3].url, '/analyses/uploaded-frame/azure-read');
    assert.deepEqual(JSON.parse(sent[3].options.body), {session_id:'image-session', language:'fr'});
    assert.equal(app.get('image-result').textContent, 'Sortie');
    assert.match(app.get('image-status').textContent, provider === 'azure' ? /Read with Azure/ : /Read on laptop/);
  });
}

test('a late Azure result is discarded after deletion and regular image consent is scoped separately', async () => {
  const {app, sent} = setup();
  app.state.caps.azure_read_consent_version = '2026-11-azure-read-v1';
  app.controls();
  await agree(app);
  await app.showImageResult([frame]);
  photo(app);

  const pending = app.get('azure-image').onclick();
  app.get('everyone').checked = true;
  app.get('cloud').checked = true;
  app.get('allow').onclick();
  await pending;
  assert.equal(sent.filter(c => c.url === '/sessions').length, 2);

  const originalFetch = app.context.fetch;
  let resolve;
  app.context.fetch = (url, options) => url.endsWith('/azure-read')
    ? new Promise(done => { resolve = done; })
    : originalFetch(url, options);
  const reading = app.showImageResult([frame]);
  await app.revoke();
  resolve(ok({answer:'Late text', language:'en', expires_at:frame.expires_at, read_provider:'azure'}));
  await reading;
  assert.equal(app.get('image-result').hidden, true);
  assert.doesNotMatch(app.get('image-result').textContent, /Late text/);
  assert.equal(app.spoken.length, 0);
});

test('an unchecked sharing box prevents reusing a previously shared image session', async () => {
  const {app, sent} = setup();
  app.state.account = {role:'user', expires_at:frame.expires_at};
  const first = app.uploadImage();
  app.get('everyone').checked = true;
  app.get('admin-share').checked = true;
  app.get('allow').onclick();
  await first;
  app.showImageResult([frame]);
  photo(app);
  await agree(app);
  const decisions = sent.filter(c => c.url.endsWith('/consent')).map(c => JSON.parse(c.options.body).admin_view_allowed);
  assert.deepEqual(decisions, [true, false]);
});

test('Azure scene descriptions use a separate consent and preserve the laptop result on failure', async () => {
  const {app, sent} = setup();
  app.state.account = {role:'user', expires_at:frame.expires_at};
  app.state.caps.azure_vision_consent_version = '2026-11-azure-vision-v1';
  app.controls();
  assert.equal(app.get('azure-describe-image').hidden, false);
  const originalFetch = app.context.fetch;
  app.context.fetch = async (url, options) => {
    if (!url.endsWith('/azure-describe')) return originalFetch(url, options);
    sent.push({url, options});
    return {ok:false, status:503, json:async () => ({detail:'Vision quota reached.'})};
  };
  const pending = app.get('azure-describe-image').onclick();
  app.get('everyone').checked = true;
  app.get('allow').onclick();
  assert.equal(sent.length, 0);
  assert.match(app.get('cloud-copy').textContent, /scene description/);
  app.get('cloud').checked = true;
  app.get('allow').onclick();
  await pending;
  assert.deepEqual(JSON.parse(sent[1].options.body), {
    decision:'allow', cloud_allowed:true, version:'2026-11-azure-vision-v1', admin_view_allowed:false
  });
  assert.equal(sent[2].options.body.get('scan_mode'), 'describe');
  await app.showImageResult([frame]);
  assert.equal(sent[3].url, '/analyses/uploaded-frame/azure-describe');
  assert.equal(sent.length, 4);
  assert.match(app.get('image-result').textContent, /Visible text/);
  assert.match(app.get('image-status').textContent, /laptop result is shown/);
});
