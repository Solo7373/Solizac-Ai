/* Solizac AI prototype — vanilla JS, no build step. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = {
  sessionId: localStorage.getItem("solizac.session"),
  language: localStorage.getItem("solizac.lang") || "en",
  messages: [],
  memories: [],
  device: null,
  scenarios: [],
  backend: null,
  provider: null,
  attachments: null,
  auth: null,
  micPermission: "unknown",
  file: null,
  attachmentId: null,
  attachmentMeta: null,
  persona: null,
  user: null,
  authStatus: null,
  pendingEmail: null,
  registrationToken: null,
  resendTimer: null,
  grants: [],
  audit: [],
  busy: false,
  trustTab: "audit",
  deviceTab: "inbox",
  callTimer: null,
  callSeconds: 0,
  callConnectTimer: null,
  callMode: null,
  inCall: false,
  callConsentGranted: false,
  recorder: null,
  recChunks: [],
  recStream: null,
  recMime: "",
  recording: false,
  recTimer: null,
  toastTimer: null,
};

const chat = $("#chat");
const scenarioStrip = $(".scenario-strip");
const input = $("#input");
const sendBtn = $("#sendBtn");
const scenariosEl = $("#scenarios");
const trustSheet = $("#trustSheet");
const deviceSheet = $("#deviceSheet");
const trustBody = $("#trustBody");
const deviceBody = $("#deviceBody");
const sidebar = $("#sidebar");
const sidebarBackdrop = $("#sidebarBackdrop");
const menuBtn = $("#menuBtn");
const sidebarCloseBtn = $("#sidebarCloseBtn");
const sidebarMedia = window.matchMedia("(max-width: 900px)");
const langBtn = $("#langBtn");
const langMenu = $("#langMenu");
const langLabel = $("#langLabel");
const engineBadge = $("#engineBadge");
const engineDot = $("#engineDot");
const engineLabel = $("#engineLabel");
const attachBtn = $("#attachBtn");
const fileInput = $("#fileInput");
const micBtn = $("#micBtn");
const voiceCallBtn = $("#voiceCallBtn");
const callTalkBtn = $("#callTalkBtn");
const callPill = $("#callPill");
const callTranscript = $("#callTranscript");
const callConsentRow = $("#callConsentRow");
const callConsent = $("#callConsent");
const callConsentText = $("#callConsentText");
const callNote = $("#callNote");
const attachTray = $("#attachTray");
const attachName = $("#attachName");
const attachMeta = $("#attachMeta");
const attachIconUse = $("#attachIconUse");
const attachRemove = $("#attachRemove");
const attachConsentRow = $("#attachConsentRow");
const attachConsent = $("#attachConsent");
const attachConsentText = $("#attachConsentText");
const personaLabel = $("#personaLabel");
const signOutBtn = $("#signOutBtn");
const authGate = $("#authGate");
const authBubble = $("#authBubble");
const authSub = $("#authSub");
const authActions = $("#authActions");
const authAlt = $("#authAlt");
const emailForm = $("#emailForm");
const emailInput = $("#emailInput");
const emailStartBtn = $("#emailStartBtn");
const codeForm = $("#codeForm");
const codeInput = $("#codeInput");
const codeTarget = $("#codeTarget");
const codeHint = $("#codeHint");
const codeVerifyBtn = $("#codeVerifyBtn");
const codeResendBtn = $("#codeResendBtn");
const codeBackBtn = $("#codeBackBtn");
const nameForm = $("#nameForm");
const nameInput = $("#nameInput");
const nameSubmitBtn = $("#nameSubmitBtn");
const nameBackBtn = $("#nameBackBtn");
const googleSignIn = $("#googleSignIn");
const devSignIn = $("#devSignIn");
const authError = $("#authError");
const authFine = $("#authFine");
const micBanner = $("#micBanner");
const micBannerText = $("#micBannerText");
const micRetryBtn = $("#micRetryBtn");
const micDismissBtn = $("#micDismissBtn");
const toastEl = $("#toast");
const themeBtn = $("#themeBtn");
const themeColor = $("#themeColor");

const LANG_LABELS = { en: "EN", sw: "SW", lg: "LG", fr: "FR" };

function applyTheme(theme) {
  const dark = theme === "dark";
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  localStorage.setItem("solizac.theme", dark ? "dark" : "light");
  if (themeBtn) {
    themeBtn.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    themeBtn.title = dark ? "Light mode" : "Dark mode";
  }
  if (themeColor) {
    themeColor.content = dark ? "#151a16" : "#edefe8";
  }
}

if (themeBtn) {
  themeBtn.addEventListener("click", () => {
    applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
}
applyTheme(document.documentElement.dataset.theme || "light");
const LANG_PLACEHOLDERS = {
  en: "Ask Solizac anything…",
  sw: "Uliza Solizac chochote…",
  lg: "Buuza Solizac ekintu kyonna…",
  fr: "Demande a Solizac quoi…",
};
const AUDIT_LABELS = {
  "session.started": "Session started",
  "permission.requested": "Permission requested",
  "permission.approved": "Permission approved",
  "permission.denied": "Permission denied",
  "permission.revoked": "Access revoked",
  "tool.completed": "Action completed",
  "tool.failed": "Action failed",
  "tool.denied": "Action blocked",
  "memory.saved": "Memory saved",
  "memory.deleted": "Memory deleted",
  "lesson.saved": "Rule learned",
  "lesson.deleted": "Rule deleted",
};

/* --------------------------------------------------------------- helpers */

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

