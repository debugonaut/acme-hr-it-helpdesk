(() => {
  const chat = document.getElementById("chat");
  const form = document.getElementById("composer");
  const questionInput = document.getElementById("question");
  const empInput = document.getElementById("employee-id");
  const micBtn = document.getElementById("mic-btn");
  const sendBtn = document.getElementById("send-btn");
  const hint = document.getElementById("hint");
  const statusEl = document.getElementById("status");
  const statusText = document.getElementById("status-text");
  const suggestions = document.getElementById("suggestions");

  let mediaRecorder = null;
  let recordedChunks = [];
  let recording = false;
  let busy = false;
  let currentAudio = null;

  empInput.value = localStorage.getItem("acme_emp_id") || "";
  empInput.addEventListener("input", () => {
    empInput.value = empInput.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
    localStorage.setItem("acme_emp_id", empInput.value);
  });

  function employeeId() {
    const v = empInput.value.trim().toUpperCase();
    return v || null;
  }

  function setHint(text, cls = "") {
    hint.textContent = text;
    hint.className = "hint" + (cls ? " " + cls : "");
  }

  function scrollToBottom() {
    chat.scrollTop = chat.scrollHeight;
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function addUserMessage(text, isVoice) {
    const wrap = el("div", "msg user");
    const bubble = el("div", "bubble");
    if (isVoice) {
      const meta = el("div", "meta");
      meta.appendChild(el("span", "tag voice", "Voice"));
      bubble.appendChild(meta);
    }
    bubble.appendChild(el("p", "", text));
    wrap.appendChild(bubble);
    chat.appendChild(wrap);
    scrollToBottom();
  }

  function addTyping() {
    const wrap = el("div", "msg assistant");
    const bubble = el("div", "bubble");
    const typing = el("div", "typing");
    typing.appendChild(el("span"));
    typing.appendChild(el("span"));
    typing.appendChild(el("span"));
    bubble.appendChild(typing);
    wrap.appendChild(bubble);
    chat.appendChild(wrap);
    scrollToBottom();
    return wrap;
  }

  function categoryLabel(res) {
    if (res.category === "prompt_injection") return ["Blocked: prompt injection", "danger"];
    if (res.category === "out_of_scope") return ["Blocked: out of HR/IT scope", "warn"];
    if (res.category === "small_talk") return ["Greeting", "neutral"];
    if (res.category === "error") return ["Error", "danger"];
    return null;
  }

  function addAssistantMessage(res, audioSrc) {
    const wrap = el("div", "msg assistant");
    const bubble = el("div", "bubble");
    const meta = el("div", "meta");

    const cat = categoryLabel(res);
    if (cat) meta.appendChild(el("span", "tag " + cat[1], cat[0]));
    else meta.appendChild(el("span", "tag", "Answered"));

    if (res.redactions && res.redactions.length) {
      const kinds = res.redactions.map((r) => r.type).join(", ");
      meta.appendChild(el("span", "tag warn", "PII redacted: " + kinds));
    }
    const toolCalls = res.tool_calls || [];
    const tools = [...new Set(toolCalls.map((t) => t.name))];
    if (tools.length) {
      meta.appendChild(el("span", "tag neutral", "Tools: " + tools.join(", ")));
    }
    bubble.appendChild(meta);

    (res.answer || "").split(/\n{2,}/).forEach((part) => bubble.appendChild(el("p", "", part)));

    if (res.sources && res.sources.length) {
      const box = el("div", "sources");
      box.appendChild(el("span", "", "Sources:"));
      res.sources.forEach((s) => box.appendChild(el("span", "source", s.citation || `${s.source} - ${s.section}`)));
      bubble.appendChild(box);
    }

    if (audioSrc) {
      const row = el("div", "audio-row");
      const audio = el("audio");
      audio.controls = true;
      audio.src = audioSrc;
      row.appendChild(audio);
      bubble.appendChild(row);
      audio.play().catch(() => {});
      if (currentAudio) {
        try { currentAudio.pause(); } catch (e) { /* ignore */ }
      }
      currentAudio = audio;
    }

    wrap.appendChild(bubble);
    chat.appendChild(wrap);
    scrollToBottom();
  }

  function setBusy(value) {
    busy = value;
    sendBtn.disabled = value || recording;
    micBtn.disabled = value && !recording;
    questionInput.disabled = value;
  }

  async function readError(response) {
    try {
      const data = await response.json();
      return data.detail || data.message || `Request failed (${response.status})`;
    } catch (e) {
      return `Request failed (${response.status})`;
    }
  }

  async function askText(question) {
    const text = (question || "").trim();
    if (!text || busy) return;
    addUserMessage(text, false);
    const typing = addTyping();
    setBusy(true);
    setHint("Thinking…");
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, employee_id: employeeId() }),
      });
      typing.remove();
      if (!response.ok) throw new Error(await readError(response));
      const res = await response.json();
      addAssistantMessage(res, null);
      setHint("Type a question, or tap the microphone to speak. The same guardrails apply to voice.");
    } catch (err) {
      typing.remove();
      addAssistantMessage({ answer: "Something went wrong: " + err.message, category: "error" }, null);
      setHint("Request failed. Check the server logs.", "error");
    } finally {
      setBusy(false);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const q = questionInput.value;
    questionInput.value = "";
    askText(q);
  });

  suggestions.addEventListener("click", (event) => {
    const btn = event.target.closest(".chip");
    if (!btn || busy) return;
    askText(btn.dataset.q);
  });

  // ---- Voice ----------------------------------------------------------
  function pickMimeType() {
    const options = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return "";
    return options.find((t) => MediaRecorder.isTypeSupported(t)) || "";
  }

  function setRecordingUi(on) {
    recording = on;
    micBtn.classList.toggle("recording", on);
    micBtn.title = on ? "Stop recording" : "Ask by voice";
    sendBtn.disabled = on || busy;
    questionInput.disabled = on || busy;
    if (on) setHint("Listening… tap the microphone again to stop and send.", "recording");
  }

  async function startRecording() {
    if (busy || recording) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
      setHint("Voice recording is not supported in this browser. Please type your question.", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = pickMimeType();
      mediaRecorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      recordedChunks = [];
      mediaRecorder.addEventListener("dataavailable", (e) => {
        if (e.data && e.data.size > 0) recordedChunks.push(e.data);
      });
      mediaRecorder.addEventListener("stop", () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(recordedChunks, { type: mediaRecorder.mimeType || "audio/webm" });
        if (blob.size < 500) {
          setHint("Recording was too short. Tap the microphone and speak your question.", "error");
          return;
        }
        sendVoice(blob);
      });
      mediaRecorder.start();
      setRecordingUi(true);
    } catch (err) {
      setHint("Microphone access was denied. Allow the microphone in your browser and try again.", "error");
    }
  }

  function stopRecording() {
    if (mediaRecorder && mediaRecorder.state !== "inactive") {
      mediaRecorder.stop();
    }
    setRecordingUi(false);
  }

  micBtn.addEventListener("click", () => {
    if (recording) stopRecording();
    else startRecording();
  });

  async function sendVoice(blob) {
    setBusy(true);
    setHint("Transcribing your question…");
    const typing = addTyping();
    try {
      const formData = new FormData();
      const ext = (blob.type || "").includes("mp4") ? "m4a" : (blob.type || "").includes("ogg") ? "ogg" : "webm";
      formData.append("audio", blob, `question.${ext}`);
      if (employeeId()) formData.append("employee_id", employeeId());
      const response = await fetch("/api/voice", { method: "POST", body: formData });
      typing.remove();
      if (!response.ok) throw new Error(await readError(response));
      const res = await response.json();
      const transcript = res.transcript || "(no speech detected)";
      addUserMessage(transcript, true);
      const audioSrc = res.audio_base64 ? `data:${res.audio_mime || "audio/mpeg"};base64,${res.audio_base64}` : null;
      addAssistantMessage(res, audioSrc);
      setHint("Type a question, or tap the microphone to speak. The same guardrails apply to voice.");
    } catch (err) {
      typing.remove();
      addAssistantMessage({ answer: "Something went wrong: " + err.message, category: "error" }, null);
      setHint("Voice request failed. Check that speech keys are configured.", "error");
    } finally {
      setBusy(false);
    }
  }

  // ---- Health ---------------------------------------------------------
  async function checkHealth() {
    try {
      const response = await fetch("/api/health");
      if (!response.ok) throw new Error("bad status");
      const data = await response.json();
      statusEl.classList.add("online");
      statusEl.classList.remove("offline");
      statusText.textContent = `Online · ${data.llm_model}`;
      statusEl.title = `STT: ${data.stt_provider}, TTS: ${data.tts_provider}, tickets: ${data.ticket_provider}, tools: ${data.tools.join(", ")}`;
    } catch (err) {
      statusEl.classList.add("offline");
      statusEl.classList.remove("online");
      statusText.textContent = "Offline";
    }
  }
  checkHealth();
  questionInput.focus();
})();
