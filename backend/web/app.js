/* Local, same-origin client. Access tokens and camera frames are never put in storage. */
"use strict";
const $ = id => document.getElementById(id);
const mobile = window.worldLensMobile;
const dashboard = window.worldLensDashboard;
const state = {token: "", authMode: "legacy", signupEnabled: false, registering: false, account: null, canManage: true, caps: null, session: null, allowed: false, selected: null,
  pc: null, media: null, recorder: null, audio: null, generation: 0, busy: false,
  polling: false, frames: new Map(), questions: new Map(), signature: "", questionSignature: "", answer: "",
  view: "live", deleting: false, deletePending: false, recordRequest: false, recordJob: null, voiceFeedback: "",
  answerId: null, answerLanguage: "en", answerExpires: null, playback: 0, timer: null,
  clock: null, speechExpires: null, speechAudio: null, speechRequest: null, speechReplay: null, candidates: [], selectedFrame: null, statusPolling: false,
  signCamera: false, signRead: null, signResult: null, notices: [], noticeResult: null,
  imageSession: false, imageConsentVersion: null, imageAdminShare: false, imageSequence: 0, imageJob: null, imageResult: null};
let requests = new AbortController();
// Server time handles phone/laptop clock differences. Elapsed monotonic time
// prevents a clock rollback extending retention; wall time covers device sleep.
function retentionNow() {
  const clock = state.clock;
  return clock ? clock.server + Math.max(0, performance.now() - clock.monotonic, Date.now() - clock.wall) : Date.now();
}
function syncClock(value) {
  const server = Date.parse(value);
  if (!Number.isFinite(server)) return;
  const current = state.clock ? retentionNow() : server;
  state.clock = {server: Math.max(server, current), monotonic: performance.now(), wall: Date.now()};
}
function expired(value) { const at = Date.parse(value); return !Number.isFinite(at) || at <= retentionNow(); }
function signConsentVersion() {
  return state.caps?.sign_consent_version || state.caps?.azure_sign_consent_version;
}
function readingProviderLabel(provider) {
  return {azure: "Read with Azure", local: "Read locally", local_fallback: "Read locally · Azure unavailable"}[provider] || "";
}
function cloudVoiceEnabled() {
  return Boolean(mobile && state.caps?.chirp_voice && $("cloud-speech").checked);
}
function updateSpeechOutput() {
  $("speech-output").textContent = cloudVoiceEnabled()
    ? "Uses Google HD voice when available."
    : state.caps?.piper_answers ? "Uses Piper for English and French, with your device voice as a fallback."
      : "Uses your device’s available voice.";
}
function expireMemory() {
  if (state.account && expired(state.account.expires_at)) {
    clearAccount("Your sign-in expired. Sign in again.");
  }
  let framesChanged = false, questionsChanged = false;
  for (const [id, record] of state.frames) if (expired(record.expiresAt)) {
    if (record.url) URL.revokeObjectURL(record.url);
    record.img.removeAttribute("src"); record.node.remove(); state.frames.delete(id); framesChanged = true;
  }
  for (const [id, record] of state.questions) if (expired(record.expiresAt)) {
    record.node.remove(); state.questions.delete(id); questionsChanged = true;
  }
  if (framesChanged) {
    state.signature = "";
    $("memory-count").textContent = `${state.frames.size} ${state.frames.size === 1 ? "frame" : "frames"}`;
    if (!state.frames.size) $("timeline").replaceChildren(emptyState("No unexpired frames", "Temporary frames expire automatically, including when the connection is lost."));
  }
  if (questionsChanged) {
    state.questionSignature = ""; $("question-count").textContent = String(state.questions.size);
    if (!state.questions.size) $("question-history").replaceChildren(emptyState("No unexpired questions", "Ask about your recent memory from the Live screen."));
  }
  if (state.speechExpires && expired(state.speechExpires)) {
    stopPlayback();
  }
  if (state.speechReplay && expired(state.speechReplay.expires_at)) state.speechReplay = null;
  if (state.answerId && expired(state.answerExpires)) clearAnswer("This answer has expired.");
  if (state.selectedFrame && expired(state.selectedFrame.expires_at)) {
    selectFrame(null); $("question-source").textContent = mobile
      ? "That photo expired. Choose a newer photo."
      : "Selected frame expired. Choose a new frame or search recent memory.";
    if (mobile && state.view === "question") error($("question-source").textContent);
  }
  const candidates = state.candidates.filter(frame => !expired(frame.expires_at));
  if (candidates.length !== state.candidates.length) renderCandidates(candidates);
  if (state.imageResult && expired(state.imageResult.expires_at)) clearImageResult("This image result expired. Choose an image to test again.");
  if (state.imageJob && expired(state.imageJob.expires_at)) {
    state.imageJob = null; clearImageResult("This image expired before its result was available. Choose an image to test again.");
  }
  if (state.signResult && expired(state.signResult.expires_at)) {
    clearSignResult(); signStatus("Sign text expired. Take another photo to read it again.", "retry");
  }
  state.notices = state.notices.filter(notice => !expired(notice.expires_at));
  if (state.noticeResult?.expires_at && expired(state.noticeResult.expires_at)) clearNoticeResult();
  mobile?.expireSigns();
  controls();
}
function error(message = "") {
  if ($("error").textContent !== message) $("error").textContent = message;
  $("error").hidden = !message;
}
function controls() {
  const recording = state.recorder?.state === "recording";
  const locked = !!state.pc || !!state.media || state.busy || !!state.audio || state.recordRequest;
  const viewer = $("role").value === "viewer";
  const signOpen = state.signCamera && !!state.media;
  $("start").disabled = !state.caps || locked || !!state.imageJob || state.deletePending || (!viewer && !state.caps.privacy_ready);
  $("image-file").disabled = !state.caps || !state.caps.privacy_ready || locked || !!state.imageJob || state.deletePending || viewer;
  $("analyse-image").disabled = $("image-file").disabled || !$("image-file").files?.length;
  $("azure-image").hidden = !state.caps?.azure_read_consent_version;
  $("azure-image").disabled = $("azure-image").hidden || $("analyse-image").disabled;
  $("azure-describe-image").hidden = !state.caps?.azure_vision_consent_version;
  $("azure-describe-image").disabled = $("azure-describe-image").hidden || $("analyse-image").disabled;
  if (mobile) {
    $("photo-mode").disabled = $("image-file").disabled;
    $("photo-azure-tools").hidden = $("azure-image").hidden && $("azure-describe-image").hidden;
    $("cloud-speech-option").hidden = !state.caps?.chirp_voice;
  }
  $("ask-image").disabled = !state.allowed || !state.imageResult || locked;
  $("image-test").hidden = viewer;
  $("sign-reader").hidden = viewer || !signConsentVersion();
  $("open-sign-camera").hidden = signOpen;
  $("open-sign-camera").disabled = $("sign-reader").hidden || $("start").disabled;
  $("read-sign").hidden = $("stop-sign-camera").hidden = !signOpen;
  $("read-sign").setAttribute("aria-disabled", String(!signOpen || !!state.signRead));
  $("repeat-sign").hidden = !state.signResult;
  $("stop").hidden = state.signCamera;
  $("stop").disabled = !state.pc && !state.media && !state.audio && !state.recordRequest;
  $("revoke").disabled = !state.session || !state.canManage || state.deleting;
  $("ask").disabled = !state.allowed || state.signCamera || !state.canManage || state.busy || !!state.audio || state.recordRequest;
  $("record").disabled = !state.allowed || state.signCamera || !state.canManage || !state.caps?.voice_input || state.busy || state.recordRequest;
  $("speak").disabled = !state.answerId || !state.allowed || state.busy;
  $("connect").disabled = locked || state.deleting || !!state.account;
  $("token").disabled = locked || state.deleting || state.authMode === "accounts";
  for (const name of ["username", "password"]) $(name).disabled = $("connect").disabled || state.authMode !== "accounts";
  $("confirm-password").disabled = $("connect").disabled || !state.registering;
  $("signup-toggle").hidden = !state.signupEnabled;
  $("signup-toggle").disabled = $("connect").disabled;
  $("connect-form").hidden = !!state.account;
  $("sign-out").hidden = !state.account;
  $("sign-out").disabled = state.deleting;
  $("admin-accounts").hidden = state.account?.role !== "admin";
  if (!mobile || dashboard) {
    $("sessions").disabled = locked;
    $("refresh-sessions").disabled = locked || !state.caps;
  }
  for (const name of ["role", "language", "mode", "target"]) $(name).disabled = locked || state.deletePending;
  $("session-bar").hidden = !state.session;
  $("session-label").textContent = state.deletePending ? "Deletion needs attention" : state.imageSession ? "Saved-image session" : signOpen ? "Sign camera open" : state.pc ? "Session open" : "Camera stopped";
  $("session-detail").textContent = state.deletePending ? "Keep this tab open and retry Stop & delete session."
    : state.signCamera ? "Stop & delete if anyone says no." : "Stop the stream to pause. Stop & delete if anyone says no.";
  $("options-hint").textContent = locked ? "Stop the stream or finish your question before changing these options." : viewer ? "The phone controls capture mode. Choose the language for your questions." : "Choose your mode and language before starting.";
  if (!mobile) {
    const voiceHint = recording ? "Recording… Select Stop recording when you are done (15 seconds maximum)."
      : state.recordRequest ? "Waiting for microphone permission…"
      : !state.caps ? "Connect to check voice availability. You can also type a question."
      : !state.caps.voice_input ? "Voice input is unavailable in this server mode. Type your question instead."
      : state.voiceFeedback || "Record up to 15 seconds, then review the transcript.";
    if ($("voice-hint").textContent !== voiceHint) $("voice-hint").textContent = voiceHint;
    $("record").setAttribute("aria-pressed", String(recording));
  }
  $("camera-empty").hidden = !!$("video").srcObject;
  $("video").setAttribute("aria-hidden", String(!$("video").srcObject));
  $("video-caption").hidden = !$("video").srcObject;
  $("video-caption").textContent = viewer ? "Detected faces covered" : "Local camera preview";
  $("live-status").setAttribute("data-live", String(state.pc?.connectionState === "connected"));
  renderNoticeControls();
  mobile?.render();
}
function showView(view, focus = true) {
  if (mobile) return mobile.showView(view, focus);
  if (!["live", "memory", "settings"].includes(view)) view = "live";
  state.view = view;
  for (const name of ["live", "memory", "settings"]) {
    $("view-" + name).hidden = name !== view;
    if (name === view) $("nav-" + name).setAttribute("aria-current", "page");
    else $("nav-" + name).removeAttribute("aria-current");
  }
  document.title = `Describe the World · ${view[0].toUpperCase() + view.slice(1)}`;
  if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
  if (focus) { $(view + "-heading").focus({preventScroll: true}); window.scrollTo({top: 0}); }
}
function showMemory(kind) {
  if (mobile) return mobile.showMemory(kind);
  const questions = kind === "questions";
  $("frames-content").hidden = questions; $("questions-content").hidden = !questions;
  $("show-frames").setAttribute("aria-pressed", String(!questions));
  $("show-questions").setAttribute("aria-pressed", String(questions));
}
function emptyState(title, copy) {
  const node = element("div", "", "empty-state");
  node.append(element("h2", title), element("p", copy)); return node;
}
// Insert new rows without detaching unchanged controls or the focused element.
function reconcile(container, nodes) {
  const keep = new Set(nodes); let next = container.firstChild;
  for (const node of nodes) {
    if (node === next) next = next.nextSibling;
    else container.insertBefore(node, next);
  }
  for (const child of [...container.children]) if (!keep.has(child)) child.remove();
}
function selectFrame(frame) {
  if (frame && expired(frame.expires_at)) {
    expireMemory();
    error(mobile ? "That photo expired. Choose another photo." : "This frame has expired. Choose a new frame.");
    return;
  }
  state.selected = frame?.id || null;
  state.selectedFrame = frame ? {id: frame.id, captured_at: frame.captured_at, expires_at: frame.expires_at} : null;
  $("question-source").textContent = frame
    ? `${mobile ? "Selected photo" : "Selected frame"} · ${new Date(frame.captured_at).toLocaleTimeString()}`
    : "Search recent session memory";
  $("use-memory").hidden = !frame;
  for (const [id, record] of state.frames) {
    record.node.classList.toggle("selected", id === state.selected);
    record.select.setAttribute("aria-pressed", String(id === state.selected));
  }
  if (frame) {
    mobile?.useSelectedFrame();
    showView(mobile ? "question" : "live");
    if (!mobile) $("question").focus();
  }
}
async function api(path, options = {}) {
  const {body, blob, signal = requests.signal, ...rest} = options;
  const response = await fetch(path, {...rest, cache: "no-store", signal,
    headers: {Authorization: `Bearer ${state.token}`, ...(body && !(body instanceof FormData) ? {"Content-Type": "application/json"} : {})},
    body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined});
  syncClock(response.headers?.get("X-Server-Time"));
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const issue = new Error(typeof data.detail === "string" ? data.detail : `Request failed (${response.status}).`);
    issue.status = response.status; throw issue;
  }
  return response.status === 204 ? null : blob ? response.blob() : response.json();
}
function releaseSpeechAudio() {
  const playing = state.speechAudio;
  if (!playing) return;
  state.speechAudio = null;
  playing.audio.pause();
  URL.revokeObjectURL(playing.url);
}
function stopPlayback() {
  state.playback++;
  state.speechExpires = null;
  state.speechRequest = null;
  releaseSpeechAudio();
  window.speechSynthesis?.cancel();
  mobile?.setPlaying(false);
}
function say(text, language = $("language").value, expiresAt = null, {onStart, onError} = {}) {
  if (expiresAt && expired(expiresAt)) return;
  stopPlayback();
  state.speechExpires = expiresAt;
  if (!("speechSynthesis" in window)) return error("Speech is unavailable in this browser. You can read the answer on screen.");
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = {en: "en-US", fr: "fr-FR", ar: "ar"}[language] || "en-US";
  if (dashboard) utterance.rate = dashboard.speechRate();
  const voice = speechSynthesis.getVoices().find(v => v.localService && v.lang.startsWith(language));
  if (voice) utterance.voice = voice;
  if (mobile) {
    const playback = state.playback;
    if (onStart) utterance.onstart = () => {
      if (playback === state.playback) onStart();
    };
    utterance.onend = () => {
      if (playback === state.playback) mobile.setPlaying(false);
    };
    utterance.onerror = () => {
      if (playback !== state.playback) return;
      mobile.setPlaying(false);
      onError?.();
    };
    mobile.setPlaying(true);
  }
  speechSynthesis.speak(utterance);
}
function clearMemory() {
  stopPlayback();
  state.speechReplay = null;
  for (const record of state.frames.values()) if (record.url) URL.revokeObjectURL(record.url);
  state.frames.clear(); state.questions.clear(); state.signature = ""; state.questionSignature = "";
  state.notices = []; clearNoticeResult();
  if ($("notice-name")) { $("notice-name").value = ""; $("notice-tools").open = false; }
  state.selected = null; state.selectedFrame = null; state.canManage = true; clearAnswer();
  $("timeline").replaceChildren(emptyState("No frames in this session", "Start a consented camera session to build temporary visual memory."));
  $("question-history").replaceChildren(emptyState("No questions yet", "Your unexpired questions will appear here."));
  $("memory-count").textContent = "0 frames"; $("question-count").textContent = "0";
  $("question").value = ""; $("question-source").textContent = "Search recent session memory";
  $("use-memory").hidden = true;
  resetImageTest();
  state.signCamera = false;
  clearSignResult(); signStatus("Open the sign camera to get started.");
  mobile?.clearMemory();
}
function clearImageResult(message = mobile ? "Choose a photo, then tap Analyze photo." : "Choose an image, then select Analyze image.") {
  state.imageResult = null; $("image-result").textContent = ""; $("image-result").hidden = true;
  $("ask-image").hidden = true; $("image-status").textContent = message;
}
function resetImageTest() {
  $("image-file").value = ""; state.imageJob = null; state.imageSession = false; state.imageSequence = 0;
  clearImageResult(state.caps ? undefined : "Connect to your laptop, then choose an image.");
}
function signStatus(message, stage = "off", options) {
  if (mobile) return mobile.setSignStage(stage, message, options);
  if ($("sign-status").textContent !== message) $("sign-status").textContent = message;
}
function clearSignResult() {
  state.signResult = null;
  $("sign-result").textContent = ""; $("sign-result").hidden = true;
}
async function playSpeech(result, {fallbackToDevice = false} = {}) {
  const {text, language, expires_at: expiresAt, audio_wav: wav} = result;
  if (expired(expiresAt)) return;
  if (!wav || typeof Audio === "undefined") return say(text, language, expiresAt);

  stopPlayback();
  const playback = state.playback;
  state.speechExpires = expiresAt;
  try {
    const audio = new Audio();
    const bytes = Uint8Array.from(atob(wav), character => character.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], {type: "audio/wav"}));
    state.speechAudio = {audio, url};
    audio.addEventListener("ended", () => {
      if (playback === state.playback) {
        releaseSpeechAudio();
        mobile?.setPlaying(false);
      }
    }, {once: true});
    audio.src = url;
    if (dashboard) audio.defaultPlaybackRate = audio.playbackRate = dashboard.speechRate();
    if (!dashboard) mobile?.setPlaying(true);
    await audio.play();
    if (dashboard && playback === state.playback) mobile.setPlaying(true);
  } catch (issue) {
    if (playback === state.playback && !fallbackToDevice && mobile && state.speechAudio && issue.name === "NotAllowedError") {
      mobile.prepareAudio(state.speechAudio.audio);
      return;
    }
    if (playback === state.playback) say(text, language, expiresAt);
  }
}
function repeatSign() {
  expireMemory();
  const result = state.signResult || mobile?.retryHint();
  if (result) return playSpeech(result);
}

