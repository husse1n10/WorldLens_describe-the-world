const test = require('node:test');
const assert = require('node:assert/strict');
const {client} = require('./support/web_client.cjs');
const frame = {id:'frame-1', captured_at:'2026-11-04T10:00:00Z', status:'completed', expires_at:'2099-01-01T00:00:00Z', result:{description:'A sign.', readable_text:['OPEN'],scan_options:{mode:'read'}}};
const question = {id:'q-1',question:'A question',answer:'An answer',created_at:frame.captured_at,expires_at:'2099-01-01T00:00:00Z',language:'fr',sources:[]};
const ok = data => ({ok:true,status:200,json:async()=>data,blob:async()=>new Blob(['image'])});

test('navigation shows one destination, focuses its heading and preserves permission state', () => {
  const app=client(); app.get('nav-settings').onclick();
  assert.equal(app.get('view-live').hidden,true); assert.equal(app.get('view-settings').hidden,false);
  assert.equal(app.get('nav-settings')['aria-current'],'page'); assert.equal(app.document.activeElement,app.get('settings-heading'));
  assert.equal(app.state.allowed,true); assert.equal(app.get('session-bar').hidden,false);
  app.get('open-questions').onclick();
  assert.equal(app.state.view,'memory'); assert.equal(app.get('frames-content').hidden,true); assert.equal(app.get('questions-content').hidden,false);
});

test('the question shortcut and consent dialog focus their headings', async () => {
  const app = client();
  app.state.caps = {privacy_ready: true, consent_text: 'Everyone must agree.'};
  app.get('go-to-question').onclick();
  assert.equal(app.document.activeElement, app.get('question-title'));
  const permission = app.permission();
  assert.equal(app.document.activeElement, app.get('permission-title'));
  app.get('deny').onclick();
  assert.equal(await permission, false);
});

test('new questions do not replace or detach an existing focused read button', () => {
  const app=client(); app.renderQuestions([question]); const node=app.state.questions.get(question.id).node;
  const button=node.children[3]; button.focus(); app.renderQuestions([{...question,id:'q-new'},question]);
  assert.equal(app.get('question-history').children[1],node); assert.equal(app.document.activeElement,button);
  assert.equal(app.get('question-count').textContent,'2');
});

test('frame polling reuses image URLs and focused buttons across additions and status changes', async () => {
  const app=client(); await app.renderFrames([frame],0); const record=app.state.frames.get(frame.id); record.select.focus();
  await app.renderFrames([{...frame,id:'frame-2'}, {...frame,result:{...frame.result,description:'Updated'}}],0);
  assert.equal(app.calls.length,2); assert.equal(app.state.frames.get(frame.id),record);
  assert.equal(app.document.activeElement,record.select); assert.equal(record.description.textContent,'Updated');
  assert.equal(app.get('timeline').children[1],record.node);
  await app.renderFrames([frame],0); assert.equal(app.calls.length,2); assert.deepEqual(app.revoked,['blob:test-2']);
});

test('selecting a frame remains stable outside the thumbnail window, then clears at expiry', async () => {
  const app=client(); const selected={...frame,expires_at:new Date(app.retentionNow()+1000).toISOString()};
  await app.renderFrames([selected],0); app.showView('memory'); app.state.frames.get(frame.id).select.onclick();
  assert.equal(app.state.view,'live'); assert.equal(app.state.selected,frame.id); assert.equal(app.document.activeElement,app.get('question'));
  await app.renderFrames([],0); assert.equal(app.state.selected,frame.id);
  app.advance(1000); app.expireMemory(); assert.equal(app.state.selected,null); assert.equal(app.get('use-memory').hidden,true);
  assert.match(app.get('question-source').textContent,/expired/); assert.deepEqual(app.revoked,['blob:test-1']);
});

test('late image responses after revocation cannot restore memory', async () => {
  const app=client(); let finish; app.context.fetch=()=>new Promise(resolve=>finish=resolve);
  const pending=app.renderFrames([frame],0); app.state.generation++; app.clearMemory(); finish(ok({})); await pending;
  assert.equal(app.state.frames.size,0); assert.doesNotMatch(app.get('timeline').textContent,/A sign/);
});

