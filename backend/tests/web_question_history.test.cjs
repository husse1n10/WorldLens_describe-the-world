// Browser-controller behavior with a small DOM/speech stub; no real browser/voice claim.
const test = require('node:test');
const assert = require('node:assert/strict');
const {client} = require('./support/web_client.cjs');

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