const SIGN_FRAME_INSET = 0.1;

function sampleSignFrame(source, sourceWidth, sourceHeight, canvas, context, maxSide, inset = SIGN_FRAME_INSET) {
  const insetX = Math.floor(sourceWidth * inset);
  const insetY = Math.floor(sourceHeight * inset);
  const cropWidth = sourceWidth - 2 * insetX, cropHeight = sourceHeight - 2 * insetY;
  const scale = Math.min(1, maxSide / Math.max(cropWidth, cropHeight));
  const width = Math.max(1, Math.round(cropWidth * scale)), height = Math.max(1, Math.round(cropHeight * scale));
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
  context.drawImage(source, insetX, insetY, cropWidth, cropHeight, 0, 0, width, height);
  return context.getImageData(0, 0, width, height);
}

function signFrameMetrics({data, width, height}) {
  const gray = new Float32Array(width * height);
  let total = 0;
  for (let index = 0; index < gray.length; index++) {
    const pixel = index * 4;
    const value = 0.299 * data[pixel] + 0.587 * data[pixel + 1] + 0.114 * data[pixel + 2];
    gray[index] = value;
    total += value;
  }
  let sum = 0, squared = 0;
  for (let row = 1; row < height - 1; row++) {
    for (let col = 1; col < width - 1; col++) {
      const index = row * width + col;
      const laplacian = 4 * gray[index] - gray[index - 1] - gray[index + 1] - gray[index - width] - gray[index + width];
      sum += laplacian;
      squared += laplacian * laplacian;
    }
  }
  const count = Math.max(0, width - 2) * Math.max(0, height - 2);
  const sharpness = count ? Math.max(0, squared / count - (sum / count) ** 2) : 0;
  return {gray, width, height, sharpness, brightness: total / gray.length};
}

function signFrameScore(sample) {
  const {brightness, sharpness} = signFrameMetrics(sample);
  const exposure = Math.min(1, brightness / 65, (255 - brightness) / 20);
  return Math.log1p(sharpness) * exposure;
}

function signLetterBand({gray, width, height}) {
  let band = 0, tallest = 0;
  for (let row = 0; row < height; row++) {
    let edges = 0, lastEdge = -2;
    for (let col = 1; col < width; col++) {
      const pixel = row * width + col;
      if (col - lastEdge >= 2 && Math.abs(gray[pixel] - gray[pixel - 1]) >= 24) {
        edges++;
        lastEdge = col;
      }
    }
    // A few isolated edges could be the sign border. Look for rows of repeated strokes.
    band = edges >= 6 ? band + 1 : 0;
    tallest = Math.max(tallest, band);
  }
  return tallest;
}

function signFrameMoving({gray, width, height, brightness}, previous, region, dx = 0, dy = 0) {
  if (previous?.width !== width || previous.height !== height) return false;
  const left = Math.max(region?.left ?? 0, dx), right = Math.min(region?.right ?? width - 1, width - 1 + dx);
  const top = Math.max(region?.top ?? 0, dy), bottom = Math.min(region?.bottom ?? height - 1, height - 1 + dy);
  if (left > right || top > bottom) return true;
  const pixels = (right - left + 1) * (bottom - top + 1);
  const offset = dy * width + dx;
  let lightChange = brightness - previous.brightness;
  if (region) {
    let total = 0;
    for (let y = top; y <= bottom; y++) {
      for (let x = left; x <= right; x++) {
        const i = y * width + x;
        total += gray[i] - previous.gray[i - offset];
      }
    }
    lightChange = total / pixels;
  }
  let difference = 0;
  for (let y = top; y <= bottom; y++) {
    for (let x = left; x <= right; x++) {
      const index = y * width + x;
      difference += Math.abs(gray[index] - previous.gray[index - offset] - lightChange);
    }
  }
  return difference / pixels >= (region ? 18 : 6);
}

function signFramingCue(frame, previous) {
  const {width, height, brightness, sharpness} = frame;
  if (brightness < 46) return "dark";
  if (signFrameMoving(frame, previous)) return "moving";
  const band = signLetterBand(frame);
  if (brightness >= 238 && band < 2) return "glare";
  if (band < 2 || sharpness < 32) return "center";
  return band < Math.max(6, Math.round(Math.max(width, height) * 0.034)) ? "closer" : "steady";
}