test('a partial image batch releases its URLs if permission fails on a later frame', async () => {
  const app=client(); let calls=0; app.context.fetch=async()=>++calls===1 ? ok({}) : {ok:false,status:403,json:async()=>({detail:'Revoked'})};
  await assert.rejects(app.renderFrames([frame,{...frame,id:'frame-2'}],0),/Revoked/);
  assert.deepEqual(app.revoked,['blob:test-1']); assert.equal(app.state.frames.size,0);
});

test('missing images have bounded retries and do not hide analysis text', async () => {
  const app=client(); let count=0; app.context.fetch=async()=>{count++;return {ok:false,status:404,json:async()=>({detail:'Expired'})};};
  for(let i=0;i<5;i++) await app.renderFrames([frame],0);
  assert.equal(count,3); assert.equal(app.state.frames.get(frame.id).description.textContent,'A sign.');
  assert.match(app.state.frames.get(frame.id).status.textContent,/Image unavailable/);
});

test('turning off automatic speech retains the answer and its replay metadata', async () => {
  const app=client(); app.state.polling=true; app.get('auto-speak').checked=false; app.get('question').value='Where is it?';
  app.context.fetch=async()=>ok({id:'q-answer',answer:'Une réponse.',language:'fr',expires_at:'2099-01-01T00:00:00Z',sources:[]});
  await app.ask(); assert.equal(app.spoken.length,0); assert.equal(app.state.answerId,'q-answer'); assert.equal(app.get('answer').lang,'fr');
  assert.equal(app.get('speak').disabled,false);
  assert.match(app.get('answer-status').textContent, /Answer ready.*Read answer aloud/);
});

test('Piper plays a new answer and replays it from Memory', async () => {
  const app = client();
  app.state.polling = true;
  app.state.caps = {piper_answers: true};
  app.get('question').value = question.question;
  const calls = [], players = [];
  app.context.atob = atob;
  app.context.Audio = class {
    addEventListener() {}
    async play() { players.push(this.src); }
    pause() {}
  };
  app.context.fetch = async (url, options) => {
    calls.push([url, JSON.parse(options.body)]);
    return url === '/questions' ? ok(question) : ok({
      text: 'Une réponse.', language: 'fr', expires_at: question.expires_at, audio_wav: 'UklGRg==',
    });
  };
  await app.ask();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(players.length, 1);
  app.renderQuestions([question]);
  await app.state.questions.get(question.id).read.onclick();
  assert.equal(players.length, 2);
  assert.equal(app.spoken.length, 0);
  assert.deepEqual(calls.slice(1), Array.from({length: 2}, () => [
    '/speech-text?piper=true', {question_id: question.id, language: 'fr'},
  ]));
});

test('a pending answer voice stays stopped when its response arrives late', async () => {
  const app = client();
  app.state.caps = {piper_answers: true};
  let finish;
  app.context.fetch = () => new Promise(resolve => { finish = resolve; });
  const pending = app.readQuestion(question.id, question.language);
  app.get('silence').onclick();
  finish(ok({text: 'Late answer', expires_at: question.expires_at}));
  await pending;
  assert.equal(app.spoken.length, 0);
});

test('asking about a selected frame sends its identifier instead of session retrieval', async () => {
  const app=client(); app.state.polling=true; app.state.selected=frame.id; app.get('question').value='Read it';
  let body; app.context.fetch=async(_url,opts)=>{body=JSON.parse(opts.body);return ok({id:'q',answer:'OPEN',language:'en',expires_at:'2099-01-01T00:00:00Z',sources:[]});};
  await app.ask(); assert.equal(body.analysis_id,frame.id); assert.equal(body.session_id,undefined);
});

test('a failed deletion retains the session and blocks replacement until a successful retry', async () => {
  const app=client(); app.state.caps={privacy_ready:true,voice_input:true}; app.context.fetch=async()=>{throw new Error('offline');};
  await app.revoke(); assert.equal(app.state.allowed,false); assert.equal(app.state.session,'session-1'); assert.equal(app.state.deletePending,true);
  assert.equal(app.get('start').disabled,true); assert.equal(app.get('revoke').disabled,false);
  app.context.fetch=async()=>ok({files_pending_cleanup:0}); await app.revoke();
  assert.equal(app.state.session,null); assert.equal(app.state.deletePending,false); assert.equal(app.get('session-bar').hidden,true);
});

