/* The task screens use app.js for session, media, and server operations. */
"use strict";

function spokenPhotoIndex(text, language) {
  if (typeof text !== "string" || !["en", "fr"].includes(language)) return -1;
  const phrase = text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const french = language === "fr";
  const ordinal = french
    ? /^(?:(?:la|le) )?(premier|premiere|deuxieme|second|seconde|troisieme)(?: photo)?$/
    : /^(?:the )?(first|second|third)(?: one| photo)?$/;
  const number = french
    ? /^(?:(?:photo|numero|choix) )?(un|une|deux|trois|[123])$/
    : /^(?:(?:photo|number|choice) )?(one|two|three|[123])$/;
  const word = (phrase.match(ordinal) || phrase.match(number))?.[1];
  const aliases = french
    ? [["1", "un", "une", "premier", "premiere"], ["2", "deux", "deuxieme", "second", "seconde"], ["3", "trois", "troisieme"]]
    : [["1", "one", "first"], ["2", "two", "second"], ["3", "three", "third"]];
  return aliases.findIndex(options => options.includes(word));
}

function signAnnouncementReading(result) {
  if (!Array.isArray(result?.ocr_evidence) || result.image_quality?.issues?.length) return null;
  const lines = new Map();
  for (const region of result.ocr_evidence) {
    if (!Number.isFinite(region?.score) || region.score < 0.8 || typeof region.text !== "string") continue;
    const text = region.text.replace(/\s+/g, " ").trim().slice(0, 180);
    const key = text.normalize("NFKD").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
    if (key.length >= 2 && !lines.has(key)) lines.set(key, text);
    if (lines.size === 3) break;
  }
  return lines.size ? {key: [...lines.keys()].join(""), text: [...lines.values()].join(". ").slice(0, 180)} : null;
}