function locateSignText({gray, width, height}, previousBand) {
  const maxGap = Math.max(8, Math.round(Math.min(width, height) * .12));
  let band = null, best = null, bestScore = 0;

  function finishBand() {
    if (!band) return;
    const {left, right, top, bottom, strength} = band;
    const rows = bottom - top + 1;
    const x = (left + right) / (2 * width), y = (top + bottom) / (2 * height);
    const centerDistance = Math.hypot(x - .5, y - .5);
    const trackingDistance = previousBand
      ? Math.hypot(x - (previousBand.left + previousBand.right) / (2 * width),
        y - (previousBand.top + previousBand.bottom) / (2 * height)) : 0;
    const score = strength / (.2 + centerDistance + .8 * trackingDistance);
    if (rows >= 4 && rows <= height * .36 && score > bestScore) {
      // Letter strokes change within the line. Borders and plain vertical stripes do not.
      let crossStrokes = 0;
      for (let x = left; x <= right; x++) {
        for (let y = top + 1; y <= bottom; y++) {
          if (Math.abs(gray[y * width + x] - gray[(y - 1) * width + x]) < 26) continue;
          crossStrokes++;
          break;
        }
      }
      if (crossStrokes >= Math.max(4, (right - left) * .12)) {
        best = band;
        bestScore = score;
      }
    }
    band = null;
  }

  for (let y = 1; y < height - 1; y++) {
    let first = 0, last = -maxGap, strokes = 0;
    let left = 0, right = 0, strength = 0;
    for (let x = 1; x < width - 1; x++) {
      const pixel = y * width + x;
      if (x - last < 2 || Math.abs(gray[pixel] - gray[pixel - 1]) < 26) continue;
      if (x - last > maxGap) { first = x; strokes = 0; }
      last = x;
      strokes++;
      if (strokes >= 6 && strokes > strength) { left = first; right = x; strength = strokes; }
    }
    if (!strength || (band && Math.min(band.right, right) - Math.max(band.left, left) < (right - left) * .5)) finishBand();
    if (!strength) continue;
    if (!band) band = {left, right, top: y, bottom: y, strength: 0};
    band.left = Math.min(band.left, left);
    band.right = Math.max(band.right, right);
    band.bottom = y;
    band.strength += strength;
  }
  finishBand();
  return best;
}

function guidedSignFraming(frame, previous, previousBand) {
  const {width, height, brightness, sharpness} = frame;
  if (brightness < 46) return {cue: "dark"};
  const tracking = previous?.width === width && previous.height === height ? previousBand : null;
  const band = locateSignText(frame, tracking);
  if (!band || sharpness < 32) return {cue: brightness >= 238 ? "glare" : "search"};
  if (band.bottom - band.top + 1 < Math.max(5, Math.round(Math.min(width, height) * .036))) return {cue: "closer", band};

  const x = (band.left + band.right) / (2 * width), y = (band.top + band.bottom) / (2 * height);
  if (band.right - band.left > width * .90) return {cue: "wider", band};
  const horizontal = x < .31 || band.left < width * .045 ? "left" : x > .69 || band.right > width * .955 ? "right" : null;
  const vertical = y < .29 || band.top < height * .045 ? "up" : y > .71 || band.bottom > height * .955 ? "down" : null;
  if (horizontal && (!vertical || Math.abs(x - .5) >= Math.abs(y - .5))) return {cue: horizontal, band};
  if (vertical) return {cue: vertical, band};
  if (tracking) {
    // Align small hand movements before comparing the text. The capture timer
    // still measures drift from the first centered frame.
    const dx = Math.round((band.left + band.right - tracking.left - tracking.right) / 2);
    const dy = Math.round((band.top + band.bottom - tracking.top - tracking.bottom) / 2);
    if (Math.hypot(dx, dy) > Math.max(4, Math.min(width, height) * .035)
      || signFrameMoving(frame, previous, band, dx, dy)) return {cue: "moving", band};
  }
  return {cue: "ready", x, y, band};
}

async function captureSignBurst(video, signal) {
  const sample = document.createElement("canvas");
  const sampleContext = sample.getContext("2d", {willReadFrequently: true});
  let candidate = document.createElement("canvas"), best = null, count = 0;
  for (let attempt = 0; attempt < 3; attempt++) {
    if (attempt) await new Promise(resolve => setTimeout(resolve, 160));
    if (signal.aborted || document.hidden) return null;
    if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) continue;
    const capturedAt = retentionNow();
    const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
    candidate.width = Math.max(1, Math.round(video.videoWidth * scale));
    candidate.height = Math.max(1, Math.round(video.videoHeight * scale));
    candidate.getContext("2d").drawImage(video, 0, 0, candidate.width, candidate.height);
    let score = 0;
    if (sampleContext) {
      // Give the sign in the aiming guide more weight than the edges of the scene.
      score = signFrameScore(sampleSignFrame(candidate, candidate.width, candidate.height, sample, sampleContext, 160));
    }
    count++;
    if (!best || score > best.score) {
      const spare = best?.canvas;
      best = {canvas: candidate, score, capturedAt, index: count};
      candidate = spare || document.createElement("canvas");
    }
  }
  if (!best) return null;
  const image = await new Promise(resolve => best.canvas.toBlob(resolve, "image/jpeg", 0.92));
  return image ? {image, capturedAt: best.capturedAt, index: best.index, count} : null;
}

