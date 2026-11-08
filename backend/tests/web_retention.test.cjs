const test = require('node:test');
const assert = require('node:assert/strict');
const {client} = require('./support/web_client.cjs');
const base = Date.parse('2026-11-05T10:00:00Z');
const iso = ms => new Date(base + ms).toISOString();
const frame = {id:'f1', captured_at:iso(0), expires_at:iso(10000), status:'completed', result:{description:'Private frame text'}};
const question = {id:'q1', created_at:iso(0), expires_at:iso(10000), question:'Private question', answer:'Private answer', language:'fr', sources:[]};
const ok = (data, clock) => ({ok:true,status:200,headers:{get:()=>clock},json:async()=>data,blob:async()=>new Blob(['image'])});
function setup() { const app=client(); app.syncClock(iso(0)); return app; }

test('local expiry removes thumbnails, question text, selected source and active speech without polling', async () => {
  const app=setup(); app.state.polling=true;
  await app.renderFrames([frame],0); app.renderQuestions([question]); app.selectFrame(frame);
  Object.assign(app.state,{answerId:question.id,answer:question.answer,answerExpires:question.expires_at,speechExpires:question.expires_at});
  app.get('answer').textContent=question.answer;
  const cancellations=app.cancellations(), callCount=app.calls.length;
  app.advance(10000); app.intervals.find(timer=>timer.ms===1000).fn();
  assert.equal(app.calls.length,callCount); assert.equal(app.state.frames.size,0); assert.equal(app.state.questions.size,0);
  assert.deepEqual(app.revoked,['blob:test-1']); assert.equal(app.state.selected,null); assert.equal(app.state.answerId,null);
  assert.equal(app.get('speak').disabled,true); assert.equal(app.state.questionSignature,'');
  assert.doesNotMatch(app.get('timeline').textContent,/Private/); assert.doesNotMatch(app.get('question-history').textContent,/Private/);
  assert.doesNotMatch(app.get('answer').textContent,/Private/); assert.ok(app.cancellations()>cancellations);
});

test('expiry runs even when polling is already stuck or fails offline', async () => {
  const app=setup(); await app.renderFrames([frame],0); app.renderQuestions([question]);
  app.context.fetch=async()=>{throw new Error('offline');};
  app.advance(11000); await app.poll();
  assert.equal(app.state.frames.size,0); assert.equal(app.state.questions.size,0); assert.match(app.get('error').textContent,/offline/);
  app.state.polling=true; await app.poll(); assert.equal(app.state.answerId,null);
});

test('server clock offsets do not extend retention after device clock rollback or stale replies', () => {
  const app=setup(); app.renderQuestions([question]); app.shiftWall(-3600000); app.advance(9000);
  app.syncClock(iso(1000)); assert.equal(app.retentionNow(),base+9000);
  app.advance(1000); app.expireMemory(); assert.equal(app.state.questions.size,0);
});

test('wall time catches up after sleep even when monotonic time did not advance', () => {
  const app=setup(); app.renderQuestions([question]); app.shiftWall(11000); app.state.polling=true;
  app.listeners.visibilitychange(); assert.equal(app.state.questions.size,0);
});

test('expired or missing expiry metadata is not rendered or downloaded', async () => {
  const app=setup();
  await app.renderFrames([{...frame,expires_at:iso(0)}, {...frame,id:'bad',expires_at:null}],0);
  app.renderQuestions([{...question,expires_at:'bad'}]);
  assert.equal(app.calls.length,0); assert.equal(app.state.frames.size,0); assert.equal(app.state.questions.size,0);
});

test('a thumbnail that finishes downloading after expiry cannot restore its card', async () => {
  const app=setup(); let finish; app.context.fetch=()=>new Promise(resolve=>finish=resolve);
  const pending=app.renderFrames([frame],0); app.advance(11000); finish(ok({})); await pending;
  assert.equal(app.state.frames.size,0); assert.doesNotMatch(app.get('timeline').textContent,/Private/);
});

test('a slow second thumbnail cannot retain a first thumbnail that expired during the batch', async () => {
  const app=setup(); let finish, ready; const waiting=new Promise(resolve=>ready=resolve); let calls=0;
  app.context.fetch=async()=>{if(++calls===1) return ok({}); ready(); return new Promise(resolve=>finish=resolve);};
  const pending=app.renderFrames([frame,{...frame,id:'f2',expires_at:iso(20000)}],0);
  await waiting; app.advance(11000); finish(ok({})); await pending;
  assert.equal(app.state.frames.has('f1'),false); assert.equal(app.state.frames.size,1); assert.deepEqual(app.revoked,['blob:test-1']);
});

test('late answer and speech responses are discarded after their server expiry', async () => {
  const app=setup(); app.state.polling=true; app.get('question').value='Read it';
  app.context.fetch=async()=>ok(question,iso(11000)); await app.ask();
  assert.equal(app.state.answerId,null); assert.equal(app.spoken.length,0); assert.match(app.get('answer').textContent,/expired/);
  app.context.fetch=async()=>ok({text:'Private replay',language:'fr',expires_at:iso(10000)},iso(11000));
  await app.readQuestion(question.id,'fr'); assert.equal(app.spoken.length,0);
});

test('history replay receives its own speech expiry even when no current answer is open', async () => {
  const app=setup(); app.renderQuestions([question]);
  app.context.fetch=async()=>ok({text:'Saved reply',language:'fr',expires_at:iso(10000)},iso(0));
  await app.readQuestion(question.id,'en'); assert.equal(app.spoken[0].lang,'fr-FR');
  const count=app.cancellations(); app.advance(10000); app.expireMemory(); assert.ok(app.cancellations()>count);
});

test('page exit clears memory before a possible back-forward cache restore', async () => {
  const app=setup(); app.get('role').value='viewer'; await app.renderFrames([frame],0); app.renderQuestions([question]);
  app.listeners.pagehide(); assert.equal(app.state.frames.size,0); assert.equal(app.state.questions.size,0);
  assert.deepEqual(app.revoked,['blob:test-1']); assert.equal(app.state.pc,null);
});

test('unexpired cards retain identity and focus when only older cards expire', async () => {
  const app=setup(); await app.renderFrames([frame,{...frame,id:'f2',expires_at:iso(20000)}],0);
  const keep=app.state.frames.get('f2'); keep.select.focus(); app.advance(10000); app.expireMemory();
  assert.equal(app.state.frames.get('f2'),keep); assert.equal(app.document.activeElement,keep.select);
  assert.equal(app.get('memory-count').textContent,'1 frame'); assert.match(keep.time.textContent,/Expires/);
});

test('page exit aborts a pending answer and releases busy controls on restoration', async () => {
  const app=setup(); app.state.polling=true; app.get('role').value='viewer'; app.get('question').value='Private pending question';
  app.context.fetch=(_url,options)=>new Promise((_resolve,reject)=>options.signal.addEventListener('abort',()=>{
    const error=new Error('aborted'); error.name='AbortError'; reject(error);
  }));
  const pending=app.ask(); assert.equal(app.state.busy,true); app.listeners.pagehide(); await pending;
  assert.equal(app.state.busy,false); assert.equal(app.state.answerId,null); assert.equal(app.spoken.length,0);
  assert.equal(app.get('question').value,''); assert.equal(app.get('ask').disabled,false);
});
