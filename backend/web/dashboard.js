/* Laptop presentation and input controls. The shared task client owns sessions and media. */
"use strict";

const commonEvidenceWords = new Set(
  "an and are at can could did for from i in is it of on or read said says see sign text the to was were with you no yes visible image photo un une la le les de des du et que qui ce cette dans est sont je peux au aux sur avec panneau texte lis lire dit".split(" ")
);

function evidenceWords(text) {
  return typeof text === "string"
    ? text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().match(/[\p{L}\p{N}]+/gu) || []
    : [];
}

function ocrRegionPoints(box, width, height) {
  if (!Array.isArray(box) || box.length !== 4
    || box.some(point => !Array.isArray(point) || point.length !== 2 || point.some(value => !Number.isFinite(value)))) return null;
  const points = box.map(([x, y]) => [Math.max(0, Math.min(width, x)), Math.max(0, Math.min(height, y))]);
  const area = points.reduce((sum, [x, y], index) => {
    const [nextX, nextY] = points[(index + 1) % points.length];
    return sum + x * nextY - y * nextX;
  }, 0);
  return Math.abs(area) > 1 ? points : null;
}

function evidenceIndex(words) {
  let text = "";
  const offsets = [0];
  for (const word of words) {
    text += word;
    offsets.push(text.length);
  }
  return {text, offsets, boundaries: new Set(offsets)};
}

function containsEvidencePhrase(index, phrase) {
  // Compare complete tokens while allowing OCR to join or split words.
  return index.offsets.some(offset => index.boundaries.has(offset + phrase.length) && index.text.startsWith(phrase, offset));
}