function icon(name, className = "icon") {
  return `<svg class="${className}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

function qs(params) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, value);
    }
  });
  return search.toString();
}

async function api(path, options = {}) {
  const { headers, ...rest } = options;
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(headers || {}) },
    ...rest,
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      if (payload && payload.detail) detail = payload.detail;
    } catch (_) { /* keep default */ }
    const error = new Error(detail);
    error.status = response.status;
    if (response.status === 401) handleUnauthorized();
    throw error;
  }
  return response.json();
}

function fmtTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function fmtDay(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return { day: "--", month: "---" };
  return {
    day: String(date.getDate()).padStart(2, "0"),
    month: date.toLocaleDateString([], { month: "short" }),
  };
}

function relDay(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return fmtTime(iso);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return `${date.getDate()} ${date.toLocaleDateString([], { month: "short" })}`;
}

function initials(name) {
  const parts = String(name || "?")
    .replace(/[^A-Za-z0-9\s.'-]/g, "")
    .split(/\s+/)
    .filter((part) => part && !/^(mr|mrs|ms|dr)\.?$/i.test(part));
  return (parts.slice(0, 2).map((part) => part[0]).join("") || "?").toUpperCase();
}

function toast(message) {
  if (!message) return;
  toastEl.textContent = message;
  toastEl.classList.add("show");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toastEl.classList.remove("show"), 1900);
}

function speak(text, lang, onEnd) {
  if (!("speechSynthesis" in window)) {
    if (onEnd) onEnd();
    return;
  }
  const clean = String(text || "").trim();
  if (!clean) {
    if (onEnd) onEnd();
    return;
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(clean);
  const voiceLang = lang === "sw" ? "sw" : lang === "lg" ? "lg" : "en";
  const voices = window.speechSynthesis.getVoices() || [];
  const voice =
    voices.find((item) => item.lang === voiceLang) ||
    voices.find((item) => item.lang && item.lang.toLowerCase().startsWith(voiceLang));
  if (voice) utterance.voice = voice;
  utterance.rate = 1;
  utterance.onend = () => { if (onEnd) onEnd(); };
  utterance.onerror = () => { if (onEnd) onEnd(); };
  window.speechSynthesis.speak(utterance);
}

/* ------------------------------------------------------------- recording */

function recorderMime() {
  if (!window.MediaRecorder) return "";
  const options = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4",
  ];
  return options.find((mime) => MediaRecorder.isTypeSupported(mime)) || "";
}

function cleanupRecording() {
  if (state.recTimer) {
    clearTimeout(state.recTimer);
    state.recTimer = null;
  }
  if (state.recStream) {
    state.recStream.getTracks().forEach((track) => track.stop());
  }
  state.recorder = null;
  state.recStream = null;
  state.recChunks = [];
  state.recMime = "";
  state.recording = false;
  micBtn?.classList.remove("recording");
  callTalkBtn?.classList.remove("recording");
}

function micErrorMessage(error) {
  if (!window.isSecureContext) {
    return "Voice needs a secure page. Open Solizac over HTTPS (or localhost) and try again.";
  }
  const name = error && error.name;
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Microphone is blocked. Allow it in your browser's site settings, then try again.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No microphone was found in this browser.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "The microphone is busy in another app. Close it, then try again.";
  }
  return (error && error.message) || "Microphone access is needed to record a voice note.";
}

function showMicBanner(message) {
  if (!micBanner) return;
  if (micBannerText) micBannerText.textContent = message;
  micBanner.hidden = false;
}

function hideMicBanner() {
  if (micBanner) micBanner.hidden = true;
}

const MIC_LABELS = {
  granted: "Allowed",
  denied: "Blocked",
  prompt: "Ask when used",
  insecure: "Needs HTTPS",
  unsupported: "Not supported",
  unknown: "Not checked",
};

async function micPermissionState() {
  if (!window.isSecureContext) return "insecure";
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return "unsupported";
  if (!navigator.permissions || !navigator.permissions.query) return "unknown";
  try {
    const result = await navigator.permissions.query({ name: "microphone" });
    return result.state || "unknown";
  } catch (_) {
    return "unknown";
  }
}

async function refreshMicPermission() {
  state.micPermission = await micPermissionState();
  const label = MIC_LABELS[state.micPermission] || MIC_LABELS.unknown;
  const primerState = $("#primerMicState");
  if (primerState) primerState.textContent = label;
  if (state.trustTab === "access" && trustSheet?.classList.contains("open")) {
    renderTrust();
  }
}

async function requestMicrophonePermission() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    state.micPermission = "unsupported";
    const message = "This browser cannot record audio. Try Chrome, Edge or Safari over HTTPS.";
    showMicBanner(message);
    toast(message);
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((track) => track.stop());
    state.micPermission = "granted";
    hideMicBanner();
    toast("Microphone allowed. Voice notes and calls are ready.");
  } catch (error) {
    const message = micErrorMessage(error);
    state.micPermission = "denied";
    showMicBanner(message);
    toast(message);
  }
  const primerState = $("#primerMicState");
  if (primerState) {
    primerState.textContent = MIC_LABELS[state.micPermission] || MIC_LABELS.unknown;
  }
  if (state.trustTab === "access" && trustSheet?.classList.contains("open")) {
    renderTrust();
  }
}

async function startRecording() {
  if (!window.isSecureContext) {
    throw new Error(
      "Voice needs a secure page. Open Solizac over HTTPS (or localhost) and try again."
    );
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error("This browser cannot record audio.");
  }
  if (!window.MediaRecorder) {
    throw new Error("This browser cannot record audio.");
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    throw new Error(micErrorMessage(error));
  }
  const mime = recorderMime();
  let recorder;
  try {
    recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
  } catch (error) {
    stream.getTracks().forEach((track) => track.stop());
    throw new Error("This browser cannot start the microphone.");
  }
  hideMicBanner();
  const chunks = [];
  recorder.addEventListener("dataavailable", (event) => {
    if (event.data && event.data.size) chunks.push(event.data);
  });
  state.recStream = stream;
  state.recChunks = chunks;
  state.recorder = recorder;
  state.recMime = recorder.mimeType || mime || "audio/webm";
  state.recording = true;
  recorder.start();
  state.recTimer = setTimeout(() => {
    if (!state.recording) return;
    toast("Voice note reached 60 seconds.");
    if (state.callMode === "solizac") {
      toggleCallTalk();
    } else {
      toggleMic();
    }
  }, 60000);
}

function stopRecording() {
  return new Promise((resolve, reject) => {
    const recorder = state.recorder;
    if (!recorder) {
      reject(new Error("Nothing is recording."));
      return;
    }
    recorder.addEventListener("stop", () => {
      const mime = state.recMime || recorder.mimeType || "audio/webm";
      const blob = new Blob(state.recChunks, { type: mime });
      cleanupRecording();
      if (!blob.size) {
        reject(new Error("The recording was empty."));
        return;
      }
      resolve(blob);
    }, { once: true });
    try {
      recorder.stop();
    } catch (error) {
      cleanupRecording();
      reject(error);
    }
  });
}

function cancelRecording() {
  const recorder = state.recorder;
  if (recorder && recorder.state !== "inactive") {
    try {
      recorder.stop();
    } catch (_) {
      /* the stream is stopped below either way */
    }
  }
  cleanupRecording();
}

function writeAscii(view, offset, text) {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(offset + i, text.charCodeAt(i));
  }
}

async function blobToWav(blob) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) throw new Error("Audio conversion is not available in this browser.");
  const ctx = new AudioCtx();
  try {
    const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
    const channels = audio.numberOfChannels;
    const length = audio.length;
    const samples = new Float32Array(length);
    for (let channel = 0; channel < channels; channel += 1) {
      const data = audio.getChannelData(channel);
      for (let i = 0; i < length; i += 1) {
        samples[i] += data[i] / channels;
      }
    }
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);
    writeAscii(view, 0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeAscii(view, 8, "WAVE");
    writeAscii(view, 12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, audio.sampleRate, true);
    view.setUint32(28, audio.sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeAscii(view, 36, "data");
    view.setUint32(40, samples.length * 2, true);
    let offset = 44;
    for (let i = 0; i < samples.length; i += 1) {
      const sample = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      offset += 2;
    }
    return new Blob([buffer], { type: "audio/wav" });
  } finally {
    if (ctx.close) ctx.close().catch(() => {});
  }
}

function voiceNoteFile(blob, prefix = "voice-note") {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  return new File([blob], `${prefix}-${stamp}.wav`, { type: "audio/wav" });
}

function scrollToBottom() {
  requestAnimationFrame(() => {
    const last = chat.lastElementChild;
    if (last) {
      const isLong = (last.textContent || "").length > 260 || !!last.querySelector(".perm-card");
      if (isLong) {
        // Long answers and permission cards should open at their first line,
        // not at the bottom where the beginning is already off-screen. Scroll
        // only the chat box, never an ancestor, or the page layout moves.
        const delta = last.getBoundingClientRect().top - chat.getBoundingClientRect().top;
        chat.scrollTop = Math.max(0, chat.scrollTop + delta - 6);
        return;
      }
    }
    chat.scrollTop = chat.scrollHeight;
  });
}

/* ---------------------------------------------------------------- render */

function markPermissionPrimerSeen() {
  if (state.user?.id) {
    localStorage.setItem(`solizac.permissions.${state.user.id}`, "1");
  }
  renderChat();
}

function permissionPrimerHtml() {  if (!state.user) return "";
  const key = `solizac.permissions.${state.user.id}`;
  if (localStorage.getItem(key) === "1") return "";
  const label = MIC_LABELS[state.micPermission] || MIC_LABELS.unknown;
  const blocked = !window.isSecureContext;
  return `
    <section class="permission-primer" aria-label="Voice and file permissions">
      <div class="pp-head">
        ${icon("shield")}
        <strong>Before you use voice or files</strong>
      </div>
      <div class="pp-row">
        <div class="pp-copy">
          <strong>Microphone <span class="perm-state" id="primerMicState">${esc(label)}</span></strong>
          <p>${blocked
            ? "This page needs HTTPS before the browser will allow the microphone. Localhost is the only exception."
            : "Only listens while you record a voice note or talk in a Solizac call. You can revoke it in your browser at any time."}</p>
        </div>
        <button class="small-btn" type="button" data-mic-permit ${blocked ? "disabled" : ""}>Allow microphone</button>
      </div>
      <div class="pp-row">
        <div class="pp-copy">
          <strong>Files &amp; photos</strong>
          <p>The paperclip opens your browser's file picker. Nothing is uploaded until you press send, and cloud analysis needs a separate consent tick each time.</p>
        </div>
        <button class="small-btn" type="button" data-dismiss-primer>Got it</button>
      </div>
      <button class="pp-dismiss" type="button" data-dismiss-primer>Not now</button>
    </section>`;
}

function welcomeHtml() {
  const name =
    state.user?.first_name ||
    state.user?.name?.split(" ")[0] ||
    state.persona?.short_name ||
    state.persona?.name?.split(" ")[0] ||
    "there";
  const engineNote = state.backend?.name === "ollama"
    ? `<span class="welcome-note">${icon("check")} Local model connected</span>`
    : state.backend?.name === "gemini"
      ? `<span class="welcome-note">${icon("check")} Gemini teacher connected</span>`
      : state.backend?.name === "solizac"
        ? `<span class="welcome-note">${icon("check")} Solizac API connected</span>`
        : `<span class="welcome-note">${icon("spark")} Demo engine · set SOLIZAC_PROVIDER=gemini or solizac for free-form chat</span>`;
  const intro = state.auth?.demo_mode
    ? `I can check messages, draft replies, set reminders, add notes,
      start a voice call, prepare a message draft — or look up simple public facts
      like “who is the president of Uganda?”. I look those up directly; I just
      never touch your real private stuff without asking.`
    : `I can think with you, remember what you choose, help draft replies, and read a
      document, image or voice note when you ask. Public facts can be looked up with a
      citation, and nothing private leaves your workspace without your consent.`;
  return `
    <div class="welcome">
      <p class="welcome-eyebrow">Local-first · permissioned</p>
      <h1>Hi ${esc(name)},</h1>
      <p>${intro}</p>
      ${engineNote}
    </div>
    ${permissionPrimerHtml()}`;
}

function avatarHtml() {
  return `<div class="avatar" aria-hidden="true">s</div>`;
}

function draftsHtml(drafts, messageId) {
  return `<div class="drafts">${drafts.map((draft, index) => `
    <div class="draft-card">
      <div class="draft-tone">${esc(draft.tone)}</div>
      <p>${esc(draft.text)}</p>
      <button class="draft-use" data-draft-msg="${esc(messageId)}" data-draft-index="${index}">
        Use this reply
      </button>
    </div>`).join("")}</div>`;
}

function readPreviewHtml(preview) {
  if (!preview) return "";
  const from = preview.from ? `Replying to ${esc(preview.from)}` : "Message being answered";
  return `<div class="read-preview"><strong>${from}</strong><p>${esc(preview.text)}</p></div>`;
}

function safeSourceUrl(value) {
  try {
    const url = new URL(String(value || ""));
    if (url.protocol !== "https:" && url.protocol !== "http:") return "";
    return url.href;
  } catch (_) {
    return "";
  }
}

function sourcesHtml(sources) {
  if (!Array.isArray(sources) || !sources.length) return "";
  const cards = sources.map((source) => {
    const url = safeSourceUrl(source?.url);
    const body = url
      ? `<a class="source-card" href="${esc(url)}" target="_blank" rel="noopener noreferrer">
           ${icon("globe")}
           <span class="source-copy"><strong>${esc(source.title)}</strong><em>${esc(source.site)}${source.cached ? " · saved copy" : ""}</em></span>
         </a>`
      : `<div class="source-card">
           ${icon("globe")}
           <span class="source-copy"><strong>${esc(source.title)}</strong><em>${esc(source.site)}</em></span>
         </div>`;
    return `<div class="source-row">${body}</div>`;
  }).join("");
  return `<div class="sources">${cards}</div>`;
}

function permissionStatusHtml(permission) {
  const when = fmtTime(permission.decided_at);
  if (permission.status === "denied") {
    return `<div class="perm-status no">${icon("x")} Denied — nothing was accessed</div>`;
  }
  if (permission.status === "approved") {
    const label = permission.decision === "session" ? "Allowed for 15 minutes" : "Allowed once";
    return `
      <div class="perm-status ok">${icon("check")} ${label}${when ? " · " + when : ""}</div>
      <button class="small-btn" data-manage-access>${icon("shield")} Manage access</button>`;
  }
  return "";
}

function permissionCardHtml(permission) {
  const pending = permission.status === "pending";
  const scopes = (permission.scopes || []).map((scope) => `
    <li class="scope-item">
      ${icon(scope.icon || "shield")}
      <div class="scope-copy">
        <strong>${esc(scope.label)}</strong>
        <span>${esc(scope.description)}</span>
      </div>
    </li>`).join("");

  const preview = permission.preview
    ? permission.preview.kind === "web"
      ? `<div class="perm-preview"><strong>Public question</strong>${esc(permission.preview.query)}<br><em>Sent to Wikipedia only. No personal data.</em></div>`
      : `<div class="perm-preview"><strong>Message preview</strong>
        To: ${esc(permission.preview.to)}<br>${esc(permission.preview.body)}
      </div>`
    : "";

  const foot = (permission.scopes || []).some((scope) => scope.id === "web.read")
    ? `<p class="perm-foot">${icon("globe", "icon icon-sm")} Only the public question is sent to Wikipedia. Your messages, contacts and personal data are not included.</p>`
    : `<p class="perm-foot">${icon("lock", "icon icon-sm")} Processed on this laptop. Nothing is uploaded.</p>`;

  const actions = pending
    ? `<div class="perm-actions">
        <button class="btn primary" data-decision="once">Just this once</button>
        <button class="btn secondary" data-decision="session">15 minutes</button>
        <button class="btn ghost" data-decision="deny">No</button>
      </div>`
    : permissionStatusHtml(permission);

  const title = pending
    ? "Permission needed"
    : permission.status === "approved" ? "Access approved" : "Request declined";

  return `
    <div class="perm-card" data-request-id="${esc(permission.id)}">
      <div class="perm-head">
        <div class="perm-icon">${icon("shield")}</div>
        <div>
          <p class="perm-kicker">Consent</p>
          <h3 class="perm-title">${title}</h3>
        </div>
      </div>
      <p class="perm-reason">${esc(permission.reason)}</p>
      <ul class="scope-list">${scopes}</ul>
      ${preview}
      ${actions}
      ${foot}
    </div>`;
}

function attachmentCardHtml(attachment, deletable = true) {
  if (!attachment) return "";
  const status = attachment.status === "deleted" ? " · deleted" : "";
  const deletableButton = deletable && attachment.status !== "deleted"
    ? `<button class="small-btn attach-delete" data-delete-attachment="${esc(attachment.id)}">${icon("trash")} Delete</button>`
    : "";
  return `
    <div class="msg-attach" data-attachment-id="${esc(attachment.id)}">
      <span class="attach-icon"><svg class="icon"><use href="#i-file"></use></svg></span>
      <span class="attach-copy">
        <strong>${esc(attachment.name)}</strong>
        <em>${esc(attachment.kind || "Document")} · ${(Number(attachment.size_bytes || 0) / 1024).toFixed(1)} KB · ~${Number(attachment.chars || 0).toLocaleString()} chars${status}</em>
      </span>
      ${deletableButton}
    </div>`;
}

function messageHtml(message) {
  const meta = message.meta || {};
  if (message.kind === "permission") {
    const permission = meta.permission;
    return `
      <div class="msg-row assistant">
        ${avatarHtml()}
        <div class="perm-wrap">
          ${permission ? permissionCardHtml(permission) : `<div class="bubble">${esc(message.content)}</div>`}
          <span class="msg-time">${fmtTime(message.created_at)}</span>
        </div>
      </div>`;
  }

  let inner = `<div class="bubble">${esc(message.content)}</div>`;
  if (meta.attachment) inner += attachmentCardHtml(meta.attachment, message.kind === "answer");
  if (message.image_b64) {
    inner += `
      <div class="answer-image">
        <img src="data:${String(message.image_mime || "image/png")};base64,${message.image_b64}"
             alt="${esc(message.meta?.attachment?.name || "Attached image")}"
             loading="lazy" />
      </div>`;
  }
  if (meta.message_preview) inner += readPreviewHtml(meta.message_preview);
  if (Array.isArray(meta.sources) && meta.sources.length) inner += sourcesHtml(meta.sources);
  if (Array.isArray(meta.drafts) && meta.drafts.length) {
    inner += draftsHtml(meta.drafts, message.id);
  }

  return `
    <div class="msg-row ${message.role}">
      ${message.role === "assistant" ? avatarHtml() : ""}
      <div class="bubble-wrap">
        ${inner}
        <span class="msg-time">${fmtTime(message.created_at)}</span>
      </div>
    </div>`;
}

function renderChat() {
  if (!state.messages.length) {
    chat.innerHTML = welcomeHtml();
  } else {
    chat.innerHTML = state.messages.map(messageHtml).join("");
  }
  const pending = state.messages.some(
    (message) => message.kind === "permission" && message.meta?.permission?.status === "pending"
  );
  scenarioStrip.hidden = pending || !state.scenarios.length;
  scrollToBottom();
}

function appendMessage(message) {
  if (!message) return;
  if (message.id && state.messages.some((item) => item.id === message.id)) return;
  state.messages.push(message);
  renderChat();
}

function showTyping() {
  chat.insertAdjacentHTML(
    "beforeend",
    `<div class="msg-row assistant typing" id="typingRow">
      ${avatarHtml()}
      <div class="bubble"><span></span><span></span><span></span></div>
    </div>`
  );
  scrollToBottom();
}

function removeTyping() {
  const typing = $("#typingRow");
  if (typing) typing.remove();
}

function renderScenarios() {
  scenariosEl.innerHTML = state.scenarios.map((scenario) => `
    <button class="chip" data-prompt="${esc(scenario.prompt)}" ${state.busy ? "disabled" : ""}>
      ${icon(scenario.icon || "spark")} ${esc(scenario.label)}
    </button>`).join("");
}

function updateEngine() {
  const backend = state.backend || {};
  const live = ["ollama", "gemini", "solizac"].includes(backend.name);
  engineDot.classList.toggle("live", live);
  engineLabel.textContent = live
    ? (backend.label || "Model")
    : (state.provider?.fallback ? "Demo fallback" : "Demo engine");
  engineBadge.title = backend.detail || "Engine status";
}

function updateLanguageUi() {
  langLabel.textContent = LANG_LABELS[state.language] || "EN";
  input.placeholder = LANG_PLACEHOLDERS[state.language] || LANG_PLACEHOLDERS.en;
  $$("button[data-lang]", langMenu).forEach((button) => {
    button.classList.toggle("active", button.dataset.lang === state.language);
  });
  document.documentElement.lang = state.language === "lg" ? "lg" : state.language === "sw" ? "sw" : state.language === "fr" ? "fr" : "en";
}

function setBusy(busy) {
  state.busy = busy;
  sendBtn.disabled = busy;
  input.disabled = busy;
  $$(".chip", scenariosEl).forEach((chip) => { chip.disabled = busy; });
}

/* ---------------------------------------------------------- attachments */

function isCloudBackend() {
  const name = state.backend?.name;
  return name === "gemini" || name === "solizac";
}

function attachmentConsentRequired() {
  const cloud = isCloudBackend();
  const enabled = cloud ? !!attachConsent?.checked : true;
  if (cloud && !enabled) return true;
  return false;
}

function clearAttachmentUI() {
  state.file = null;
  state.attachmentId = null;
  state.attachmentMeta = null;
  if (attachTray) attachTray.hidden = true;
  if (attachConsentRow) attachConsentRow.hidden = true;
  if (attachConsent) attachConsent.checked = false;
  if (attachName) attachName.textContent = "Document";
  if (attachMeta) attachMeta.textContent = "Local text only · deleted after analysis window";
  if (attachIconUse) attachIconUse.setAttribute("href", "#i-file");
  if (fileInput) fileInput.value = "";
}

function renderAttachmentTray() {
  const att = state.attachmentMeta;
  const file = state.file;
  if (!file) {
    clearAttachmentUI();
    return;
  }
  if (attachTray) attachTray.hidden = false;
  const name = att?.name || file.name || "Document";
  const sizeBytes = att?.size_bytes ?? file.size ?? 0;
  const kind = att?.kind || "document";
  const kindLabel = kind === "audio" ? "Voice note" : kind === "image" ? "Image" : "Document";
  const chars = att?.chars ?? 0;
  if (attachName) attachName.textContent = name;
  if (attachIconUse) {
    attachIconUse.setAttribute("href", kind === "audio" ? "#i-mic" : "#i-file");
  }
  const limit = state.attachments?.max_bytes_label || "10 MB";
  if (attachMeta) {
    const charText = kind === "document" ? ` · ~${Number(chars).toLocaleString()} chars` : "";
    attachMeta.textContent = `${kindLabel} · ${(Number(sizeBytes) / 1024).toFixed(1)} KB${charText} · limit ${limit} · deleted after ${state.attachments?.ttl_minutes || 60} min`;
  }
  if (attachConsentRow) {
    attachConsentRow.hidden = !(isCloudBackend() && state.backend?.name);
    if (attachConsentText) {
      const provider = state.backend?.name === "solizac" ? "the Solizac API" : "Gemini";
      if (kind === "audio") {
        attachConsentText.textContent = `Send this recording to ${provider} for transcription. It is deleted after the analysis window.`;
      } else if (kind === "image") {
        attachConsentText.textContent = `Send this image to ${provider} for analysis. It is deleted after the analysis window.`;
      } else {
        attachConsentText.textContent = `Send the extracted text to ${provider} for analysis. The original file stays on this laptop.`;
      }
    }
  }
  if (attachConsent) attachConsent.checked = false;
}

async function uploadAttachment(file) {
  const response = await fetch(
    `/api/attachments?${qs({ session_id: state.sessionId, filename: file.name, language: state.language })}`,
    {
      method: "POST",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    }
  );
  if (!response.ok) {
    let detail = `Attachment failed (${response.status})`;
    try {
      const payload = await response.json();
      if (payload && payload.detail) detail = payload.detail;
    } catch (_) { /* keep default */ }
    throw new Error(detail);
  }
  const payload = await response.json();
  if (payload.session_id) state.sessionId = payload.session_id;
  state.attachmentId = payload.attachment?.id || null;
  state.attachmentMeta = payload.attachment || null;
  state.file = file;
  renderAttachmentTray();
  return payload.attachment;
}

async function finishVoiceRecording(prefix = "voice-note") {
  const blob = await stopRecording();
  const wav = await blobToWav(blob);
  return voiceNoteFile(wav, prefix);
}

async function toggleMic() {
  if (state.busy || state.callMode === "solizac") return;
  if (state.recording) {
    if (micBtn) micBtn.disabled = true;
    try {
      const file = await finishVoiceRecording();
      state.file = file;
      state.attachmentId = null;
      state.attachmentMeta = {
        name: file.name,
        kind: "audio",
        size_bytes: file.size,
        chars: 0,
        status: "ready",
      };
      renderAttachmentTray();
      toast("Voice note ready — press send.");
    } catch (error) {
      toast(error.message || "Could not save the voice note.");
    } finally {
      if (micBtn) micBtn.disabled = false;
    }
    return;
  }
  clearAttachmentUI();
  try {
    await startRecording();
    if (micBtn) micBtn.classList.add("recording");
    toast("Recording… tap the mic again to stop.");
  } catch (error) {
    const message = error.message || "Microphone access is needed to record a voice note.";
    toast(message);
    showMicBanner(message);
  }
}


/* -------------------------------------------------------------- accounts */

/*
 * The sign-in card mirrors the server handshake: email -> code -> name.
 * The browser only remembers the pending address and the short-lived
 * registration token in memory. It never sets a verified flag, user id or
 * cookie itself; those come back from the server after the code matches.
 */

const AUTH_ERRORS = {
  google_not_configured:
    "Google sign-in isn't configured on this server yet. Add the Google OAuth client ID and secret, then try again.",
  google_cancelled: "Sign-in was cancelled. You can try again whenever you're ready.",
  google_state: "That sign-in link expired. Please start again.",
  google_failed: "Google couldn't complete the sign-in. Please try again.",
  google_unavailable: "Google is temporarily unavailable. Please try again in a moment.",
  rate_limited: "Too many attempts. Wait a minute, then try again.",
};

function showAuthError(code) {
  const message = AUTH_ERRORS[code];
  if (!message) {
    authError.hidden = true;
    return;
  }
  authError.textContent = message;
  authError.hidden = false;
}

function setAuthErrorText(message) {
  authError.textContent = message || "Something went wrong. Please try again.";
  authError.hidden = false;
}

function clearAuthError() {
  authError.textContent = "";
  authError.hidden = true;
}

async function postAuth(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    let detail = payload.detail;
    if (Array.isArray(detail)) {
      detail = detail.map((item) => item.msg || "That value isn't valid.").join(" ");
    }
    const error = new Error(detail || `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

async function authStatus() {
  const response = await fetch("/api/auth/status", {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) throw new Error(`Sign-in check failed (${response.status}).`);
  return response.json();
}

function authStep(step) {
  // One visible panel at a time. "email" may legitimately show no form when
  // SMTP is missing; renderAuthGate explains that and offers Google/dev.
  emailForm.hidden = step !== "email" || !state.authStatus?.email_code;
  codeForm.hidden = step !== "code";
  nameForm.hidden = step !== "name";
  const alternatives = !!(state.authStatus?.google || state.authStatus?.dev_login);
  authAlt.hidden = step !== "email" || !alternatives;
  clearAuthError();
}

function stopResendCountdown() {
  if (state.resendTimer) {
    clearInterval(state.resendTimer);
    state.resendTimer = null;
  }
  if (codeResendBtn) {
    codeResendBtn.disabled = false;
    codeResendBtn.textContent = "Send another code";
  }
}

function resetAuthFlow({ focus = true } = {}) {
  state.pendingEmail = null;
  state.registrationToken = null;
  stopResendCountdown();
  if (codeInput) codeInput.value = "";
  if (codeHint) {
    codeHint.textContent = "";
    codeHint.hidden = true;
  }
  if (nameInput) nameInput.value = "";
  authStep("email");
  if (focus && emailInput) emailInput.focus();
}

function renderAuthGate(status) {
  state.authStatus = status;
  document.body.classList.remove("authed");
  authGate.hidden = false;
  authActions.hidden = false;
  authFine.hidden = false;
  googleSignIn.hidden = !status.google;
  devSignIn.hidden = !status.dev_login;
  signOutBtn.hidden = true;
  resetAuthFlow({ focus: false });

  const emailReady = !!status.email_code;
  const anyMethod = emailReady || status.google || status.dev_login;
  authActions.hidden = !anyMethod;
  authBubble.textContent = "Welcome to Solizac.";
  authSub.textContent = emailReady
    ? "No password. Tell me your email and I'll send a six-digit code."
    : "Use one of the verified sign-in methods below.";
  authFine.hidden = !anyMethod;

  if (!anyMethod) {
    authBubble.textContent = "Sign in is not set up yet";
    authSub.textContent = "The owner needs to add email or Google credentials.";
    setAuthErrorText(
      "Sign-in is not configured on this server yet. Add SMTP settings or Google OAuth keys."
    );
  } else if (!emailReady) {
    authSub.textContent =
      "Email codes aren't configured on this server yet. Use Google, or ask the owner to add SMTP settings.";
  }
}

async function refreshAuthGate() {
  try {
    renderAuthGate(await authStatus());
  } catch (error) {
    authGate.hidden = false;
    authBubble.textContent = "Sign in unavailable";
    authSub.textContent = "The server is not answering. Please try again.";
    authActions.hidden = true;
    authFine.hidden = true;
    setAuthErrorText(error.message);
  }
}

function handleUnauthorized() {
  if (document.body.classList.contains("authed")) {
    refreshAuthGate();
  }
}

function hideAuthGate() {
  authGate.hidden = true;
  clearAuthError();
  document.body.classList.add("authed");
  if (signOutBtn) signOutBtn.hidden = false;
}

function startResendCountdown(seconds) {
  if (!codeResendBtn) return;
  let left = Math.max(0, Math.ceil(Number(seconds) || 0));
  if (state.resendTimer) clearInterval(state.resendTimer);
  state.resendTimer = null;
  codeResendBtn.disabled = left > 0;
  codeResendBtn.textContent =
    left > 0 ? `Send another code (${left}s)` : "Send another code";
  if (left <= 0) return;
  state.resendTimer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(state.resendTimer);
      state.resendTimer = null;
      codeResendBtn.disabled = false;
      codeResendBtn.textContent = "Send another code";
      return;
    }
    codeResendBtn.textContent = `Send another code (${left}s)`;
  }, 1000);
}

