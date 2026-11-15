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
  const video = app.get('video');
  app.document.createElement = tag => tag === 'canvas' ? {
    getContext: () => ({
      drawImage(source) { if (source === video) captured++; },
      getImageData(_x, _y, width, height) {
        return {width, height, data: new Uint8ClampedArray(width * height * 4).fill(128)};
      },
    }),
    toBlob: callback => callback(new Blob(['frame'], {type: 'image/jpeg'})),
  } : create(tag);
  // Advance the gaps between frames without firing the request timeout.
  app.context.setTimeout = (callback, delay) => {
    if (delay === 160) queueMicrotask(callback);
  };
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
  assert.match(app.get('cloud-copy').textContent, /one face-covered photo to Microsoft Azure for each sign reading/);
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

test('a sign camera with local fallback can start without Azure consent', async () => {
  const {app, sent, cameraRequests} = setup();
  app.state.caps.sign_consent_version = signConsent;
  const opening = app.get('open-sign-camera').onclick();
  assert.equal(app.get('cloud-label').hidden, false);
  assert.match(app.get('cloud-copy').textContent, /Optional/);
  app.get('everyone').checked = true;
  app.get('allow').onclick();
  await opening;
  assert.equal(cameraRequests(), 1);
  assert.deepEqual(JSON.parse(sent[1].options.body), {decision: 'allow', cloud_allowed: false, version: signConsent});
});

test('a tap samples three frames, uploads one photo, and replays without another upload', async () => {
  const {app, sent, captured} = setup();
  await openCamera(app);
  let finish;
  app.context.fetch = (url, options) => {
    sent.push({url, options});
    return new Promise(resolve => { finish = resolve; });
  };
  const reading = app.get('read-sign').onclick();
  await app.get('read-sign').onclick();
  await tick();
  assert.equal(app.get('read-sign')['aria-disabled'], 'true');
  assert.equal(captured(), 3);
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
  assert.match(app.get('sign-status').textContent, /read the sign. Take another photo/);
  assert.equal(app.get('repeat-sign').hidden, true);
  app.context.fetch = async () => { throw new TypeError('Failed to fetch'); };
  await app.get('read-sign').onclick();
  assert.match(app.get('sign-status').textContent, /Check your connection, then take another photo/);
  assert.equal(app.get('read-sign')['aria-disabled'], 'false');
});

test('sign audio uses the selected language, replays without a request, and stops on expiry', async () => {
  const {app, sent} = setup();
  const players = [];
  app.context.atob = atob;
  app.context.Audio = class {
    constructor() { players.push(this); }
    addEventListener() {}
    async play() { this.playing = true; }
    pause() { this.playing = false; }
  };
  await openCamera(app);
  app.get('language').value = 'fr';
  app.context.fetch = async (url, options) => {
    sent.push({url, options});
    return ok({text: 'Entrée', audio_wav: 'UklGRg==', expires_at: new Date(Date.now() + 1000).toISOString()});
  };
  await app.get('read-sign').onclick();
  assert.equal(sent[2].options.body.get('voice_language'), 'fr');
  assert.equal(players[0].playing, true);
  assert.equal(app.spoken.length, 0);

  await app.get('repeat-sign').onclick();
  assert.equal(players[0].playing, false);
  assert.equal(players[1].playing, true);
  assert.equal(sent.length, 3);

  app.advance(2000);
  app.expireMemory();
  assert.equal(players[1].playing, false);
  assert.equal(app.get('repeat-sign').hidden, true);
  assert.deepEqual(app.revoked, players.map(player => player.src));
});

test('an unreadable photo shows and speaks one retry hint without another upload', async () => {
  const {app, sent, captured} = setup();
  await openCamera(app);
  app.get('language').value = 'fr';
  const hint = 'Tenez le téléphone bien immobile et reprenez la photo.';
  app.context.fetch = async (url, options) => {
    sent.push({url, options});
    return ok({text: '', retry_hint: hint, expires_at: '2099-01-01T00:00:00Z'});
  };
  await app.get('read-sign').onclick();
  assert.equal(captured(), 3);
  assert.equal(sent.length, 3);
  assert.equal(app.get('sign-result').textContent, hint);
  assert.equal(app.get('repeat-sign').hidden, true);
  assert.deepEqual(app.spoken.map(({text, lang}) => [text, lang]), [['Texte illisible. Réessayez.', 'fr-FR']]);
});

test('blocked sign audio uses the device voice and releases the audio URL', async () => {
  const {app} = setup();
  app.context.atob = atob;
  app.context.Audio = class {
    addEventListener() {}
    async play() { throw new Error('Playback blocked'); }
    pause() {}
  };
  await openCamera(app);
  app.get('auto-speak').checked = false;
  app.get('language').value = 'fr';
  app.context.fetch = async () => ok({text: 'Entrée', audio_wav: 'UklGRg==', expires_at: '2099-01-01T00:00:00Z'});
  await app.get('read-sign').onclick();
  await app.get('repeat-sign').onclick();
  assert.deepEqual(app.spoken.map(({text, lang}) => [text, lang]), [['Entrée', 'fr-FR']]);
  assert.equal(app.revoked.length, 1);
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