function matchingTextRegions(result, answer, language, width, height) {
  if (!Array.isArray(result?.ocr_evidence) || typeof answer !== "string"
    || !Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) return [];
  const meaningful = word => word.length > 1 && !commonEvidenceWords.has(word);
  const parts = answer.split(/[\n;\/“”«»"]+|[.!?]\s+/u).map(evidenceWords);
  const answerIndexes = parts.map(evidenceIndex);
  const excerpts = parts.map(words => {
    const start = words.findIndex(word => !commonEvidenceWords.has(word));
    return start < 0 ? [] : words.slice(start);
  }).filter(words => words.length >= 2 && words.some(meaningful)).map(words => words.join(""));
  const matchesLine = line => {
    const words = evidenceWords(line);
    if (!words.some(meaningful)) return false;
    if (answerIndexes.some(index => containsEvidencePhrase(index, words.join("")))) return true;
    // A complete answer excerpt can also occur within a longer OCR line.
    const index = evidenceIndex(words);
    return excerpts.some(excerpt => containsEvidencePhrase(index, excerpt));
  };
  const translations = new Map();
  if (Array.isArray(result.text_translations)) for (const entry of result.text_translations) {
    if (entry && typeof entry.source_text === "string") {
      if (language === "en") translations.set(entry.source_text, entry.english);
      else if (entry.language === language) translations.set(entry.source_text, entry.text);
    }
  }
  const matches = [];
  for (const region of result.ocr_evidence) {
    if (!region || typeof region.text !== "string" || !(matchesLine(region.text) || matchesLine(translations.get(region.text)))) continue;
    const points = ocrRegionPoints(region.box, width, height);
    if (points) matches.push({text: region.text.trim(), points});
  }
  return matches;
}

function drawStraightenedPhoto(image, canvas, {width, height, inverse}) {
  if (![width, height].every(size => Number.isInteger(size) && size >= 32 && size <= 1280)
    || !Array.isArray(inverse) || inverse.length !== 9 || !inverse.every(Number.isFinite)
    || image.naturalWidth < 2 || image.naturalHeight < 2) return false;

  const source = document.createElement("canvas");
  const sourceScale = Math.min(1, 1440 / Math.max(image.naturalWidth, image.naturalHeight));
  source.width = Math.max(2, Math.round(image.naturalWidth * sourceScale));
  source.height = Math.max(2, Math.round(image.naturalHeight * sourceScale));
  const original = source.getContext("2d", {willReadFrequently: true});
  const output = canvas.getContext("2d");
  if (!original || !output) return false;
  original.drawImage(image, 0, 0, source.width, source.height);
  const input = original.getImageData(0, 0, source.width, source.height).data;
  const scale = Math.min(1, 720 / Math.max(width, height));
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const pixels = output.createImageData(canvas.width, canvas.height);
  const [a, b, c, d, e, f, g, h, i] = inverse;
  const dx = (width - 1) / (canvas.width - 1), dy = (height - 1) / (canvas.height - 1);
  const sx = (source.width - 1) / (image.naturalWidth - 1), sy = (source.height - 1) / (image.naturalHeight - 1);
  let drawn = 0;
  // The OCR transform maps each corrected pixel back into the protected source.
  for (let row = 0; row < canvas.height; row++) {
    const y = row * dy;
    for (let col = 0; col < canvas.width; col++) {
      const x = col * dx;
      const denominator = g * x + h * y + i;
      if (Math.abs(denominator) < 1e-9) continue;
      const u = Math.round((a * x + b * y + c) * sx / denominator);
      const v = Math.round((d * x + e * y + f) * sy / denominator);
      if (!(u >= 0 && u < source.width && v >= 0 && v < source.height)) continue;
      const from = (v * source.width + u) * 4, to = (row * canvas.width + col) * 4;
      pixels.data[to] = input[from];
      pixels.data[to + 1] = input[from + 1];
      pixels.data[to + 2] = input[from + 2];
      pixels.data[to + 3] = 255;
      drawn++;
    }
  }
  if (drawn < canvas.width * canvas.height * 0.95) return false;
  output.putImageData(pixels, 0, 0);
  return true;
}

window.worldLensDashboard = (() => {
  const preferencesKey = "worldlens.dashboard.preferences.v1";
  const speeds = [{label: "Slow", rate: 0.8}, {label: "Normal", rate: 1}, {label: "Fast", rate: 1.25}];
  const rows = new Map();
  let memoryItems = [];
  let selected = null;
  let currentFilter = null;
  let detailKey = "";
  let photoRequest = null;
  let photoURL = null;
  let noticeRequest = null;
  const noticeURLs = [];
  let refreshing = false;
  let signStage = "off";
  let speakingAnswer = false;

  function write(id, value) {
    if ($(id).textContent !== value) $(id).textContent = value;
  }

  function when(value) {
    return new Date(value).toLocaleString([], {month: "short", day: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit"});
  }

  function symbol(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const use = document.createElementNS(svg.namespaceURI, "use");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", `#i-${name}`);
    svg.append(use);
    return svg;
  }

  function clearPhotoEvidence(prefix) {
    const overlay = $(prefix + "-highlights");
    const caption = $(prefix + "-matches");
    overlay.setAttribute("hidden", "");
    overlay.replaceChildren();
    caption.hidden = true;
    caption.textContent = "";
    $(prefix + "-original-label").hidden = true;
    $(prefix + "-straightened").hidden = true;
    const canvas = $(prefix + "-straightened-image");
    canvas.width = canvas.height = 1;
  }

  function drawTextHighlights(overlay, image, matches) {
    if (!matches.length) return;
    overlay.setAttribute("viewBox", `0 0 ${image.naturalWidth} ${image.naturalHeight}`);
    const shapes = matches.map(({points}) => {
      const polygon = document.createElementNS(overlay.namespaceURI, "polygon");
      polygon.setAttribute("points", points.map(point => point.join(",")).join(" "));
      return polygon;
    });
    overlay.replaceChildren(...shapes);
    overlay.removeAttribute("hidden");
  }

  async function showPhotoEvidence(prefix, sourceId, answer, language, signal, current) {
    const image = $(prefix + "-image");
    let matches = [];
    try {
      const analysis = await api("/analyses/" + encodeURIComponent(sourceId), {signal});
      if (!current()) return;
      await image.decode();
      if (analysis.id === sourceId && !expired(analysis.expires_at) && current()) {
        matches = matchingTextRegions(analysis.result, answer, language, image.naturalWidth, image.naturalHeight);
        const correction = ["local", "hf_space"].includes(analysis.mode) ? analysis.result?.ocr_rectification : null;
        if (correction && drawStraightenedPhoto(image, $(prefix + "-straightened-image"), correction)) {
          $(prefix + "-original-label").hidden = false;
          $(prefix + "-straightened").hidden = false;
        }
      }
    } catch (issue) {
      if (current() && [401, 403].includes(issue.status)) void poll();
    }
    if (!current() || image.hidden || answer === null) return;
    const overlay = $(prefix + "-highlights");
    const caption = $(prefix + "-matches");
    drawTextHighlights(overlay, image, matches);
    const french = language === "fr";
    caption.lang = french ? "fr" : "en";
    caption.textContent = matches.length
      ? (french ? "Texte correspondant" : "Matching OCR text") + " · " + [...new Set(matches.map(match => match.text))].join(" · ")
      : french ? "Surlignage du texte indisponible." : "Text highlights unavailable for this answer.";
    caption.hidden = false;
  }

  function releasePhoto() {
    photoRequest?.abort();
    photoRequest = null;
    if (photoURL) URL.revokeObjectURL(photoURL);
    photoURL = null;
    const image = $("memory-detail-image");
    image.removeAttribute("src");
    image.hidden = true;
    $("memory-detail-photo").hidden = true;
    $("memory-detail-photo-status").hidden = true;
    $("memory-detail-capture").hidden = true;
    clearPhotoEvidence("memory-detail");
    write("memory-detail-photo-status", "");
    write("memory-detail-capture", "");
    noticeRequest?.abort(); noticeRequest = null;
    noticeURLs.splice(0).forEach(URL.revokeObjectURL);
    $("notice-photos").replaceChildren();
    $("notice-photos").hidden = true;
  }

  async function showPhoto(source, item) {
    const request = photoRequest = new AbortController();
    const generation = state.generation;
    const status = $("memory-detail-photo-status");
    $("memory-detail-photo").hidden = false;
    $("memory-detail-capture").hidden = false;
    write("memory-detail-capture", (item.kind === "question" ? "Photo used · " : "Captured · ") + when(source.captured_at));
    status.hidden = false;
    write("memory-detail-photo-status", "Loading protected photo…");
    const current = () => photoRequest === request && generation === state.generation && state.allowed && !expired(item.expiresAt);
    try {
      const blob = await api(`/analyses/${encodeURIComponent(source.id)}/image`, {blob: true, signal: request.signal});
      if (!current()) return;
      const image = $("memory-detail-image");
      image.alt = item.kind === "question" ? "Protected photo used for this answer" : "Protected session photo";
      image.src = photoURL = URL.createObjectURL(blob);
      image.hidden = false;
      status.hidden = true;
      void showPhotoEvidence("memory-detail", source.id, item.kind === "question" ? item.text : null, item.language, request.signal, current);
    } catch (issue) {
      if (!current()) return;
      write("memory-detail-photo-status", "The photo is unavailable.");
      if ([401, 403].includes(issue.status)) void poll();
    }
  }

  async function showNoticePhoto(container, source, label, signal, current) {
    const figure = element("figure", "", "notice-photo");
    const stage = element("div", "", "evidence-photo-stage");
    const image = document.createElement("img");
    image.alt = label + " · Protected session photo";
    image.hidden = true;
    const overlay = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    overlay.setAttribute("class", "evidence-photo-overlay");
    overlay.setAttribute("aria-hidden", "true");
    overlay.setAttribute("hidden", "");
    stage.append(image, overlay);
    const caption = element("figcaption", "");
    const time = element("time", when(source.captured_at), "support");
    time.dateTime = source.captured_at;
    caption.append(element("strong", label), time);
    const status = element("p", "Loading protected photo…", "support");
    status.setAttribute("role", "status");
    const changed = source.highlights.map(region => region.text).join(" · ");
    if (changed) caption.append(element("p", changed, "notice-highlight-text"));
    figure.append(stage, caption, status); container.append(figure);
    try {
      const blob = await api(`/analyses/${encodeURIComponent(source.id)}/image`, {blob: true, signal});
      if (!current()) return;
      const url = URL.createObjectURL(blob);
      noticeURLs.push(url); image.src = url;
      await image.decode();
      if (!current()) return;
      const matches = source.highlights.map(region => ({points: ocrRegionPoints(region.box, image.naturalWidth, image.naturalHeight)}))
        .filter(match => match.points);
      drawTextHighlights(overlay, image, matches);
      image.hidden = false; status.hidden = true;
    } catch (issue) {
      if (!current()) return;
      status.textContent = "The photo is unavailable.";
      if ([401, 403].includes(issue.status)) void poll();
    }
  }

  function showNoticePhotos(notice) {
    const container = $("notice-photos");
    const request = noticeRequest = new AbortController();
    const generation = state.generation;
    const current = () => request === noticeRequest && generation === state.generation && state.allowed && !expired(notice.expires_at);
    container.hidden = false;
    void showNoticePhoto(container, notice.before, "Earlier photo", request.signal, current);
    if (notice.after) void showNoticePhoto(container, notice.after, "Later photo", request.signal, current);
  }

  function showDetail(item) {
    const key = item ? JSON.stringify([item.id, item.title, item.text, item.stamp, item.source, item.expiresAt, Boolean(item.play), Boolean(item.ask), item.notice]) : "";
    if (key === detailKey) return;
    detailKey = key;
    releasePhoto();
    $("memory-detail").hidden = !item;
    $("memory-detail-actions").hidden = !item || !(item.play || item.ask);
    write("memory-detail-title", item?.title || "");
    $("memory-detail-title").lang = item?.language || "en";
    write("memory-detail-meta", item?.stamp || "");
    write("memory-detail-text", item?.text || "");
    $("memory-detail-text").hidden = !item?.text;
    $("memory-detail-text").lang = item?.language || "en";
    const play = $("memory-latest-action"), askPhoto = $("memory-ask-photo");
    play.hidden = !item?.play;
    play.textContent = item?.kind === "question" ? "Replay answer" : "Read aloud";
    play.onclick = item?.play ? () => { if (!expired(item.expiresAt)) item.play(); } : null;
    askPhoto.hidden = !item?.ask;
    askPhoto.onclick = item?.ask ? () => { if (!expired(item.expiresAt)) item.ask(); } : null;
    if (item?.source) void showPhoto(item.source, item);
    if (item?.notice) showNoticePhotos(item.notice);
  }

  function selectItem(id) {
    const item = memoryItems.find(entry => entry.id === id);
    if (!item || expired(item.expiresAt)) return;
    if (selected !== id) stopPlayback();
    selected = id;
    for (const [key, row] of rows) {
      const active = key === selected;
      if (row.button.tabIndex !== (active ? 0 : -1)) row.button.tabIndex = active ? 0 : -1;
      if (row.button.getAttribute("aria-pressed") !== String(active)) row.button.setAttribute("aria-pressed", String(active));
    }
    showDetail(item);
  }

  function renderMemory(filter, signs, replaySign) {
    if (state.view !== "memory" || !state.caps) return;
    for (const button of $("memory-filters").querySelectorAll("button")) button.tabIndex = button.getAttribute("aria-pressed") === "true" ? 0 : -1;
    const items = [];
    if (filter === "all" || filter === "signs") for (const note of signs) items.push({
      id: `sign:${note.at}`, kind: "sign", at: note.at, stamp: `Sign · ${when(note.at)}`, title: note.text,
      language: note.language, expiresAt: note.expires_at, play: () => replaySign(note),
    });
    if (filter !== "questions" && filter !== "notices") for (const [id, frame] of state.frames) {
      const sign = Boolean(frame.readableText);
      if (filter === "signs" && !sign) continue;
      const kind = sign ? "sign" : "photo";
      items.push({id: `photo:${id}`, kind, at: Date.parse(frame.capturedAt),
        stamp: `${sign ? "Sign" : "Photo"} · ${when(frame.capturedAt)}`,
        title: frame.readableText || frame.description.textContent, language: frame.description.lang || "en",
        expiresAt: frame.expiresAt, source: {id, captured_at: frame.capturedAt},
        play: frame.select.disabled ? null : () => readStoredSpeech({analysis_id: id}, frame.description.lang || "en"),
        ask: !frame.select.disabled && state.canManage ? () => frame.select.click() : null});
    }
    if (filter === "all" || filter === "questions") for (const [id, answer] of state.questions) items.push({
      id: `answer:${id}`, kind: "question", at: Date.parse(answer.createdAt),
      stamp: `${answer.outcome === "needs_selection" ? "Photo choice" : "Answer"} · ${when(answer.createdAt)}`,
      title: answer.question.textContent, text: answer.answer.textContent, language: answer.answer.lang,
      expiresAt: answer.expiresAt, source: answer.source, play: () => readQuestion(id, answer.answer.lang || "en"),
    });
    if (filter === "all" || filter === "notices") for (const notice of state.notices) {
      const capture = (notice.after || notice.before).captured_at;
      const status = {changed: "Text changed", same: "Same text", retake_comparison: "Retake needed", remembered: "Reference saved"}[notice.outcome];
      items.push({id: `notice:${notice.name}`, kind: "notice", at: Date.parse(capture), stamp: `${status} · ${when(capture)}`,
        title: notice.name, text: notice.answer, language: notice.language, expiresAt: notice.expires_at, notice});
    }
    memoryItems = items.filter(item => !expired(item.expiresAt)).sort((a, b) => b.at - a.at);
    if (currentFilter !== filter) { selected = null; currentFilter = filter; }
    const container = $("memory-items");
    const hadFocus = container.contains(document.activeElement);
    const wanted = new Set(memoryItems.map(item => item.id));
    for (const key of rows.keys()) if (!wanted.has(key)) rows.delete(key);
    const buttons = memoryItems.map(item => {
      let row = rows.get(item.id);
      if (!row) {
        const button = element("button", "", "memory-row");
        button.type = "button";
        const icon = element("span", "", "memory-icon");
        icon.append(symbol({sign: "scan", photo: "photo", question: "voice", notice: "scan"}[item.kind]));
        const copy = element("span", "", "memory-row-copy");
        const title = element("strong", "", "memory-row-title");
        title.dir = "auto";
        const stamp = element("small", "", "support");
        copy.append(title, stamp);
        button.append(icon, copy);
        button.onclick = () => selectItem(item.id);
        row = {button, title, stamp}; rows.set(item.id, row);
      }
      if (row.title.textContent !== item.title) row.title.textContent = item.title;
      row.title.lang = item.language || "en";
      if (row.stamp.textContent !== item.stamp) row.stamp.textContent = item.stamp;
      return row.button;
    });
    reconcile(container, buttons);
    const count = memoryItems.length;
    write("memory-overview", count ? `${count} ${count === 1 ? "item" : "items"}, newest first.`
      : !state.session ? "Open a phone session or use the camera to build memory."
        : filter === "notices" ? "Remember or compare a notice on the phone to see it here." : "No recent items match this filter.");
    if (count) selectItem(wanted.has(selected) ? selected : memoryItems[0].id);
    else { selected = null; showDetail(null); }
    if (hadFocus && !container.contains(document.activeElement)) (rows.get(selected)?.button || $("memory-heading")).focus();
  }

  function clearMemoryView() {
    showDetail(null);
    rows.clear(); memoryItems = []; selected = null; currentFilter = null;
    $("memory-items").replaceChildren();
  }

  function keyboardGroup(container, previous, next) {
    container.addEventListener("keydown", event => {
      if (![previous, next, "Home", "End"].includes(event.key)) return;
      const buttons = [...container.querySelectorAll("button")].filter(button => !button.hidden);
      const index = buttons.indexOf(document.activeElement);
      if (index < 0) return;
      event.preventDefault();
      const move = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
        : (index + (event.key === next ? 1 : buttons.length - 1)) % buttons.length;
      buttons[move].click(); buttons[move].focus();
    });
  }

  function changeRole(role) {
    if ($("role").value === role) return;
    if (state.media || state.pc || state.recordJob) void stopStream();
    state.generation++; state.session = null; state.allowed = false;
    $("role").value = role;
    clearMemory();
    controls();
  }

  function available() {
    return Boolean(state.caps && !state.busy && !state.recordRequest && !state.deleting && !state.deletePending);
  }

  async function reloadSessions() {
    if (refreshing || !state.caps) return;
    const generation = state.generation;
    refreshing = true; controls();
    try { await refreshSessions(); }
    catch (issue) { if (generation === state.generation) error(issue.message); }
    finally { refreshing = false; controls(); }
  }

  function openPhone() {
    if (!available()) return;
    changeRole("viewer");
    showView("live");
    if (!state.pc) void reloadSessions();
  }

  function openLocal(view, kind) {
    if (!available()) return;
    changeRole("publisher");
    if ((kind === "sign" && !state.signCamera) || (kind === "live" && state.signCamera)) {
      if (state.media || state.pc) void stopStream();
    }
    showView(view);
    if (kind && !state.media && !state.pc) void mobile.openCamera(kind);
  }

  function speechRate() { return speeds[Number($("voice-speed").value)]?.rate || 1; }

  function mediaConstraint(id) {
    const deviceId = $(id).value;
    return deviceId ? {deviceId: {exact: deviceId}} : {};
  }

  async function updateDevices() {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      for (const [kind, label] of [["videoinput", "Camera"], ["audioinput", "Microphone"]]) {
        const select = $(label.toLowerCase() + "-device"), previous = select.value;
        const options = devices.filter(device => device.kind === kind && device.deviceId && device.deviceId !== "default");
        select.replaceChildren(new Option(`Default ${label.toLowerCase()}`, ""), ...options.map((device, index) => new Option(device.label || `${label} ${index + 1}`, device.deviceId)));
        if (options.some(device => device.deviceId === previous)) select.value = previous;
      }
    } catch (_) { /* The browser's default camera and microphone remain available. */ }
  }

  function preferences(announce) {
    const speed = speeds[Number($("voice-speed").value)]?.label || "Normal";
    $("voice-speed").setAttribute("aria-valuetext", speed);
    document.documentElement.classList.toggle("large-text", $("large-text").checked);
    if (!announce) return;
    const values = {language: $("language").value, speed: $("voice-speed").value, shortcuts: $("keyboard-shortcuts").checked,
      autoplay: $("auto-speak").checked, larger: $("large-text").checked};
    try { window.localStorage.setItem(preferencesKey, JSON.stringify(values)); } catch (_) { /* Current tab still uses the preferences. */ }
    write("settings-status", announce === "voice-speed" ? `Voice speed ${speed.toLowerCase()}.` : "Setting saved.");
  }

  function showSignStage(stage) {
    $("camera-blocked-help").hidden = stage !== "blocked";
    if (stage === signStage) return;
    signStage = stage;
    const active = document.activeElement;
    if (![document.body, $("sign-heading"), $("open-sign-camera"), $("read-sign"), $("sign-status")].includes(active)) return;
    if (stage === "live") $("read-sign").focus({preventScroll: true});
    if (["blocked", "retry", "no-text", "connection"].includes(stage)) $("sign-status").focus({preventScroll: true});
  }

  function playbackChanged(active) {
    const reading = Boolean(active && state.view === "question" && state.answerId && !$("silence").hidden);
    if (reading === speakingAnswer) return;
    speakingAnswer = reading;
    write("answer-playback-status", reading ? "Reading aloud." : "Playback ended.");
    if (reading && [$("answer-card-title"), $("speak")].includes(document.activeElement)) $("silence").focus({preventScroll: true});
  }

  function render() {
    $("dashboard-nav").hidden = !state.caps;
    const showUsage = Boolean(state.caps && (state.account?.role === "admin" || state.authMode === "legacy"));
    $("cloud-usage").hidden = !showUsage;
    if (!showUsage) write("usage-report", "");
    if (!state.caps) return;
    const viewer = $("role").value === "viewer";
    const live = state.pc?.connectionState === "connected";
    $("camera-indicator").hidden = !state.media && !live;
    $("viewer-controls").hidden = !viewer;
    $("camera-options").hidden = viewer;
    $("live-memory").hidden = !state.allowed;
    $("live-memory").classList.toggle("primary", viewer);
    $("refresh-sessions").hidden = Boolean(state.pc);
    $("stream-detail").hidden = viewer && live;
    $("memory-phone").hidden = Boolean(state.session);
    $("show-notices").hidden = !state.caps.notice_comparison;
    for (const id of ["home-sign", "home-question", "home-phone", "home-live", "home-photo", "question-phone"]) $(id).disabled = !available();
    $("refresh-sessions").disabled ||= refreshing;
    $("start").disabled ||= viewer && (refreshing || !$("sessions").value);
    $("camera-device").disabled = Boolean(state.media || state.busy);
    $("microphone-device").disabled = Boolean(state.audio || state.recordRequest || state.busy);
    if (state.view !== "memory") showDetail(null);
    if (!state.answerId || state.view !== "question") write("answer-playback-status", "");
    write("live-heading", viewer ? "Phone session" : "Describe surroundings");
    write("start", viewer ? "Open selected session" : "Start live camera");
    write("stop", viewer ? "Disconnect phone view" : "Stop camera");
    write("silence", state.view === "question" && state.answerId ? "Stop answer" : "Stop audio");
    write("camera-empty-title", viewer ? "Phone preview" : "Camera preview");
    if (viewer && !state.pc && !state.busy) {
      write("live-status", state.allowed ? "Session memory open" : "Choose a phone session");
      write("stream-detail", state.allowed ? "Open session memory to review photos and answers." : "Start the camera on your phone, then refresh the list here.");
      write("preview-label", "The laptop shows the protected phone stream.");
    }
  }

  function init() {
    try {
      const saved = JSON.parse(window.localStorage.getItem(preferencesKey) || "{}");
      if (["en", "fr"].includes(saved.language)) $("language").value = saved.language;
      if (["0", "1", "2"].includes(saved.speed)) $("voice-speed").value = saved.speed;
      $("keyboard-shortcuts").checked = saved.shortcuts === true;
      $("large-text").checked = saved.larger === true;
      $("auto-speak").checked = saved.autoplay !== false;
    } catch (_) { /* The default preferences are usable without browser storage. */ }
    preferences();
    for (const id of ["language", "voice-speed", "keyboard-shortcuts", "large-text", "auto-speak"]) $(id).addEventListener("change", () => preferences(id));
    $("nav-settings").addEventListener("click", () => { void updateDevices(); });
    navigator.mediaDevices?.addEventListener("devicechange", updateDevices);
    $("home-phone").onclick = $("question-phone").onclick = $("memory-phone").onclick = openPhone;
    $("home-sign").onclick = $("question-read-sign").onclick = () => openLocal("sign", "sign");
    $("home-live").onclick = () => {
      if (!state.media && !state.pc && !state.busy) {
        $("mode").value = "describe";
        $("mode").onchange();
      }
      openLocal("live", "live");
    };
    $("home-photo").onclick = () => openLocal("photo");
    $("home-question").onclick = () => showView("question");
    $("question-camera").onclick = () => openLocal("question", "live");
    $("refresh-usage").onclick = async () => {
      const generation = state.generation;
      try {
        const report = await api("/admin/cloud-usage");
        if (generation !== state.generation) return;
        const {read, vision} = report.resources;
        write("usage-report", report.month + " UTC · Read " + read.submissions + " of " + read.limit
          + " · Vision " + vision.submissions + " of " + vision.limit + " · Read status checks " + report.polls);
      } catch (issue) {
        if (generation === state.generation) write("usage-report", issue.message);
      }
    };
    $("refresh-sessions").onclick = reloadSessions;
    $("sessions").onchange = controls;
    $("read-camera-help").onclick = () => say($("camera-blocked-help").querySelector("ol").innerText, "en");
    $("memory-detail-image").addEventListener("error", () => {
      if (!photoURL) return;
      URL.revokeObjectURL(photoURL); photoURL = null;
      $("memory-detail-image").removeAttribute("src"); $("memory-detail-image").hidden = true;
      clearPhotoEvidence("memory-detail");
      $("memory-detail-photo-status").hidden = false;
      write("memory-detail-photo-status", "The photo is unavailable.");
    });
    keyboardGroup($("memory-filters"), "ArrowLeft", "ArrowRight");
    keyboardGroup($("memory-items"), "ArrowUp", "ArrowDown");
    document.addEventListener("keydown", event => {
      if (!state.caps || event.defaultPrevented || document.querySelector("dialog[open]")) return;
      if (event.key === "Escape") {
        const stop = state.view === "sign" ? $("stop-sign-camera") : state.view === "question" ? $("cancel-recording") : null;
        if (stop && !stop.hidden) { event.preventDefault(); stop.click(); }
        return;
      }
      if (!$("keyboard-shortcuts").checked || event.repeat || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return;
      if (event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable]")) return;
      const button = {r: $("home-sign"), a: $("home-question")}[event.key];
      if (button && !button.disabled) { event.preventDefault(); button.click(); }
    });
  }

  return {init, render, changeRole, showSignStage, renderMemory, clearMemory: clearMemoryView, playbackChanged, speechRate, showPhotoEvidence, clearPhotoEvidence,
    cameraConstraints: () => mediaConstraint("camera-device"), microphoneConstraints: () => mediaConstraint("microphone-device")};
})();