async function requestEmailCode(email) {
  // Step 1. The server throttles by address and returns a masked destination
  // plus a countdown. In local debug mode it also returns the code so the flow
  // can be tested without a mailbox; that field is never present in production.
  emailStartBtn.disabled = true;
  const originalLabel = emailStartBtn.textContent;
  emailStartBtn.textContent = "Sending…";
  try {
    const payload = await postAuth("/auth/email/start", { email });
    state.pendingEmail = payload.email || email;
    emailInput.value = state.pendingEmail;
    codeTarget.textContent = payload.masked || state.pendingEmail;
    codeInput.value = "";
    authStep("code");
    authBubble.textContent = "Check your inbox.";
    const minutes = Math.max(1, Math.round((payload.expires_in || 600) / 60));
    authSub.textContent = `I sent a six-digit code to ${
      payload.masked || state.pendingEmail
    }. It expires in ${minutes} minutes.`;
    codeHint.textContent = payload.debug_code
      ? `Local test code: ${payload.debug_code}`
      : "";
    codeHint.hidden = !payload.debug_code;
    startResendCountdown(payload.resend_in ?? 45);
    codeInput.focus();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    emailStartBtn.disabled = false;
    emailStartBtn.textContent = originalLabel;
  }
}

async function startEmailCode(event) {
  event?.preventDefault();
  const email = String(emailInput.value || "").trim();
  if (!email) {
    setAuthErrorText("Enter the email address you want to use.");
    emailInput.focus();
    return;
  }
  await requestEmailCode(email);
}

