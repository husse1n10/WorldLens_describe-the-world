// Browser-controller behavior with a small DOM/speech stub; no real browser/voice claim.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {client} = require('./support/web_client.cjs');

const dashboardContext = vm.createContext({window: {}});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../web/dashboard.js'), 'utf8'), dashboardContext);
const {matchingTextRegions} = dashboardContext;

function textRegion(text, y = 20) {
  return {text, box: [[8, y], [145, y + 3], [144, y + 22], [7, y + 19]]};
}

function highlightedLines(regions, answer, options = {}) {
  const result = {ocr_evidence: regions, text_translations: options.translations};
  const matches = matchingTextRegions(result, answer, options.language || 'en', 200, 160);
  return Array.from(matches, region => region.text);
}

test('answer highlights select the matching OCR line among similar signs', () => {
  const room = textRegion('LIBRARY ROOM B', 85);
  const evidence = {ocr_evidence: [textRegion('OFFICE HOURS', 15), textRegion('LIBRARY ROOM A', 50), room]};
  const matches = matchingTextRegions(evidence, 'I read “Library Room B”.', 'en', 200, 160);
  assert.deepEqual(Array.from(matches, region => region.text), ['LIBRARY ROOM B']);
  assert.deepEqual(JSON.parse(JSON.stringify(matches[0].points)), room.box);
  assert.deepEqual(highlightedLines(evidence.ocr_evidence, 'It said Library Room C.'), []);
});

test('a complete answer excerpt matches a longer line without picking the wrong room', () => {
  const regions = [textRegion('NORTH WING ROOM B'), textRegion('NORTH WING ROOM A', 60)];
  assert.deepEqual(highlightedLines(regions, 'It says “Room B”.'), ['NORTH WING ROOM B']);
  assert.deepEqual(highlightedLines(regions, 'It says Room B.'), ['NORTH WING ROOM B']);
  assert.deepEqual(highlightedLines([textRegion('ROOM 202')], 'It says room 2.'), []);
});

test('text matching handles accents, joined OCR words, and an explicitly saved translation', () => {
  assert.deepEqual(highlightedLines([textRegion('ENTREEB')], 'Le panneau indique « Entrée B ».', {language: 'fr'}), ['ENTREEB']);
  const region = textRegion('المدخل الرئيسي');
  const translation = {source_text: region.text, text: 'Entrée principale', english: 'Main entrance', language: 'fr'};
  assert.deepEqual(highlightedLines([region], 'Main entrance', {translations: [translation]}), [region.text]);
  assert.deepEqual(highlightedLines([region], '« Entrée principale »', {language: 'fr', translations: [translation]}), [region.text]);
});

test('missing, invalid, or out-of-image OCR boxes leave the source photo unmarked', () => {
  const text = 'ROOM B';
  const regions = [{text}, {text, box: [[0, 0], [1, 1], [2, 2], [3, 3]]},
    {text, box: [[210, 20], [250, 20], [250, 40], [210, 40]]}, {text, box: [[0, 0], [Infinity, 0], [12, 9], [0, 9]]}];
  assert.deepEqual(highlightedLines(regions, text), []);
  assert.deepEqual(highlightedLines(undefined, text), []);
  assert.deepEqual(highlightedLines([textRegion('VISIBLE TEXT')], 'Visible text reads “Room B”.'), []);
});

const question = {id: 'answer-1', question: 'Où est la tasse ?', answer: 'Aucune image pertinente.',
  created_at: '2026-11-03T10:00:00Z', language: 'fr', expires_at: '2099-01-01T00:00:00Z', sources: [], outcome: 'no_evidence'};

test('a refreshed history shows no-evidence answers and replays their saved language', async () => {
  const app = client();
  app.renderQuestions([question]);
  const card = app.get('question-history').children[0];
  assert.match(card.children[0].textContent, /No matching image/);
  assert.equal(card.children[2].textContent, question.answer);
  await card.children[3].onclick();
  assert.equal(app.calls[0].url, '/speech-text');
  assert.deepEqual(JSON.parse(app.calls[0].options.body), {question_id: question.id, language: 'fr'});
  assert.equal(app.spoken[0].lang, 'fr-FR');
});

test('all returned history entries appear, and unchanged polling preserves button focus', () => {
  const app = client();
  const items = Array.from({length: 7}, (_, i) => ({...question, id: 'answer-' + i}));
  app.renderQuestions(items);
  const card = app.get('question-history').children[0];
  app.renderQuestions(items);
  assert.equal(app.get('question-history').children.length, 7);
  assert.equal(app.get('question-history').children[0], card);
});

test('empty or expired history has a useful empty state', () => {
  const app = client();
  app.renderQuestions([]);
  assert.match(app.get('question-history').children[0].textContent, /No unexpired questions/);
});

test('expired answers cannot be replayed from cached text', async () => {
  const app = client();
  Object.assign(app.state, {answerId: question.id, answer: question.answer, polling: true});
  app.context.fetch = async () => ({ok: false, status: 404, json: async () => ({detail: 'Answer expired.'})});
  await app.readQuestion(question.id, 'fr');
  assert.equal(app.spoken.length, 0);
  assert.equal(app.state.answerId, null);
  assert.match(app.get('error').textContent, /expired/);
});

test('revoked consent clears displayed answers and stops replay', async () => {
  const app = client();
  app.renderQuestions([question]);
  app.context.fetch = async () => ({ok: false, status: 403, json: async () => ({detail: 'Revoked.'})});
  await app.readQuestion(question.id, 'fr');
  assert.equal(app.spoken.length, 0);
  assert.equal(app.state.allowed, false);
  assert.equal(app.state.questions.size, 0);
  assert.doesNotMatch(app.get('question-history').textContent, /Où est/);
});

for (const action of ['session changed', 'Stop voice pressed']) {
  test('an in-flight replay is discarded after ' + action, async () => {
    const app = client(); let resolve;
    app.context.fetch = () => new Promise(done => {resolve = done;});
    const pending = app.readQuestion(question.id, 'fr');
    if (action === 'session changed') app.state.generation++;
    else app.get('silence').onclick();
    resolve({ok: true, status: 200, json: async () => ({text: 'Must not be spoken'})});
    await pending;
    assert.equal(app.spoken.length, 0);
  });
}