test('consent dialog requires the cloud checkbox too and supports Escape without consent', async () => {
  const app=client(); app.state.caps={cloud_processing:true,consent_text:'Everyone must agree.'};
  let result; const pending=app.permission().then(value=>result=value);
  app.get('allow').onclick(); assert.equal(app.get('permission-error').hidden,false); assert.equal(app.document.activeElement,app.get('everyone'));
  app.get('everyone').checked=true; app.get('allow').onclick(); assert.equal(app.document.activeElement,app.get('cloud')); assert.equal(result,undefined);
  app.get('permission-dialog').oncancel({preventDefault(){}}); await pending; assert.equal(result,false);
});

test('local consent can start only after explicit agreement', async () => {
  const app=client(); app.state.caps={cloud_processing:false,consent_text:'Everyone must agree.'}; const pending=app.permission();
  app.get('everyone').checked=true; app.get('allow').onclick(); assert.equal(await pending,true); assert.equal(app.get('permission-dialog').open,false);
});

test('capture stays disabled with a missing face model but stopped dashboard memory can open', () => {
  const app=client(); app.state.caps={privacy_ready:false}; app.controls(); assert.equal(app.get('start').disabled,true);
  app.get('role').value='viewer'; app.controls(); assert.equal(app.get('start').disabled,false);
});

for (const useRelay of [false, true]) test(`camera status distinguishes permission, connecting, live, and stopped (${useRelay ? 'TURN' : 'LAN'})`, async () => {
  const app = client();
  app.state.caps = {privacy_ready:true, cloud_processing:false, webrtc_turn:useRelay};
  app.state.polling = true;
  app.controls();
  const turnConfig = {iceServers:[{urls:'turn:example.com:3478?transport=tcp', username:'test', credential:'test'}], iceTransportPolicy:'relay'};
  let grantCamera, answerOffer, stopped = 0;
  const track = {addEventListener(){}, stop(){stopped++;}};
  app.context.navigator.mediaDevices = {getUserMedia:() => new Promise(resolve => grantCamera = resolve)};
  app.context.RTCPeerConnection = class {
    constructor(ice) {
      assert.deepEqual(JSON.parse(JSON.stringify(ice)), useRelay ? turnConfig : {iceServers:[]});
    }
    connectionState = 'new';
    iceGatheringState = 'complete';
    addTrack() {}
    async createOffer() { return {type:'offer', sdp:'test offer'}; }
    async setLocalDescription(offer) { this.localDescription = offer; }
    async setRemoteDescription() { this.connectionState = 'connected'; this.onconnectionstatechange(); }
    close() {}
  };
  app.context.fetch = async url => {
    if (url === '/sessions') return ok({id:'camera-session'});
    if (url.endsWith('/ice')) { assert.equal(useRelay, true); return ok(turnConfig); }
    if (url.endsWith('/webrtc')) return new Promise(resolve => answerOffer = resolve);
    return ok({});
  };

  const pending = app.start();
  await new Promise(resolve => setImmediate(resolve));
  app.get('everyone').checked = true;
  app.get('allow').onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(app.get('live-status').textContent, /Waiting for camera permission/);

  grantCamera({getTracks:() => [track], getVideoTracks:() => [track]});
  await new Promise(resolve => setImmediate(resolve));
  assert.match(app.get('live-status').textContent, /Camera on.*Connecting/);
  answerOffer(ok({type:'answer', sdp:'test answer'}));
  await pending;
  assert.equal(app.get('live-status').textContent, 'Camera live');
  await app.stopStream();
  assert.equal(app.get('live-status').textContent, 'Camera off');
  assert.equal(stopped, 1);
});

test('mode and language remain locked during a stream and microphone capture', () => {
  const app=client(); app.state.pc={}; app.controls(); assert.equal(app.get('language').disabled,true); assert.match(app.get('options-hint').textContent,/Stop/);
  app.state.pc=null; app.state.audio={}; app.controls(); assert.equal(app.get('ask').disabled,true); assert.equal(app.get('role').disabled,true);
  app.state.audio=null; app.controls(); assert.equal(app.get('language').disabled,false);
});