async function verifyEmailCode(event) {
  // Step 2. A successful response either opens an existing account immediately
  // (the cookie arrives with it) or returns needs_name plus a one-use token.
  // The token, not the typed email, is what authorizes account creation.
  event?.preventDefault();
  const code = String(codeInput.value || "").replace(/\D/g, "").slice(0, 6);
  if (code.length !== 6) {
    setAuthErrorText("Enter the six-digit code from the email.");
    codeInput.focus();
    return;
  }
  if (!state.pendingEmail) {
    resetAuthFlow();
    setAuthErrorText("Request a new code for your email address.");
    return;
  }
  codeVerifyBtn.disabled = true;
  const originalLabel = codeVerifyBtn.textContent;
  codeVerifyBtn.textContent = "Checking…";
  try {
    const payload = await postAuth("/auth/email/verify", {
      email: state.pendingEmail,
      code,
    });
    if (payload.authenticated) {
      window.location.reload();
      return;
    }
    if (payload.needs_name) {
      state.registrationToken = payload.registration_token;
      authStep("name");
      authBubble.textContent = "One last thing.";
      authSub.textContent = "Your email is verified. What should I call you?";
      nameInput.value = payload.suggested_name || "";
      nameInput.focus();
      nameInput.select();
      return;
    }
    setAuthErrorText("I couldn't finish the sign-in. Please start again.");
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    codeVerifyBtn.disabled = false;
    codeVerifyBtn.textContent = originalLabel;
  }
}

async function registerAccount(event) {
  // Step 3. The display name is the only piece of account data the browser
  // supplies. Everything else (email, verified state, user id) comes from the
  // consumed token on the server.
  event?.preventDefault();
  const name = String(nameInput.value || "").trim();
  if (!name) {
    setAuthErrorText("Tell me the name you want me to use.");
    nameInput.focus();
    return;
  }
  if (!state.registrationToken) {
    resetAuthFlow();
    setAuthErrorText("That verification expired. Request a new code.");
    return;
  }
  nameSubmitBtn.disabled = true;
  const originalLabel = nameSubmitBtn.textContent;
  nameSubmitBtn.textContent = "Creating…";
  try {
    await postAuth("/auth/register", {
      registration_token: state.registrationToken,
      name,
    });
    window.location.reload();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    nameSubmitBtn.disabled = false;
    nameSubmitBtn.textContent = originalLabel;
  }
}