window.worldLensMobile = (() => {
  const views = ["home", "sign", "live", "photo", "question", "memory", "settings"];
  const titles = {home: "Home", sign: "Read a sign", live: "Describe surroundings", photo: "Analyze a photo",
    question: "Ask a question", memory: "Memory", settings: "Settings"};
  const signTones = {
    off: "plain", connecting: "busy", live: "live", reading: "busy", result: "result",
    "no-text": "problem", connection: "problem", retry: "problem", blocked: "problem",
  };
  const framingCopy = {
    en: {
      checking: "Aim at the sign. Checking the frame.",
      dark: "The image looks dark. Try better light.",
      glare: "The image looks washed out. Try a different angle.",
      moving: "Hold the camera steady.",
      center: "Center the lettering in the guide and hold steady.",
      closer: "Move the camera closer so the letters look larger.",
      steady: "Frame looks steady. Take a photo.",
      search: "Slowly sweep your phone to find text.",
      left: "Turn your phone slightly left.",
      right: "Turn your phone slightly right.",
      up: "Tilt your phone slightly up.",
      down: "Tilt your phone slightly down.",
      wider: "Try a wider view of the sign.",
      ready: "Text detected. Hold still.",
    },
    fr: {
      checking: "Visez le panneau. Vérification de l’image.",
      dark: "L’image est sombre. Cherchez plus de lumière.",
      glare: "L’image est très claire. Essayez un autre angle.",
      moving: "Gardez la caméra immobile.",
      center: "Centrez le texte dans le cadre et gardez la caméra immobile.",
      closer: "Rapprochez la caméra pour agrandir les lettres.",
      steady: "L’image est stable. Prenez une photo.",
      search: "Balayez lentement la scène avec le téléphone pour trouver du texte.",
      left: "Tournez légèrement le téléphone vers la gauche.",
      right: "Tournez légèrement le téléphone vers la droite.",
      up: "Inclinez légèrement le téléphone vers le haut.",
      down: "Inclinez légèrement le téléphone vers le bas.",
      wider: "Cadrez le panneau plus largement.",
      ready: "Texte détecté. Ne bougez plus.",
    },
  };
  const questionStates = {
    ready: ["Ready for a question", "plain"],
    microphone: ["Waiting for the microphone…", "busy"],
    recording: ["Recording. Speak now.", "recording"],
    transcribing: ["Checking what you said…", "busy"],
    review: ["Check your question", "plain"],
    sending: ["Looking for an answer…", "busy"],
    "choose-photo": ["Which photo?", "plain"],
    answer: ["Answer ready", "result"],
    "voice-error": ["Try again", "problem"],
    "send-error": ["Question not sent", "problem"],
    "empty-question": ["Enter a question", "problem"],
  };
  const memoryFilters = {all: "all", frames: "frames", signs: "signs", questions: "questions",
    ...(window.worldLensDashboard ? {notices: "notices"} : {})};
  const tutorialSteps = [
    {button: "home-sign", title: "Read a sign",
      copy: "Aim at a sign. Turn on Guided capture to hear directions and have WorldLens take one photo. You can also tap Take photo and Read aloud."},
    {button: "home-question", title: "Ask a question",
      copy: "Tap Start recording, speak, then tap Stop recording. You can choose Type instead. Tap Send question, then Play answer."},
    {button: "home-live", title: "Describe surroundings",
      copy: "Tap Listen to observation to hear the latest scene. Turn on Announce signs to hear new sign text as the camera sees it."},
    {button: "home-photo", title: "Analyze a photo",
      copy: "Choose a saved photo. Select Describe the photo or Read its text, then tap Analyze photo."},
    {button: "nav-memory", title: "Memory",
      copy: "Find recent photos, signs and answers. If WorldLens asks which photo, choose the one you meant."},
    {button: "nav-settings", title: "Settings",
      copy: "Choose English or French, make text larger, or open Quick tutorial to see this guide again."},
    {button: "nav-home", title: "Home",
      copy: "Return to the main buttons to start another task."},
  ];
  const tutorialKey = "worldlens.mobile.tutorial.v1";
  const signPreferenceKey = "worldlens.mobile.sign.";
  const signs = [];
  const photoChoices = new Map();
  let answerPhoto = null;
  let canRetakeReading = false;
  let signStage = "off";
  let signCopy = "Open the sign camera to get started.";
  let signLanguage = "en";
  let signStatusSpoken = false;
  let signFraming = null;
  let guidedArmed = false;
  let guidedMedia = null;
  let retry = null;
  let opening = null;
  let questionStage = "ready";
  let questionIssue = "";
  let choiceNotice = "";
  let typing = false;
  let micExplained = false;
  let micOrigin = null;
  let pendingChoice = null;
  let questionMicrophoneCopy = "";
  let recordingSince = 0;
  let permissionPlaying = false;
  let preparedAudio = null;
  let liveSigns = null;
  let memoryFilter = "all";
  let emptySigns;
  let tutorialStep = 0;
  let tutorialSeen = false;
  let tutorialOrigin = null;

  function write(id, value) {
    if ($(id).textContent !== value) $(id).textContent = value;
  }

  function hasSeenTutorial() {
    if (tutorialSeen) return true;
    try { return window.localStorage.getItem(tutorialKey) === "1"; }
    catch { return false; }
  }

  function positionTutorial() {
    const dialog = $("tutorial-dialog");
    if (!dialog.open) return;
    const frame = dialog.getBoundingClientRect();
    const viewport = window.visualViewport;
    const viewportLeft = viewport?.offsetLeft ?? 0;
    const viewportTop = viewport?.offsetTop ?? 0;
    const margin = 12, gap = 34;
    const left = Math.max(0, viewportLeft - frame.left) + margin;
    const top = Math.max(0, viewportTop - frame.top) + margin;
    const right = Math.min(frame.width, viewportLeft + (viewport?.width ?? frame.width) - frame.left) - margin;
    const bottom = Math.min(frame.height, viewportTop + (viewport?.height ?? frame.height) - frame.top) - margin;
    const button = $(tutorialSteps[tutorialStep].button).getBoundingClientRect();
    const x = button.left - frame.left;
    const y = button.top - frame.top;
    const center = x + button.width / 2;
    const above = y - top - gap;
    const below = bottom - y - button.height - gap;
    const room = Math.max(above, below);
    const visible = button.width > 0 && button.height > 0 && center >= left && center <= right
      && y >= top - margin && y + button.height <= bottom + margin;
    // Keep the tip usable if zoom or the keyboard leaves no room beside the button.
    const side = !visible || room < 140 ? "center" : above >= below ? "above" : "below";
    dialog.dataset.side = side;
    const size = (key, value) => dialog.style.setProperty(`--guide-${key}`, `${value}px`);
    size("panel-width", Math.max(1, right - left));
    size("panel-height", Math.max(1, side === "center" ? bottom - top : room));
    if (side === "center") {
      size("panel-left", (left + right) / 2);
      size("panel-top", (top + bottom) / 2);
      dialog.style.setProperty("--guide-panel-bottom", "auto");
      return;
    }

    const width = $("tutorial-panel").offsetWidth;
    size("panel-left", Math.max(left, Math.min(center - width / 2, right - width)));
    if (side === "above") {
      dialog.style.setProperty("--guide-panel-top", "auto");
      size("panel-bottom", frame.height - y + gap);
    } else {
      size("panel-top", y + button.height + gap);
      dialog.style.setProperty("--guide-panel-bottom", "auto");
    }
    size("target-left", x);
    size("target-top", y);
    size("target-width", button.width);
    size("target-height", button.height);
    size("arrow-left", center);
    size("arrow-top", side === "above" ? y - gap : y + button.height + 7);
    size("arrow-height", gap - 7);
  }

  function showTutorialStep(index) {
    tutorialStep = index;
    const step = tutorialSteps[index];
    write("tutorial-title", step.title);
    write("tutorial-copy", step.copy);
    write("tutorial-progress", `Quick tutorial · ${index + 1} of ${tutorialSteps.length}`);
    $("tutorial-back").hidden = index === 0;
    write("tutorial-next", index === tutorialSteps.length - 1 ? "Done" : "Next");
    const dialog = $("tutorial-dialog");
    if (!dialog.open) dialog.showModal();
    $(step.button).scrollIntoView({block: "nearest", inline: "nearest"});
    positionTutorial();
    $("tutorial-panel").scrollTop = 0;
    $("tutorial-title").focus({preventScroll: true});
  }

  function openTutorial(origin) {
    if ($("tutorial-dialog").open) return;
    tutorialOrigin = {view: state.view, origin, scroll: window.scrollY};
    if (state.view !== "home") showView("home", false);
    window.scrollTo({top: 0});
    showTutorialStep(0);
  }

  function closeTutorial() {
    const dialog = $("tutorial-dialog");
    if (dialog.open) dialog.close();
    tutorialOrigin = null;
  }

  function dismissTutorial() {
    const previous = tutorialOrigin;
    tutorialSeen = true;
    try { window.localStorage.setItem(tutorialKey, "1"); }
    catch { /* Keep the preference for this tab when storage is unavailable. */ }
    closeTutorial();
    if (previous && state.caps) {
      showView(previous.view, false);
      window.scrollTo({top: previous.scroll ?? 0});
      const focus = previous.origin.getClientRects().length ? previous.origin : $(previous.view + "-heading");
      focus.focus({preventScroll: true});
    }
  }

  function showView(view, focus) {
    const next = views.includes(view) ? view : "home";
    if (state.view !== next && state.caps) {
      const leavingSign = state.view === "sign" && ((state.signCamera && state.media) || opening === "sign");
      const leavingLiveSetup = ["live", "question"].includes(state.view) && opening === "live";
      if (leavingSign || leavingLiveSetup) {
        opening = null;
        void stopStream();
      }
      if (state.view === "question" && state.recordJob) {
        cancelRecording();
        setQuestionStage("ready");
        controls();
      }
      stopPlayback();
      if (next === "live" && liveSigns) liveSigns.since = retentionNow();
    }
    state.view = next;
    const connected = Boolean(state.caps);
    for (const name of views) $("view-" + name).hidden = !connected || name !== next;
    for (const name of ["home", "memory", "settings"]) {
      const button = $("nav-" + name);
      if (name === next) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    document.title = connected ? "WorldLens · " + (next === "live" && $("role").value === "viewer" ? "Phone session" : titles[next]) : "WorldLens · Sign in";
    if (connected && location.hash !== "#" + next) history.replaceState(null, "", "#" + next);
    render();
    if (focus) {
      $(connected ? next + "-heading" : "setup-title").focus({preventScroll: true});
      window.scrollTo({top: 0});
    }
  }

  function focusAfterAction(id, origin) {
    if (document.activeElement === document.body || document.activeElement === origin) {
      $(id).focus({preventScroll: true});
    }
  }

  async function openCamera(kind) {
    const sign = kind === "sign";
    const view = state.view;
    const forQuestion = view === "question";
    const button = $(sign ? "open-sign-camera" : "start");
    if (opening || button.disabled || (sign && state.media)) return;
    const options = captureOptions();
    if (forQuestion || $("role").value === "viewer") {
      options.mode = "describe";
      options.target = "";
    }
    if (!sign && options.mode === "find" && !options.target) {
      $("camera-options").open = true;
      $("target").focus();
      return;
    }
    const origin = document.activeElement;
    opening = kind;
    let started;
    try {
      started = await start(sign, options);
    } finally {
      const cancelled = opening !== kind;
      opening = null;
      render();
      if (!cancelled && state.view === view) {
        if (dashboard && sign && started === false) {
          showView("home", true);
        } else if (forQuestion && !$("question-workspace").hidden) {
          focusAfterAction($("record").hidden ? "question" : "record", origin);
        } else {
          // Browser permission can return focus to the body after hiding its trigger.
          focusAfterAction(view + "-heading", origin.hidden ? origin : document.body);
        }
      }
    }
  }

  function stopCamera() {
    const origin = document.activeElement;
    opening = null;
    void stopStream();
    if (state.view === "sign" && !$("open-sign-camera").disabled) focusAfterAction("open-sign-camera", origin);
    else focusAfterAction(state.view + "-heading", origin);
  }

  function setSignStage(stage, copy, {language = "en", spoken = false} = {}) {
    signStage = stage;
    signCopy = copy;
    signLanguage = language;
    signStatusSpoken = spoken;
    if (stage !== "no-text") retry = null;
    if (state.view === "sign") {
      renderSign();
      if (stage === "result" && document.activeElement === $("read-sign")) $("sign-result-label").focus();
    }
  }

  function retryHint() {
    return retry && state.signCamera && state.media && !expired(retry.expires_at) ? retry : null;
  }

  function stopSignFraming() {
    if (!signFraming) return;
    clearInterval(signFraming.timer);
    signFraming = null;
    $("sign-aim-guide").hidden = true;
  }

  function showFramingCopy() {
    const status = $("sign-framing-status");
    const language = $("language").value;
    const cue = signFraming.hint || "checking";
    status.lang = language;
    status.setAttribute("aria-live", framingSpeechEnabled() ? "off" : "polite");
    write("sign-framing-status", (framingCopy[language] || framingCopy.en)[cue]);
    if (signStage === "live") $("sign-state").dataset.tone = ["steady", "ready"].includes(cue) ? "live"
      : ["checking", "search"].includes(cue) ? "plain" : "problem";
  }

  function framingSpeechEnabled() {
    return Boolean(window.speechSynthesis && !signFraming?.speechFailed && (guidedArmed || $("sign-framing-voice").checked));
  }

  function speakFramingCue(immediate = false) {
    const framing = signFraming;
    if (!framing || !framingSpeechEnabled() || speechBusy()) return;
    const cue = framing.hint || "checking";
    const now = performance.now();
    if (!immediate && (cue === "checking" || cue === framing.spoken || (cue !== "ready" && now < framing.nextSpeech))) return;
    framing.spoken = cue;
    framing.nextSpeech = now + 4000;
    const language = $("language").value;
    say((framingCopy[language] || framingCopy.en)[cue], language, null, {onError() {
      if (signFraming !== framing) return;
      framing.speechFailed = true;
      showFramingCopy();
      error(language === "fr" ? "Le guidage vocal est indisponible. Le cadrage reste affiché."
        : "Spoken guidance is unavailable. Framing hints are still on screen.");
    }});
    framing.playback = state.playback;
  }

  function armGuidedCapture() {
    if (!$("sign-guided-capture").checked || !state.signCamera || !state.media || !state.allowed || state.signRead) return;
    guidedArmed = true;
    stopPlayback(); stopSignFraming(); clearSignResult();
    const language = $("language").value;
    setSignStage("live", (framingCopy[language] || framingCopy.en).checking, {language});
  }

  function beginSignCapture() {
    guidedArmed = false;
    return state.view === "sign" && Boolean($("sign-guided-capture")?.checked);
  }

  function checkSignFrame(video, framing) {
    if (signFraming !== framing || state.view !== "sign" || !state.allowed || state.media !== framing.media
      || state.signRead || state.signResult || document.hidden || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;
    if (guidedArmed && video.currentTime === framing.videoTime) return;
    framing.videoTime = video.currentTime;
    let pixels;
    try {
      pixels = sampleSignFrame(video, video.videoWidth, video.videoHeight, framing.canvas, framing.context,
        320, guidedArmed ? 0 : SIGN_FRAME_INSET);
    } catch {
      return; // Wait for the next camera frame after a stream or orientation change.
    }
    const frame = signFrameMetrics(pixels);
    const position = guidedArmed ? guidedSignFraming(frame, framing.previous, framing.previousBand) : null;
    const cue = position?.cue || signFramingCue(frame, framing.previous);
    framing.previous = frame;
    framing.previousBand = position?.band;
    if (guidedArmed) {
      const now = performance.now(), ready = framing.ready;
      if (cue !== "ready") framing.ready = null;
      else if (!ready || Math.hypot(ready.x - position.x, ready.y - position.y) > .04) {
        framing.ready = {x: position.x, y: position.y, since: now, frames: 1};
      } else ready.frames++;
    }
    const guide = $("sign-aim-guide");
    const scale = Math.min(video.clientWidth / video.videoWidth, video.clientHeight / video.videoHeight) * (1 - 2 * SIGN_FRAME_INSET);
    guide.style.width = Math.round(video.videoWidth * scale) + "px";
    guide.style.height = Math.round(video.videoHeight * scale) + "px";
    guide.hidden = !scale;
    if (framing.pending !== cue) {
      framing.pending = cue;
      if (cue !== "ready") return;
    }
    if (framing.hint !== cue) {
      framing.hint = cue;
      showFramingCopy();
    }
    speakFramingCue();
    const ready = framing.ready;
    if (guidedArmed && ready?.frames >= 4) {
      const elapsed = performance.now() - ready.since;
      // Give the text cue time to finish, with a deadline for browsers that stall speech.
      const waitingForSpeech = framingSpeechEnabled() && (framing.spoken !== "ready" || speechBusy());
      if (elapsed >= 1000 && (!waitingForSpeech || elapsed >= 2500)) void readSign();
    }
  }

  function renderSignFraming(video, signOn, active, stage) {
    const status = $("sign-framing-status");
    if (!status) return;
    const guided = $("sign-guided-capture");
    const media = signOn ? state.media : null;
    if (media !== guidedMedia) {
      guidedMedia = media;
      guidedArmed = Boolean(media && guided?.checked);
    }
    const aiming = active && (!guided?.checked || guidedArmed);
    if (!aiming || (signFraming && signFraming.media !== state.media)) stopSignFraming();
    if (aiming && !signFraming) {
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("2d", {willReadFrequently: true});
      if (context) {
        const framing = {canvas, context, media: state.media, previous: null, pending: null, hint: null, spoken: null, nextSpeech: 0, playback: null};
        framing.timer = setInterval(() => checkSignFrame(video, framing), 350);
        signFraming = framing;
      }
    }
    status.hidden = !signFraming;
    $("sign-status").hidden = Boolean(signFraming && stage === "live");
    $("sign-framing-voice-option").hidden = !(signFraming && window.speechSynthesis) || Boolean(guided?.checked);
    if (signFraming) showFramingCopy();
  }

  function renderSign() {
    const video = $("video");
    const signOn = state.signCamera && Boolean(state.media);
    const videoReady = signOn && video.readyState >= 2 && video.videoWidth > 0;
    const pending = opening === "sign";
    const signAvailable = Boolean(signConsentVersion() && state.caps?.privacy_ready);
    const liveOn = !state.signCamera && Boolean(state.media || state.pc);
    const waiting = !videoReady && (pending || signStage === "live");
    const stage = waiting ? "connecting" : signStage;
    const blocked = !signAvailable || liveOn;
    const copy = !state.caps?.privacy_ready ? "Face protection must be ready before you use the camera."
      : !signConsentVersion() ? "Sign reading is unavailable on this server."
      : liveOn ? "Stop the live camera before opening the sign camera."
      : waiting && signStage !== "connecting" ? "Opening camera…"
      : signCopy;
    const hint = retryHint();
    const result = Boolean(state.signResult);
    const aiming = (signOn || pending) && !result;
    $("sign-state").dataset.tone = blocked ? "problem" : signTones[stage];
    $("sign-status").lang = signLanguage;
    $("sign-status").setAttribute("aria-live", signStatusSpoken ? "off" : "polite");
    write("sign-status", copy);
    $("sign-result-card").hidden = $("sign-result").hidden;
    $("view-sign").dataset.result = String(result);
    $("view-sign").dataset.aiming = $("app-shell").dataset.aiming = String(aiming);
    $("sign-preview").hidden = !signOn && !pending;
    renderSignFraming(video, signOn, videoReady && state.allowed && !blocked && !state.signRead && !result && !document.hidden, stage);
    if ($("sign-guided-capture")) {
      const guided = $("sign-guided-capture");
      const again = $("sign-guided-again");
      const french = $("language").value === "fr";
      $("sign-guided-option").hidden = !signAvailable || liveOn;
      $("sign-guided-option").lang = again.lang = french ? "fr" : "en";
      write("sign-guided-label", french ? "Capture guidée" : "Guided capture");
      write("sign-guided-help", french ? "Donne des indications, puis prend une photo et lit le texte lorsqu’il est centré et stable."
        : "Speaks directions, then takes a photo and reads the text when it is centered and steady.");
      again.hidden = !guided.checked || !videoReady || guidedArmed || Boolean(state.signRead) || !state.allowed;
      write("sign-guided-again", result ? (french ? "Lire un autre panneau" : "Scan another sign")
        : (french ? "Réessayer la capture guidée" : "Try guided capture again"));
    }
    $("open-sign-camera").hidden = signOn || pending;
    write("open-sign-camera", stage === "blocked" || stage === "retry" ? "Try again" : "Open camera");
    $("read-sign").hidden = !signOn && !pending;
    $("read-sign").setAttribute("aria-disabled", String(!videoReady || Boolean(state.signRead)));
    $("read-sign").classList.toggle("primary", !result);
    $("read-sign").classList.toggle("secondary", result);
    write("take-photo-label", result ? "Take another photo" : "Take photo");
    $("stop-sign-camera").hidden = !signOn && !pending;
    const replay = $("repeat-sign");
    const replaySlot = $(hint ? "sign-hint-actions" : "sign-controls");
    if (replay.parentElement !== replaySlot) replaySlot.prepend(replay);
    $("sign-hint-actions").hidden = !hint;
    replay.hidden = !result && !hint;
    replay.classList.toggle("primary", result);
    replay.classList.toggle("secondary", !result);
    write("play-sign-label", result ? "Read aloud" : "Hear hint");
    dashboard?.showSignStage(stage);
  }

  function setQuestionStage(stage) {
    questionStage = stage;
    questionIssue = "";
    choiceNotice = "";
    if (state.view === "question") renderQuestion();
  }

  function questionError(kind, issue) {
    const messages = {
      empty: "I didn’t hear anything. Speak clearly and record again.",
      microphone: issue?.name === "NotAllowedError"
        ? "Allow microphone access in your browser’s site settings, or type your question."
        : "The microphone could not start. Record again or type your question.",
      transcribe: issue?.name === "TypeError"
        ? "The connection dropped. Check your connection and record again, or type your question."
        : "The recording could not be transcribed. Record again or type your question.",
      send: issue?.name === "TypeError"
        ? "Check your connection and choose Try again. Your question is still here."
        : (issue?.message || "Try again in a moment.") + " Your question is still here.",
    };
    questionStage = kind === "send" ? "send-error" : "voice-error";
    questionIssue = messages[kind];
    if (state.view === "question") renderQuestion();
  }

  function renderQuestion() {
    const connecting = opening === "live";
    const questionInProgress = ["choose-photo", "review", "sending", "send-error"].includes(questionStage);
    const phoneContext = dashboard && $("role").value === "viewer" && state.session;
    const hasContext = state.pc || state.frames.size || state.selectedFrame || state.imageSession || state.answerId || questionInProgress || phoneContext;
    const available = state.allowed && !state.signCamera && state.canManage && !connecting && Boolean(hasContext);
    $("question-read-sign").hidden = !signConsentVersion() || !state.caps.privacy_ready
      || !state.canManage || state.signCamera || connecting || state.busy || Boolean(state.recordRequest || state.recordJob)
      || questionStage === "choose-photo" || state.deletePending || state.deleting;
    $("question-gate").hidden = available;
    $("question-workspace").hidden = !available;
    if (!available) {
      $("question-camera").disabled = $("start").disabled;
      write("question-gate-copy", connecting ? "Opening camera…"
        : !state.caps?.privacy_ready ? "Camera unavailable. Check Settings."
        : state.signCamera && state.media ? "Stop the sign camera first."
        : dashboard ? "Use a camera or open a phone session for context." : "Let WorldLens see what you’re asking about.");
      return;
    }
    const recording = state.recorder?.state === "recording";
    const choiceJob = state.recordJob?.choice;
    const hasAnswer = Boolean(state.answerId);
    const stage = choiceJob ? "choose-photo" : state.recordRequest ? "microphone" : recording ? "recording"
      : state.recordJob?.transcribing ? "transcribing" : questionStage === "answer" && !hasAnswer ? "ready" : questionStage;
    const [title, tone] = questionStates[stage];
    const inProgress = ["microphone", "recording", "transcribing"].includes(stage);
    const pickingPhoto = stage === "choose-photo";
    const review = stage === "review" || stage === "send-error";
    const voiceError = stage === "voice-error";
    const sending = stage === "sending";
    const voice = Boolean(state.caps?.voice_input);
    const showDraft = !pickingPhoto && !inProgress && !hasAnswer && (typing || !voice || review || sending);
    $("question-state").dataset.tone = choiceJob && recording ? "recording" : tone;
    write("question-state-title", stage === "ready" && state.pc?.connectionState === "connected" ? "Camera ready" : title);
    write("voice-hint", questionIssue);
    $("voice-hint").hidden = !questionIssue;
    $("question-preview").hidden = !state.media || !!state.selectedFrame || stage !== "ready" || typing;
    $("recording-visual").hidden = !recording || Boolean(choiceJob);
    $("record-elapsed").hidden = !recording;
    if (recording) {
      const elapsed = Math.floor(Math.max(0, performance.now() - recordingSince) / 1000);
      write("record-elapsed", "0:" + String(Math.min(elapsed, choiceJob ? 6 : 15)).padStart(2, "0"));
    }
    $("question-draft").hidden = !showDraft;
    $("question-draft").dataset.review = String(review);
    $("question-context").hidden = !state.selectedFrame || pickingPhoto || inProgress || hasAnswer || sending;
    $("question").readOnly = sending;
    write("question-label", review ? "Your question" : "Type your question");
    $("record").hidden = pickingPhoto || !voice || (!inProgress && (typing || review || voiceError || sending || hasAnswer));
    $("record").removeAttribute("aria-pressed");
    $("record-again").hidden = !voice || inProgress || hasAnswer || !(review || voiceError);
    $("record-again").disabled = $("record").disabled;
    $("record-again").classList.toggle("primary", voiceError);
    $("record-again").classList.toggle("secondary", !voiceError);
    $("type-question").hidden = pickingPhoto || !voice || inProgress || hasAnswer || review || sending;
    write("type-question", typing ? "Record instead" : "Type instead");
    $("ask").hidden = !showDraft;
    write("ask", sending ? "Sending…" : stage === "send-error" ? "Try again" : "Send question");
    if ($("hear-question")) {
      $("hear-question").hidden = !review || !showDraft || !("speechSynthesis" in window);
      $("hear-question").lang = $("language").value;
      write("hear-question", $("language").value === "fr" ? "Écouter la question" : "Hear question");
    }
    $("cancel-recording").hidden = !inProgress && !choiceJob;
    $("answer-card").hidden = !hasAnswer;
    $("speak").hidden = $("new-question").hidden = !hasAnswer;
    $("retake-reading").hidden = !hasAnswer || !canRetakeReading || !state.pc;
    $("retake-reading").disabled = $("ask").disabled;
    $("photo-picker").hidden = !pickingPhoto;
    write("photo-question", pickingPhoto ? $("question").value.trim() : "");
    $("photo-picker-empty").hidden = $("retry-photo-question").hidden = !!state.candidates.length;
    if (pickingPhoto) renderChoiceControls(voice, choiceJob, recording);
  }

  function photoChoiceFrames() {
    return state.candidates.map(frame => ({...frame, number: photoChoices.get(frame.id).number}));
  }

  function choiceWords(language, frames) {
    const french = language === "fr";
    const words = french ? ["première", "deuxième", "troisième"] : ["first", "second", "third"];
    return frames.map(frame => words[frame.number - 1]).join(french ? " ou " : " or ");
  }

  function renderChoiceControls(voice, job, recording) {
    const count = state.candidates.length;
    const busy = Boolean(state.recordJob) || state.busy;
    const listening = Boolean(job && recording);
    const language = job?.language || $("language").value;
    const french = language === "fr";
    $("photo-choice-controls").hidden = !count && !job;
    $("hear-choices").hidden = !("speechSynthesis" in window);
    $("hear-choices").disabled = !count || busy;
    $("choose-by-voice").hidden = !voice;
    $("choose-by-voice").disabled = !listening && (!count || busy);
    $("retry-photo-question").disabled = busy;
    $("edit-photo-question").disabled = busy;
    $("photo-choice-controls").lang = $("photo-choice-status").lang = language;
    write("hear-choices", french ? "Écouter les choix" : "Hear choices");
    write("choose-by-voice", french ? (listening ? "Arrêter l’écoute" : "Choisir par la voix")
      : (listening ? "Stop listening" : "Choose by voice"));
    const status = listening ? (french ? "Dites " : "Say ") + choiceWords(language, job.frames) + "."
      : state.recordRequest ? (french ? "Autorisez l’accès au microphone." : "Allow microphone access.")
      : job ? (french ? "Vérification de votre choix…" : "Checking your choice…") : choiceNotice;
    write("photo-choice-status", status);
    $("photo-choice-status").hidden = !status;
    for (const {button} of photoChoices.values()) button.disabled = busy;
  }

  function releasePhotoPreview(card) {
    if (card.url) URL.revokeObjectURL(card.url);
    card.url = null;
    card.image.removeAttribute("src");
    card.image.hidden = true;
  }

  function missingPhotoPreview(card) {
    releasePhotoPreview(card);
    card.placeholder.textContent = "Preview unavailable";
    card.placeholder.hidden = false;
  }

  async function loadPhotoPreview(frame, card) {
    const session = state.session;
    const signal = card.request.signal;
    try {
      const photo = await api("/analyses/" + encodeURIComponent(frame.id) + "/image", {blob: true, signal});
      if (signal.aborted || session !== state.session || !state.allowed || expired(frame.expires_at)) return;
      card.url = URL.createObjectURL(photo);
      card.image.src = card.url;
      card.image.hidden = false;
      card.placeholder.hidden = true;
    } catch (issue) {
      if (signal.aborted || session !== state.session || expired(frame.expires_at)) return;
      missingPhotoPreview(card);
      if (issue.status === 401 || issue.status === 403) void poll();
    }
  }

  function photoChoiceDescription(frame) {
    return (state.frames.get(frame.id)?.readableText || frame.description || "").trim().slice(0, 240);
  }

  function choosePhoto(frame) {
    if (state.view !== "question" || questionStage !== "choose-photo" || $("ask").disabled) return;
    const current = state.candidates.find(candidate => candidate.id === frame.id);
    if (!current || expired(current.expires_at)) { expireMemory(); return; }
    stopPlayback();
    selectFrame(current);
    if (state.selected === current.id) void ask($("question-heading"));
  }

  function createPhotoChoice(frame, number) {
    const button = element("button", "", "photo-choice");
    button.type = "button";
    const preview = element("span", "", "photo-thumbnail");
    preview.setAttribute("aria-hidden", "true");
    const image = document.createElement("img");
    image.alt = "";
    image.hidden = true;
    const placeholder = element("span", "Loading photo…", "support");
    preview.append(image, placeholder);
    const copy = element("span", "", "photo-choice-copy");
    const title = element("strong", "Use photo " + number);
    const description = element("span", photoChoiceDescription(frame) || "No description available", "support photo-choice-description");
    description.dir = "auto";
    const time = element("small", new Date(frame.captured_at).toLocaleTimeString([], {hour: "numeric", minute: "2-digit", second: "2-digit"}), "support");
    title.id = "photo-title-" + frame.id;
    description.id = "photo-description-" + frame.id;
    time.id = "photo-time-" + frame.id;
    button.setAttribute("aria-labelledby", title.id);
    button.setAttribute("aria-describedby", description.id + " " + time.id);
    copy.append(title, description, time);
    button.append(preview, copy);
    const card = {button, number, image, placeholder, request: new AbortController(), url: null};
    image.addEventListener("error", () => {
      if (!card.request.signal.aborted && card.url) missingPhotoPreview(card);
    });
    button.onclick = () => choosePhoto(frame);
    void loadPhotoPreview(frame, card);
    return card;
  }

  function renderPhotoChoices(items) {
    const wanted = new Set(items.map(frame => frame.id));
    for (const [id, card] of photoChoices) {
      if (wanted.has(id)) continue;
      card.request.abort();
      releasePhotoPreview(card);
      photoChoices.delete(id);
    }
    const buttons = items.map((frame, index) => {
      if (!photoChoices.has(frame.id)) photoChoices.set(frame.id, createPhotoChoice(frame, index + 1));
      return photoChoices.get(frame.id).button;
    });
    reconcile($("candidate-frames"), buttons);
    $("candidate-frames").hidden = !buttons.length;
  }

  function hearPhotoChoices() {
    if (state.view !== "question" || questionStage !== "choose-photo" || state.recordJob) return;
    const frames = photoChoiceFrames().filter(frame => !expired(frame.expires_at));
    if (!frames.length) return;
    const language = $("language").value;
    const french = language === "fr";
    const names = french ? ["Première photo", "Deuxième photo", "Troisième photo"] : ["First photo", "Second photo", "Third photo"];
    const options = frames.map(frame => {
      const description = photoChoiceDescription(frame);
      const time = new Date(frame.captured_at).toLocaleTimeString(french ? "fr-FR" : "en-US", {hour: "numeric", minute: "2-digit", second: "2-digit"});
      return [names[frame.number - 1], description, (french ? "Prise à " : "Captured at ") + time].filter(Boolean).join(". ");
    });
    const guide = state.caps?.voice_input
      ? (french ? "Sélectionnez Choisir par la voix, puis dites " : "Select Choose by voice, then say ") + choiceWords(language, frames) + "."
      : "";
    const expiresAt = frames.reduce((first, frame) => Date.parse(frame.expires_at) < Date.parse(first) ? frame.expires_at : first, frames[0].expires_at);
    say(options.join(". ") + ". " + guide, language, expiresAt);
  }

  function showPhotoChoices(origin) {
    setQuestionStage("choose-photo");
    if (origin && state.view === "question") {
      focusAfterAction("question-state-title", origin);
      if (document.activeElement === $("question-state-title")) $("question-state-title").scrollIntoView({block: "nearest"});
    }
    if ($("auto-speak").checked && "speechSynthesis" in window) hearPhotoChoices();
  }

  function photoChoiceIsCurrent(choice) {
    return state.view === "question" && questionStage === "choose-photo" && state.allowed
      && choice.language === $("language").value
      && choice.question === $("question").value.trim()
      && choice.frames.length === state.candidates.length
      && choice.frames.every((frame, index) => frame.id === state.candidates[index].id && !expired(frame.expires_at));
  }

  function photoChoiceError(kind, choice) {
    const french = choice.language === "fr";
    const messages = french ? {
      changed: "Les photos ont changé. Choisissez de nouveau.",
      invalid: "Je n’ai pas compris le choix. Dites " + choiceWords(choice.language, choice.frames) + ".",
      microphone: "Le microphone est indisponible. Vous pouvez choisir une photo à l’écran.",
      transcribe: "Impossible de transcrire votre choix. Réessayez ou choisissez à l’écran.",
      cancelled: "Écoute annulée.",
    } : {
      changed: "The photos changed. Choose again.",
      invalid: "I couldn’t match your choice. Say " + choiceWords(choice.language, choice.frames) + ".",
      microphone: "The microphone is unavailable. You can choose a photo on screen.",
      transcribe: "Your choice could not be transcribed. Try again or choose on screen.",
      cancelled: "Listening cancelled.",
    };
    choiceNotice = messages[kind];
    if (state.view === "question" && questionStage === "choose-photo") renderQuestion();
  }

  function matchPhotoChoice(choice, text) {
    if (!photoChoiceIsCurrent(choice)) { photoChoiceError("changed", choice); return null; }
    const number = spokenPhotoIndex(text, choice.language) + 1;
    const frame = choice.frames.find(candidate => candidate.number === number);
    if (!frame) { photoChoiceError("invalid", choice); return null; }
    return frame;
  }

  function startRecording(choice = null) {
    if ($(choice ? "choose-by-voice" : "record").disabled) return;
    if (state.recorder?.state === "recording") {
      void record(choice);
      return;
    }
    if (choice && !photoChoiceIsCurrent(choice)) { photoChoiceError("changed", choice); return; }
    if (choice) choiceNotice = "";
    stopPlayback();
    typing = false;
    micOrigin = document.activeElement;
    if (micExplained) {
      void record(choice);
      return;
    }
    pendingChoice = choice;
    $("microphone-copy").lang = choice?.language || "en";
    write("microphone-copy", !choice ? questionMicrophoneCopy : choice.language === "fr"
      ? "WorldLens écoute votre choix de photo pendant six secondes au maximum et envoie l’enregistrement pour transcription."
      : "WorldLens listens for a photo choice for up to six seconds and sends the recording for transcription.");
    $("microphone-dialog").showModal();
    $("microphone-title").focus();
  }

  function finishRecording() {
    if (state.view === "question" && micOrigin && !document.hidden) {
      const active = document.activeElement;
      if (active === micOrigin || active === $("record") || active === document.body) {
        const destination = questionStage === "choose-photo" ? ($("choose-by-voice").disabled ? "question-state-title" : "choose-by-voice")
          : questionStage === "review" ? (dashboard ? "question" : "question-state-title")
          : $("record-again").hidden ? "record" : "record-again";
        $(destination).focus({preventScroll: true});
      }
    }
    micOrigin = null;
  }

  function clearAnswerPhoto() {
    canRetakeReading = false;
    if (!answerPhoto) return;
    answerPhoto.request.abort();
    answerPhoto.image.onerror = null;
    releasePhotoPreview(answerPhoto);
    dashboard?.clearPhotoEvidence?.("answer-photo");
    answerPhoto = null;
    $("answer-photo").hidden = true;
  }

  function showAnswer(question, answer, origin) {
    write("answer-question", question);
    canRetakeReading = answer.can_retake === true;
    const source = answer.sources?.[0];
    if (source?.id) {
      const image = $("answer-photo-image"), placeholder = $("answer-photo-status");
      const card = {image, placeholder, request: new AbortController(), url: null};
      answerPhoto = card;
      $("answer-photo").hidden = false;
      placeholder.textContent = "Loading photo…";
      placeholder.hidden = false;
      image.onerror = () => {
        if (answerPhoto === card && card.url) {
          missingPhotoPreview(card);
          dashboard?.clearPhotoEvidence?.("answer-photo");
        }
      };
      const preview = loadPhotoPreview({...source, expires_at: answer.expires_at}, card);
      if (dashboard?.showPhotoEvidence) {
        const generation = state.generation;
        const current = () => answerPhoto === card && card.url && generation === state.generation
          && state.allowed && !expired(answer.expires_at);
        void preview.then(() => {
          if (current()) return dashboard.showPhotoEvidence("answer-photo", source.id, answer.answer, answer.language, card.request.signal, current);
        });
      }
    }
    setQuestionStage("answer");
    if (origin && state.view === "question") focusAfterAction("answer-card-title", origin);
  }

  function showMemory(kind) {
    memoryFilter = memoryFilters[kind] || "all";
    renderMemory();
  }

  async function replaySign(note) {
    if (!signs.includes(note) || !state.allowed || expired(note.expires_at)) return;
    stopPlayback();
    const session = state.session, generation = state.generation, playback = state.playback;
    try {
      const result = await api("/sessions/" + session);
      if (generation !== state.generation || playback !== state.playback || document.hidden) return;
      if (result.consent !== "allowed") {
        void poll();
        return;
      }
      await playSpeech(note);
    } catch (issue) {
      if (generation === state.generation) error(issue.message);
    }
  }

  function saveSign(result, at) {
    const node = element("article", "", "card stack");
    const stamp = new Date(at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    const text = element("strong", result.text);
    text.dir = "auto";
    text.lang = result.language;
    const button = element("button", "Play sign text", "button secondary");
    button.type = "button";
    button.setAttribute("aria-label", "Play sign text from " + stamp);
    const note = {...result, node, at, stamp};
    button.onclick = () => replaySign(note);
    node.append(element("p", "Sign · " + stamp, "support"), text, button);
    signs.unshift(note);
    if (signs.length > 6) signs.pop();
  }

  function pruneSigns() {
    const count = signs.length;
    for (let index = signs.length - 1; index >= 0; index--) {
      if (expired(signs[index].expires_at)) signs.splice(index, 1);
    }
    return count !== signs.length;
  }

  function renderMemory() {
    pruneSigns();
    const allowed = kind => memoryFilter === "all" || memoryFilter === kind;
    for (const kind of Object.keys(memoryFilters)) $("show-" + kind).setAttribute("aria-pressed", String(kind === memoryFilter));
    if (dashboard) {
      dashboard.renderMemory(memoryFilter, signs, replaySign);
      return;
    }
    const items = [];
    if (allowed("signs")) for (const note of signs) items.push({
      at: note.at, stamp: "Sign · " + note.stamp, text: note.text, language: note.language, label: "Play sign text", action: () => replaySign(note),
    });
    const onlySigns = memoryFilter === "signs";
    let hasAnnouncedPhotos = false;
    for (const frame of state.frames.values()) {
      const announcement = frame.signAnnouncement;
      frame.node.hidden = onlySigns && !announcement;
      if (!allowed("frames") && !(onlySigns && announcement)) continue;
      if (announcement) hasAnnouncedPhotos = true;
      items.push({
        at: Date.parse(frame.capturedAt), stamp: (announcement ? "Announced sign · " : "Photo · ") + frame.time.textContent,
        text: announcement?.text || frame.description.textContent, language: announcement?.language || frame.description.lang,
        label: frame.select.disabled ? "Photo is processing" : "Ask about this photo",
        disabled: frame.select.disabled, action: () => frame.select.click(),
      });
    }
    if (allowed("questions")) for (const answer of state.questions.values()) items.push({
      at: Date.parse(answer.createdAt), stamp: "Answer · " + answer.meta.textContent, text: answer.question.textContent,
      language: answer.answer.lang, label: "Play answer", action: () => answer.read.click(),
    });
    items.sort((a, b) => b.at - a.at);
    write("memory-overview", items.length ? items.length + (items.length === 1 ? " recent item" : " recent items") + " in this session" : "No saved items in this session yet.");
    $("signs-content").hidden = !allowed("signs") || (!signs.length && (memoryFilter === "all" || hasAnnouncedPhotos));
    $("frames-content").hidden = !allowed("frames") && !(onlySigns && hasAnnouncedPhotos);
    write("memory-photos-heading", onlySigns ? "Announced signs" : "Recent photos");
    $("questions-content").hidden = !allowed("questions");
    reconcile($("sign-history"), signs.length ? signs.map(note => note.node) : [emptySigns]);
    const latest = items[0];
    $("memory-latest").hidden = !latest;
    if (latest) {
      write("memory-latest-detail", latest.text);
      $("memory-latest-detail").lang = latest.language || "en";
      write("memory-latest-meta", latest.stamp);
      write("memory-latest-action", latest.label);
      $("memory-latest-action").disabled = Boolean(latest.disabled);
      $("memory-latest-action").onclick = latest.action;
    } else {
      write("memory-latest-detail", "");
      write("memory-latest-meta", "");
      $("memory-latest-action").onclick = null;
    }
  }

  function renderLiveResult() {
    let latest = null;
    if (state.pc && state.allowed) {
      for (const [id, frame] of state.frames) {
        // On-demand question photos use sequence 0, separate from stream samples.
        if (frame.sequence === 0 || frame.select.disabled || expired(frame.expiresAt)) continue;
        if (!latest || Date.parse(frame.capturedAt) > Date.parse(latest.frame.capturedAt)) latest = {id, frame};
      }
    }
    $("live-result").hidden = !latest;
    const listen = $("listen-live");
    if (!latest) {
      write("live-result-text", "");
      write("live-result-time", "");
      listen.onclick = null;
      return;
    }
    const {id, frame} = latest;
    write("live-result-time", "Photo from " + new Date(frame.capturedAt).toLocaleTimeString());
    write("live-result-text", [frame.description.textContent, frame.text.textContent].filter(Boolean).join(" "));
    const language = frame.description.lang || "en";
    $("live-result-text").lang = language;
    listen.onclick = () => readStoredSpeech({analysis_id: id}, language);
  }

  function liveSignAvailable() {
    return Boolean(!dashboard && state.allowed && state.media && state.pc?.connectionState === "connected"
      && !state.signCamera && $("role").value === "publisher" && window.speechSynthesis);
  }

  function speechBusy() {
    return state.speechRequest !== null || state.speechAudio || window.speechSynthesis?.speaking || window.speechSynthesis?.pending;
  }

  function clearSignAnnouncements() {
    liveSigns = null;
    $("announce-signs").checked = false;
    $("sign-announcement-error").hidden = true;
  }

  function signAnnouncementError(language) {
    const status = $("sign-announcement-error");
    status.lang = language;
    write("sign-announcement-error", language === "fr"
      ? "L’annonce audio n’a pas pu démarrer. Sélectionnez « Listen to observation » pour écouter la dernière observation."
      : "The announcement could not play. Use Listen to observation to hear the latest reading.");
    status.hidden = false;
  }

  function toggleSignAnnouncements() {
    if (!$("announce-signs").checked || !liveSignAvailable()) {
      const playing = liveSigns?.playback === state.playback;
      clearSignAnnouncements();
      if (playing) stopPlayback();
      return;
    }
    liveSigns = {since: retentionNow(), sequence: 0, last: null, playback: null};
    if (!speechBusy()) {
      const language = $("language").value;
      // A tap can start device speech on browsers that require user interaction.
      say(language === "fr" ? "Annonces de panneaux activées." : "Sign announcements on.", language, null,
        {onError: () => signAnnouncementError(language)});
      liveSigns.playback = state.playback;
    }
    void poll();
  }

  function announceLiveSign(items) {
    const tracker = liveSigns;
    if (!tracker || state.view !== "live" || !liveSignAvailable() || document.hidden
      || state.busy || state.recordJob || speechBusy()) return;
    // Allow for small differences between browser and server capture clocks.
    const earliest = Math.max(tracker.since - 500, retentionNow() - 30000);
    let frame = null;
    for (const item of items) {
      if (!Number.isInteger(item.sequence) || item.sequence <= (frame?.sequence ?? tracker.sequence)
        || item.status !== "completed" || !(Date.parse(item.captured_at) >= earliest) || expired(item.expires_at)) continue;
      frame = item;
    }
    const record = frame && state.frames.get(frame.id);
    if (!record?.url) return;
    tracker.sequence = frame.sequence;
    if (record.signAnnouncement) return;
    const reading = signAnnouncementReading(frame.result);
    if (!reading || tracker.last?.key === reading.key) return;
    tracker.last = {key: reading.key, expiresAt: frame.expires_at};
    const language = $("language").value;
    const prefix = language === "fr" ? "Texte visible. " : "Visible text. ";
    $("sign-announcement-error").hidden = true;
    say(prefix + reading.text, language, frame.expires_at, {
      onStart() {
        if (liveSigns !== tracker || state.frames.get(frame.id) !== record || expired(frame.expires_at)) return;
        record.signAnnouncement = {text: reading.text, language};
        record.title.textContent = "Announced sign";
      },
      onError: () => signAnnouncementError(language),
    });
    tracker.playback = state.playback;
  }

  function playButtonForView() {
    if (state.view === "question" && questionStage === "choose-photo") return $("hear-choices");
    if (state.view === "question" && $("hear-question") && !$("hear-question").hidden) return $("hear-question");
    if (state.view === "sign" && $("repeat-sign").hidden && !$("read-sign").hidden) return $("read-sign");
    return $({sign: "repeat-sign", question: "speak", live: "listen-live"}[state.view] || "memory-latest-action");
  }

  function setPlaying(active) {
    const returnFocus = !active && document.activeElement === $("silence");
    if (!active) {
      preparedAudio = null;
      $("resume-audio").hidden = true;
    }
    permissionPlaying = active && $("permission-dialog").open;
    $("silence").hidden = !active || permissionPlaying;
    write("read-permission", permissionPlaying ? "Stop reading permission" : "Read permission aloud");
    if (returnFocus && state.caps) {
      const play = playButtonForView();
      if (play.getClientRects().length && !play.disabled) play.focus({preventScroll: true});
      else $(state.view + "-heading").focus({preventScroll: true});
    }
    dashboard?.playbackChanged(active);
  }

  function render() {
    const connected = Boolean(state.caps);
    $("connection-panel").hidden = connected;
    $("nav-settings").hidden = $("phone-dock").hidden = !connected;
    $("home-find").disabled = !connected || !state.caps?.privacy_ready || Boolean(state.media || state.pc || state.busy || state.audio || state.deletePending);
    const sign = state.view === "sign";
    const cameraOn = Boolean(state.media || state.pc);
    const live = state.pc?.connectionState === "connected";
    if ($("live-sign-announcements")) {
      const available = liveSignAvailable();
      $("live-sign-announcements").hidden = !available;
      if (!available && liveSigns) clearSignAnnouncements();
    }
    $("camera-indicator").dataset.active = String(cameraOn);
    write("camera-indicator-text", live && $("role").value === "viewer" ? "Phone live" : cameraOn ? "Camera on" : opening ? "Connecting" : "Camera off");
    if (!connected || !sign) {
      $("app-shell").dataset.aiming = "false";
      stopSignFraming();
    }
    if (!connected) { dashboard?.render(); return; }
    write("mobile-account", state.account ? "Signed in as " + state.account.username : "Connected with an access token.");
    $("edit-connection").hidden = Boolean(state.account);
    $("live-state").dataset.tone = live ? "live" : cameraOn || opening === "live" ? "busy" : "plain";
    $("start").hidden = cameraOn || opening === "live";
    $("live-question").hidden = !(state.allowed && !state.signCamera && state.canManage);
    $("stop").hidden = (sign && (state.signCamera || opening === "sign")) || (!cameraOn && !opening);
    $("stop").disabled = $("stop").hidden;
    const stopSlot = $(state.view === "live" ? "live-stop-slot" : "phone-dock");
    if ($("stop").parentElement !== stopSlot) stopSlot.prepend($("stop"));
    $("live-stop-slot").hidden = $("stop").hidden;
    $("session-bar").hidden = !state.session && !opening;
    $("session-privacy").hidden = !state.session;
    if (state.deletePending) $("session-privacy").open = true;
    const slot = $(sign ? "sign-preview" : state.view === "question" ? "question-preview" : "live-preview");
    if ($("camera-preview").parentElement !== slot) slot.append($("camera-preview"));
    if (sign) renderSign();
    if (state.view === "live") renderLiveResult();
    $("photo-camera-hint").hidden = !cameraOn && !opening;
    if (state.view === "question") renderQuestion();
    if (state.view === "memory") renderMemory();
    const stopAudio = $("silence");
    const playButton = playButtonForView();
    const canPlaceNear = playButton.getClientRects().length > 0;
    const parent = canPlaceNear ? playButton.parentElement : $("phone-dock");
    if (stopAudio.parentElement !== parent) {
      const anchor = dashboard && state.view === "question" ? playButton : playButton.nextSibling;
      parent.insertBefore(stopAudio, canPlaceNear ? anchor : parent.firstChild);
    }
    const resume = $("resume-audio");
    if (resume.parentElement !== parent) parent.insertBefore(resume, stopAudio);
    if (dashboard) dashboard.render();
    else positionTutorial();
  }

  function rememberSignPreference(id) {
    try { window.localStorage.setItem(signPreferenceKey + id, $(id).checked ? "1" : "0"); }
    catch (_) { /* Preferences can be used for this visit when storage is unavailable. */ }
  }

  function init() {
    questionMicrophoneCopy = $("microphone-copy").textContent;
    emptySigns = emptyState("No signs yet", "Use Read a sign to keep its text in this session’s temporary memory.");
    for (const button of document.querySelectorAll("[data-view]")) button.onclick = () => showView(button.dataset.view, true);
    for (const name of ["home", "memory", "settings"]) $("nav-" + name).onclick = () => showView(name, true);
    for (const kind of ["all", "signs"]) $("show-" + kind).onclick = () => showMemory(kind);
    if (dashboard) $("show-notices").onclick = () => showMemory("notices");
    if ($("sign-framing-voice")) $("sign-framing-voice").onchange = () => {
      rememberSignPreference("sign-framing-voice");
      if (!signFraming) return;
      signFraming.speechFailed = false;
      showFramingCopy();
      if ($("sign-framing-voice").checked) speakFramingCue(true);
      else if (signFraming.playback === state.playback) stopPlayback();
    };
    for (const id of ["sign-guided-capture", "sign-framing-voice"]) {
      if (!$(id)) continue;
      try { $(id).checked = window.localStorage.getItem(signPreferenceKey + id) === "1"; }
      catch (_) { /* Preferences can be used for this visit when storage is unavailable. */ }
    }
    if ($("sign-guided-capture")) {
      $("sign-guided-capture").onchange = () => {
        rememberSignPreference("sign-guided-capture");
        if ($("sign-guided-capture").checked) armGuidedCapture();
        else {
          guidedArmed = false;
          if (signFraming && signFraming.playback === state.playback) stopPlayback();
          stopSignFraming(); renderSign();
        }
      };
      $("sign-guided-again").onclick = () => {
        const origin = document.activeElement;
        armGuidedCapture();
        if (origin === $("sign-guided-again")) $("sign-heading").focus({preventScroll: true});
      };
    }
    if ($("hear-question")) $("hear-question").onclick = () => {
      const transcript = $("question").value.trim();
      if (transcript) say(transcript, $("question").lang || $("language").value);
    };
    if (!dashboard) {
      $("tutorial-open").onclick = () => openTutorial($("tutorial-open"));
      $("tutorial-back").onclick = () => { if (tutorialStep > 0) showTutorialStep(tutorialStep - 1); };
      $("tutorial-next").onclick = () => {
        if (tutorialStep === tutorialSteps.length - 1) dismissTutorial();
        else showTutorialStep(tutorialStep + 1);
      };
      $("tutorial-skip").onclick = dismissTutorial;
      $("tutorial-dialog").addEventListener("cancel", event => { event.preventDefault(); dismissTutorial(); });
      window.addEventListener("resize", positionTutorial);
      window.addEventListener("scroll", positionTutorial);
      window.visualViewport?.addEventListener("resize", positionTutorial);
      window.visualViewport?.addEventListener("scroll", positionTutorial);
    }
    $("home-sign").onclick = () => { showView("sign", true); void openCamera("sign"); };
    $("home-question").onclick = () => {
      showView("question", true);
      if (!$("question-gate").hidden) void openCamera("live");
    };
    $("home-find").onclick = () => {
      if (state.media || state.pc || state.busy || !state.caps || state.deletePending) return;
      if (dashboard) dashboard.changeRole("publisher");
      showView("live", true);
      $("mode").value = "find";
      $("mode").onchange();
      $("camera-options").open = true;
      $("target").focus();
    };
    $("home-live").onclick = () => {
      showView("live", true);
      if (state.media || state.pc) return;
      $("mode").value = "describe";
      $("mode").onchange();
      $("camera-options").open = false;
      void openCamera("live");
    };
    $("question-camera").onclick = () => openCamera("live");
    $("question-read-sign").onclick = () => {
      if ($("question-read-sign").hidden) return;
      if (state.media || state.pc) void stopStream();
      showView("sign", true);
      void openCamera("sign");
    };
    $("live-question").onclick = () => showView("question", true);
    if ($("announce-signs")) $("announce-signs").onchange = toggleSignAnnouncements;
    $("open-sign-camera").onclick = () => openCamera("sign");
    $("start").onclick = () => openCamera("live");
    $("stop").onclick = $("stop-sign-camera").onclick = stopCamera;
    $("video").addEventListener("loadeddata", render);
    $("video").addEventListener("playing", render);
    $("read-permission").onclick = () => permissionPlaying ? stopPlayback() : say($("permission-copy").textContent, "en");
    $("resume-audio").onclick = async () => {
      if (!preparedAudio || expired(state.speechExpires)) { stopPlayback(); return; }
      const audio = preparedAudio;
      try {
        await audio.play();
        if (preparedAudio === audio) {
          if (dashboard) setPlaying(true);
          preparedAudio = null;
          $("resume-audio").hidden = true;
          $("silence").focus();
        }
      } catch (issue) {
        if (preparedAudio === audio) error("Your browser could not play the audio. You can still read the result.");
      }
    };
    $("record").onclick = $("record-again").onclick = () => startRecording();
    $("hear-choices").onclick = hearPhotoChoices;
    $("choose-by-voice").onclick = () => {
      if (state.recordJob?.choice) return startRecording(state.recordJob.choice);
      expireMemory();
      if (state.candidates.length) startRecording({frames: photoChoiceFrames(), language: $("language").value, question: $("question").value.trim()});
    };
    $("type-question").onclick = () => {
      typing = !typing;
      setQuestionStage("ready");
      $(typing ? "question" : "record").focus();
    };
    $("retry-photo-question").onclick = () => ask($("retry-photo-question"));
    $("retake-reading").onclick = () => ask($("retake-reading"));
    $("edit-photo-question").onclick = () => {
      stopPlayback();
      clearAnswer();
      setQuestionStage("review");
      $("question").focus();
    };
    $("allow-microphone").onclick = () => {
      const choice = pendingChoice;
      pendingChoice = null;
      $("microphone-dialog").close();
      micExplained = true;
      stopPlayback();
      if (choice && !photoChoiceIsCurrent(choice)) { photoChoiceError("changed", choice); finishRecording(); return; }
      void record(choice);
    };
    $("cancel-microphone").onclick = () => { pendingChoice = null; $("microphone-dialog").close(); finishRecording(); };
    $("microphone-dialog").addEventListener("cancel", () => { pendingChoice = null; });
    $("cancel-recording").onclick = () => {
      const choice = state.recordJob?.choice;
      cancelRecording();
      if (choice) {
        photoChoiceError("cancelled", choice);
        controls();
        finishRecording();
        ($("choose-by-voice").disabled ? $("question-state-title") : $("choose-by-voice")).focus();
        return;
      }
      setQuestionStage($("question").value.trim() ? "review" : "ready");
      controls();
      finishRecording();
      if (document.activeElement === document.body) ($("record").hidden ? $("record-again") : $("record")).focus();
    };
    $("new-question").onclick = () => {
      stopPlayback();
      clearAnswer();
      $("question").value = "";
      typing = false;
      setQuestionStage("ready");
      controls();
      ($("record").hidden ? $("question") : $("record")).focus();
    };
    $("edit-connection").onclick = () => clearAccount("Enter your access token to connect again.");
  }

  return {
    init, render, showView, showMemory, openCamera, setPlaying, setSignStage, saveSign, retryHint, setQuestionStage, beginSignCapture,
    questionError, renderPhotoChoices, showPhotoChoices, showAnswer, clearAnswerPhoto, finishRecording,
    matchPhotoChoice, photoChoiceError, choosePhoto, announceLiveSign,
    prepareAudio(audio) {
      preparedAudio = audio;
      $("resume-audio").hidden = false;
    },
    recordingStarted() {
      recordingSince = performance.now();
      if (state.view === "question" && micOrigin) focusAfterAction(state.recordJob?.choice ? "choose-by-voice" : "record", micOrigin);
    },
    useSelectedFrame() {
      clearAnswer();
      setQuestionStage($("question").value.trim() ? "review" : "ready");
    },
    setRetryHint(result) { retry = result; },
    reviewTranscript(language) {
      $("question").lang = language;
      setQuestionStage("review");
    },
    finishQuestion(origin) {
      if (questionStage === "sending") setQuestionStage("ready");
      if (origin && state.view === "question" && questionStage === "send-error") focusAfterAction("ask", origin);
    },
    expireSigns() {
      if (liveSigns?.last && expired(liveSigns.last.expiresAt)) liveSigns.last = null;
      if (pruneSigns()) renderMemory();
    },
    clearMemory() {
      signs.length = 0;
      retry = null;
      typing = false;
      pendingChoice = null;
      if ($("announce-signs")) clearSignAnnouncements();
      setQuestionStage("ready");
      if (dashboard) dashboard.clearMemory();
      else renderMemory();
    },
    connected() {
      showView(location.hash.slice(1), true);
      if (!dashboard && !hasSeenTutorial()) openTutorial($(state.view + "-heading"));
    },
    signedOut() {
      micExplained = false;
      if (!dashboard) closeTutorial();
      showView("home", true);
      history.replaceState(null, "", location.pathname);
    },
  };
})();