test('larger-text preference changes the root font without storing a token or image', () => {
  const app=client(); app.get('large-text').checked=true; app.get('large-text').onchange();
  assert.match(app.document.documentElement.className,/large-text/);
  app.get('large-text').checked=false; app.get('large-text').onchange(); assert.equal(app.document.documentElement.className,'');
});

test('a revoked polling response invalidates an already pending question', async () => {
  const app=client(); let answer;
  app.get('question').value='What is there?';
  app.context.fetch=async url=>url==='/questions' ? new Promise(resolve=>answer=resolve) : {ok:false,status:403,json:async()=>({detail:'Revoked'})};
  const pending=app.ask(); await app.poll(); answer(ok({id:'late',answer:'Must not appear',language:'en',expires_at:'2099-01-01T00:00:00Z',sources:[]})); await pending;
  assert.equal(app.state.allowed,false); assert.equal(app.state.answerId,null); assert.doesNotMatch(app.get('answer').textContent,/Must not/);
});

test('microphone tracks stop if recorder initialization fails', async () => {
  const app=client(); let stopped=0; app.state.caps={voice_input:true}; app.controls();
  const audio={getTracks:()=>[{stop(){stopped++;}}]};
  app.context.navigator.mediaDevices={getUserMedia:async()=>audio};
  app.context.MediaRecorder=class {static isTypeSupported(){return true;} constructor(){throw new Error('Recorder unavailable');}};
  app.context.window.MediaRecorder=app.context.MediaRecorder;
  await app.record(); assert.equal(stopped,1); assert.equal(app.state.audio,null); assert.equal(app.state.recordRequest,false);
});

test('hiding the page during microphone permission discards a late grant', async () => {
  const app=client(); let grant,stopped=0; app.state.caps={voice_input:true}; app.controls();
  app.context.navigator.mediaDevices={getUserMedia:()=>new Promise(resolve=>grant=resolve)}; app.context.window.MediaRecorder={};
  app.get('role').value='viewer'; const pending=app.record(); app.document.hidden=true; app.listeners.visibilitychange(); app.document.hidden=false;
  grant({getTracks:()=>[{stop(){stopped++;}}]}); await pending; assert.equal(stopped,1); assert.equal(app.state.audio,null);
});

test('voice status announces recording, transcription, and when to review the question', async () => {
  const app = client();
  app.state.caps = {voice_input:true};
  app.controls();
  let grantMicrophone, transcribe;
  app.context.navigator.mediaDevices = {getUserMedia:() => new Promise(resolve => grantMicrophone = resolve)};
  app.context.MediaRecorder = class {
    static isTypeSupported() { return true; }
    start() { this.state = 'recording'; }
  };
  app.context.window.MediaRecorder = app.context.MediaRecorder;
  app.context.fetch = () => new Promise(resolve => transcribe = resolve);

  const permission = app.record();
  assert.match(app.get('voice-hint').textContent, /Waiting for microphone permission/);
  grantMicrophone({getTracks:() => [{stop(){}}]});
  await permission;
  assert.match(app.get('voice-hint').textContent, /Recording/);
  const recorder = app.state.recorder;
  recorder.state = 'inactive';
  const pending = recorder.onstop();
  assert.match(app.get('voice-hint').textContent, /Transcribing your question/);
  transcribe(ok({text:'What is on the sign?'}));
  await pending;
  assert.match(app.get('voice-hint').textContent, /Transcript ready.*Send question/);
  assert.equal(app.get('question').value, 'What is on the sign?');
  assert.equal(app.document.activeElement, app.get('question'));
});

test('successful connection clears the password field and collapses setup', async () => {
  const app=client(); app.state.allowed=false; app.state.session=null; app.controls(); app.get('token').value='public-test-value';
  app.context.fetch=async()=>ok({mode:'local',model:'test model',privacy_ready:true,voice_input:true,languages:['en','fr'],retention_minutes:15});
  await app.get('connect-form').onsubmit({preventDefault(){}});
  assert.equal(app.get('token').value,''); assert.equal(app.get('connection-panel').open,false);
  assert.equal(app.get('connection-summary').textContent,'Connected'); assert.equal(app.get('start').disabled,false);
});