function backToEmail() {
  const previous = state.pendingEmail;
  resetAuthFlow({ focus: false });
  emailInput.value = previous || "";
  authBubble.textContent = "Welcome to Solizac.";
  authSub.textContent =
    "No password. Tell me your email and I'll send a six-digit code.";
  emailInput.focus();
}

async function signOut() {
  if (signOutBtn) signOutBtn.disabled = true;
  let ok = false;
  try {
    const response = await fetch("/auth/logout", {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    ok = response.ok;
  } catch (_) { /* reported below */ }
  if (!ok) {
    if (signOutBtn) signOutBtn.disabled = false;
    toast("Couldn't sign out. Check your connection and try again.");
    return;
  }
  localStorage.removeItem("solizac.session");
  window.location.href = "/";
}

async function devSignInNow() {
  if (devSignIn) devSignIn.disabled = true;
  try {
    const response = await fetch("/auth/dev", {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || `Sign-in failed (${response.status}).`);
    }
    window.location.reload();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    if (devSignIn) devSignIn.disabled = false;
  }
}

/* ------------------------------------------------------------ bootstrap */

function applyBootstrap(data) {
  state.sessionId = data.session?.id || state.sessionId;
  if (state.sessionId) localStorage.setItem("solizac.session", state.sessionId);
  state.language = data.session?.language || state.language;
  localStorage.setItem("solizac.lang", state.language);
  state.messages = data.messages || [];
  state.memories = data.memories || [];
  state.device = data.device || null;
  state.scenarios = data.scenarios || [];
  state.backend = data.backend || null;
  state.provider = data.provider || null;
  state.attachments = data.attachments || null;
  state.persona = data.persona || null;
  state.user = data.user || null;
  state.auth = data.auth || null;
  state.grants = data.grants || [];
  clearAttachmentUI();

  personaLabel.textContent =
    state.user?.name?.split(" ")[0] ||
    state.persona?.short_name ||
    state.persona?.name ||
    "You";
  updateLanguageUi();
  updateEngine();
  renderScenarios();
  renderChat();
  renderAttachmentTray();
  refreshMicPermission();
}

async function init() {
  bindEvents();
  chat.innerHTML = `<div class="empty">Waking up…</div>`;

  const params = new URLSearchParams(window.location.search);
  const authErrorCode = params.get("auth_error");
  if (authErrorCode) {
    history.replaceState({}, "", window.location.pathname);
  }

  let status;
  try {
    status = await authStatus();
  } catch (error) {
    authGate.hidden = false;
    authBubble.textContent = "Sign in unavailable";
    authSub.textContent = "I couldn't reach the server.";
    authActions.hidden = true;
    authFine.hidden = true;
    setAuthErrorText(error.message);
    return;
  }

  if (!status.authenticated) {
    renderAuthGate(status);
    if (authErrorCode) showAuthError(authErrorCode);
    return;
  }

  try {
    const data = await api(`/api/bootstrap?${qs({
      session_id: state.sessionId,
      language: state.language,
    })}`);
    applyBootstrap(data);
    hideAuthGate();
    if (authErrorCode) showAuthError(authErrorCode);
  } catch (error) {
    if (error.status === 401) {
      await refreshAuthGate();
      if (authErrorCode) showAuthError(authErrorCode);
      return;
    }
    authGate.hidden = true;
    document.body.classList.add("authed");
    chat.innerHTML = `
      <div class="empty">
        ${icon("alert")}
        I couldn't reach the local server.<br><br>
        ${esc(error.message)}
        <br><br>
        <button class="small-btn" data-retry>Retry</button>
      </div>`;
  }
}

/* ------------------------------------------------------------------ chat */

async function sendMessage(text) {
  const message = String(text || "").trim();
  if (state.busy) return;
  if (!message && !state.file) return;
  if (state.file && attachmentConsentRequired() && !state.callConsentGranted) {
    const audio = state.attachmentMeta?.kind === "audio" || String(state.file.type || "").startsWith("audio/");
    toast(audio ? "Tick the voice-note consent box before sending this recording." : "Tick the analysis consent box before sending this document.");
    return;
  }
  const consentGranted = state.file
    ? (isCloudBackend() ? (!!attachConsent?.checked || state.callConsentGranted) : true)
    : true;

  setBusy(true);
  input.value = "";
  if (state.file && !state.attachmentId) {
    try {
      const attachment = await uploadAttachment(state.file);
      state.attachmentId = attachment?.id || state.attachmentId;
      state.attachmentMeta = attachment || state.attachmentMeta;
      if (attachment?.session_id) state.sessionId = attachment.session_id;
    } catch (error) {
      setBusy(false);
      toast(error.message);
      return;
    }
  }
  state.messages.push({
    id: `local-${Date.now()}`,
    role: "user",
    content: message || (state.attachmentMeta?.name ? `Analyse ${state.attachmentMeta.name}.` : ""),
    kind: state.file ? "attachment" : "text",
    created_at: new Date().toISOString(),
    meta: state.file ? { attachment: state.attachmentMeta || { id: state.attachmentId, name: state.attachmentMeta?.name, kind: "Document", status: "ready", size_bytes: 0, chars: 0 } } : {},
  });
  renderChat();
  showTyping();

  try {
    const response = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.sessionId,
        message,
        language: state.language,
        attachment_id: state.attachmentId,
        cloud_consent: consentGranted,
      }),
    });
    removeTyping();
    if (response.session_id) {
      state.sessionId = response.session_id;
      localStorage.setItem("solizac.session", state.sessionId);
    }
    if (response.type === "answer") {
      appendMessage(response.message);
      if (response.image_b64) {
        const last = state.messages[state.messages.length - 1];
        if (last) {
          last.image_b64 = response.image_b64;
          last.image_mime = response.image_mime;
          renderChat();
        }
      }
      await runUiActions(response.ui);
      const sourceKind =
        state.messages
          .filter((message) => message.role === "user")
          .pop()?.meta?.attachment?.kind;
      const isCall =
        Array.isArray(response.ui) &&
        response.ui.some((item) => item && item.type === "call");
      const inVoiceCall = state.callMode === "solizac" && state.inCall;
      if (response.reply && (sourceKind === "audio" || isCall)) {
        // Audio-transcribed answers and live-call lines are spoken back through
        // text-to-speech; plain text chat answers stay text-only.
        if (inVoiceCall) {
          if (callTranscript) {
            callTranscript.hidden = false;
            callTranscript.textContent = response.reply;
          }
          setCallStatus("Speaking…");
          speak(response.reply, state.language, () => {
            if (state.callMode === "solizac") setCallStatus("Tap the mic to speak");
          });
        } else {
          speak(response.reply, state.language);
        }
      }
      if (response.drafts?.length) {
        toast("Three replies ready. Pick one when you're ready.");
      }
      clearAttachmentUI();
      renderChat();
    } else if (response.type === "attachment_consent_required") {
      toast(`Sending to ${response.consent?.provider_label || "this provider"} needs your consent.`);
      return;
    } else if (response.type === "permission_required") {
      appendMessage(response.message);
    } else if (response.type === "error") {
      toast(response.error || "Something went wrong.");
    }
  } catch (error) {
    removeTyping();
    toast(error.message);
  } finally {
    setBusy(false);
    if (!state.callMode) input.focus();
  }
}

async function deleteAttachmentNow(button) {
  const card = button.closest(".msg-attach");
  const id = card?.dataset.attachmentId;
  if (!id) return;
  try {
    await api(`/api/attachments/${id}?session_id=${encodeURIComponent(state.sessionId)}`, { method: "DELETE" });
  } catch (error) {
    toast(error.message);
    return;
  }
  if (state.attachmentId === id) clearAttachmentUI();
  state.messages = state.messages.map((message) => {
    if (!message.meta?.attachment || message.meta.attachment.id !== id) return message;
    const next = { ...message, meta: { ...message.meta, attachment: { ...message.meta.attachment, status: "deleted" } } };
    return next;
  });
  renderChat();
}

async function decidePermission(requestId, decision, button) {
  const card = button.closest(".perm-card");
  if (card) {
    $$("button", card).forEach((item) => { item.disabled = true; });
  }
  try {
    const response = await api(`/api/permissions/${requestId}/decision`, {
      method: "POST",
      body: JSON.stringify({ session_id: state.sessionId, decision }),
    });
    if (response.session_id) state.sessionId = response.session_id;

    const permissionMessage = state.messages.find(
      (message) => message.kind === "permission" && message.meta?.request_id === requestId
    );
    if (permissionMessage) {
      try {
        permissionMessage.meta.permission = await api(
          `/api/permissions/${requestId}?${qs({ session_id: state.sessionId })}`
        );
      } catch (_) { /* keep the local state */ }
    }

    if (response.type === "answer") {
      appendMessage(response.message);
      await runUiActions(response.ui);
      toast(decision === "deny" ? "Nothing was accessed." : "Approved — done.");
    } else if (response.type === "permission_required") {
      appendMessage(response.message);
    }
    renderChat();
    await refreshGrants();
  } catch (error) {
    toast(error.message);
    if (card) $$("button", card).forEach((item) => { item.disabled = false; });
  }
}

async function useDraft(button) {
  const messageId = button.dataset.draftMsg;
  const index = Number(button.dataset.draftIndex);
  const message = state.messages.find((item) => String(item.id) === String(messageId));
  const draft = message?.meta?.drafts?.[index];
  const recipient = message?.meta?.message_preview?.from;
  const channel = message?.meta?.message_preview?.channel || "sms";
  if (!draft) return;
  if (!recipient) {
    toast("Tell me who this reply is for first.");
    return;
  }
  button.disabled = true;
  try {
    const response = await api("/api/actions", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.sessionId,
        action: "messages.send",
        args: { name: recipient, body: draft.text, channel },
        language: state.language,
      }),
    });
    if (response.session_id) state.sessionId = response.session_id;
    if (response.type === "permission_required") {
      appendMessage(response.message);
    } else if (response.type === "answer") {
      appendMessage(response.message);
      await runUiActions(response.ui);
      toast(`Sent to ${recipient}.`);
    }
  } catch (error) {
    button.disabled = false;
    toast(error.message);
  }
}

