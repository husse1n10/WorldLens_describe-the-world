const test=require('node:test');
const assert=require('node:assert/strict');
const {client}=require('./support/web_client.cjs');
const base=Date.parse('2026-11-05T10:00:00Z');
const iso=ms=>new Date(base+ms).toISOString();
const candidate={id:'older-frame',captured_at:iso(-200000),expires_at:iso(10000),description:'Possible red cup'};
const ok=value=>({ok:true,status:200,json:async()=>value});

test('ambiguous result offers explicit frames and sends the chosen source on the next question',async()=>{
 const app=client(); app.syncClock(iso(0)); app.state.polling=true; app.get('question').value='Where is the cup?';
 let sent;
 app.context.fetch=async(_url,options)=>{sent=JSON.parse(options.body);return ok({id:'q',answer:'Choose a frame.',language:'en',outcome:'needs_selection',expires_at:iso(20000),sources:[],candidates:[candidate]});};
 await app.ask(); assert.equal(app.get('candidate-frames').hidden,false); assert.equal(app.state.selected,null);
 app.get('candidate-frames').children[0].onclick(); assert.equal(app.state.selected,candidate.id);
 assert.equal(app.document.activeElement,app.get('question')); assert.equal(app.get('candidate-frames').hidden,true);
 await app.renderFrames([],0); assert.equal(app.state.selected,candidate.id);
 await app.ask(); assert.equal(sent.analysis_id,candidate.id); assert.equal(sent.session_id,undefined);
});

test('candidate text uses literal DOM content and expiry clears choices outside the recent thumbnail list',()=>{
 const app=client(); app.syncClock(iso(0)); app.renderCandidates([{...candidate,description:'<img onerror=bad>'}]);
 assert.match(app.get('candidate-frames').textContent,/<img onerror=bad>/);
 app.advance(10000); app.expireMemory(); assert.equal(app.get('candidate-frames').hidden,true); assert.equal(app.state.candidates.length,0);
});

test('revocation clears selected candidate metadata and all candidate descriptions',()=>{
 const app=client(); app.syncClock(iso(0)); app.renderCandidates([candidate]); app.selectFrame(candidate); app.clearMemory();
 assert.equal(app.state.selectedFrame,null); assert.equal(app.state.candidates.length,0); assert.equal(app.get('candidate-frames').children.length,0);
});

test('a removed explicit source is cleared when its question returns 404',async()=>{
 const app=client(); app.syncClock(iso(0)); app.state.polling=true; app.selectFrame(candidate); app.get('question').value='Read it';
 app.context.fetch=async()=>({ok:false,status:404,json:async()=>({detail:'Source deleted'})});
 await app.ask(); assert.equal(app.state.selected,null); assert.equal(app.state.selectedFrame,null);
});

test('model status distinguishes first loading, active work, idle and failure without invented percentages',()=>{
 const app=client();
 app.showInference({stages:{vision:{state:'loading'}}}); assert.match(app.get('inference-status').textContent,/first use/);
 app.showInference({busy:true,stages:{ocr:{state:'busy'}}}); assert.match(app.get('inference-status').textContent,/Reading text/);
 app.showInference({stages:{ocr:{state:'ready'}}}); assert.match(app.get('inference-status').textContent,/idle/);
 app.showInference({stages:{ocr:{state:'error'}}}); assert.match(app.get('inference-status').textContent,/failed/);
 assert.doesNotMatch(app.get('inference-status').textContent,/%/);
});

test('late status response from an earlier session cannot overwrite current status',async()=>{
 const app=client(); app.state.caps={mode:'local'}; let finish;
 app.context.fetch=()=>new Promise(resolve=>finish=resolve);
 const pending=app.pollStatus(); app.state.generation++; app.get('inference-status').textContent='Current session';
 finish(ok({inference:{stages:{vision:{state:'loading'}}}})); await pending;
 assert.equal(app.get('inference-status').textContent,'Current session'); assert.equal(app.state.statusPolling,false);
});