test('failed session-list refresh does not roll back a successfully validated connection', async () => {
  const app=client(); app.state.allowed=false; app.state.session=null; app.get('role').value='viewer'; app.controls(); app.get('token').value='public-test-value';
  app.context.fetch=async url=>{if(url==='/sessions') throw new Error('List unavailable');return ok({mode:'local',model:'test',privacy_ready:true,voice_input:true,languages:['en','fr'],retention_minutes:15});};
  await app.get('connect-form').onsubmit({preventDefault(){}}); assert.equal(app.state.token,'public-test-value'); assert.match(app.get('error').textContent,/List unavailable/);
});

test('completed keyboard submission restores Ask focus only when it was lost to the body', async () => {
  const app=client(); app.state.polling=true; app.get('question').value='Read the sign'; app.get('ask').focus(); let answer;
  app.context.fetch=()=>new Promise(resolve=>answer=resolve);
  const pending=app.ask(); app.document.activeElement=app.document.body;
  answer(ok({id:'q',answer:'OPEN',language:'en',expires_at:'2099-01-01T00:00:00Z',sources:[]})); await pending;
  assert.equal(app.document.activeElement,app.get('ask'));
});

test('account-mode browser signs in with a password and clears user data on sign-out', async () => {
  const app = client({authMode:'accounts'});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(app.get('token-label').hidden, true);
  assert.equal(app.get('username-label').hidden, false);
  assert.equal(app.get('connect-copy').textContent, 'Sign in');
  assert.equal(app.get('signup-toggle').hidden, true);
  app.get('username').value = 'monitor';
  app.get('password').value = 'test-only password';
  const requests = [];
  app.context.fetch = async (url, options) => {
    requests.push({url, options});
    const data = url === '/auth/login'
      ? {access_token:'mock-login', username:'monitor', role:'admin', expires_at:'2099-01-01T00:00:00Z'}
      : url === '/auth/users' ? {items:[{username:'alice', role:'user'}]}
        : {mode:'local', languages:['en', 'fr'], privacy_ready:true};
    return {ok:true, status:url === '/auth/logout' ? 204 : 200, json:async () => data};
  };

  await app.get('connect-form').onsubmit({preventDefault(){}});
  assert.equal(requests[0].url, '/auth/login');
  assert.equal(JSON.parse(requests[0].options.body).username, 'monitor');
  assert.equal(requests[1].options.headers.Authorization, 'Bearer mock-login');
  assert.equal(app.get('password').value, '');
  assert.equal(app.get('admin-accounts').hidden, false);
  await app.get('load-accounts').onclick();
  assert.match(app.get('account-list').textContent, /alice/);

  await app.get('sign-out').onclick();
  assert.equal(requests.at(-1).url, '/auth/logout');
  assert.equal(requests.at(-1).options.headers.Authorization, 'Bearer mock-login');
  assert.equal(app.state.token, '');
  assert.equal(app.state.session, null);
  assert.equal(app.get('admin-accounts').hidden, true);
  assert.equal(app.get('account-list').textContent, '');
});

test('browser signup checks the repeated password and returns to sign-in after creation', async () => {
  const app = client({authMode:'accounts', signupEnabled:true});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(app.get('signup-toggle').hidden, false);
  app.get('signup-toggle').onclick();
  assert.equal(app.get('confirm-password-label').hidden, false);
  assert.equal(app.get('password').autocomplete, 'new-password');
  app.get('username').value = 'New.User';
  app.get('password').value = 'test-only long password';
  app.get('confirm-password').value = 'a different password';
  const requests = [];
  app.context.fetch = async (url, options) => {
    requests.push({url, body:JSON.parse(options.body)});
    return ok({username:'new.user'});
  };
  await app.get('connect-form').onsubmit({preventDefault(){}});
  assert.equal(requests.length, 0);
  assert.match(app.get('error').textContent, /Passwords do not match/);

  app.get('confirm-password').value = app.get('password').value;
  await app.get('connect-form').onsubmit({preventDefault(){}});
  assert.deepEqual(requests, [{url:'/auth/register', body:{username:'New.User', password:'test-only long password'}}]);
  assert.equal(app.get('username').value, 'new.user');
  assert.equal(app.get('confirm-password-label').hidden, true);
  assert.equal(app.get('password').value, '');
  assert.equal(app.get('confirm-password').value, '');
  assert.equal(app.get('connect-copy').textContent, 'Sign in');
  assert.match(app.get('connection-status').textContent, /Account created/);
});