async function runUiActions(actions) {
  if (!Array.isArray(actions)) return;
  for (const action of actions) {
    if (action.type === "open_device") {
      await openDevice(action.tab || "inbox");
    } else if (action.type === "device_refresh") {
      if (action.tab) {
        state.deviceTab = action.tab;
        syncDeviceTabs();
      }
      await refreshDevice();
      if (deviceSheet.classList.contains("open")) renderDevice();
    } else if (action.type === "call") {
      openCall(action);
    } else if (action.type === "whatsapp") {
      // Backend name is kept for compatibility; the UI presents a neutral
      // message-draft panel rather than a phone-app screen.
      openMessageDraft(action);
    } else if (action.type === "memory_refresh") {
      await refreshMemories();
      if (trustSheet.classList.contains("open")) renderTrust();
    }
  }
}

/* --------------------------------------------------------------- sidebar */

// On wide screens the sidebar is a static column. Below 900px it becomes an
// off-canvas drawer: the menu button opens it, the backdrop or Escape closes
// it, and inert keeps the hidden links out of the keyboard tab order.
function sidebarDrawerMode() {
  return sidebarMedia.matches;
}

function syncSidebarA11y() {
  if (sidebarDrawerMode()) {
    sidebar.setAttribute("role", "dialog");
    sidebar.setAttribute("aria-modal", "true");
    if (!sidebar.classList.contains("open")) {
      sidebar.setAttribute("aria-hidden", "true");
      sidebar.inert = true;
    }
  } else {
    sidebar.removeAttribute("role");
    sidebar.removeAttribute("aria-modal");
    sidebar.removeAttribute("aria-hidden");
    sidebar.inert = false;
  }
}

function openSidebar() {
  if (!sidebarDrawerMode()) return;
  sidebar.classList.add("open");
  sidebar.inert = false;
  sidebar.removeAttribute("aria-hidden");
  sidebarBackdrop.hidden = false;
  requestAnimationFrame(() => sidebarBackdrop.classList.add("open"));
  menuBtn.setAttribute("aria-expanded", "true");
  setTimeout(() => sidebarCloseBtn?.focus(), 60);
}

function closeSidebar({ restoreFocus = true } = {}) {
  const wasOpen = sidebar.classList.contains("open");
  sidebar.classList.remove("open");
  sidebarBackdrop.classList.remove("open");
  menuBtn.setAttribute("aria-expanded", "false");
  if (sidebarDrawerMode()) {
    sidebar.setAttribute("aria-hidden", "true");
    sidebar.inert = true;
  }
  if (wasOpen) {
    setTimeout(() => {
      if (!sidebar.classList.contains("open")) sidebarBackdrop.hidden = true;
    }, 260);
  } else {
    sidebarBackdrop.hidden = true;
  }
  if (wasOpen && restoreFocus && sidebarDrawerMode()) menuBtn.focus();
}

function toggleSidebar() {
  if (sidebar.classList.contains("open")) closeSidebar();
  else openSidebar();
}

function onSidebarModeChange() {
  closeSidebar({ restoreFocus: false });
  syncSidebarA11y();
}

/* ---------------------------------------------------------------- sheets */

function openSheet(id) {
  // A sheet and the drawer both use the viewport; keep them from stacking.
  closeSidebar({ restoreFocus: false });
  closeSheets();
  langMenu.hidden = true;
  const sheet = document.getElementById(id);
  if (!sheet) return;
  sheet.classList.add("open");
  sheet.setAttribute("aria-hidden", "false");
  const closeButton = sheet.querySelector(".sheet-close");
  if (closeButton) setTimeout(() => closeButton.focus(), 50);
}

function closeSheets() {
  $$(".sheet.open").forEach((sheet) => {
    sheet.classList.remove("open");
    sheet.setAttribute("aria-hidden", "true");
  });
}

function syncTrustTabs() {
  $$("[data-trust-tab]").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.trustTab === state.trustTab);
  });
}

function syncDeviceTabs() {
  $$("[data-device-tab]").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.deviceTab === state.deviceTab);
  });
}

async function openTrust(tab = "audit") {
  state.trustTab = tab;
  syncTrustTabs();
  openSheet("trustSheet");
  trustBody.innerHTML = `<div class="empty">Reading the local audit log…</div>`;
  await Promise.all([refreshAudit(), refreshGrants(), refreshMemories()]);
  await refreshMicPermission();
  renderTrust();
}

async function refreshAudit() {
  try {
    const data = await api(`/api/audit?${qs({ session_id: state.sessionId, limit: 120 })}`);
    state.audit = data.events || [];
  } catch (_) {
    state.audit = [];
  }
}

async function refreshGrants() {
  try {
    const data = await api(`/api/grants?${qs({ session_id: state.sessionId })}`);
    state.grants = data.grants || [];
  } catch (_) {
    state.grants = [];
  }
}

async function refreshMemories() {
  try {
    const data = await api(`/api/memories?${qs({ session_id: state.sessionId })}`);
    state.memories = data.memories || [];
  } catch (_) {
    state.memories = [];
  }
}

async function refreshDevice() {
  try {
    state.device = await api("/api/device");
  } catch (_) { /* keep existing */ }
}

function renderTrust() {
  if (state.trustTab === "audit") trustBody.innerHTML = auditHtml();
  else if (state.trustTab === "access") trustBody.innerHTML = accessHtml();
  else trustBody.innerHTML = memoryHtml();
}

function auditHtml() {
  const exportHref = `/api/audit/export?${qs({ session_id: state.sessionId })}`;
  const toolbar = `
    <div class="audit-toolbar">
      <p>Metadata only — no message bodies, contact details or payloads.</p>
      <a class="small-btn" href="${exportHref}">${icon("download")} Export</a>
    </div>`;

  if (!state.audit.length) {
    return toolbar + `<div class="empty">${icon("list")}No activity yet. Every permission and action will appear here.</div>`;
  }

  const rows = state.audit.map((event) => {
    const label = AUDIT_LABELS[event.event] || event.event.replaceAll(".", " ");
    const scopes = event.detail?.scopes || (event.scope ? [event.scope] : []);
    const chips = scopes.map((scope) => `<span class="audit-scope">${esc(scope)}</span>`).join(" ");
    const mode = event.detail?.mode ? `mode: ${esc(event.detail.mode)}` : "";
    const count = event.detail?.count ? `${event.detail.count} item(s)` : "";
    const error = event.detail?.error ? `error: ${esc(event.detail.error)}` : "";
    const meta = [mode, count, error].filter(Boolean).join(" · ");
    const bad = ["denied", "error", "failed"].includes(event.status) || /denied|failed|blocked/.test(event.event);
    const warn = /requested/.test(event.event);
    const dotClass = bad ? "bad" : warn ? "warn" : "";
    return `
      <div class="audit-item">
        <span class="audit-dot ${dotClass}"></span>
        <div>
          <div class="audit-event">${esc(label)}</div>
          ${meta ? `<div class="audit-meta">${meta}</div>` : ""}
          ${chips ? `<div>${chips}</div>` : ""}
        </div>
        <span class="audit-time">${fmtTime(event.created_at)}</span>
      </div>`;
  }).join("");

  return toolbar + `<div class="audit-list">${rows}</div>`;
}

function accessHtml() {
  const mic = state.micPermission || "unknown";
  const micLabel = MIC_LABELS[mic] || MIC_LABELS.unknown;
  const micNote = mic === "denied"
    ? "The browser has blocked the microphone. Open this site's permissions in the address bar, allow the microphone, then check again."
    : mic === "insecure"
      ? "The microphone needs a secure page. Open Solizac over HTTPS (or localhost)."
      : mic === "unsupported"
        ? "This browser does not expose microphone recording. Try Chrome, Edge or Safari."
        : "Used only while you record a voice note or talk in a Solizac call. The browser keeps the final say.";
  const micAction = mic === "granted"
    ? `<span class="perm-ok">${icon("check")} Allowed</span>`
    : `<button class="small-btn" type="button" data-mic-permit>${mic === "denied" ? "Check again" : "Allow microphone"}</button>`;

  const cards = state.grants.map((grant) => `
    <div class="grant-card">
      <div class="grant-top">
        <span class="grant-name">${esc(grant.label)}</span>
        <span class="grant-mode">${grant.mode === "session" ? "15 min" : "once"}</span>
      </div>
      <div class="grant-meta">
        ${grant.expires_at ? `Expires ${fmtTime(grant.expires_at)}` : "One-time access"}
      </div>
      <button class="grant-revoke" data-grant-revoke="${esc(grant.id)}">Revoke</button>
    </div>`).join("");

  const demoReset = state.auth?.demo_mode
    ? `<div class="trust-footer">
        <p>Reset returns the demo workspace and the consent history to the seeded
        example. It never touches real data.</p>
        <button class="small-btn danger" data-reset-demo>${icon("trash")} Reset demo data</button>
      </div>`
    : "";

  return `
    <div class="perm-panel">
      <p class="perm-kicker">Browser permissions</p>
      <div class="perm-card">
        <div class="perm-top">
          <span class="perm-name">${icon("mic")} Microphone</span>
          <span class="perm-state ${mic === "granted" ? "ok" : mic === "denied" ? "bad" : ""}">${esc(micLabel)}</span>
        </div>
        <p class="perm-note">${esc(micNote)}</p>
        <div class="perm-action">${micAction}</div>
      </div>
      <div class="perm-card">
        <div class="perm-top">
          <span class="perm-name">${icon("paperclip")} Files &amp; photos</span>
          <span class="perm-state">File picker</span>
        </div>
        <p class="perm-note">The paperclip opens your browser's file picker. Files are read in your browser first; nothing goes to a cloud model until you tick its consent box and press send. Files expire after the analysis window.</p>
      </div>
    </div>
    <div class="memory-note">${icon("lock")} Access is scoped, time-bounded and revocable. Revoking is immediate.</div>
    ${cards || `<div class="empty">${icon("shield")}No active access. Solizac will ask again next time.</div>`}
    ${demoReset}`;
}

