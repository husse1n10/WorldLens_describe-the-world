const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {client} = require('./support/web_client.cjs');

const context = vm.createContext({window: {}});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../web/mobile.js'), 'utf8'), context);

test('spoken photo choices accept common English and French ordinals and numbers', () => {
  const index = context.spokenPhotoIndex;
  assert.equal(index('The second one.', 'en'), 1);
  assert.equal(index('Photo 3', 'en'), 2);
  assert.equal(index('La deuxième !', 'fr'), 1);
  assert.equal(index('Numéro un', 'fr'), 0);
  assert.equal(index('Troisième photo', 'fr'), 2);
});

test('ambiguous, negated and empty transcripts leave the photo unselected', () => {
  const index = context.spokenPhotoIndex;
  assert.equal(index('first or second', 'en'), -1);
  assert.equal(index('not the second one', 'en'), -1);
  assert.equal(index('la première ou la deuxième', 'fr'), -1);
  assert.equal(index('', 'fr'), -1);
  assert.equal(index('photo 4', 'en'), -1);
});

test('automatic announcements use confident OCR from a clear photo', () => {
  const reading = context.signAnnouncementReading;
  const regions = [{text: 'SALLE B', score: 0.93}, {text: 'unreliable text', score: 0.79}];
  assert.equal(reading({ocr_evidence: regions}).text, 'SALLE B');
  assert.equal(reading({ocr_evidence: regions, image_quality: {issues: ['blurred']}}), null);
  assert.equal(reading({ocr_evidence: [], readable_text: ['Unverified caption text']}), null);
  assert.equal(reading({ocr_evidence: [{text: 'uncertain', score: 0.79}]}), null);
});

test('the sign comparison ignores casing, accents, and OCR word spacing', () => {
  const reading = text => context.signAnnouncementReading({ocr_evidence: [{text, score: 0.92}]});
  assert.equal(reading(' Entrée B. ').key, reading('ENTREEB').key);
  assert.notEqual(reading('Entrée B').key, reading('Entrée A').key);
  assert.equal(reading('…'), null);
});

function sample(values) {
  const data = new Uint8ClampedArray(9 * 9 * 4);
  for (let index = 0; index < 81; index++) {
    const value = values[index % values.length];
    data.set([value, value, value, 255], index * 4);
  }
  return {width: 9, height: 9, data};
}

function framingSample({letterHeight = 26, shift = 0, background = 190, ink = 25} = {}) {
  const width = 120, height = 90;
  const data = new Uint8ClampedArray(width * height * 4);
  for (let row = 0; row < height; row++) {
    for (let col = 0; col < width; col++) {
      const x = col - 25 - shift;
      const stroke = row >= 32 && row < 32 + letterHeight && x >= 0 && x < 56 && x % 7 < 3;
      const value = stroke ? ink : background;
      data.set([value, value, value, 255], (row * width + col) * 4);
    }
  }
  return {data, width, height};
}

test('live framing distinguishes poor light, a washed-out view, and an empty frame', () => {
  const {signFrameMetrics, signFramingCue} = client().context;
  assert.equal(signFramingCue(signFrameMetrics(sample([20]))), 'dark');
  assert.equal(signFramingCue(signFrameMetrics(sample([248]))), 'glare');
  assert.equal(signFramingCue(signFrameMetrics(sample([150]))), 'center');
});

test('small printed detail prompts a closer view and larger steady lettering is ready', () => {
  const {signFrameMetrics, signFramingCue} = client().context;
  const small = signFrameMetrics(framingSample({letterHeight: 3}));
  const large = signFrameMetrics(framingSample());
  assert.equal(signFramingCue(small, small), 'closer');
  assert.equal(signFramingCue(large, large), 'steady');
  const lightOnDark = signFrameMetrics(framingSample({background: 75, ink: 235}));
  assert.equal(signFramingCue(lightOnDark, lightOnDark), 'steady');
});

test('live framing detects movement without mistaking a uniform exposure change for motion', () => {
  const {signFrameMetrics, signFramingCue} = client().context;
  const previous = signFrameMetrics(framingSample());
  assert.equal(signFramingCue(signFrameMetrics(framingSample({shift: 15})), previous), 'moving');
  const brighter = signFrameMetrics(framingSample({background: 210, ink: 45}));
  assert.equal(signFramingCue(brighter, previous), 'steady');
});

function cameraBurst(onWait) {
  const app = client();
  const frames = [sample([98, 120, 141, 120]), sample([25, 215]), sample([3, 24])];
  const encoded = [];
  let captures = 0;
  app.document.createElement = tag => {
    assert.equal(tag, 'canvas');
    let frame;
    const canvas = {toBlob(callback, type) {
      encoded.push(frame);
      callback(new Blob([String(frame)], {type}));
    }};
    canvas.getContext = () => ({
      drawImage(source) {
        if (source === video) { frame = ++captures; canvas.frame = frame; }
        else frame = source.frame;
      },
      getImageData() { return frames[frame - 1]; },
    });
    return canvas;
  };
  app.context.setTimeout = (callback, delay) => {
    assert.equal(delay, 160);
    app.advance(delay);
    onWait?.();
    callback();
  };
  const video = {readyState: 2, videoWidth: 720, videoHeight: 480};
  return {capture: signal => app.context.captureSignBurst(video, signal), encoded,
    captures: () => captures, now: () => app.retentionNow()};
}

test('the sign burst encodes only the sharp, well-lit frame and keeps its capture time', async () => {
  const camera = cameraBurst();
  const start = camera.now();
  const photo = await camera.capture(new AbortController().signal);
  assert.equal(camera.captures(), 3);
  assert.deepEqual(camera.encoded, [2]);
  assert.equal(photo.index, 2);
  assert.equal(photo.count, 3);
  assert.equal(photo.capturedAt, start + 160);
  assert.equal(await photo.image.text(), '2');
});

test('cancelling during the sign burst stops capture before encoding', async () => {
  const controller = new AbortController();
  const camera = cameraBurst(() => controller.abort());
  assert.equal(await camera.capture(controller.signal), null);
  assert.equal(camera.captures(), 1);
  assert.deepEqual(camera.encoded, []);
});
