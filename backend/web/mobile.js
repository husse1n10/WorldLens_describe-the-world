/* The phone layout uses app.js for all session, media, and server operations. */
"use strict";

window.worldLensMobile = (() => {
  const views = ["home", "sign", "live", "question", "memory", "settings"];
  const titles = {home: "Home", sign: "Read a sign", live: "Live camera", question: "Ask a question", memory: "Memory", settings: "Settings"};
  const signStates = {
    off: ["Camera off", "plain"],
    connecting: ["Camera connecting", "busy"],
    live: ["Camera live", "live"],
    reading: ["Reading sign", "busy"],
    result: ["Sign text ready", "result"],
    "no-text": ["No text found", "problem"],
    connection: ["Connection interrupted", "problem"],
    retry: ["Try another photo", "problem"],
    blocked: ["Camera access blocked", "problem"],
  };
  const questionStates = {
    ready: ["Ready for a question", "plain", "Speak or type a question about what the camera saw."],
    microphone: ["Microphone connecting", "busy", "Your browser may ask for microphone access."],
    recording: ["Recording", "recording", "Recording. Speak now. Select Stop recording when you are done."],
    transcribing: ["Checking what you said", "busy", "Transcribing your recording."],
    review: ["Check your question", "plain", "Review the words below, then send your question or record again."],
    sending: ["Looking at the evidence", "busy", "WorldLens is checking your recent camera memory."],
    answer: ["Answer ready", "result", "Answer ready. Read it below or play it aloud."],
    "voice-error": ["Recording needs attention", "problem", ""],
    "send-error": ["Question not sent", "problem", ""],
    "empty-question": ["Enter a question", "problem", "Type a question or start recording."],
  };
  const memoryFilters = {all: "all", frames: "frames", signs: "signs", questions: "questions"};
  const signs = [];
  let signStage = "off";
  let signCopy = "Open the sign camera to get started.";
  let retry = null;
  let opening = null;
  let questionStage = "ready";
  let questionIssue = "";
  let micExplained = false;
  let micOrigin = null;
  let recordingSince = 0;
  let permissionPlaying = false;
  let preparedAudio = null;
  let memoryFilter = "all";
  let emptySigns;

  function write(id, value) {
    if ($(id).textContent !== value) $(id).textContent = value;
  }

  function card(name, label, tone, copy) {
    $(name + "-state").dataset.tone = tone;
    write(name + "-state-title", label);
    const status = name === "sign" ? "sign-status" : "voice-hint";
    write(status, copy);
  }

  function showView(view, focus) {
    const next = views.includes(view) ? view : "home";
    if (state.view !== next && state.caps) {
      const leavingSign = state.view === "sign" && ((state.signCamera && state.media) || opening === "sign");
      if (leavingSign) {
        opening = null;
        void stopStream();
      }
      if (state.view === "question" && state.recordJob) {
        cancelRecording();
        setQuestionStage("ready");
        controls();
      }
      stopPlayback();
    }
    state.view = next;
    const connected = Boolean(state.caps);
    for (const name of views) $("view-" + name).hidden = !connected || name !== next;
    for (const name of ["home", "memory", "settings"]) {
      const button = $("nav-" + name);
      if (name === next) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    document.title = connected ? "WorldLens · " + titles[next] : "WorldLens · Sign in";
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
    const button = $(sign ? "open-sign-camera" : "start");
    if (opening || button.disabled || (sign && state.media)) return;
    if (!sign && $("mode").value === "find" && !$("target").value.trim()) {
      $("camera-options").open = true;
      $("target").focus();
      return;
    }
    const origin = document.activeElement;
    opening = kind;
    try {
      await start(sign);
    } finally {
      opening = null;
      render();
      // Browser permission can return focus to the body after hiding its trigger.
      if (state.view === kind) focusAfterAction(kind + "-heading", origin.hidden ? origin : document.body);
    }
  }

  function stopCamera() {
    const origin = document.activeElement;
    opening = null;
    void stopStream();
    if (state.view === "sign" && !$("open-sign-camera").disabled) focusAfterAction("open-sign-camera", origin);
    else focusAfterAction(state.view + "-heading", origin);
  }

  function setSignStage(stage, copy) {
    signStage = stage;
    signCopy = copy;
    if (stage !== "no-text") retry = null;
    if (state.view === "sign") renderSign();
  }

  function retryHint() {
    return retry && state.signCamera && state.media && !expired(retry.expires_at) ? retry : null;
  }

  function renderSign() {
    const video = $("video");
    const signOn = state.signCamera && Boolean(state.media);
    const videoReady = signOn && video.readyState >= 2 && video.videoWidth > 0;
    const pending = opening === "sign";
    const signAvailable = Boolean(state.caps?.azure_sign_consent_version && state.caps.privacy_ready);
    const liveOn = !state.signCamera && Boolean(state.media || state.pc);
    const waiting = (signStage === "live" && !videoReady) || (pending && signStage === "off");
    const stage = waiting ? "connecting" : signStage;
    const [title, tone] = signStates[stage];
    const blocked = !signAvailable || liveOn;
    const copy = !state.caps?.privacy_ready ? "Face protection must be ready before you use the camera."
      : !state.caps.azure_sign_consent_version ? "Sign reading is unavailable on this server."
      : liveOn ? "Stop the live camera before opening the sign camera."
      : waiting && signStage !== "connecting" ? "Getting the camera preview ready."
      : signCopy;
    $("sign-status").lang = stage === "no-text" && retryHint() ? retry.language : "en";
    card("sign", blocked ? "Camera unavailable" : title, blocked ? "problem" : tone, copy);
    $("sign-result-card").hidden = $("sign-result").hidden;
    $("view-sign").dataset.result = String(Boolean(state.signResult));
    $("open-sign-camera").hidden = signOn || pending;
    write("open-sign-camera", stage === "blocked" || stage === "retry" ? "Try again" : "Open sign camera");
    $("read-sign").hidden = !signOn && !pending;
    $("read-sign").setAttribute("aria-disabled", String(!videoReady || Boolean(state.signRead)));
    $("read-sign").classList.toggle("primary", !state.signResult);
    $("read-sign").classList.toggle("secondary", Boolean(state.signResult));
    $("stop-sign-camera").hidden = !signOn && !pending;
    $("repeat-sign").hidden = !state.signResult && !retryHint();
    write("play-sign-label", state.signResult ? "Play sign text" : "Play retry hint");
  }

  function setQuestionStage(stage) {
    questionStage = stage;
    questionIssue = "";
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
    const available = state.allowed && !state.signCamera && state.canManage;
    $("question-gate").hidden = available;
    $("question-workspace").hidden = !available;
    if (!available) {
      write("question-gate-copy", state.signCamera && state.media
        ? "Stop the sign camera, then start live camera to ask about the scene."
        : "Start a live camera session or choose a saved frame in Memory.");
      return;
    }
    const recording = state.recorder?.state === "recording";
    const hasAnswer = Boolean(state.answerId);
    const stage = state.recordRequest ? "microphone" : recording ? "recording" : state.recordJob?.transcribing ? "transcribing"
      : questionStage === "answer" && !hasAnswer ? "ready" : questionStage;
    const [title, tone, status] = questionStates[stage];
    const inProgress = ["microphone", "recording", "transcribing"].includes(stage);
    const retrying = ["review", "voice-error", "send-error"].includes(stage);
    const sending = stage === "sending";
    const voice = Boolean(state.caps?.voice_input);
    card("question", title, tone, questionIssue || (stage === "ready" && !voice ? "Type a question about what the camera saw." : status));
    $("recording-visual").hidden = !recording;
    $("record-elapsed").hidden = !recording;
    if (recording) {
      const elapsed = Math.floor(Math.max(0, performance.now() - recordingSince) / 1000);
      write("record-elapsed", "0:" + String(Math.min(elapsed, 15)).padStart(2, "0"));
    }
    $("question-draft").hidden = inProgress || hasAnswer;
    $("question-draft").dataset.review = String(retrying);
    $("question").readOnly = sending;
    write("question-label", retrying ? "Your question" : "Type your question");
    $("record").hidden = !voice || retrying || sending || hasAnswer;
    $("record").removeAttribute("aria-pressed");
    $("record-again").hidden = !voice || !retrying || hasAnswer;
    $("record-again").disabled = $("record").disabled;
    $("ask").hidden = inProgress || hasAnswer;
    $("ask").classList.toggle("primary", !voice || retrying);
    $("ask").classList.toggle("secondary", voice && !retrying);
    write("ask", sending ? "Sending…" : stage === "send-error" ? "Try again" : "Send question");
    $("cancel-recording").hidden = !inProgress;
    $("answer-card").hidden = !hasAnswer;
    $("speak").hidden = $("new-question").hidden = !hasAnswer;
  }

  function startRecording() {
    if ($("record").disabled) return;
    if (state.recorder?.state === "recording") {
      void record();
      return;
    }
    micOrigin = document.activeElement;
    if (micExplained) {
      void record();
      return;
    }
    $("microphone-dialog").showModal();
    $("microphone-title").focus();
  }

  function finishRecording() {
    if (state.view === "question" && micOrigin && !document.hidden) {
      const active = document.activeElement;
      if (active === micOrigin || active === $("record") || active === document.body) {
        const destination = questionStage === "review" ? "question-state-title"
          : $("record-again").hidden ? "record" : "record-again";
        $(destination).focus({preventScroll: true});
      }
    }
    micOrigin = null;
  }

  function showAnswer(question, focus) {
    write("answer-question", question);
    setQuestionStage("answer");
    if (focus && state.view === "question") focusAfterAction("answer-card-title", $("ask"));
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
    const items = [];
    if (allowed("signs")) for (const note of signs) items.push({
      at: note.at, stamp: "Sign · " + note.stamp, text: note.text, language: note.language, label: "Play sign text", action: () => replaySign(note),
    });
    if (allowed("frames")) for (const frame of state.frames.values()) items.push({
      at: Date.parse(frame.capturedAt), stamp: "Frame · " + frame.time.textContent, text: frame.description.textContent,
      language: frame.description.lang, label: frame.select.disabled ? "Frame is processing" : "Ask about this frame",
      disabled: frame.select.disabled, action: () => frame.select.click(),
    });
    if (allowed("questions")) for (const answer of state.questions.values()) items.push({
      at: Date.parse(answer.createdAt), stamp: "Answer · " + answer.meta.textContent, text: answer.question.textContent,
      language: answer.answer.lang, label: "Play answer", action: () => answer.read.click(),
    });
    items.sort((a, b) => b.at - a.at);
    write("memory-overview", items.length ? items.length + (items.length === 1 ? " recent item" : " recent items") + " in this session" : "No saved items in this session yet.");
    $("signs-content").hidden = !allowed("signs") || (memoryFilter === "all" && !signs.length);
    $("frames-content").hidden = !allowed("frames");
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
      const play = state.view === "sign" ? $("repeat-sign") : state.view === "question" ? $("speak") : $("memory-latest-action");
      if (play.getClientRects().length && !play.disabled) play.focus({preventScroll: true});
      else $(state.view + "-heading").focus({preventScroll: true});
    }
  }

  function render() {
    const connected = Boolean(state.caps);
    $("connection-panel").hidden = connected;
    $("nav-settings").hidden = $("phone-dock").hidden = !connected;
    const sign = state.view === "sign";
    const cameraOn = Boolean(state.media || state.pc);
    const live = state.pc?.connectionState === "connected";
    $("camera-indicator").dataset.active = String(cameraOn);
    write("camera-indicator-text", cameraOn ? "Camera on" : opening ? "Connecting" : "Camera off");
    if (!connected) return;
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
    const slot = $(sign ? "sign-preview" : "live-preview");
    if ($("camera-preview").parentElement !== slot) slot.append($("camera-preview"));
    if (sign) renderSign();
    if (state.view === "question") renderQuestion();
    if (state.view === "memory") renderMemory();
    const stopAudio = $("silence");
    const playButton = sign ? $("repeat-sign") : state.view === "question" ? $("speak") : $("memory-latest-action");
    const canPlaceNear = !playButton.hidden && (sign || state.view === "question" || (state.view === "memory" && !$("memory-latest").hidden));
    const parent = canPlaceNear ? playButton.parentElement : $("phone-dock");
    if (stopAudio.parentElement !== parent) parent.insertBefore(stopAudio, canPlaceNear ? playButton.nextSibling : parent.firstChild);
    const resume = $("resume-audio");
    if (resume.parentElement !== parent) parent.insertBefore(resume, stopAudio);
  }

  function init() {
    emptySigns = emptyState("No signs yet", "Use Read a sign to keep its text in this session’s temporary memory.");
    for (const button of document.querySelectorAll("[data-view]")) button.onclick = () => showView(button.dataset.view, true);
    for (const name of ["home", "memory", "settings"]) $("nav-" + name).onclick = () => showView(name, true);
    for (const kind of ["all", "signs"]) $("show-" + kind).onclick = () => showMemory(kind);
    $("home-sign").onclick = () => { showView("sign", true); void openCamera("sign"); };
    $("home-live").onclick = $("question-camera").onclick = () => { showView("live", true); void openCamera("live"); };
    $("home-question").onclick = $("live-question").onclick = () => showView("question", true);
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
          preparedAudio = null;
          $("resume-audio").hidden = true;
          $("silence").focus();
        }
      } catch (issue) {
        if (preparedAudio === audio) error("Your browser could not play the audio. You can still read the result.");
      }
    };
    $("record").onclick = $("record-again").onclick = startRecording;
    $("allow-microphone").onclick = () => {
      $("microphone-dialog").close();
      micExplained = true;
      stopPlayback();
      void record();
    };
    $("cancel-microphone").onclick = () => $("microphone-dialog").close();
    $("cancel-recording").onclick = () => {
      cancelRecording();
      setQuestionStage($("question").value.trim() ? "review" : "ready");
      controls();
      finishRecording();
      if (document.activeElement === document.body) ($("record").hidden ? $("record-again") : $("record")).focus();
    };
    $("new-question").onclick = () => {
      stopPlayback();
      clearAnswer();
      $("question").value = "";
      setQuestionStage("ready");
      controls();
      ($("record").hidden ? $("question") : $("record")).focus();
    };
    $("edit-connection").onclick = () => clearAccount("Enter your access token to connect again.");
  }

  return {
    init, render, showView, showMemory, setPlaying, setSignStage, saveSign, retryHint, setQuestionStage,
    questionError, showAnswer, finishRecording,
    prepareAudio(audio) {
      preparedAudio = audio;
      $("resume-audio").hidden = false;
    },
    recordingStarted() {
      recordingSince = performance.now();
      if (state.view === "question" && micOrigin) focusAfterAction("record", micOrigin);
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
    finishQuestion(focus) {
      if (questionStage === "sending") setQuestionStage("ready");
      if (focus && state.view === "question" && questionStage === "send-error") focusAfterAction("ask", $("ask"));
    },
    expireSigns() {
      if (pruneSigns()) renderMemory();
    },
    clearMemory() {
      signs.length = 0;
      retry = null;
      setQuestionStage("ready");
      renderMemory();
    },
    connected() { showView(location.hash.slice(1), true); },
    signedOut() {
      micExplained = false;
      showView("home", true);
      history.replaceState(null, "", location.pathname);
    },
  };
})();
