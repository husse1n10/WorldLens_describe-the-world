const test = require('node:test');
const assert = require('node:assert/strict');
const {client} = require('./support/web_client.cjs');

const signConsent = '2026-11-azure-sign-v1';
const ok = value => ({ok: true, status: 200, json: async () => value});
const tick = () => new Promise(resolve => setImmediate(resolve));

function setup() {
  const app = client();
  const sent = [];
  let stopped = 0, captured = 0, cameraRequests = 0;
  const track = {stop() { stopped++; }, addEventListener() {}};
  const media = {getVideoTracks: () => [track], getTracks: () => [track]};
  app.state.caps = {privacy_ready: true, azure_sign_consent_version: signConsent};
  app.state.polling = true;
  app.context.navigator.mediaDevices = {getUserMedia: async options => {
    assert.equal(options.video.facingMode.ideal, 'environment');
    assert.equal(options.audio, false);
    cameraRequests++;
    return media;
  }};
  app.context.RTCPeerConnection = class { constructor() { assert.fail('Sign camera should use a local preview'); } };
  const create = app.document.createElement;
  app.document.createElement = tag => tag === 'canvas' ? {
    getContext: () => ({drawImage() { captured++; }}),
    toBlob: callback => callback(new Blob(['frame'], {type: 'image/jpeg'})),
  } : create(tag);
  Object.assign(app.get('video'), {readyState: 2, videoWidth: 1920, videoHeight: 1080});
  app.context.fetch = async (url, options) => {
    sent.push({url, options});
    if (url === '/sessions') return ok({id: 'sign-session'});
    return ok({});
  };
  app.controls();
  return {app, sent, cameraRequests: () => cameraRequests, captured: () => captured, stopped: () => stopped};
}

async function openCamera(app) {
  const opening = app.get('open-sign-camera').onclick();
  app.get('everyone').checked = true;
  app.get('cloud').checked = true;
  app.get('allow').onclick();
  await opening;
}

test('sign camera requires separate Azure consent before opening and never uploads until asked', async () => {
  const {app, sent, cameraRequests, captured} = setup();
  const opening = app.get('open-sign-camera').onclick();
  assert.match(app.get('cloud-copy').textContent, /each time I select Read sign/);
  app.get('everyone').checked = true;
  app.get('allow').onclick();
  assert.equal(app.get('permission-error').hidden, false);
  assert.equal(sent.length, 0);
  assert.equal(cameraRequests(), 0);
  app.get('deny').onclick();
  await opening;
  assert.equal(app.state.session, 'session-1');

  await openCamera(app);
  assert.equal(cameraRequests(), 1);
  assert.equal(captured(), 0);
  assert.deepEqual(sent.map(({url}) => url), ['/sessions', '/sessions/sign-session/consent']);
  assert.deepEqual(JSON.parse(sent[1].options.body), {decision: 'allow', cloud_allowed: true, version: signConsent});
  assert.equal(app.document.activeElement, app.get('read-sign'));
  assert.equal(app.get('read-sign').hidden, false);
  assert.equal(app.get('ask').disabled, true);
});

test('each tap uploads one snapshot and Repeat replays text without an upload', async () => {
  const {app, sent, captured} = setup();
  await openCamera(app);
  let finish;
  app.context.fetch = (url, options) => {
    sent.push({url, options});
    return new Promise(resolve => { finish = resolve; });
  };
  const reading = app.get('read-sign').onclick();
  await app.get('read-sign').onclick();
  assert.equal(app.get('read-sign')['aria-disabled'], 'true');
  assert.equal(captured(), 1);
  assert.equal(sent.length, 3);
  assert.equal(sent[2].url, '/sessions/sign-session/read-sign');
  assert.equal(sent[2].options.body.get('image').name, 'sign.jpg');
  finish(ok({text: 'Entrance', expires_at: '2099-01-01T00:00:00Z'}));
  await reading;
  assert.equal(app.get('sign-result').textContent, 'Entrance');
  assert.equal(app.get('read-sign')['aria-disabled'], 'false');
  assert.equal(app.get('repeat-sign').hidden, false);
  assert.deepEqual(app.spoken.map(item => item.text), ['Entrance']);
  app.get('repeat-sign').onclick();
  assert.deepEqual(app.spoken.map(item => item.text), ['Entrance', 'Entrance']);
  assert.equal(sent.length, 3);
});

test('missing text and network errors tell the user how to retry', async () => {
  const {app} = setup();
  await openCamera(app);
  app.context.fetch = async () => ok({text: ''});
  await app.get('read-sign').onclick();
  assert.match(app.get('sign-status').textContent, /No clear text detected. Move closer/);
  assert.equal(app.get('repeat-sign').hidden, true);
  app.context.fetch = async () => { throw new TypeError('Failed to fetch'); };
  await app.get('read-sign').onclick();
  assert.match(app.get('sign-status').textContent, /Check your internet connection.*Read sign again/);
  assert.equal(app.get('read-sign')['aria-disabled'], 'false');
});

test('stopping the camera aborts the request and discards a late result', async () => {
  const {app, stopped} = setup();
  await openCamera(app);
  let finish, signal;
  app.context.fetch = (url, options) => {
    if (url.endsWith('/stop')) return Promise.resolve(ok({stopped: true}));
    signal = options.signal;
    return new Promise(resolve => { finish = resolve; });
  };
  const reading = app.get('read-sign').onclick();
  await tick();
  app.get('stop-sign-camera').onclick();
  assert.equal(stopped(), 1);
  assert.equal(signal.aborted, true);
  assert.equal(app.document.activeElement, app.get('open-sign-camera'));
  finish(ok({text: 'Late reading', expires_at: '2099-01-01T00:00:00Z'}));
  await reading;
  assert.equal(app.get('sign-result').hidden, true);
  assert.equal(app.spoken.length, 0);
});