function memoryHtml() {
  if (!state.memories.length) {
    return `<div class="empty">${icon("spark")}No memories yet. Ask Solizac to remember a preference.</div>`;
  }
  const cards = state.memories.map((memory) => {
    const learned = memory.source === "lesson";
    const text = learned
      ? String(memory.text || "").replace(/^\[Rule\]\s*/i, "")
      : memory.text;
    return `
    <div class="memory-card">
      ${learned ? '<span class="memory-tag">rule</span>' : ""}
      <p>${esc(text)}</p>
      <button class="memory-del" data-memory-del="${memory.id}" aria-label="Delete memory">
        ${icon("trash")}
      </button>
    </div>`;
  }).join("");
  return `
    <div class="memory-note">${icon("lock")} Solizac remembers what you ask it to and the rules you teach it. Delete anything, anytime.</div>
    ${cards}`;
}

async function openDevice(tab = "inbox") {
  state.deviceTab = tab;
  syncDeviceTabs();
  openSheet("deviceSheet");
  deviceBody.innerHTML = `<div class="empty">Opening your workspace…</div>`;
  await refreshDevice();
  renderDevice();
}

function renderDevice() {
  const device = state.device;
  if (!device) {
    deviceBody.innerHTML = `<div class="empty">No workspace data available.</div>`;
    return;
  }
  const title = $("#deviceTitle");
  if (title) {
    const name = device.persona?.short_name || "Your";
    title.textContent = name === "Your" ? "Your workspace" : `${name}'s workspace`;
  }
  const banner = `<div class="device-banner">${icon("alert")} Demo workspace — these messages, notes and contacts are fictional.</div>`;

  if (state.deviceTab === "inbox") {
    const items = (device.inbox || []).map((message) => `
      <div class="inbox-item">
        <div class="inbox-avatar ${message.unread ? "unread" : ""}">${initials(message.sender)}</div>
        <div class="inbox-main">
          <div class="inbox-top">
            <span class="inbox-name">${esc(message.sender)}</span>
            <span class="inbox-time">${relDay(message.received_at)}</span>
          </div>
          <p class="inbox-text">${esc(message.body)}</p>
          <div class="inbox-tags">
            ${message.unread ? `<span class="tag unread">Unread</span>` : ""}
            <span class="tag">${esc(message.channel)}</span>
          </div>
        </div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">Inbox empty.</div>`);
    return;
  }

  if (state.deviceTab === "sent") {
    const items = (device.outbox || []).map((message) => `
      <div class="inbox-item">
        <div class="inbox-avatar">${initials(message.name)}</div>
        <div class="inbox-main">
          <div class="inbox-top">
            <span class="inbox-name">To ${esc(message.name)}</span>
            <span class="inbox-time">${relDay(message.created_at)}</span>
          </div>
          <p class="inbox-text">${esc(message.body)}</p>
          <div class="inbox-tags">
            <span class="tag unread">Sent</span>
            <span class="tag">${esc(message.channel)}</span>
          </div>
        </div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">Nothing sent yet.</div>`);
    return;
  }

  if (state.deviceTab === "notes") {
    const items = (device.notes || []).map((note) => `
      <div class="note-card">
        <h3>${esc(note.title)}</h3>
        <p>${esc(note.body || "")}</p>
        <div class="note-date">${relDay(note.created_at)}</div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">No notes yet.</div>`);
    return;
  }

  if (state.deviceTab === "alarms") {
    const items = (device.alarms || []).map((alarm) => `
      <div class="alarm-row">
        <div>
          <div class="alarm-time">${esc(alarm.time)}</div>
          <div class="alarm-label">${esc(alarm.label)}</div>
        </div>
        <div class="toggle" aria-hidden="true"></div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">No reminders set.</div>`);
    return;
  }

  if (state.deviceTab === "calendar") {
    const items = (device.events || []).map((event) => {
      const date = fmtDay(event.start_at);
      return `
        <div class="event-row">
          <div class="event-date"><strong>${date.day}</strong><span>${esc(date.month)}</span></div>
          <div class="event-main">
            <div class="event-title">${esc(event.title)}</div>
            <div class="event-meta">${fmtTime(event.start_at)} · ${event.duration_min} min</div>
          </div>
        </div>`;
    }).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">Nothing scheduled.</div>`);
    return;
  }

  const contacts = (device.contacts || []).map((contact) => `
    <div class="contact-row">
      <div class="contact-avatar">${initials(contact.name)}</div>
      <div class="contact-main">
        <div class="contact-name">${esc(contact.name)}</div>
        <div class="contact-meta">${esc(contact.relationship || "contact")} · ${esc(contact.phone || "no number")}</div>
      </div>
    </div>`).join("");
  deviceBody.innerHTML = banner + (contacts || `<div class="empty">No contacts.</div>`);
}

/* -------------------------------------------------------------- overlays */

function setCallStatus(text) {
  const el = $("#callStatus");
  if (el) el.textContent = text;
}

function callProviderLabel() {
  return state.backend?.name === "solizac" ? "the Solizac API" : "Gemini";
}

function resetCallChrome() {
  if (callPill) callPill.textContent = "Demo call";
  if (callTalkBtn) {
    callTalkBtn.hidden = true;
    callTalkBtn.disabled = false;
    callTalkBtn.classList.remove("recording");
  }
  if (callConsentRow) callConsentRow.hidden = true;
  if (callConsent) callConsent.checked = false;
  if (callTranscript) {
    callTranscript.hidden = true;
    callTranscript.textContent = "";
  }
  if (callNote) callNote.textContent = "No real call is placed.";
}

function openCall(action) {
  closeSidebar({ restoreFocus: false });
  closeSheets();
  langMenu.hidden = true;
  if (state.recording) cancelRecording();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  state.callMode = "phone";
  state.inCall = false;
  state.callConsentGranted = false;
  resetCallChrome();
  const overlay = $("#callOverlay");
  $("#callName").textContent = action.name || "Unknown";
  $("#callNumber").textContent = action.phone || "";
  $("#callAvatar").textContent = initials(action.name);
  setCallStatus("Calling…");
  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");

  clearInterval(state.callTimer);
  clearTimeout(state.callConnectTimer);
  state.callSeconds = 0;
  state.callConnectTimer = setTimeout(() => {
    if (state.callMode !== "phone") return;
    setCallStatus("Connected");
    state.callTimer = setInterval(() => {
      state.callSeconds += 1;
      const minutes = String(Math.floor(state.callSeconds / 60)).padStart(2, "0");
      const seconds = String(state.callSeconds % 60).padStart(2, "0");
      setCallStatus(`Connected · ${minutes}:${seconds}`);
    }, 1000);
  }, 1600);
}

function openSolizacCall() {
  closeSheets();
  langMenu.hidden = true;
  if (state.recording) cancelRecording();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  const overlay = $("#callOverlay");
  state.callMode = "solizac";
  state.inCall = true;
  state.callConsentGranted = !isCloudBackend();
  resetCallChrome();
  if (callPill) callPill.textContent = "Solizac voice";
  $("#callName").textContent = "Solizac";
  $("#callNumber").textContent = "Voice to voice · in this browser";
  $("#callAvatar").textContent = "S";
  setCallStatus("Connecting…");
  if (callTalkBtn) callTalkBtn.hidden = false;
  if (micBtn) micBtn.disabled = true;
  if (callConsentRow) callConsentRow.hidden = !isCloudBackend();
  if (callConsentText) {
    callConsentText.textContent = `Allow ${callProviderLabel()} to transcribe this call. Audio is deleted after the analysis window.`;
  }
  if (callNote) callNote.textContent = "Voice to voice. Nothing is recorded until you tap the mic.";
  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");
  clearInterval(state.callTimer);
  clearTimeout(state.callConnectTimer);
  state.callSeconds = 0;
  state.callConnectTimer = setTimeout(() => {
    if (state.callMode !== "solizac") return;
    setCallStatus("Tap the mic to speak");
  }, 700);
}

async function toggleCallTalk() {
  if (state.callMode !== "solizac" || state.busy) return;
  if (state.recording) {
    if (callTalkBtn) callTalkBtn.disabled = true;
    setCallStatus("Transcribing…");
    try {
      const file = await finishVoiceRecording("call");
      state.file = file;
      state.attachmentId = null;
      state.attachmentMeta = {
        name: file.name,
        kind: "audio",
        size_bytes: file.size,
        chars: 0,
        status: "ready",
      };
      state.callConsentGranted = true;
      await sendMessage("");
      if (state.callMode === "solizac" && $("#callStatus")?.textContent === "Transcribing…") {
        setCallStatus("Tap the mic to speak");
      }
    } catch (error) {
      toast(error.message || "Could not transcribe the call audio.");
      if (state.callMode === "solizac") setCallStatus("Tap the mic to speak");
    } finally {
      if (callTalkBtn) callTalkBtn.disabled = false;
    }
    return;
  }
  if (isCloudBackend() && !callConsent?.checked) {
    toast("Tick the call consent box before speaking.");
    return;
  }
  state.callConsentGranted = true;
  try {
    await startRecording();
    if (callTalkBtn) callTalkBtn.classList.add("recording");
    setCallStatus("Listening…");
  } catch (error) {
    const message = error.message || "Microphone access is needed for a voice call.";
    toast(message);
    showMicBanner(message);
    setCallStatus("Tap the mic to speak");
  }
}

function endCall() {
  const overlay = $("#callOverlay");
  const wasSolizac = state.callMode === "solizac";
  if (state.recording) cancelRecording();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  overlay.classList.remove("open");
  overlay.setAttribute("aria-hidden", "true");
  clearInterval(state.callTimer);
  clearTimeout(state.callConnectTimer);
  state.callTimer = null;
  state.callConnectTimer = null;
  state.callMode = null;
  state.inCall = false;
  state.callConsentGranted = false;
  resetCallChrome();
  if (micBtn) micBtn.disabled = false;
  toast(wasSolizac ? "Voice call ended" : "Call ended · demo");
}