async function readSign() {
  if (!state.signCamera || !state.media || !state.allowed || state.signRead || document.hidden) return;
  const video = $("video");
  const subject = dashboard ? "sign" : "phone";
  if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
    signStatus(`Camera is warming up. Hold the ${subject} steady.`, "connecting");
    return;
  }
  const request = new AbortController();
  const session = state.session, language = $("language").value;
  const guided = mobile?.beginSignCapture() || false;
  const french = language === "fr";
  const autoSpeak = guided || $("auto-speak").checked;
  const announce = (message, stage, aloud = guided, expiresAt = null) => {
    const spoken = aloud && Boolean(window.speechSynthesis);
    signStatus(message, stage, {language, spoken});
    if (spoken) say(message, language, expiresAt, {onError() {
      if (state.session === session) signStatus(message, stage, {language});
    }});
  };
  state.signRead = request; clearSignResult(); controls();
  stopPlayback();
  announce(french ? "Gardez le téléphone immobile." : `Hold the ${subject} steady.`, "reading", false);
  const timer = setTimeout(() => request.abort(), 35000);
  try {
    const photo = await captureSignBurst(video, request.signal);
    if (state.signRead !== request || document.hidden) return;
    if (!photo || request.signal.aborted) {
      announce(french ? "La photo a échoué. Gardez le téléphone immobile et réessayez."
        : `Could not take a photo. Hold the ${subject} steady and try again.`, "retry");
      return;
    }
    const {image, capturedAt} = photo;
    const body = new FormData();
    body.append("image", image, image.type === "image/png" ? "sign.png" : "sign.jpg");
    if (language === "en" || language === "fr") body.append("voice_language", language);
    if (cloudVoiceEnabled()) body.append("chirp", "true");
    announce(french ? "Photo prise. Lecture du panneau." : "Photo taken. Reading the sign.", "reading");
    const result = await api(`/sessions/${session}/read-sign`, {method: "POST", body, signal: request.signal});
    if (state.signRead !== request || document.hidden) return;
    if (!result.text) {
      if (result.retry_hint && !expired(result.expires_at)) {
        if (mobile) mobile.setRetryHint({text: result.retry_hint, language, expires_at: result.expires_at});
        else {
          $("sign-result").textContent = result.retry_hint;
          $("sign-result").lang = language;
          $("sign-result").hidden = false;
        }
        announce(mobile ? result.retry_hint : french ? "Texte illisible. Réessayez." : "No readable text. Try another photo.",
          "no-text", autoSpeak, result.expires_at);
      } else {
        announce(french ? "Je n’ai pas pu lire le panneau. Reprenez une photo."
          : "I couldn’t read the sign. Take another photo.", "no-text", autoSpeak);
      }
      return;
    }
    if (expired(result.expires_at)) {
      announce(french ? "Cette lecture a expiré. Reprenez une photo." : "This reading expired. Take another photo.", "retry");
      return;
    }
    state.signResult = {...result, language};
    $("sign-result").textContent = result.text;
    $("sign-result").lang = language;
    $("sign-result").hidden = false;
    mobile?.saveSign(state.signResult, capturedAt);
    const provider = readingProviderLabel(result.read_provider || "azure");
    const selection = photo.count > 1 ? `Selected frame ${photo.index} of ${photo.count}` : "";
    if ($("sign-provider")) $("sign-provider").textContent = [provider, selection].filter(Boolean).join(" · ");
    const deviceFallback = guided && Boolean(window.speechSynthesis);
    signStatus(mobile ? (french ? "Lecture prête." : "Sign text ready.")
      : `Sign text ready. ${provider}. Select Repeat sign text to hear it again.`, "result", {language, spoken: deviceFallback});
    if (autoSpeak) void playSpeech(state.signResult, {fallbackToDevice: deviceFallback});
  } catch (e) {
    if (state.signRead !== request || document.hidden) return;
    if (e.status === 401 && state.account) { clearAccount("Your sign-in expired. Sign in again."); return; }
    if ([403, 404, 409].includes(e.status)) {
      void stopStream();
      announce(french ? "La session est terminée. Rouvrez la caméra." : "This sign session ended. Open the sign camera again to retry.", "retry");
    } else if (request.signal.aborted || e.name === "TypeError") {
      announce(french ? "Vérifiez la connexion, puis reprenez une photo." : "Check your connection, then take another photo.", "connection");
    } else {
      announce(french ? "La photo est illisible. Attendez un instant, puis réessayez."
        : "The photo could not be read. Wait a moment, then take another photo.", "retry");
    }
  } finally {
    clearTimeout(timer);
    if (state.signRead === request) { state.signRead = null; controls(); }
  }
}
function clearAnswer(message = "A little context starts with a question.") {
  state.answer = ""; state.answerId = null; state.answerExpires = null;
  renderCandidates([]);
  $("answer").textContent = message; $("evidence").textContent = "";
  if (mobile) {
    mobile.clearAnswerPhoto();
    $("answer-question").textContent = "";
    $("photo-question").textContent = "";
  }
}
function renderCandidates(items) {
  state.candidates = items.filter(frame => !expired(frame.expires_at));
  if (mobile) return mobile.renderPhotoChoices(state.candidates);
  const nodes = state.candidates.map(frame => {
    const button = element("button", "", "secondary candidate-frame"); button.type = "button";
    const title = element("strong", `Use frame from ${new Date(frame.captured_at).toLocaleTimeString()}`);
    const detail = element("span", frame.description || "Recorded image"); detail.dir = "auto";
    button.append(title, detail, element("small", `Expires ${new Date(frame.expires_at).toLocaleTimeString()}`));
    button.onclick = () => { selectFrame(frame); renderCandidates([]); };
    return button;
  });
  $("candidate-frames").replaceChildren(...nodes); $("candidate-frames").hidden = !nodes.length;
}
function inferenceStatus(message) {
  // Avoid announcing the same live-region message on every status poll.
  if ($("inference-status").textContent !== message) $("inference-status").textContent = message;
}
function showInference(info) {
  const labels = {ocr: "Reading text", vision: "Image analysis", objects: "Checking objects", embedding: "Preparing memory search",
    translation: "Translation", transcription: "Transcribing speech", retrieval: "Searching memory"};
  if (!info) { inferenceStatus(state.caps?.mode === "demo" ? "Synthetic demo — no AI models are running." : "Processing status is unavailable in this server mode."); return; }
  const stages = Object.entries(info.stages || {}).filter(([key]) => labels[key]);
  const active = stages.find(([, value]) => ["loading", "busy"].includes(value.state));
  const failed = stages.some(([, value]) => value.state === "error");
  inferenceStatus(active ? `${labels[active[0]]}${active[1].state === "loading" ? " — loading for the first use" : ""}…` : info.busy ? "Processing on your laptop…" : info.waiting ? "Waiting for the current model task…" : failed ? "A model task failed. Check the server details or try a new capture." : stages.length ? "Models idle. Ready for the next task." : "Models load when first needed. The first result can take longer.");
}
async function pollStatus() {
  if (!state.caps || state.statusPolling || document.hidden) return;
  const generation = state.generation;
  state.statusPolling = true;
  try {
    const caps = await api("/status");
    if (generation === state.generation) { showInference(caps.inference); $("arabic-status").textContent = caps.arabic_text_enabled ? "Enabled · models load when needed" : "Off in server settings"; }
  } catch (e) {
    if (generation === state.generation) {
      if (e.status === 401 && state.account) clearAccount("Your sign-in expired. Sign in again.");
      else inferenceStatus("Unable to refresh model status. Check the laptop connection.");
    }
  }
  finally { state.statusPolling = false; }
}
function readQuestion(id, language) {
  if (id) return readStoredSpeech({question_id: id}, language);
}
async function readStoredSpeech(source, language) {
  if (!state.allowed) return;
  expireMemory();
  if (!state.allowed || document.hidden) return;
  stopPlayback();
  const generation = state.generation, session = state.session, playback = state.playback;
  state.speechRequest = playback;
  const chirp = cloudVoiceEnabled();
  const key = JSON.stringify({...source, language});
  const replay = chirp && state.speechReplay?.key === key ? state.speechReplay : null;
  const path = replay ? "/speech-text" : chirp ? "/speech-text?chirp=true"
    : state.caps?.piper_answers ? "/speech-text?piper=true" : "/speech-text";
  try {
    // Validate retention and consent at playback time, including after refresh.
    const result = await api(path, {method: "POST", body: {...source, language}});
    if (generation === state.generation && session === state.session && state.allowed && playback === state.playback && !document.hidden) {
      if (expired(result.expires_at)) { expireMemory(); return; }
      const resolvedLanguage = result.language || language;
      if (replay && replay.text === result.text && replay.language === resolvedLanguage) result.audio_wav = replay.audio_wav;
      if (chirp && result.audio_wav) state.speechReplay = {...result, key, language: resolvedLanguage};
      await playSpeech({...result, language: resolvedLanguage});
    }
  } catch (e) {
    if (generation !== state.generation) return;
    if (e.status === 403) { state.generation++; state.allowed = false; stopMedia(); clearMemory(); }
    if (e.status === 404) {
      if (state.speechReplay?.key === key) state.speechReplay = null;
      if (source.question_id && state.answerId === source.question_id) clearAnswer("This answer has expired or was deleted.");
      state.questionSignature = ""; void poll();
    }
    error(e.message); controls();
  } finally {
    if (state.speechRequest === playback) state.speechRequest = null;
  }
}
function speakAnswer(answer) {
  if ((state.caps?.piper_answers || cloudVoiceEnabled()) && answer.id) return readQuestion(answer.id, answer.language);
  say(answer.answer, answer.language, answer.expires_at);
}
function renderQuestions(items) {
  items = items.filter(q => !expired(q.expires_at) && (!mobile || dashboard || q.outcome !== "needs_selection"));
  const signature = JSON.stringify(items);
  if (signature === state.questionSignature) return;
  state.questionSignature = signature;
  const wanted = new Set(items.map(q => q.id));
  for (const id of state.questions.keys()) if (!wanted.has(id)) state.questions.delete(id);
  const nodes = items.map(q => {
    let record = state.questions.get(q.id);
    if (!record) {
      const node = element("article", "", "qa past-question");
      const meta = element("p", "", "small"), question = element("strong", ""), answer = element("p", "");
      question.dir = "auto"; answer.dir = "auto";
      const read = element("button", "Read answer aloud", "secondary"); read.type = "button";
      node.append(meta, question, answer, read);
      record = {node, meta, question, answer, read}; state.questions.set(q.id, record);
    }
    record.expiresAt = q.expires_at;
    record.createdAt = q.created_at;
    if (dashboard) {
      record.source = q.sources?.[0];
      record.outcome = q.outcome;
    }
    record.meta.textContent = `${new Date(q.created_at).toLocaleTimeString()} · ${q.outcome === "needs_selection" ? "Frame choice needed" : q.sources?.length ? "Recorded image" : "No matching image"} · Expires ${new Date(q.expires_at).toLocaleTimeString()}`;
    record.question.textContent = q.question; record.answer.textContent = q.answer;
    record.answer.lang = q.language || "en";
    record.read.setAttribute("aria-label", `Read answer to: ${q.question}`);
    record.read.onclick = () => readQuestion(q.id, q.language || $("language").value);
    return record.node;
  });
  reconcile($("question-history"), nodes.length ? nodes : [emptyState("No unexpired questions", "Ask about your recent memory from the Live screen.")]);
  $("question-count").textContent = String(items.length);
}
async function renderFrames(items, generation) {
  items = items.filter(frame => !expired(frame.expires_at));
  const freshURLs = []; const prepared = [];
  try {
    for (const frame of items) {
      const prior = state.frames.get(frame.id);
      let url = prior?.url || null, attempts = prior?.attempts || 0;
      if (!url && attempts < 3) {
        attempts++;
        try {
          const blob = await api(`/analyses/${frame.id}/image`, {blob: true});
          if (generation !== state.generation) return;
          if (expired(frame.expires_at)) continue;
          url = URL.createObjectURL(blob); freshURLs.push(url);
        } catch (e) { if (e.status === 403 || e.name === "AbortError") throw e; }
      }
      if (generation !== state.generation) return;
      prepared.push({frame, prior, url, attempts});
    }
    const accepted = prepared.filter(({frame}) => !expired(frame.expires_at));
    const acceptedURLs = new Set(accepted.map(item => item.url));
    for (const url of freshURLs) if (!acceptedURLs.has(url)) URL.revokeObjectURL(url);
    const wanted = new Set(accepted.map(item => item.frame.id));
    for (const [id, record] of state.frames) if (!wanted.has(id)) {
      if (record.url) URL.revokeObjectURL(record.url); state.frames.delete(id);
    }
    const nodes = accepted.map(({frame, prior, url, attempts}) => {
      let record = prior;
      if (!record) {
        const node = element("article", "", "frame"), body = element("div", "", "frame-body");
        const img = document.createElement("img"); img.alt = "Retained frame with detected faces covered"; img.loading = "lazy";
        const time = element("p", "", "small"), title = element("strong", ""), description = element("p", "");
        const text = element("p", "", "visible-text"), status = element("p", "", "frame-state");
        const objects = element("p", "", "small"), processing = element("p", "", "small");
        description.dir = "auto"; text.dir = "auto";
        const select = element("button", mobile ? "Ask about this photo" : "Ask about this frame", mobile ? "button secondary" : "secondary"); select.type = "button";
        body.append(time, title, description, text, objects, processing, status, select); node.append(img, body);
        record = {node, img, time, title, description, text, objects, processing, status, select}; state.frames.set(frame.id, record);
      }
      record.url = url; record.attempts = attempts; record.expiresAt = frame.expires_at;
      record.capturedAt = frame.captured_at;
      record.sequence = frame.sequence;
      if (url && record.img.src !== url) record.img.src = url;
      record.img.hidden = !url;
      record.time.textContent = `${new Date(frame.captured_at).toLocaleTimeString()} · Expires ${new Date(frame.expires_at).toLocaleTimeString()}`;
      const mode = frame.result?.scan_options?.mode;
      record.title.textContent = record.signAnnouncement ? "Announced sign"
        : mode === "find" ? "Find result" : mode === "read" ? "Reading result" : "Possible description";
      record.description.textContent = frame.result?.description || frame.error || "Waiting for analysis. The first result may take a few minutes.";
      record.description.lang = frame.request_options?.language || "en";
      record.text.textContent = frame.result?.readable_text?.length ? "Detected text (may contain errors): " + frame.result.readable_text.join(" · ") : "";
      record.text.hidden = !record.text.textContent;
      record.readableText = frame.result?.readable_text?.join("\n") || "";
      record.objects.textContent = objectSummary(frame.result); record.objects.hidden = !record.objects.textContent;
      record.processing.textContent = processingSummary(frame.result); record.processing.hidden = !record.processing.textContent;
      record.status.textContent = frame.status === "completed" ? "Ready to ask" : frame.status === "failed" ? "Analysis failed" : "Analysis pending";
      if (!url) record.status.textContent += " · Image unavailable";
      record.select.disabled = frame.status !== "completed";
      record.select.setAttribute("aria-label", `Ask about ${mobile ? "photo" : "frame"} from ${record.time.textContent}`);
      record.select.onclick = () => selectFrame(frame);
      record.node.classList.toggle("selected", frame.id === state.selected);
      record.select.setAttribute("aria-pressed", String(frame.id === state.selected));
      return record.node;
    });
    freshURLs.length = 0; // Ownership has transferred to the keyed cards.
    reconcile($("timeline"), nodes.length ? nodes : [emptyState("Waiting for a useful frame", "Aim at a well-lit sign or object. The first analysis may take a few minutes on your laptop.")]);
    $("memory-count").textContent = `${accepted.length} ${accepted.length === 1 ? "frame" : "frames"}`;
    // A source can remain valid after leaving the latest 12 visible thumbnails.
    // Keep the explicit selection until its own deadline; the API revalidates it.
  } finally { freshURLs.forEach(URL.revokeObjectURL); }
}
function cancelRecording() {
  const job = state.recordJob;
  state.recordJob = null;
  job?.controller.abort();
  clearTimeout(state.timer);
  if (state.recorder?.state === "recording") state.recorder.stop();
  state.recorder = null;
  state.recordRequest = false;
  if (job?.transcribing) state.busy = false;
  state.voiceFeedback = "";
  state.audio?.getTracks().forEach(t => t.stop()); state.audio = null;
  $("record").textContent = mobile ? "Start recording" : "Record question";
}
function stopMedia() {
  stopPlayback();
  cancelRecording();
  state.media?.getTracks().forEach(t => t.stop()); state.media = null;
  state.signRead?.abort(); state.signRead = null;
  if (state.signCamera) {
    clearSignResult(); signStatus("Sign camera stopped. Open it again when ready.");
  }
  const pc = state.pc; state.pc = null; if (pc) pc.close();
  $("video").srcObject = null;
  if ($("live-status").textContent !== "Camera off") $("live-status").textContent = "Camera off";
  controls();
}
async function stopStream() {
  const generation = ++state.generation;
  state.imageSession = false; stopMedia();
  if (state.session && $("role").value === "publisher") {
    try { await api(`/sessions/${state.session}/stop`, {method: "POST"}); }
    catch (e) { if (generation === state.generation && !state.signCamera) error(e.message); }
  }
  if (generation === state.generation) $("stream-detail").textContent = state.signCamera ? "" : "Stream stopped. Consented memory remains until it expires or you delete it.";
}
async function revoke() {
  const session = state.session;
  state.generation++; state.allowed = false; state.deleting = true; state.deletePending = !!session;
  requests.abort(); requests = new AbortController();
  stopMedia(); clearMemory(); controls();
  if (!session) { state.deleting = false; controls(); return; }
  try {
    const result = await api(`/sessions/${session}`, {method: "DELETE"});
    if (result.files_pending_cleanup) {
      error("Permission revoked and memory inaccessible. Some files could not be removed yet; retry deletion.");
    } else {
      state.session = null; state.deletePending = false; error();
      $("stream-detail").textContent = "Permission revoked. The session’s stored frames and answers were deleted.";
    }
  } catch (e) { error(`Camera stopped. Server deletion is not confirmed: ${e.message} Reconnect and retry the delete button.`); }
  state.deleting = false; controls();
}
function permission(kind = "camera") {
  const signCamera = kind === "sign-camera";
  const image = !signCamera && kind !== "camera";
  const azureRead = kind === "azure-read";
  const azureDescribe = kind === "azure-describe";
  const azure = azureRead || azureDescribe;
  const signLocal = signCamera && Boolean(state.caps.sign_consent_version);
  const optionalQuestionAzure = !signCamera && !azure && Boolean(state.caps.azure_question_consent_version);
  const requiresCloud = (signCamera && !signLocal) || azure || state.caps.cloud_processing;
  $("everyone").checked = false; $("cloud").checked = false; $("admin-share").checked = false;
  $("admin-share-label").hidden = !state.account || signCamera;
  $("admin-share-copy").textContent = image
    ? "Everyone pictured agrees that WorldLens administrators may view this session’s protected images and answers."
    : "Everyone agrees that WorldLens administrators may view this session’s protected video and memory.";
  $("permission-error").hidden = true;
  $("cloud-label").hidden = !(requiresCloud || optionalQuestionAzure || (signLocal && state.caps.azure_sign_consent_version));
  const readLabel = mobile ? "Take photo" : "Read sign";
  $("cloud-copy").textContent = signCamera ? "I agree to sending one face-covered photo to Microsoft Azure for each sign reading." + (signLocal ? " (Optional)" : "")
    : optionalQuestionAzure ? "Allow Azure text reading for this session (optional)."
    : azure ? `I agree to sending this one face-covered image to Microsoft Azure for ${azureRead ? "reading" : "scene description"}.` : "They also agree to sending selected covered images to the configured cloud AI provider.";
  const azureRetention = " Azure may keep the image and result for up to 24 hours.";
  let description;
  if (signCamera) {
    description = `The camera preview stays on this device. For each reading, WorldLens picks one photo from three frames on this device, then covers detected faces before reading it. Face detection can miss people. Select ${readLabel} when ready.`;
    if ($("sign-guided-capture")) description += " When Guided capture is on, WorldLens takes one photo automatically once it finds centered, steady text.";
    if (state.caps.azure_sign_consent_version) {
      description += (signLocal ? " If you allow Azure text reading, WorldLens" : " WorldLens") + " sends that protected photo to Microsoft Azure." + azureRetention;
    }
    if (mobile) description += " Recognized text stays in temporary Memory in this tab.";
  } else if (image) {
    description = "Analyze a saved image without using your camera. Only use an image you have permission to upload, and confirm anyone pictured agrees. Detected faces are covered before AI, sharing and temporary storage; detection can miss people. Images and answers expire with session memory. Stop & delete session removes them." + (azureRead ? " WorldLens sends one protected image to Microsoft Azure, which may retain the image and result for up to 24 hours."
    : azureDescribe ? " WorldLens sends one protected image to Azure Vision for a caption and object detection. Local deletion cannot guarantee deletion by the cloud provider."
    : state.caps.cloud_processing ? " This server uses cloud AI: selected covered images will be sent to the configured cloud provider. Local deletion cannot guarantee deletion by that provider." : " Processing runs on the WorldLens server.");
  } else {
    description = state.caps.consent_text;
  }
  if (optionalQuestionAzure) description += " If you allow Azure text reading, WorldLens sends one protected photo to Microsoft Azure each time you ask it to read text." + azureRetention;
  if (cloudVoiceEnabled()) description += " Google HD voice receives the text WorldLens turns into audio. You can turn it off in Settings.";
  $("permission-copy").textContent = description;
  $("everyone-copy").textContent = image ? "I have permission to use this image, and anyone pictured has agreed." : "Everyone present has explicitly agreed to this session.";
  $("allow").textContent = signCamera ? "Agree — open sign camera" : azureRead ? "Agree — read with Azure" : azureDescribe ? "Agree — describe with Azure" : image ? "Agree — analyze image" : "They agree — start";
  const dialog = $("permission-dialog"); dialog.showModal();
  if (mobile) {
    $("permission-title").textContent = image ? "Use this photo?" : dashboard ? "Allow your camera" : "Allow camera access?";
    $("allow").textContent = image ? "Agree and use photo" : dashboard ? "Allow camera" : "Agree and open camera";
    $("permission-title").focus();
  }
  return new Promise(resolve => {
    const finish = value => { stopPlayback(); dialog.close(); dialog.oncancel = null; resolve(value); };
    $("allow").onclick = () => {
      if (!$("everyone").checked || (requiresCloud && !$("cloud").checked)) {
        $("permission-error").hidden = false;
        (!$("everyone").checked ? $("everyone") : $("cloud")).focus();
        return;
      }
      finish(true);
    };
    $("deny").onclick = () => finish(false);
    dialog.oncancel = event => { event.preventDefault(); finish(false); };
  });
}
function captureOptions(mode = $("mode").value) {
  return {language: $("language").value, mode, target: mode === "find" ? $("target").value.trim() : ""};
}
async function uploadImage(azureMode = null) {
  const button = $(azureMode === "describe" ? "azure-describe-image" : azureMode === "read" ? "azure-image" : "analyse-image");
  if (button.disabled) return;
  const file = $("image-file").files?.[0];
  if (!file) return;
  if (!file.size || file.size > 6 * 1024 * 1024) { error("Choose an image between 1 byte and 6 MB."); return; }
  if (!/\.(jpe?g|png|webp)$/i.test(file.name)) { error("Use a JPEG, PNG or WebP image."); return; }
  const options = azureMode ? {mode: azureMode, language: $("language").value, target: ""}
    : captureOptions(mobile ? $("photo-mode").value : undefined);
  if (options.mode === "find" && !options.target) { error("Enter the object to find."); return; }
  const restoreFocus = document.activeElement === button;
  state.busy = true; error(); controls();
  let generation = state.generation, pendingSession = null;
  try {
    const agreed = await permission(azureMode ? "azure-" + azureMode : "image");
    if (!agreed || generation !== state.generation || document.hidden) {
      if (generation === state.generation) clearImageResult("Image analysis cancelled. Choose an image when ready.");
      return;
    }
    const adminShare = !!state.account && $("admin-share").checked;
    const questionConsent = !azureMode && $("cloud").checked && state.caps.azure_question_consent_version;
    const consentVersion = azureMode === "describe" ? state.caps.azure_vision_consent_version
      : azureMode === "read" ? state.caps.azure_read_consent_version : questionConsent || state.caps.consent_version;
    if (!state.imageSession || !state.session || !state.allowed ||
        state.imageConsentVersion !== consentVersion || state.imageAdminShare !== adminShare) {
      pendingSession = (await api("/sessions", {method: "POST"})).id;
      if (generation !== state.generation || document.hidden) return;
      await api(`/sessions/${pendingSession}/consent`, {method: "POST", body: {
        decision: "allow", cloud_allowed: Boolean(azureMode || questionConsent || state.caps.cloud_processing),
        version: consentVersion,
        ...(state.account ? {admin_view_allowed: adminShare} : {})
      }});
      if (generation !== state.generation || document.hidden) return;
      clearMemory(); state.session = pendingSession; pendingSession = null;
      state.allowed = true; state.imageSession = true;
      state.imageConsentVersion = consentVersion; state.imageAdminShare = adminShare; generation = ++state.generation;
    }
    const body = new FormData();
    body.append("session_id", state.session); body.append("request_id", crypto.randomUUID());
    body.append("sequence", String(++state.imageSequence));
    // Upload time, not the photo's EXIF date. The server strips metadata and validates pixels.
    body.append("captured_at", new Date(retentionNow()).toISOString());
    body.append("image", file, "uploaded-image" + file.name.slice(file.name.lastIndexOf(".")).toLowerCase());
    body.append("language", options.language); body.append("scan_mode", options.mode); body.append("target", options.target);
    clearImageResult("Uploading image for protected analysis…");
    const job = await api("/analyses", {method: "POST", body});
    if (generation !== state.generation || document.hidden) return;
    if (expired(job.expires_at)) { clearImageResult("The uploaded image expired. Choose an image to try again."); return; }
    state.imageJob = {id: job.id, session: state.session, expires_at: job.expires_at, azureMode, language: options.language};
    $("image-status").textContent = "Image uploaded. Analysis is pending; first model loading can take longer.";
    if (!mobile) $("stream-detail").textContent = "Saved-image testing. Your camera is off. Results appear below and in Memory.";
  } catch (e) {
    if (generation === state.generation && e.name !== "AbortError") {
      if (e.status === 409) state.imageSession = false;
      if ([403, 404].includes(e.status)) { state.generation++; state.allowed = false; clearMemory(); }
      error(e.message); $("image-status").textContent = "Image was not analysed. Check the error above and choose an image to retry.";
    }
  } finally {
    if (pendingSession) await api(`/sessions/${pendingSession}`, {method: "DELETE"}).catch(() => {});
    $("image-file").value = ""; state.busy = false; controls();
    if (restoreFocus && generation === state.generation && state.view === (mobile ? "photo" : "live") && document.activeElement === document.body) $("image-status").focus({preventScroll: true});
    void poll();
  }
}
function objectSummary(result) {
  if (result?.object_detection_status === "unavailable") return "Object checks were unavailable for this image.";
  const objects = (result?.objects || []).filter(item => item.source === "yolox");
  return objects.length ? "Possible objects: " + objects.map(item => `${item.label} (${item.position})`).join(" · ") : "";
}
function processingSummary(result) {
  return result?.image_processing?.steps?.length ? "An enhanced copy was used for visual analysis. The original protected image is retained." : "";
}
function showImageResult(items) {
  const pending = state.imageJob;
  if (!pending || pending.session !== state.session) return;
  const job = items.find(frame => frame.id === pending.id);
  if (!job || !["completed", "failed"].includes(job.status)) return;
  if (pending.azureMode && (state.busy || state.audio || state.recordRequest || document.hidden)) return;
  state.imageJob = null;
  if (expired(job.expires_at)) { clearImageResult("This image result has expired."); return; }
  if (job.status === "failed") { clearImageResult("Image analysis failed. " + (job.error || "Choose an image to try again.")); return; }
  state.imageResult = {id: job.id, captured_at: job.captured_at, expires_at: job.expires_at};
  $("image-status").textContent = "Image ready. It is also available in Memory until it expires.";
  $("image-result").textContent = [job.result?.description, ...(job.result?.readable_text || []), objectSummary(job.result), processingSummary(job.result)].filter(Boolean).join("\n");
  $("image-result").lang = job.request_options?.language || "en";
  $("image-result").hidden = false; $("ask-image").hidden = false;
  if (pending.azureMode) return analyzeWithAzure(pending);
}
async function analyzeWithAzure(pending) {
  const generation = state.generation, describe = pending.azureMode === "describe";
  state.busy = true; controls();
  $("image-status").textContent = describe ? "Azure is describing the selected image…" : "Azure is reading the selected image…";
  try {
    const answer = await api(`/analyses/${pending.id}/azure-${pending.azureMode}`, {method: "POST", body: {
      session_id: pending.session, language: pending.language
    }});
    if (generation !== state.generation || document.hidden || !state.imageResult) return;
    if (expired(answer.expires_at)) { clearImageResult("This image result has expired."); return; }
    $("image-status").textContent = describe ? (answer.description_provider === "local_fallback" ? "Described on the server · Azure unavailable" : "Described with Azure") : answer.read_provider === "azure" ? "Read with Azure" : "Read on laptop · Azure was unavailable or unsure";
    $("image-result").textContent = answer.answer;
    $("image-result").lang = answer.language;
    if ($("auto-speak").checked) void speakAnswer(answer);
  } catch (e) {
    if (generation === state.generation && state.imageResult && e.name !== "AbortError") {
      if ([403, 404].includes(e.status)) { state.allowed = false; clearMemory(); }
      else $("image-status").textContent = describe ? "Azure description unavailable. The laptop result is shown." : "Azure reading failed. The laptop result is shown.";
      error(e.message);
    }
  } finally { state.busy = false; controls(); }
}
async function gather(pc) {
  if (pc.iceGatheringState === "complete") return;
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => { pc.removeEventListener("icegatheringstatechange", check); reject(new Error("Connection setup timed out. Use the same Wi-Fi as your laptop.")); }, 12000);
    function check() { if (pc.iceGatheringState === "complete") { clearTimeout(timer); pc.removeEventListener("icegatheringstatechange", check); resolve(); } }
    pc.addEventListener("icegatheringstatechange", check); check();
  });
}
async function refreshSessions() {
  const generation = state.generation; const data = await api("/sessions");
  if (generation !== state.generation) return;
  const previous = $("sessions").value; $("sessions").replaceChildren();
  for (const session of data.items) {
    const option = document.createElement("option"); option.value = session.id;
    option.textContent = `${session.streaming ? "Live" : "Memory"} · ${new Date(session.created_at).toLocaleTimeString()} · ${session.owner || session.id.slice(0, 6)}`;
    $("sessions").append(option);
  }
  if (!data.items.length) { const empty = element("option", "No sessions yet — start on your phone"); empty.value = ""; $("sessions").append(empty); }
  if ([...$("sessions").options].some(o => o.value === previous)) $("sessions").value = previous;
}
async function start(signCamera = false, options = captureOptions()) {
  if ($(signCamera ? "open-sign-camera" : "start").disabled) return;
  state.busy = true; error(); controls(); const generation = ++state.generation;
  const publisher = $("role").value === "publisher";
  const permissionFirst = signCamera || (mobile && publisher);
  try {
    if (permissionFirst) {
      const agreed = await permission(signCamera ? "sign-camera" : "camera");
      if (generation !== state.generation || document.hidden) return;
      if (!agreed) {
        if (signCamera) signStatus(mobile ? "Camera cancelled." : "Sign camera cancelled. Open it when ready.");
        return false;
      }
    }
    clearMemory(); state.allowed = false;
    if (publisher) {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera access needs HTTPS with a trusted certificate (or localhost on the laptop). See SETUP_WINDOWS.md.");
      if (!signCamera && options.mode === "find" && !options.target) throw new Error("Enter the object to find.");
      const session = await api("/sessions", {method: "POST"});
      if (generation !== state.generation) return;
      state.session = session.id; state.signCamera = signCamera;
      if (document.hidden) { await revoke(); return; }
      controls();
      if (!permissionFirst) {
        const agreed = await permission();
        if (generation !== state.generation) return;
        if (!agreed || document.hidden) { await revoke(); return; }
      }
      const questionConsent = !signCamera && $("cloud").checked && state.caps.azure_question_consent_version;
      await api(`/sessions/${state.session}/consent`, {method: "POST", body: {
        decision: "allow",
        cloud_allowed: signCamera ? $("cloud").checked : Boolean(questionConsent || state.caps.cloud_processing),
        version: signCamera ? signConsentVersion() : questionConsent || state.caps.consent_version,
        ...(state.account && !signCamera ? {admin_view_allowed: $("admin-share").checked} : {})
      }});
      if (generation !== state.generation || document.hidden) return;
      state.allowed = true;
      $("live-status").textContent = "Waiting for camera permission…";
      if (signCamera && mobile) signStatus("Your browser may ask for camera access.", "connecting");
      const device = dashboard ? dashboard.cameraConstraints() : {facingMode: {ideal: "environment"}};
      const media = await navigator.mediaDevices.getUserMedia({audio: false, video: {...device,
        width: {ideal: signCamera ? 1920 : 640}, height: {ideal: signCamera ? 1080 : 480}}});
      if (generation !== state.generation || document.hidden) { media.getTracks().forEach(t => t.stop()); return; }
      state.media = media; $("video").srcObject = media; controls();
      media.getVideoTracks().forEach(track => track.addEventListener("ended", () => {
        if (state.media !== media) return;
        error("The camera stopped. Check camera permission and start again.");
        void stopStream();
      }, {once: true}));
      if (signCamera) {
        $("live-status").textContent = "Sign camera on";
        $("preview-label").textContent = "This preview stays on this device. Select Read sign to read one protected photo.";
        $("stream-detail").textContent = "";
        signStatus(dashboard ? "Camera ready. Hold the sign up to the camera."
          : mobile ? "Camera ready. Point at the sign." : "Sign camera open. Aim at the sign and select Read sign.", "live");
        if (!mobile && state.view === "live") $("read-sign").focus({preventScroll: true});
        return;
      }
      $("preview-label").textContent = `This ${dashboard ? "camera" : "phone"} preview is local. The server covers detected faces before sharing or saving frames.`;
    } else {
      state.session = $("sessions").value;
      if (!state.session) throw new Error("Start a phone session, then refresh the session list.");
      const session = await api(`/sessions/${state.session}`);
      if (generation !== state.generation) return;
      if (session.consent !== "allowed") throw new Error("Permission is no longer granted.");
      state.allowed = true;
      state.canManage = session.can_manage !== false;
      if (!session.streaming) {
        $("stream-detail").textContent = state.canManage ? "This stream has ended. You can still ask about its unexpired memory." : "This stream has ended. You can view its shared memory.";
        return;
      }
      $("preview-label").textContent = "Protected live view: detected faces are covered on the laptop.";
    }
    if (generation !== state.generation) return;
    $("live-status").textContent = publisher ? "Camera on. Connecting stream…" : "Connecting to the live view…";
    const ice = state.caps?.webrtc_turn
      ? await api(`/sessions/${state.session}/ice`)
      : {iceServers: []};
    if (generation !== state.generation) return;
    const pc = new RTCPeerConnection(ice); state.pc = pc;
    if (publisher) state.media.getVideoTracks().forEach(track => pc.addTrack(track, state.media));
    else { pc.addTransceiver("video", {direction: "recvonly"}); pc.ontrack = event => { if (state.pc === pc) { $("video").srcObject = event.streams[0] || new MediaStream([event.track]); controls(); } }; }
    pc.onconnectionstatechange = () => {
      if (state.pc !== pc) return;
      if (pc.connectionState === "connected") {
        const message = publisher ? "Camera live" : "Live view connected";
        if ($("live-status").textContent !== message) $("live-status").textContent = message;
      } else if (["failed", "disconnected"].includes(pc.connectionState)) {
        error("Live connection lost. Check your network and start again."); void stopStream();
      }
      controls();
    };
    await pc.setLocalDescription(await pc.createOffer()); await gather(pc);
    const answer = await api(`/sessions/${state.session}/webrtc`, {method: "POST", body: {sdp: pc.localDescription.sdp, type: "offer", role: publisher ? "publisher" : "viewer", options}});
    if (generation !== state.generation) return;
    await pc.setRemoteDescription(answer);
    $("stream-detail").textContent = mobile ? "Hold the camera steady. The latest observation will appear here."
      : "Useful covered frames are remembered automatically. The first AI result may take a few minutes on a laptop.";
  } catch (e) {
    if (generation !== state.generation) return;
    stopMedia();
    if (signCamera) {
      signStatus(e.name === "NotAllowedError"
        ? mobile ? "Allow WorldLens to use the camera in your browser’s site settings, then choose Try again."
          : "Camera permission was denied. Allow camera access in your browser, then open the sign camera again."
        : "The sign camera could not open. Check your camera and connection, then try again.",
        e.name === "NotAllowedError" ? "blocked" : "retry");
    } else error(mobile && e.name === "NotAllowedError"
      ? "Camera access blocked. Allow it in your browser’s site settings, then try again."
      : e.message);
    if (publisher && state.allowed && state.session) await api(`/sessions/${state.session}/stop`, {method: "POST"}).catch(() => {});
  } finally { state.busy = false; controls(); void poll(); }
}
function element(tag, text, className) {
  const node = document.createElement(tag); node.textContent = text;
  if (className) node.className = className; return node;
}
function parseNoticeCommand(question) {
  const phrase = question.trim().normalize("NFKC").replace(/[’‘]/gu, "'").replace(/[.?!…\s]+$/u, "");
  const remember = /^(?:please\s+)?(?:remember|save)\s+(?:this|the)\s+(?:notice|sign|photo)\s+as\s+(.+)$/iu.exec(phrase)
    || /^(?:m[ée]morise[z]?|enregistre[z]?)\s+(?:ce\s+panneau|cette\s+(?:affiche|photo))\s+comme\s+(.+)$/iu.exec(phrase);
  const compare = /^what(?:'s|\s+has)?\s+changed\s+(?:on|in|with)\s+(.+)$/iu.exec(phrase)
    || /^qu'est-ce\s+qui\s+a\s+chang[ée]\s+sur\s+(.+)$/iu.exec(phrase);
  const match = remember || compare;
  if (!match) return null;
  return {action: remember ? "remember" : "compare", name: match[1].replace(/^(?:(?:the|le|la|les)\s+|l')/iu, "").trim()};
}

function renderNoticeControls() {
  const tools = $("notice-tools");
  if (!tools) return;
  tools.hidden = !state.caps?.notice_comparison || !state.allowed || !state.canManage;
  const busy = tools.hidden || $("ask").disabled || Boolean(state.recordJob) || state.deletePending;
  $("notice-remember").disabled = $("notice-compare").disabled = busy;
  $("notice-replay").disabled = busy || !state.noticeResult;
  const context = state.selectedFrame
    ? `Selected photo from ${new Date(state.selectedFrame.captured_at).toLocaleTimeString()}.`
    : "Uses the latest photo in this session. Take a new photo before comparing.";
  if ($("notice-context").textContent !== context) $("notice-context").textContent = context;
}

function clearNoticeResult() {
  if (state.noticeResult?.expires_at && state.noticeResult.expires_at === state.speechExpires) stopPlayback();
  state.noticeResult = null;
  if (!$("notice-response")) return;
  $("notice-response").hidden = true;
  $("notice-feedback").textContent = "";
  $("notice-times").textContent = "";
}

function sameNoticePhotos(item, result) {
  return item.before?.id === result.before?.id && item.after?.id === result.after?.id;
}

function speakNotice(result) {
  if (result.expires_at) return playSpeech({...result, text: result.answer});
  say(result.answer, result.language);
}

async function replayNotice() {
  expireMemory();
  const result = state.noticeResult;
  if (!state.allowed || !result || document.hidden) return;
  const generation = state.generation;
  try {
    if (result.before) {
      const data = await api(`/sessions/${state.session}/notices`);
      if (generation !== state.generation || result !== state.noticeResult || document.hidden) return;
      if (!data.items.some(item => sameNoticePhotos(item, result))) { clearNoticeResult(); return; }
    }
    await speakNotice(result);
  } catch (issue) {
    if (generation === state.generation && issue.name !== "AbortError") { error(issue.message); void poll(); }
  }
}

async function runNotice(command, origin, fromQuestion = false) {
  if (!$("notice-tools") || $("notice-remember").disabled) return;
  const generation = state.generation;
  const restoreFocus = document.activeElement === origin;
  const name = command.name.trim();
  const language = $("language").value === "fr" ? "fr" : "en";
  $("notice-tools").open = true;
  if (name.length > 64 || !name) {
    error(language === "fr" ? "Saisissez un nom de 1 à 64 caractères." : "Enter a notice name between 1 and 64 characters.");
    $("notice-name").focus();
    return;
  }
  $("notice-name").value = name;
  state.busy = true;
  stopPlayback(); clearNoticeResult(); error();
  if (fromQuestion) { clearAnswer(); mobile.setQuestionStage("sending"); }
  $("notice-response").hidden = false;
  $("notice-feedback").lang = language;
  $("notice-feedback").textContent = language === "fr" ? "Analyse du panneau…" : "Checking the notice photo…";
  controls();
  try {
    const speech = cloudVoiceEnabled() ? "?chirp=true" : state.caps.piper_answers ? "?piper=true" : "";
    const result = await api(`/sessions/${state.session}/notices${speech}`, {
      method: "POST", body: {action: command.action, name, language, analysis_id: state.selected},
    });
    if (generation !== state.generation || !state.allowed || document.hidden) return;
    if (result.expires_at && expired(result.expires_at)) { clearNoticeResult(); return; }
    state.noticeResult = result;
    if (fromQuestion) $("question").value = "";
    $("notice-feedback").textContent = result.answer;
    const labels = language === "fr" ? ["Photo de référence", "Photo récente"] : ["Earlier photo", "Later photo"];
    $("notice-times").lang = language;
    $("notice-times").textContent = [result.before, result.after].filter(Boolean)
      .map((photo, index) => `${labels[index]} · ${new Date(photo.captured_at).toLocaleTimeString()}`).join(". ");
    if ($("auto-speak").checked) void speakNotice(result);
  } catch (issue) {
    if (generation !== state.generation || issue.name === "AbortError") return;
    clearNoticeResult();
    if (fromQuestion) mobile.questionError("send", issue);
    else error(issue.message);
  } finally {
    state.busy = false;
    if (fromQuestion) mobile.finishQuestion(restoreFocus ? origin : null);
    controls();
    if (restoreFocus && generation === state.generation && state.view === "question" && state.noticeResult
      && [document.body, origin].includes(document.activeElement)) $("notice-response-title").focus();
    void poll();
  }
}

async function poll() {
  expireMemory();
  if (!state.session || !state.allowed || state.polling || (state.signCamera && !state.media && !mobile)) return;
  state.polling = true; const generation = state.generation; const session = state.session;
  const connection = state.pc, opening = state.busy;
  try {
    const info = await api(`/sessions/${session}`);
    if (generation !== state.generation) return;
    if (info.consent !== "allowed") { state.generation++; state.allowed = false; stopMedia(); clearMemory(); error("Permission was revoked. This session has been cleared."); return; }
    if (state.signCamera) return;
    if (!info.streaming && !opening && !state.busy && connection && state.pc === connection && connection.connectionState === "connected") stopMedia();
    const notices = state.caps?.notice_comparison && (dashboard || state.noticeResult?.before)
      ? api(`/sessions/${session}/notices`).catch(issue => {
        if ([401, 403, 404].includes(issue.status) || issue.name === "AbortError") throw issue;
        return null;
      }) : null;
    const noticeResult = state.noticeResult;
    const [data, questions, noticeData] = await Promise.all([
      api(`/history?session_id=${session}&recent=true&limit=12`), api(`/sessions/${session}/questions`), notices,
    ]);
    if (generation !== state.generation) return;
    await renderFrames(data.items, generation);
    if (generation !== state.generation) return;
    mobile?.announceLiveSign?.(data.items);
    await showImageResult(data.items);
    if (generation !== state.generation || !state.allowed) return;
    renderQuestions(questions.items);
    if (noticeData) {
      if (dashboard) state.notices = noticeData.items;
      if (noticeResult?.before && noticeResult === state.noticeResult
        && !noticeData.items.some(item => sameNoticePhotos(item, noticeResult))) clearNoticeResult();
    }
    expireMemory();
  } catch (e) {
    if (generation === state.generation && e.name !== "AbortError") {
      if (e.status === 401 && state.account) { clearAccount("Your sign-in expired. Sign in again."); return; }
      if ([403, 404].includes(e.status)) { state.generation++; state.allowed = false; stopMedia(); clearMemory(); }
      if (!state.signCamera) error(e.message);
    }
  } finally { state.polling = false; controls(); }
}
async function ask(origin = $("ask")) {
  expireMemory();
  if ($("ask").disabled) return;
  const restoreFocus = document.activeElement === origin;
  const question = $("question").value.trim();
  if (mobile && !question) {
    mobile.setQuestionStage("empty-question");
    $("question").focus();
    return;
  }
  if ($("notice-tools") && state.caps?.notice_comparison) {
    const command = parseNoticeCommand(question);
    if (command) return runNotice(command, origin, true);
    clearNoticeResult();
  }
  if (mobile && $("hear-question") && !$("hear-question").hidden) stopPlayback();
  mobile?.setQuestionStage("sending");
  state.busy = true; controls(); error(); const generation = state.generation;
  try {
    clearAnswer("Looking at the evidence…");
    if (!question) throw new Error("Enter or record a question first.");
    const source = state.selected ? {analysis_id: state.selected} : {session_id: state.session, recent_seconds: 300};
    if (!state.selected && state.caps?.sign_consent_version && state.pc) source.live_camera = true;
    const answer = await api("/questions", {method: "POST", body: {question, language: $("language").value, ...source}});
    if (generation !== state.generation) return;
    if (expired(answer.expires_at)) {
      const message = mobile ? "That photo expired. Try again for a newer photo." : "This answer expired before it arrived. Ask about a newer frame.";
      clearAnswer(message);
      mobile?.questionError("send", new Error(message));
      return;
    }
    if (mobile && answer.outcome === "needs_selection") {
      renderCandidates(answer.candidates || []);
      mobile.showPhotoChoices(restoreFocus ? origin : null);
      return;
    }
    state.answer = answer.answer; state.answerId = answer.id;
    state.answerLanguage = answer.language; state.answerExpires = answer.expires_at;
    $("answer").textContent = answer.answer; $("answer").lang = answer.language;
    renderCandidates(answer.candidates || []);
    const photoTimes = answer.sources?.map(source => new Date(source.captured_at).toLocaleTimeString()).join(", ");
    const evidenceLabel = mobile ? "Photo used · " : "Evidence: ";
    $("evidence").textContent = answer.outcome === "needs_selection" ? "Choose a recorded frame before asking again."
      : photoTimes ? [evidenceLabel + photoTimes, readingProviderLabel(answer.read_provider)].filter(Boolean).join(" · ")
        : "No relevant stored image found.";
    mobile?.showAnswer(question, answer, restoreFocus ? origin : null);
    if ($("auto-speak").checked) void speakAnswer(answer);
  } catch (e) {
    if (generation === state.generation) {
      const photoGone = e.status === 404 && state.selected;
      if (photoGone) selectFrame(null);
      if (mobile) mobile.questionError("send", photoGone ? new Error("That photo expired. Try again to choose another one.") : e);
      else error(e.message);
      $("answer").textContent = "Unable to answer. Try again when a frame is ready.";
    }
  }
  finally {
    state.busy = false; controls();
    if (restoreFocus && generation === state.generation && state.view === "live" && document.activeElement === document.body) $("ask").focus({preventScroll: true});
    mobile?.finishQuestion(restoreFocus ? origin : null);
    void poll();
  }
}
async function record(choice = null) {
  if ($(choice ? "choose-by-voice" : "record").disabled) return;
  if (state.recorder?.state === "recording") {
    if ((state.recordJob?.choice ?? null) === choice) state.recorder.stop();
    return;
  }
  if (state.recordJob) return;
  const generation = state.generation;
  const job = {controller: new AbortController(), transcribing: false, choice};
  const current = () => state.recordJob === job && generation === state.generation;
  const language = choice?.language || $("language").value;
  let requestedAudio;
  state.recordJob = job;
  error(); state.voiceFeedback = ""; state.recordRequest = true; controls();
  try {
    if (!window.MediaRecorder || !navigator.mediaDevices) throw new Error("Voice recording is unavailable. Type your question instead.");
    const audio = await navigator.mediaDevices.getUserMedia({audio: dashboard?.microphoneConstraints() || true}); requestedAudio = audio;
    if (!current() || document.hidden) { audio.getTracks().forEach(t => t.stop()); return; }
    state.audio = audio; state.recordRequest = false;
    const mimeType = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm"].find(t => MediaRecorder.isTypeSupported(t));
    const recorder = new MediaRecorder(audio, mimeType ? {mimeType} : {}); const chunks = [];
    state.recorder = recorder; let timer;
    recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
    recorder.onstop = async () => {
      clearTimeout(timer); audio.getTracks().forEach(t => t.stop()); if (state.audio === audio) state.audio = null;
      if (!current()) return;
      if (!choice) $("record").textContent = mobile ? "Start recording" : "Record question";
      state.recorder = null;
      job.transcribing = true;
      state.busy = true;
      if (!choice) state.voiceFeedback = "Transcribing your question…";
      controls();
      let selectedPhoto;
      try {
        const body = new FormData(); body.append("audio", new Blob(chunks, {type: recorder.mimeType}), "question.audio");
        body.append("language", language); body.append("session_id", state.session);
        const result = await api("/transcriptions", {method: "POST", body, signal: job.controller.signal});
        if (current()) {
          if (choice) selectedPhoto = mobile.matchPhotoChoice(choice, result.text);
          else {
            if (mobile && !result.text?.trim()) { mobile.questionError("empty"); return; }
            state.voiceFeedback = "Transcript ready. Review it, then select Ask assistant.";
            $("question").value = result.text;
            if (mobile) mobile.reviewTranscript(language);
            else $("question").focus();
          }
        }
      } catch (e) {
        if (current()) {
          state.voiceFeedback = "";
          if (choice) mobile.photoChoiceError("transcribe", choice);
          else if (mobile) mobile.questionError("transcribe", e);
          else error(e.message);
        }
      } finally {
        if (state.recordJob === job) {
          state.recordJob = null; state.busy = false; controls();
          mobile?.finishRecording();
          if (selectedPhoto) mobile.choosePhoto(selectedPhoto);
        }
      }
    };
    recorder.start();
    if (!choice) $("record").textContent = "Stop recording";
    controls();
    mobile?.recordingStarted();
    timer = state.timer = setTimeout(() => { if (recorder.state === "recording") recorder.stop(); }, choice ? 6000 : 15000);
  } catch (e) {
    requestedAudio?.getTracks().forEach(t => t.stop());
    if (state.audio === requestedAudio) state.audio = null;
    if (current()) {
      state.recorder = null;
      if (choice) mobile.photoChoiceError("microphone", choice);
      else if (mobile) mobile.questionError("microphone", e);
      else error(e.message);
    }
  }
  finally {
    if (state.recordJob === job) {
      state.recordRequest = false;
      const finished = !state.recorder && !job.transcribing;
      if (finished) state.recordJob = null;
      controls();
      if (finished) mobile?.finishRecording();
    }
  }
}
function clearAccount(message) {
  state.generation++; state.token = ""; state.account = null; state.caps = null;
  state.session = null; state.allowed = false;
  if (mobile) $("cloud-speech").checked = false;
  requests.abort(); requests = new AbortController();
  stopMedia(); clearMemory();
  $("account-list").replaceChildren();
  $("connection-panel").open = true;
  $("connection-summary").textContent = "Not connected";
  $("connection-badge").classList.remove("connected");
  $("setup-title").textContent = "Sign in to WorldLens";
  $("processing-badge").textContent = "Connect to get started";
  $("connection-status").textContent = message;
  controls();
  mobile?.signedOut();
}
function showAccountForm(registering) {
  state.registering = registering;
  $("confirm-password-label").hidden = !registering;
  $("confirm-password").required = registering;
  $("confirm-password").value = "";
  $("password").value = "";
  $("password").minLength = registering ? 15 : 0;
  $("password").autocomplete = registering ? "new-password" : "current-password";
  $("connect-copy").textContent = registering ? "Create account" : "Sign in";
  $("signup-toggle").textContent = registering ? "Back to sign in" : "Create account";
  $("setup-title").textContent = registering ? "Create a WorldLens account" : "Sign in to WorldLens";
  $("connection-status").textContent = registering
    ? "Choose a username and a password of at least 15 characters."
    : "Use your WorldLens username and password.";
}
async function loadAuthMode() {
  try {
    const setup = await api("/auth/mode");
    if (setup.mode !== "accounts") return;
    state.authMode = "accounts";
    state.signupEnabled = setup.signup_enabled === true;
    $("token").required = false; $("token-label").hidden = true;
    for (const name of ["username", "password"]) {
      $(name).required = true; $(name + "-label").hidden = false;
    }
    showAccountForm(false);
    controls();
  } catch (_) { /* Older servers use the original token form. */ }
}
$("signup-toggle").onclick = () => {
  if (!state.signupEnabled || $("signup-toggle").disabled) return;
  error(); showAccountForm(!state.registering); controls(); $("username").focus();
};
$("connect-form").onsubmit = async event => {
  event.preventDefault(); if ($("connect").disabled) return;
  if (state.registering && $("password").value !== $("confirm-password").value) {
    error("Passwords do not match."); $("confirm-password").focus(); return;
  }
  const oldToken = state.token;
  state.busy = true; controls(); error();
  let account = null, created = false;
  try {
    if (state.authMode === "accounts") {
      const body = {username: $("username").value, password: $("password").value};
      if (state.registering) {
        const result = await api("/auth/register", {method: "POST", body});
        showAccountForm(false);
        $("username").value = result.username;
        $("connection-status").textContent = "Account created. Sign in with your new password.";
        created = true;
        return;
      }
      account = await api("/auth/login", {method: "POST", body});
      state.token = account.access_token;
    } else {
      state.token = $("token").value.trim();
    }
    const caps = await api("/status"); state.caps = caps;
    if (mobile) $("cloud-speech").checked = Boolean(caps.chirp_voice);
    if (account) state.account = {username: account.username, role: account.role, expires_at: account.expires_at};
    showInference(caps.inference);
    $("token").value = ""; $("connection-panel").open = false;
    $("connection-status").textContent = account ? `Signed in as ${account.username}.` : "Connected. The token stays in this tab’s memory. Keep it private.";
    $("connection-summary").textContent = account ? account.username : "Laptop connected";
    $("connection-badge").classList.add("connected"); $("setup-title").textContent = "Laptop connected";
    $("model-status").textContent = `${caps.mode === "demo" ? "Synthetic demo — answers do not describe the camera" : caps.cloud_processing ? "Cloud AI enabled" : "Models run on your laptop"} · ${caps.model}`;
    $("processing-badge").textContent = caps.mode === "demo" ? "Synthetic demo · not camera answers" : caps.cloud_processing ? "Cloud processing" : "Processing on your laptop";
    $("memory-policy").textContent = `Frames expire after ${caps.retention_minutes} minutes, including saved frames.`;
    $("privacy-status").textContent = caps.privacy_ready ? "Model available" : "Model missing";
    $("voice-status").textContent = caps.voice_input ? "Available" : "Unavailable in this mode";
    updateSpeechOutput();
    $("arabic-status").textContent = caps.arabic_text_enabled ? "Enabled · models load when needed" : "Off in server settings";
    $("objects-status").textContent = !caps.object_detection_enabled ? "Off in this mode" : caps.object_model_available ? "Available · common objects" : "Model missing · reading remains available";
    $("enhancement-status").textContent = caps.image_enhancement_enabled ? "On for visual analysis" : "Off in this mode";
    $("retention-status").textContent = `${caps.retention_minutes} minutes`;
    for (const option of $("language").options) option.disabled = !caps.languages.includes(option.value);
    if (!caps.languages.includes($("language").value)) $("language").value = caps.languages.find(lang => ["en", "fr"].includes(lang)) || "en";
    if (!caps.privacy_ready) error("Face protection model is missing. Run the model download script before streaming.");
    $("stream-detail").textContent = "Ready when you are. Choose a mode, then start with permission.";
    if ($("role").value === "viewer") await refreshSessions().catch(e => error(e.message));
  } catch (e) {
    if (account && !state.account) await api("/auth/logout", {method: "POST"}).catch(() => {});
    state.token = oldToken; error(e.message);
  } finally {
    $("password").value = ""; $("confirm-password").value = "";
    state.busy = false; controls();
    if (created) $("password").focus();
    else if (state.caps && mobile) mobile.connected();
  }
};
$("sign-out").onclick = async () => {
  if (!state.account) return;
  // Close the local view and clear credentials even when the laptop is unreachable.
  const token = state.token;
  clearAccount("Signing out…");
  error();
  try {
    const response = await fetch("/auth/logout", {method: "POST", cache: "no-store", headers: {Authorization: `Bearer ${token}`}});
    if (!response.ok && response.status !== 401) throw new Error();
    if (!state.account) $("connection-status").textContent = "Signed out.";
  } catch (_) {
    if (!state.account) $("connection-status").textContent = "Signed out here. The laptop could not confirm sign-out.";
  }
};
$("load-accounts").onclick = async () => {
  const generation = state.generation;
  try {
    const result = await api("/auth/users");
    if (generation === state.generation && state.account?.role === "admin") {
      $("account-list").replaceChildren(...result.items.map(user => element("li", `${user.username} · ${user.role}`)));
    }
  } catch (e) { if (generation === state.generation) error(e.message); }
};
$("start").onclick = () => start(); $("stop").onclick = stopStream; $("revoke").onclick = revoke;
$("open-sign-camera").onclick = () => start(true);
$("read-sign").onclick = readSign;
$("repeat-sign").onclick = repeatSign;
$("stop-sign-camera").onclick = () => {
  void stopStream();
  $("open-sign-camera").focus({preventScroll: true});
};
$("analyse-image").onclick = () => uploadImage();
$("azure-image").onclick = () => uploadImage("read");
$("azure-describe-image").onclick = () => uploadImage("describe");
$("image-file").onchange = () => {
  if ($("image-file").files?.length) {
    clearImageResult(mobile ? "Photo selected. Choose a task and tap Analyze photo."
      : "Image selected. Choose a reading or analysis button to review permission and send it.");
  } else clearImageResult();
  error();
  controls();
};
$("ask-image").onclick = () => { if (state.imageResult) selectFrame(state.imageResult); };
$("ask").onclick = () => ask(); $("record").onclick = () => record();
if ($("notice-tools")) {
  for (const action of ["remember", "compare"]) {
    const button = $("notice-" + action);
    button.onclick = () => runNotice({action, name: $("notice-name").value}, button);
  }
  $("notice-replay").onclick = replayNotice;
}
$("speak").onclick = () => readQuestion(state.answerId, state.answerLanguage);
$("silence").onclick = stopPlayback;
$("read-permission").onclick = () => say($("permission-copy").textContent);
$("use-memory").onclick = () => selectFrame(null);
$("mode").onchange = () => { $("target-label").hidden = $("mode").value !== "find"; };
if (!mobile) {
  $("refresh-sessions").onclick = () => refreshSessions().catch(e => error(e.message));
  $("role").onchange = () => {
    state.generation++; state.allowed = false; state.session = null; clearMemory();
    const viewer = $("role").value === "viewer"; $("viewer-controls").hidden = !viewer;
    $("device-label").textContent = viewer ? "YOUR LAPTOP DASHBOARD" : "YOUR CAMERA COMPANION";
    $("camera-empty-title").textContent = viewer ? "A window into your session" : "Your camera is off";
    $("camera-empty-copy").textContent = viewer ? "Choose a phone session to view its live feed or recent memory." : "Start when everyone is ready. Permission comes first.";
    $("mode").parentElement.hidden = viewer; $("target-label").hidden = viewer || $("mode").value !== "find";
    $("start").textContent = viewer ? "Open selected session" : "Start with permission";
    if (viewer && state.caps) void refreshSessions().catch(e => error(e.message)); controls();
  };
  for (const name of ["live", "memory", "settings"]) $("nav-" + name).onclick = () => showView(name);
  $("memory-to-live").onclick = $("settings-to-live").onclick = () => showView("live");
  $("edit-connection").onclick = () => { $("connection-panel").open = true; $("connection-panel").scrollIntoView({block: "start"}); (state.authMode === "accounts" ? $("username") : $("token")).focus(); };
}
$("show-frames").onclick = () => showMemory("frames");
$("show-questions").onclick = () => showMemory("questions");
if (!mobile) $("open-questions").onclick = () => { showMemory("questions"); showView("memory"); };
$("large-text").onchange = () => document.documentElement.classList.toggle("large-text", $("large-text").checked);
$("auto-speak").onchange = () => { if (!$("auto-speak").checked) stopPlayback(); };
if (mobile) {
  $("cloud-speech").checked = false;
  $("cloud-speech").onchange = () => {
    state.speechReplay = null;
    if (state.noticeResult) delete state.noticeResult.audio_wav;
    stopPlayback();
    updateSpeechOutput();
  };
}
window.addEventListener("hashchange", () => { const view = location.hash.slice(1); if (mobile || ["live", "memory", "settings"].includes(view)) showView(view); });
mobile?.init();
dashboard?.init();
showView(location.hash.slice(1), false); controls();
void loadAuthMode();
if (!mobile && location.pathname === "/dashboard") { $("role").value = "viewer"; $("role").onchange(); }
document.addEventListener("visibilitychange", () => {
  expireMemory();
  if (document.hidden) stopPlayback();
  if (document.hidden && (state.pc || state.media || state.audio || state.busy || state.recordRequest)) void stopStream();
  if (!document.hidden) void poll();
});
window.addEventListener("pageshow", () => { expireMemory(); void poll(); });
window.addEventListener("pagehide", () => {
  if (state.session && $("role").value === "publisher") void fetch(`/sessions/${state.session}/stop`, {method: "POST", keepalive: true, headers: {Authorization: `Bearer ${state.token}`}}).catch(() => {});
  state.generation++; requests.abort(); requests = new AbortController(); stopMedia(); clearMemory();
});
// Does not depend on an HTTP request completing. Browsers may suspend timers;
// resume events and every user action above recheck expiry before use.
setInterval(expireMemory, 1000);
setInterval(() => { void pollStatus(); }, 3000);
setInterval(() => { void poll(); }, 3000);