function openMessageDraft(action) {
  closeSidebar({ restoreFocus: false });
  closeSheets();
  langMenu.hidden = true;
  const overlay = $("#draftOverlay");
  const name = action.name || "New message";
  $("#draftName").textContent = name;
  $("#draftChannel").textContent = action.phone || "Message draft";
  $("#draftText").textContent = action.body || "No draft text yet.";

  const relevant = (state.device?.inbox || [])
    .filter((message) => message.sender === name)
    .slice(-3);
  const context = relevant.map((message) => `
    <div class="draft-message">
      <div class="draft-message-head">
        <strong>${esc(message.sender)}</strong>
        <span>${fmtTime(message.received_at)}</span>
      </div>
      <p>${esc(message.body)}</p>
    </div>`).join("");
  $("#draftContext").innerHTML = context || `<div class="empty">No recent messages with ${esc(name)}.</div>`;

  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");
}

function closeMessageDraft() {
  const overlay = $("#draftOverlay");
  overlay.classList.remove("open");
  overlay.setAttribute("aria-hidden", "true");
}

/* ---------------------------------------------------------------- events */

function bindEvents() {
  sidebarMedia.addEventListener("change", onSidebarModeChange);
  syncSidebarA11y();
  sendBtn.addEventListener("click", () => sendMessage(input.value));
  if (signOutBtn) signOutBtn.addEventListener("click", signOut);
  if (devSignIn) devSignIn.addEventListener("click", devSignInNow);
  if (emailForm) emailForm.addEventListener("submit", startEmailCode);
  if (codeForm) codeForm.addEventListener("submit", verifyEmailCode);
  if (nameForm) nameForm.addEventListener("submit", registerAccount);
  if (codeResendBtn) {
    codeResendBtn.addEventListener("click", () => {
      if (state.pendingEmail) requestEmailCode(state.pendingEmail);
    });
  }
  if (codeBackBtn) codeBackBtn.addEventListener("click", backToEmail);
  if (nameBackBtn) nameBackBtn.addEventListener("click", backToEmail);
  if (codeInput) {
    codeInput.addEventListener("input", () => {
      const digits = codeInput.value.replace(/\D/g, "").slice(0, 6);
      if (codeInput.value !== digits) codeInput.value = digits;
    });
  }
  if (googleSignIn) {
    googleSignIn.addEventListener("click", () => {
      authBubble.textContent = "Opening Google…";
      authSub.textContent = "Choose the account you want to use.";
    });
  }
  if (micRetryBtn) {
    micRetryBtn.addEventListener("click", () => {
      hideMicBanner();
      if (state.callMode === "solizac") {
        toggleCallTalk();
      } else {
        toggleMic();
      }
    });
  }
  if (micDismissBtn) micDismissBtn.addEventListener("click", hideMicBanner);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage(input.value);
    }
  });

  scenariosEl.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-prompt]");
    if (chip && !state.busy) sendMessage(chip.dataset.prompt);
  });

  if (attachBtn) {
    attachBtn.addEventListener("click", () => {
      if (state.busy || state.recording) return;
      if (fileInput) fileInput.click();
    });
  }
  if (micBtn) {
    micBtn.addEventListener("click", toggleMic);
  }
  if (voiceCallBtn) {
    voiceCallBtn.addEventListener("click", () => {
      if (state.callMode === "solizac") {
        endCall();
      } else {
        openSolizacCall();
      }
    });
  }
  if (callTalkBtn) {
    callTalkBtn.addEventListener("click", toggleCallTalk);
  }
  if (callConsent) {
    callConsent.addEventListener("change", () => {
      state.callConsentGranted = !isCloudBackend() || !!callConsent.checked;
    });
  }
  if (fileInput) {
    fileInput.addEventListener("change", () => {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;
      const maxBytes = state.attachments?.max_bytes || (10 * 1024 * 1024);
      const formats = state.attachments?.formats || [];
      const lower = String(file.name || "").toLowerCase();
      const allowed = formats.some((fmt) => lower.endsWith(fmt));
      if (file.size > maxBytes) {
        toast(`That file is too large. The limit is ${state.attachments?.max_bytes_label || "10 MB"}.`);
        fileInput.value = "";
        return;
      }
      if (!allowed) {
        toast("That format is not supported yet. Use a text, CSV, JSON, Markdown, HTML, PDF, Word .docx, image or audio file.");
        fileInput.value = "";
        return;
      }
      state.file = file;
      renderAttachmentTray();
      uploadAttachment(file).catch((error) => {
        state.file = null;
        clearAttachmentUI();
        toast(error.message);
      });
    });
  }
  if (attachRemove) {
    attachRemove.addEventListener("click", () => clearAttachmentUI());
  }
  if (attachConsent) {
    attachConsent.addEventListener("change", () => {
      if (attachConsentRow) attachConsentRow.classList.toggle("on", attachConsent.checked);
    });
  }

  chat.addEventListener("click", (event) => {
    const micPermit = event.target.closest("[data-mic-permit]");
    if (micPermit) {
      requestMicrophonePermission();
      return;
    }
    const dismissPrimer = event.target.closest("[data-dismiss-primer]");
    if (dismissPrimer) {
      markPermissionPrimerSeen();
      return;
    }
    const decision = event.target.closest("[data-decision]");
    if (decision) {
      const card = decision.closest(".perm-card");
      if (card) decidePermission(card.dataset.requestId, decision.dataset.decision, decision);
      return;
    }
    const manage = event.target.closest("[data-manage-access]");
    if (manage) {
      openTrust("access");
      return;
    }
    const draft = event.target.closest("[data-draft-msg]");
    if (draft) {
      useDraft(draft);
      return;
    }
    const retry = event.target.closest("[data-retry]");
    if (retry) window.location.reload();
    const attachment = event.target.closest("[data-delete-attachment]");
    if (attachment) deleteAttachmentNow(attachment);
  });

  $$("[data-trust-tab]").forEach((tab) => {
    tab.addEventListener("click", async () => {
      state.trustTab = tab.dataset.trustTab;
      syncTrustTabs();
      if (state.trustTab === "audit") await refreshAudit();
      if (state.trustTab === "access") {
        await refreshGrants();
        await refreshMicPermission();
      }
      if (state.trustTab === "memory") await refreshMemories();
      renderTrust();
    });
  });

  $$("[data-device-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.deviceTab = tab.dataset.deviceTab;
      syncDeviceTabs();
      renderDevice();
    });
  });

  $$("[data-close]").forEach((button) => {
    button.addEventListener("click", () => {
      const sheet = document.getElementById(button.dataset.close);
      if (sheet) {
        sheet.classList.remove("open");
        sheet.setAttribute("aria-hidden", "true");
      }
    });
  });

  $("#trustBtn").addEventListener("click", () => openTrust(state.trustTab));
  $("#sideTrustBtn")?.addEventListener("click", () => {
    closeSidebar({ restoreFocus: false });
    openTrust(state.trustTab);
  });
  $("#sideWorkspaceBtn")?.addEventListener("click", () => {
    closeSidebar({ restoreFocus: false });
    openDevice(state.deviceTab);
  });
  $("#deviceBtn").addEventListener("click", () => openDevice(state.deviceTab));
  menuBtn?.addEventListener("click", toggleSidebar);
  sidebarCloseBtn?.addEventListener("click", () => closeSidebar());
  sidebarBackdrop?.addEventListener("click", () => closeSidebar());
  $("#endCallBtn").addEventListener("click", endCall);
  $("#draftCloseBtn").addEventListener("click", closeMessageDraft);

  engineBadge.addEventListener("click", () => {
    toast(state.backend?.detail || "Engine status unavailable.");
  });

  langBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    langMenu.hidden = !langMenu.hidden;
    langBtn.setAttribute("aria-expanded", String(!langMenu.hidden));
  });

  langMenu.addEventListener("click", (event) => {
    const button = event.target.closest("[data-lang]");
    if (!button) return;
    state.language = button.dataset.lang;
    localStorage.setItem("solizac.lang", state.language);
    updateLanguageUi();
    langMenu.hidden = true;
    langBtn.setAttribute("aria-expanded", "false");
    const name = button.querySelector("span")?.textContent || "English";
    toast(`Replies in ${name}${state.language === "lg" ? " · beta" : ""}`);
    input.focus();
  });

  document.addEventListener("click", (event) => {
    if (langMenu.hidden) return;
    if (event.target.closest("#langBtn") || event.target.closest("#langMenu")) return;
    langMenu.hidden = true;
    langBtn.setAttribute("aria-expanded", "false");
  });

  trustBody.addEventListener("click", async (event) => {
    const micPermit = event.target.closest("[data-mic-permit]");
    if (micPermit) {
      await requestMicrophonePermission();
      return;
    }
    const memoryButton = event.target.closest("[data-memory-del]");
    if (memoryButton) {
      try {
        await api(`/api/memories/${memoryButton.dataset.memoryDel}?${qs({ session_id: state.sessionId })}`, {
          method: "DELETE",
        });
        await refreshMemories();
        renderTrust();
        toast("Memory deleted.");
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const grantButton = event.target.closest("[data-grant-revoke]");
    if (grantButton) {
      try {
        await api(`/api/grants/${grantButton.dataset.grantRevoke}/revoke`, {
          method: "POST",
          body: JSON.stringify({ session_id: state.sessionId }),
        });
        await refreshGrants();
        renderTrust();
        toast("Access revoked. I'll ask again next time.");
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const resetButton = event.target.closest("[data-reset-demo]");
    if (resetButton) {
      const confirmed = window.confirm(
        "Reset the demo workspace, chat and consent history? This never touches real data."
      );
      if (!confirmed) return;
      try {
        await api("/api/demo/reset", { method: "POST" });
        localStorage.removeItem("solizac.session");
        localStorage.removeItem("solizac.lang");
        window.location.reload();
      } catch (error) {
        toast(error.message);
      }
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!langMenu.hidden) {
      langMenu.hidden = true;
      langBtn.setAttribute("aria-expanded", "false");
    }
    closeSheets();
    if ($("#callOverlay").classList.contains("open")) endCall();
    if ($("#draftOverlay").classList.contains("open")) closeMessageDraft();
    if (sidebar.classList.contains("open")) closeSidebar();
  });
}

init();
