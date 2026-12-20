/* Retail admin — ovozli boshqaruv (`_voice_control.html`).
   Mustaqil modul: mavjud sahifalar, havolalar, tugmalar va dialoglarni ishlatadi; yangi yozuvchi yo'l yo'q.
   Brauzer SpeechRecognition (streaming, tez) yoki server WAV transkripsiyasi (`/retail-admin/voice/transcribe`)
   → `/retail-admin/voice/parse` deterministik parseri → DOM amali. */
(function () {
  'use strict';
  var box = document.getElementById('vc');
  if (!box) return;
  document.documentElement.classList.add('vc-fab-on');
  var cfgNode = document.getElementById('vc-config');
  var CFG = {
    parse: '/retail-admin/voice/parse', transcribe: '/retail-admin/voice/transcribe',
    stop: '/retail-admin/voice/stop', owner: '/retail-admin/voice/owner', verify: '/retail-admin/voice/verify',
    send: '/retail-admin/ai/send', decide: '/retail-admin/ai/actions/', speak: '/retail-admin/ai/voice/speak',
    voice_call: '/retail-admin/ai/voice', ai: false
  };
  try { if (cfgNode) CFG = JSON.parse(cfgNode.textContent) || CFG; } catch (e) {}

  var $ = function (id) { return document.getElementById(id); };
  var root = document.documentElement;
  var fab = $('vc-fab'), panel = $('vc-panel'), statusEl = $('vc-status'), micBtn = $('vc-mic');
  var finalEl = $('vc-final'), interimEl = $('vc-interim'), placeholder = $('vc-placeholder');
  var preview = $('vc-preview'), previewTitle = $('vc-preview-title'), previewSub = $('vc-preview-sub');
  var choicesEl = $('vc-choices'), historyEl = $('vc-history'), historyList = $('vc-history-list');
  var settingsEl = $('vc-settings'), settingsBtn = $('vc-settings-btn'), closeBtn = $('vc-close');
  var engineEl = $('vc-engine'), timerEl = $('vc-timer'), toastEl = $('vc-toast');
  var wave = $('vc-wave');
  var aiBox = $('vc-ai'), aiLog = $('vc-ai-log'), aiChatEl = $('vc-ai-chat');
  var aiActivity = $('vc-ai-activity'), aiActivityText = $('vc-ai-activity-text');
  var aiNewBtn = $('vc-ai-new'), aiFullLink = $('vc-ai-full');
  var overlay = $('vc-overlay'), overlayHeard = $('vc-overlay-heard'), overlayAnswer = $('vc-overlay-answer');
  var overlayMeta = $('vc-overlay-meta'), overlayActions = $('vc-overlay-actions');
  var ownerStateEl = $('vc-owner-state'), ownerTrainBtn = $('vc-owner-train'), ownerResetBtn = $('vc-owner-reset');
  var MAX_SERVER_SECONDS = 15;
  var MIC_RATE = 16000;
  var Rec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  var toastTimer = null;

  var DEFAULT_SETTINGS = { engine: 'auto', lang: 'uz', autoExec: true, continuous: false, speak: true, chat: true };
  function loadSettings() {
    var out = {};
    Object.keys(DEFAULT_SETTINGS).forEach(function (k) { out[k] = DEFAULT_SETTINGS[k]; });
    try {
      var raw = JSON.parse(localStorage.getItem('mx-voice') || 'null');
      if (raw && typeof raw === 'object') {
        if (raw.engine === 'auto' || raw.engine === 'browser' || raw.engine === 'server') out.engine = raw.engine;
        if (raw.lang === 'uz' || raw.lang === 'ru' || raw.lang === 'en') out.lang = raw.lang;
        out.autoExec = raw.autoExec !== false;
        out.continuous = raw.continuous === true;
        out.speak = raw.speak !== false;
        out.chat = raw.chat !== false;
      }
    } catch (e) {}
    return out;
  }
  function saveSettings() { try { localStorage.setItem('mx-voice', JSON.stringify(settings)); } catch (e) {} }

  var settings = loadSettings();
  function ssGet(key) { try { return sessionStorage.getItem(key); } catch (e) { return null; } }
  function ssSet(key, val) { try { if (val == null || val === '') sessionStorage.removeItem(key); else sessionStorage.setItem(key, String(val)); } catch (e) {} }
  var state = {
    session: ssGet('mx-voice-session') === '1', open: false, overlayAllowed: false, muted: false, speaking: false, listening: false, busy: false, runId: 0, seq: 0, finalTimer: null,
    finalText: '', interimText: '', lastError: '', choices: [], engineUsed: '',
    recognition: null, media: null, stream: null, ac: null, an: null, mr: null,
    raf: 0, recStart: 0, recTimer: 0, serverAbort: null, recChunks: [], recPeak: 0,
    recLoudAt: 0, recSpoke: false, recWant: '', recSec: 0, recBuf: null, recSmooth: 0,
    fallbackTried: false, navigating: false, settingsOpen: false, history: [],
    fxRaf: 0, fxT0: 0, speechPulse: 0,
    motionRaf: 0, motionLast: 0, auraLvl: 0, reduceMotion: false,
    cap: { active: false, text: '', cum: [0], total: 1, startAt: 0, endAt: 0, done: false, token: 0, est: 1, last: '', browser: false, browserAt: 0, boundary: -1 },
    aiOn: !!(CFG.ai && CFG.send), chatId: (Number(ssGet('mx-voice-chat')) || null),
    aiBusy: false, aiTok: 0, aiAbort: null, aiRaw: '', aiFinal: '', aiError: '',
    aiAnswerEl: null, pendingActions: [], followTimer: 0, followAt: 0, restartTimer: 0, verifyTok: 0,
    owner: { available: true, enrolled: false, loaded: false, recording: false },
    spk: { active: false, gen: 0, stream: null, ac: null, source: null, proc: null, sink: null,
      frames: [], total: 0, rate: 16000, finish: null },
    tts: { token: 0, ctx: null, nextAt: 0, pending: 0, sources: [], abort: null, done: null, streamDone: true, played: false, an: null, anCtx: null, anBuf: null },
    bargeVoice: { gen: 0, active: false, available: true, stream: null, ac: null, source: null, proc: null, sink: null,
      pre: [], rec: [], inSpeech: false, loud: 0, speechAt: 0, lastLoud: 0, noise: 0.015, checking: false, abort: null }
  };

  function storeHistory() { try { localStorage.setItem('mx-voice-history', JSON.stringify(state.history.slice(0, 8))); } catch (e) {} }
  try { var h = JSON.parse(localStorage.getItem('mx-voice-history') || '[]'); if (Array.isArray(h)) state.history = h.slice(0, 8); } catch (e) {}

  function langBrowser() { return settings.lang === 'ru' ? 'ru-RU' : settings.lang === 'en' ? 'en-US' : 'uz-UZ'; }
  function langServer() { return settings.lang === 'ru' ? 'ru' : settings.lang === 'en' ? 'en' : 'uz'; }
  function engineLabel() {
    if (settings.engine === 'browser') return Rec ? 'Brauzer · tez' : 'Brauzer mavjud emas';
    if (settings.engine === 'server') return 'Server · aniq';
    return Rec ? 'Avto · brauzer (tez)' : 'Avto · server';
  }
  function syncEngineLabel() { if (engineEl) engineEl.textContent = engineLabel(); }
  function cleanText(s) { return String(s || '').replace(/\s+/g, ' ').trim(); }
  function normKey(s) {
    s = String(s || '').toLowerCase();
    s = s.replace(/[’‘`ʻʼʹ]/g, "'");
    return s.replace(/[^a-z0-9'а-яёўқғҳ ]/gi, ' ').replace(/'/g, '').replace(/\s+/g, ' ').trim();
  }
  function toast(text, ms) {
    if (!toastEl) return;
    clearTimeout(toastTimer);
    toastEl.textContent = text;
    toastEl.classList.add('show');
    toastTimer = setTimeout(function () { toastEl.classList.remove('show'); }, ms || 2600);
  }
  function overlayHasContent() {
    return !!((overlayHeard && !overlayHeard.hidden) ||
              (overlayAnswer && !overlayAnswer.hidden) ||
              (overlayActions && !overlayActions.hidden));
  }
  function syncOverlay() {
    if (!overlay) return;
    var show = !!(state.overlayAllowed && state.session && overlayHasContent());
    overlay.hidden = !show;
  }
  function setOverlayText(el, text) {
    if (!el) return;
    var t = cleanText(text || '');
    if (!t) { el.hidden = true; el.textContent = ''; }
    else { el.hidden = false; el.textContent = t; }
    syncOverlay();
  }
  function setHudLine(text) { setOverlayText(overlayHeard, text); }
  function setOverlayAnswer(text, tone) {
    if (!overlayAnswer) return;
    var t = String(text || '').replace(/[ \t]+/g, ' ').trim();
    if (!t) {
      overlayAnswer.hidden = true; overlayAnswer.textContent = ''; overlayAnswer.className = 'vc-overlay-answer';
      syncOverlay();
      return;
    }
    overlayAnswer.hidden = false;
    overlayAnswer.textContent = t;
    overlayAnswer.className = 'vc-overlay-answer' + (tone ? ' ' + tone : '');
    syncOverlay();
  }
  function setOverlayMeta() {
    // Holat matni («O‘ylayapman…» va h.k.) liquid glass konteynerda ko‘rsatilmaydi — joy egallamasin
    if (!overlayMeta) return;
    overlayMeta.className = 'vc-overlay-meta';
    overlayMeta.hidden = true;
    overlayMeta.textContent = '';
  }
  function setOverlayVisible(on) {
    state.overlayAllowed = !!on;
    syncOverlay();
  }
  function resetCaption(clearAnswer) {
    var c = state.cap;
    c.active = false; c.text = ''; c.cum = [0]; c.total = 1; c.startAt = 0; c.endAt = 0;
    c.done = false; c.token = 0; c.est = 1; c.last = ''; c.browser = false; c.browserAt = 0; c.boundary = -1;
    if (clearAnswer && overlayAnswer) setOverlayAnswer('');
  }
  function clearOverlay() {
    resetCaption(false);
    setHudLine('');
    setOverlayAnswer('');
    setOverlayMeta('');
    if (overlayActions) { overlayActions.hidden = true; overlayActions.textContent = ''; }
    syncOverlay();
  }
  /* ---------- o'qilayotgan matn (live caption): faqat hozir aytilayotgan qism ---------- */
  function captionCharWeight(ch) {
    if (/\s/.test(ch)) return 0.22;
    if (/[.!?…]/.test(ch)) return 4.8;
    if (/[,;:—–-]/.test(ch)) return 2.2;
    if (/[()"'«»„“]/.test(ch)) return 0.15;
    return 1;
  }
  function beginCaption(text, token) {
    var c = state.cap;
    c.active = true; c.text = String(text || ''); c.cum = [0]; c.total = 0;
    for (var i = 0; i < c.text.length; i++) { c.total += captionCharWeight(c.text.charAt(i)); c.cum.push(c.total); }
    if (c.total <= 0.01) c.total = 1;
    c.startAt = 0; c.endAt = 0; c.done = false; c.token = token;
    c.est = Math.max(0.55, c.total / 15.5); c.last = ''; c.browser = false; c.browserAt = 0; c.boundary = -1;
    setOverlayAnswer('');
  }
  function captionAudio(when, dur, token) {
    var c = state.cap;
    if (!c.active || c.token !== token) return;
    if (!c.startAt) c.startAt = when;
    c.endAt = Math.max(c.endAt, when + dur);
  }
  function captionProgress() {
    var c = state.cap;
    if (!c.active || !c.text) return 0;
    if (c.boundary >= 0) return Math.max(0, Math.min(1, c.boundary / Math.max(1, c.text.length)));
    if (c.browser) {
      if (!c.browserAt) return 0;
      var bel = (performance.now() / 1000) - c.browserAt;
      return Math.max(0, Math.min(0.985, bel / c.est));
    }
    if (!c.startAt || !state.tts.ctx) return 0;
    var now = state.tts.ctx.currentTime || 0;
    var elapsed = now - c.startAt;
    var known = Math.max(0.01, c.endAt - c.startAt);
    var denom = c.done ? Math.max(0.35, known) : Math.max(c.est, known);
    return Math.max(0, Math.min(0.999, elapsed / denom));
  }
  function captionIndexAt(p) {
    var c = state.cap, text = c.text;
    if (!text) return 0;
    if (c.boundary >= 0) return Math.min(text.length, c.boundary);
    if (p <= 0) return 0;
    var target = p * c.total, lo = 0, hi = c.cum.length - 1;
    while (lo < hi - 1) {
      var mid = (lo + hi) >> 1;
      if (c.cum[mid] <= target) lo = mid; else hi = mid;
    }
    var idx = Math.min(text.length, lo);
    // yarim so'z ko'rinmasin — joriy so'zning oxirigacha ochamiz
    while (idx < text.length && !/\s/.test(text.charAt(idx))) idx++;
    return idx;
  }
  function updateCaption() {
    var c = state.cap;
    if (!c.active || !overlayAnswer) return;
    var idx = captionIndexAt(captionProgress());
    if (idx <= 0) {
      if (c.last) { c.last = ''; setOverlayAnswer(''); }
      return;
    }
    var prefix = c.text.slice(0, idx).replace(/\s+/g, ' ').trim();
    if (!prefix) return;
    var words = prefix.split(' ');
    var maxWords = 9;
    var cut = words.length > maxWords;
    if (cut) words = words.slice(-maxWords);
    var out = (cut ? '… ' : '') + words.join(' ');
    if (out !== c.last) { c.last = out; setOverlayAnswer(out); }
  }
  function prefersReducedMotion() {
    try { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) { return false; }
  }
  function getTtsAnalyser(ctx) {
    if (!ctx || !ctx.createAnalyser) return null;
    var t = state.tts;
    if (t.an && t.anCtx === ctx) return t.an;
    try {
      var an = ctx.createAnalyser();
      an.fftSize = 512; an.smoothingTimeConstant = 0.7;
      an.connect(ctx.destination);
      t.an = an; t.anCtx = ctx; t.anBuf = new Float32Array(an.fftSize);
      return an;
    } catch (e) { t.an = null; t.anCtx = null; t.anBuf = null; return null; }
  }
  function ttsLevel() {
    var t = state.tts;
    if (!t.an || !t.anBuf || !t.an.getFloatTimeDomainData) return 0;
    try {
      t.an.getFloatTimeDomainData(t.anBuf);
      var sum = 0, n = t.anBuf.length;
      for (var i = 0; i < n; i++) { var v = t.anBuf[i]; sum += v * v; }
      return Math.max(0, Math.min(1, Math.sqrt(sum / n) * 4.4));
    } catch (e) { return 0; }
  }
  function motionFrame(now) {
    var active = state.session || state.speaking || state.listening || state.aiBusy || state.busy;
    if (!active) {
      state.motionRaf = 0;
      if (state.auraLvl !== 0) {
        state.auraLvl = 0;
        if (fab) fab.style.setProperty('--vc-lvl', '0');
      }
      return;
    }
    var target = 0.06 + 0.025 * Math.sin(now / 950);
    if (state.listening) {
      if (state.engineUsed === 'server') {
        var mic = Math.max(0, Math.min(1, state.recSmooth || 0));
        target = 0.10 + mic * 0.92 + 0.025 * Math.sin(now / 310);
      } else {
        var pulse = Math.max(0, Math.min(1, state.speechPulse || 0));
        target = 0.11 + pulse * 0.86 + 0.04 * Math.sin(now / 230) + 0.018 * Math.sin(now / 91);
      }
    } else if (state.speaking) {
      var sl = ttsLevel();
      if (sl < 0.012) sl = 0.22 + 0.16 * Math.sin(now / 145) + 0.07 * Math.sin(now / 71);
      target = 0.10 + sl * 0.95;
    } else if (state.aiBusy || state.busy) {
      target = 0.13 + 0.055 * Math.sin(now / 270) + 0.025 * Math.sin(now / 121);
    }
    target = Math.max(0, Math.min(1, target));
    var dt = state.motionLast ? Math.min(0.06, (now - state.motionLast) / 1000) : 0.016;
    state.motionLast = now;
    if (!state.reduceMotion && fab) {
      var k = target > state.auraLvl ? (1 - Math.exp(-dt * 15)) : (1 - Math.exp(-dt * 5.2));
      state.auraLvl += (target - state.auraLvl) * k;
      state.auraLvl = Math.max(0, Math.min(1, state.auraLvl));
      fab.style.setProperty('--vc-lvl', state.auraLvl.toFixed(3));
      box.style.setProperty('--vc-lvl', state.auraLvl.toFixed(3));
    }
    updateCaption();
    state.motionRaf = requestAnimationFrame(motionFrame);
  }
  function ensureMotion() {
    if (state.motionRaf) return;
    state.motionLast = 0;
    state.motionRaf = requestAnimationFrame(motionFrame);
  }
  function updateMic() {
    if (!micBtn) return;
    micBtn.setAttribute('aria-pressed', state.muted ? 'true' : 'false');
    var label = state.muted ? 'Mikrofonni yoqish' : 'Gapirishni boshlash';
    micBtn.setAttribute('aria-label', label); micBtn.title = label;
  }
  function setStatus(text, tone) {
    if (statusEl) { statusEl.textContent = text; statusEl.className = tone || ''; }
    setOverlayMeta(text, tone);
  }
  function cleanForSpeech(text) {
    var s = String(text || '');
    s = s.replace(/```[\s\S]*?```/g, ' kod ');
    s = s.replace(/`([^`]+)`/g, '$1');
    s = s.replace(/\*\*|__|~~/g, '');
    s = s.replace(/^\s{0,3}#{1,6}\s+/gm, '');
    s = s.replace(/^\s*[-*+]\s+/gm, '');
    s = s.replace(/^\s*\d+[.)]\s+/gm, '');
    s = s.replace(/\[([^\]]+)\]\((?:[^)]+)\)/g, '$1');
    s = s.replace(/https?:\/\/\S+/g, ' havola ');
    s = s.replace(/[|*_~]/g, ' ');
    return s.replace(/\s+/g, ' ').trim();
  }
  function getAudioCtx() {
    if (state.tts.ctx) return state.tts.ctx;
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    try { state.tts.ctx = new AC({ sampleRate: 24000, latencyHint: 'interactive' }); }
    catch (e) { try { state.tts.ctx = new AC(); } catch (e2) { state.tts.ctx = null; } }
    return state.tts.ctx;
  }
  function decodePcm16(b64) {
    var bin = atob(String(b64 || '')), n = bin.length >> 1;
    if (!n) return null;
    var out = new Float32Array(n);
    for (var i = 0, j = 0; i < n; i++, j += 2) {
      var v = bin.charCodeAt(j) | (bin.charCodeAt(j + 1) << 8);
      if (v >= 32768) v -= 65536;
      out[i] = v / 32768;
    }
    return out;
  }
  function ttsResolve(token) {
    if (token !== state.tts.token) return;
    var done = state.tts.done; state.tts.done = null;
    if (done) { try { done(); } catch (e) {} }
  }
  function finishTts(token) {
    if (token !== state.tts.token) return;
    if (!state.tts.streamDone || state.tts.pending > 0) return;
    ttsResolve(token);
  }
  /* ---------- TTS o'qiyotganda ovozli «to'xta» (alohida Web Audio VAD + server tinyasr) ----------
     Brauzer SpeechRecognition ikkinchi marta OCHILMAYDI: u Chrome'da asosiy tinglashni buzadi.
     Faqat qisqa nutq bo'lagi serverdagi mavjud /voice/stop (tinyasr) ga yuboriladi; boshqa gap
     qabul qilinmaydi, «to'xta» topilsa TTS darhol uziladi va asosiy tinglash qayta boshlanadi. */
  function bargeNorm(text) {
    return String(text || '').toLowerCase()
      .replace(/[’‘`ʻʼʹ]/g, "'")
      .replace(/[^a-z0-9а-яёўқғҳ' ]/gi, ' ')
      .replace(/'/g, '')
      .replace(/\s+/g, ' ').trim();
  }
  function isBargeEchoText(text) {
    var cap = state.cap;
    if (!cap || !cap.active || !cap.last) return false;
    var recent = bargeNorm(cap.last).split(' ').slice(-5);
    var toks = bargeNorm(text).split(' ').filter(Boolean);
    if (!recent.length || !toks.length) return false;
    for (var i = 0; i < toks.length; i++) {
      if (toks[i].length >= 3 && recent.indexOf(toks[i]) >= 0) return true;
    }
    return false;
  }
  function stopBargeVoice() {
    var b = state.bargeVoice;
    if (!b) return;
    b.gen += 1; b.active = false;
    if (b.abort) { try { b.abort.abort(); } catch (e) {} b.abort = null; }
    if (b.proc) { b.proc.onaudioprocess = null; try { b.proc.disconnect(); } catch (e) {} }
    if (b.source) { try { b.source.disconnect(); } catch (e) {} }
    if (b.sink) { try { b.sink.disconnect(); } catch (e) {} }
    if (b.stream) { try { b.stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); } catch (e) {} }
    if (b.ac) { try { b.ac.close(); } catch (e) {} }
    b.stream = b.ac = b.source = b.proc = b.sink = null;
    b.pre = []; b.rec = []; b.inSpeech = false; b.loud = 0; b.checking = false;
  }
  function triggerBargeVoiceStop() {
    if (!state.speaking || !state.session) return;
    clearTimeout(state.followTimer);
    if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
    stopSpeaking();                 // TTS darhol uziladi + capture stream yopiladi
    setBusyUI(false);
    resetCaption(true);
    setOverlayAnswer('');
    state.muted = false;
    setStatus('Tinglanmoqda… gapiring', 'ok');
    setTimeout(function () {
      if (!state.session || state.muted || state.speaking) return;
      startListening(true);
    }, 80);
  }
  function submitBargeVoice(chunks, rate, gen) {
    var b = state.bargeVoice;
    if (!b.active || !b.available || gen !== b.gen || !state.session || !state.speaking || b.checking) return;
    var total = 0;
    for (var i = 0; i < chunks.length; i++) total += chunks[i].length;
    if (!total || total / (rate || 16000) < 0.26) return;
    var merged = new Float32Array(total), off = 0, peak = 0;
    for (var j = 0; j < chunks.length; j++) {
      var ch = chunks[j];
      merged.set(ch, off); off += ch.length;
      for (var k = 0; k < ch.length; k++) { var av = ch[k] < 0 ? -ch[k] : ch[k]; if (av > peak) peak = av; }
    }
    // Jim/echo-cancelled mikrofonda «to'xta» pasayib ketmasin — yumshoq normalizatsiya
    if (peak > 0.008 && peak < 0.78) {
      var gain = Math.min(2.6, 0.78 / peak);
      for (var n = 0; n < merged.length; n++) merged[n] = Math.max(-1, Math.min(1, merged[n] * gain));
    }
    var blob;
    try { blob = wavBlob(merged, rate || 16000); } catch (e) { return; }
    var fd = new FormData();
    fd.append('file', blob, 'stop.wav');
    fd.append('lang', langServer());
    var ctrl = window.AbortController ? new AbortController() : null;
    b.checking = true; b.abort = ctrl;
    fetch(CFG.stop || '/retail-admin/voice/stop', {
      method: 'POST', credentials: 'same-origin', headers: { 'Accept': 'application/json' },
      body: fd, signal: ctrl ? ctrl.signal : undefined
    }).then(function (r) {
      if (r.status === 404 || r.status === 405) { b.available = false; return null; }
      return r.json().catch(function () { return null; }).then(function (j) {
        if ((r.status === 503 || r.status === 502) && j && j.available === false) b.available = false;
        return j;
      });
    }).then(function (j) {
      if (gen !== b.gen || !b.active) return;
      b.checking = false; b.abort = null;
      if (!j || !j.stop || !state.speaking || !state.session) return;
      if (isBargeEchoText(j.text || '')) return;
      triggerBargeVoiceStop();
    }).catch(function () {
      if (gen !== b.gen) return;
      b.checking = false; b.abort = null;
    });
  }
  function bargeVoiceAudio(inputBuffer, gen, rate) {
    var b = state.bargeVoice;
    if (!b.active || gen !== b.gen || !state.session || !state.speaking || state.muted) return;
    var data = inputBuffer.getChannelData(0), len = data.length;
    if (!len) return;
    var sum = 0;
    for (var i = 0; i < len; i += 2) sum += data[i] * data[i];
    var rms = Math.sqrt(sum / Math.max(1, Math.ceil(len / 2)));
    var chunk = new Float32Array(len); chunk.set(data);
    var now = performance.now();
    var threshold = Math.max(0.016, (b.noise || 0.015) * 1.8 + 0.006);
    var preMax = Math.max(4, Math.ceil((rate || 16000) * 0.42 / len));
    if (!b.inSpeech) {
      b.pre.push(chunk);
      while (b.pre.length > preMax) b.pre.shift();
      if (rms > threshold) {
        b.loud += 1;
        if (b.loud >= 2) {
          b.inSpeech = true; b.rec = b.pre.slice(); b.pre = [];
          b.speechAt = now; b.lastLoud = now;
        }
      } else {
        b.loud = 0;
        b.noise = (b.noise || 0.015) * 0.94 + rms * 0.06;
      }
    } else {
      b.rec.push(chunk);
      if (rms > 0.010) b.lastLoud = now;
      var dur = now - b.speechAt, silence = now - b.lastLoud;
      if (silence > 360 || dur > 2000) {
        var seg = b.rec; b.rec = []; b.inSpeech = false; b.loud = 0;
        submitBargeVoice(seg, rate || 16000, gen);
      }
    }
  }
  function startBargeVoice() {
    if (!state.session || !state.speaking || state.muted) return;
    var b = state.bargeVoice;
    if (!b || !b.available || b.active) return;
    var md = navigator.mediaDevices;
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!md || !md.getUserMedia || !AC) return;
    b.gen += 1; var gen = b.gen;
    b.active = true; b.pre = []; b.rec = []; b.inSpeech = false; b.loud = 0; b.checking = false;
    b.noise = 0.015; b.speechAt = 0; b.lastLoud = 0;
    md.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .then(function (stream) {
        if (gen !== b.gen || !b.active || !state.session || !state.speaking || state.muted) {
          try { stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); } catch (e) {}
          return;
        }
        b.stream = stream;
        var ac = null;
        try { ac = new AC({ sampleRate: 16000 }); } catch (e) { try { ac = new AC(); } catch (e2) { ac = null; } }
        if (!ac) { stopBargeVoice(); return; }
        b.ac = ac;
        try {
          b.source = ac.createMediaStreamSource(stream);
          b.proc = ac.createScriptProcessor(1024, 1, 1);
          b.sink = ac.createGain();
          b.sink.gain.value = 0;
          b.source.connect(b.proc);
          b.proc.connect(b.sink);
          b.sink.connect(ac.destination);
          b.proc.onaudioprocess = function (ev) { bargeVoiceAudio(ev.inputBuffer, gen, ac.sampleRate || 16000); };
          if (ac.state === 'suspended') { try { ac.resume(); } catch (e) {} }
        } catch (e) { stopBargeVoice(); }
      })
      .catch(function (err) {
        if (gen !== b.gen) return;
        var n = (err && err.name) || '';
        b.active = false;
        if (n === 'NotAllowedError' || n === 'SecurityError') b.available = false;
      });
  }
  function stopSpeaking() {
    stopBargeVoice();
    var t = state.tts;
    t.token += 1;
    if (t.abort) { try { t.abort.abort(); } catch (e) {} t.abort = null; }
    if (t.sources && t.sources.length) {
      t.sources.forEach(function (src) { try { src.onended = null; src.stop(); } catch (e) {} });
    }
    t.sources = []; t.pending = 0; t.nextAt = 0; t.streamDone = true; t.played = false; state.speaking = false;
    if (state.cap) state.cap.active = false;
    box.classList.remove('vc-speaking');
    if (window.speechSynthesis) { try { window.speechSynthesis.cancel(); } catch (e) {} }
    var done = t.done; t.done = null;
    if (done) { try { done(); } catch (e) {} }
  }
  function schedulePcm(b64, sampleRate, token) {
    if (token !== state.tts.token) return;
    var samples = decodePcm16(b64), ctx = getAudioCtx();
    if (!samples || !samples.length || !ctx) return;
    if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    var buf;
    try { buf = ctx.createBuffer(1, samples.length, sampleRate || 24000); } catch (e) { return; }
    if (buf.copyToChannel) buf.copyToChannel(samples, 0); else buf.getChannelData(0).set(samples);
    var src = ctx.createBufferSource(); src.buffer = buf;
    var an = getTtsAnalyser(ctx);
    if (an) src.connect(an); else src.connect(ctx.destination);
    var now = ctx.currentTime || 0;
    var when = Math.max(now + ((state.tts.nextAt || 0) > 0 ? 0.02 : 0.28), state.tts.nextAt || 0);
    var nextAt = when + buf.duration;
    captionAudio(when, buf.duration, token);
    state.tts.nextAt = nextAt; state.tts.pending += 1; state.tts.sources.push(src);
    src.onended = function () {
      if (token !== state.tts.token) return;
      var i = state.tts.sources.indexOf(src); if (i >= 0) state.tts.sources.splice(i, 1);
      state.tts.pending = Math.max(0, state.tts.pending - 1);
      finishTts(token);
    };
    var started = false;
    try { src.start(when); started = true; } catch (e) { try { src.start(); started = true; } catch (e2) {} }
    if (!started) {
      var idx = state.tts.sources.indexOf(src); if (idx >= 0) state.tts.sources.splice(idx, 1);
      state.tts.pending = Math.max(0, state.tts.pending - 1);
      if (state.tts.nextAt === nextAt) state.tts.nextAt = when;
    }
  }
  function browserSpeak(text, token) {
    if (token !== state.tts.token) return;
    var cap = state.cap;
    if (!window.speechSynthesis || typeof SpeechSynthesisUtterance === 'undefined') {
      if (cap.active && cap.token === token) { cap.active = false; setOverlayAnswer(cap.text); }
      ttsResolve(token); return;
    }
    var u;
    try { u = new SpeechSynthesisUtterance(text); } catch (e) {
      if (cap.active && cap.token === token) { cap.active = false; setOverlayAnswer(cap.text); }
      ttsResolve(token); return;
    }
    u.lang = langBrowser(); u.rate = 1.08; u.pitch = 1;
    var finished = false;
    function done() {
      if (finished) return; finished = true; clearTimeout(timer);
      if (cap.active && cap.token === token) {
        cap.done = true;
        if (cap.boundary < 0) cap.boundary = cap.text.length;
        updateCaption();
      }
      ttsResolve(token);
    }
    var timer = setTimeout(done, Math.max(7000, text.length * 125 + 3500));
    u.onstart = function () {
      if (token !== state.tts.token || !cap.active || cap.token !== token) return;
      cap.browser = true; cap.browserAt = performance.now() / 1000;
    };
    u.onboundary = function (ev) {
      if (token !== state.tts.token || !cap.active || cap.token !== token) return;
      var idx = Number(ev && ev.charIndex ? ev.charIndex : 0);
      var len = Number(ev && ev.charLength ? ev.charLength : 0);
      if (!len) {
        var rest = cap.text.slice(idx);
        var m = rest.match(/^[^\s]+/);
        len = m ? m[0].length : 1;
      }
      cap.boundary = Math.min(cap.text.length, idx + len);
      cap.last = '';
      updateCaption();
    };
    u.onend = done; u.onerror = done;
    try {
      if (window.speechSynthesis.paused) window.speechSynthesis.resume();
      window.speechSynthesis.speak(u);
    } catch (e) { done(); }
  }
  function speak(text, followUp) {
    stopSpeaking();
    var out = cleanForSpeech(text);
    if (!out || !settings.speak) {
      state.speaking = false;
      if (followUp) scheduleFollowUp();
      return Promise.resolve();
    }
    state.speaking = true;
    box.classList.add('vc-speaking');
    setStatus('Gapiryapman…', 'ok');
    var t = state.tts, token = t.token;
    beginCaption(out, token);
    ensureMotion();
    startBargeVoice();
    var p = new Promise(function (resolve) {
      t.done = resolve; t.streamDone = false; t.played = false;
      if (!CFG.speak || !window.fetch) { t.streamDone = true; browserSpeak(out, token); return; }
      var ctrl = window.AbortController ? new AbortController() : null;
      t.abort = ctrl;
      fetch(CFG.speak, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/x-ndjson' },
        body: JSON.stringify({ text: out, voice: 'f1' }), signal: ctrl ? ctrl.signal : undefined
      }).then(function (resp) {
        if (token !== t.token) return null;
        if (!resp.ok || !resp.body || (resp.headers.get('content-type') || '').indexOf('ndjson') < 0) {
          return resp.json().catch(function () { return {}; }).then(function (j) {
            throw new Error(j.error || ('TTS ' + resp.status));
          });
        }
        var reader = resp.body.getReader(), dec = new TextDecoder(), buf = '';
        function pump() {
          return reader.read().then(function (res) {
            if (token !== t.token) return;
            if (res.done) {
              if (buf.trim()) {
                try {
                  var tail = JSON.parse(buf);
                  if (tail.type === 'audio') { t.played = true; schedulePcm(tail.pcm, 24000, token); }
                  else if (tail.type === 'error') throw new Error(tail.message || 'TTS xatosi');
                } catch (e) { if (e && e.message) throw e; }
              }
              t.streamDone = true;
              if (token === state.tts.token && state.cap.active && state.cap.token === token) state.cap.done = true;
              if (t.played) finishTts(token); else throw new Error('TTS bo‘sh');
              return;
            }
            buf += dec.decode(res.value, { stream: true });
            var lines = buf.split('\n'); buf = lines.pop();
            for (var i = 0; i < lines.length; i++) {
              var line = lines[i].trim(); if (!line) continue;
              var ev;
              try { ev = JSON.parse(line); } catch (e) { continue; }
              if (ev.type === 'audio') { t.played = true; schedulePcm(ev.pcm, ev.sample_rate || 24000, token); }
              else if (ev.type === 'error') throw new Error(ev.message || 'TTS xatosi');
            }
            return pump();
          });
        }
        return pump();
      }).catch(function () {
        if (token !== t.token) return;
        t.streamDone = true;
        if (!t.played) browserSpeak(out, token);
        else {
          if (state.cap.active && state.cap.token === token) state.cap.done = true;
          finishTts(token);
        }
      }).then(function () { if (token === t.token && t.abort === ctrl) t.abort = null; });
    });
    return p.then(function () {
      if (token === t.token) {
        state.speaking = false;
        box.classList.remove('vc-speaking');
        stopBargeVoice();
        if (followUp) scheduleFollowUp();
      }
    });
  }
  function fmtTime(sec) {
    sec = Math.max(0, Math.floor(sec));
    return Math.floor(sec / 60) + ':' + ('0' + (sec % 60)).slice(-2);
  }
  function loadSections() {
    var out = [], seen = {};
    document.querySelectorAll('.sidebar nav a[data-label]').forEach(function (a) {
      var href = a.getAttribute('href') || '';
      if (!href || href.charAt(0) !== '/' || href.indexOf('//') === 0) return;
      if (href.indexOf('/retail-admin') !== 0 && href.indexOf('/trade') !== 0) return;
      if (seen[href]) return;
      seen[href] = true;
      out.push({ href: href, label: cleanText(a.getAttribute('data-label') || a.textContent || '') });
    });
    return out;
  }

  /* ---------- ixcham HUD va sozlamalar oynasi ---------- */
  function syncFabButton() {
    if (!fab) return;
    var active = !!state.session;
    fab.setAttribute('aria-expanded', state.open ? 'true' : 'false');
    fab.setAttribute('aria-label', (active ? 'Ovozli boshqaruvni to‘xtatish' : 'Ovozli boshqaruv (Alt+V)') + ' — uzoq bosib dialog');
    fab.title = active ? 'To‘xtatish (qisqa bosish) — uzoq bosib ovozli boshqaruv dialogi'
                       : 'Ovozli boshqaruv — bosing va gapiring; uzoq bosib dialog';
  }
  function setOpen(on) {
    state.open = !!on;
    box.classList.toggle('vc-open', state.open);
    root.classList.toggle('vc-open', state.open);
    syncFabButton();
    panel.setAttribute('aria-hidden', state.open ? 'false' : 'true');
    if (state.open) {
      renderHistory();
      if (aiBox) aiBox.hidden = !(state.aiOn && settings.chat);
      updateAiChatLabel();
    } else {
      state.settingsOpen = false;
      settingsEl.hidden = true;
      settingsBtn.setAttribute('aria-expanded', 'false');
    }
  }
  function syncHudLayer() {
    var dlg = document.querySelector('dialog[open]');
    try {
      if (dlg) { if (box.parentNode !== dlg) dlg.appendChild(box); }
      else if (box.parentNode !== document.body) document.body.appendChild(box);
    } catch (e) {}
  }
  function startSession(auto) {
    if (state.session && !auto) return;
    state.session = true;
    ssSet('mx-voice-session', '1');
    box.classList.add('vc-session-active');
    fab.setAttribute('aria-pressed', 'true');
    syncFabButton();
    setOverlayVisible(true);
    clearOverlay();
    if (aiBox) aiBox.hidden = !(state.aiOn && settings.chat);
    setOpen(false);
    state.muted = false;
    if (state.aiBusy) state.aiTok += 1;
    state.aiBusy = false;
    setBusyUI(false);
    updateMic();
    updateAiChatLabel();
    setStatus(auto ? 'Davom etmoqda…' : (state.aiOn ? 'Tayyor — gapiring yoki savol bering' : 'Tayyor — gapiring'));
    ensureMotion();
    if (!auto) {
      if (!state.aiBusy && !state.listening && !state.busy) startListening(true);
    } else {
      setTimeout(function () {
        if (!state.session) return;
        if (!state.aiBusy && !state.listening && !state.busy) startListening(true);
      }, 220);
    }
  }
  function stopSession() {
    if (!state.session) return;
    state.session = false;
    ssSet('mx-voice-session', '');
    state.choices = [];
    state.aiTok += 1;
    if (state.aiAbort) { try { state.aiAbort.abort(); } catch (e) {} state.aiAbort = null; }
    state.aiBusy = false;
    if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
    clearTimeout(state.followTimer);
    stopListening(true);
    stopSpeaking();
    setBusyUI(false);
    setAiActivity('');
    box.classList.remove('vc-session-active', 'vc-listening', 'vc-ai-busy', 'vc-speaking', 'vc-thinking', 'vc-open');
    fab.setAttribute('aria-pressed', 'false');
    syncFabButton();
    setOverlayVisible(false);
    clearOverlay();
    setOpen(false);
    resetTranscript();
    renderPreview(null);
    setStatus('To‘xtatildi');
  }
  function openPanel() {
    if (!state.session) startSession();
  }
  function closePanel() { setOpen(false); }
  function openVoiceDialog() {
    if (state.open) { closePanel(); return; }
    if (settingsEl) settingsEl.hidden = true;
    state.settingsOpen = false;
    if (settingsBtn) settingsBtn.setAttribute('aria-expanded', 'false');
    setOpen(true);
    if (state.session) clearTimeout(state.followTimer);
  }

  function resetTranscript() {
    state.finalText = ''; state.interimText = '';
    if (finalEl) finalEl.textContent = '';
    if (interimEl) interimEl.textContent = '';
    if (placeholder) placeholder.style.display = '';
    setHudLine('');
  }
  function renderTranscript(finalText, interimText) {
    if (finalEl) finalEl.textContent = finalText || '';
    if (interimEl) interimEl.textContent = interimText ? (finalText ? ' ' : '') + interimText : '';
    if (placeholder) placeholder.style.display = (finalText || interimText) ? 'none' : '';
    var tr = $('vc-transcript'); if (tr) tr.scrollTop = tr.scrollHeight;
    setHudLine(cleanText((finalText || '') + ' ' + (interimText || '')));
  }
  function setListeningUI(on) {
    state.listening = !!on;
    box.classList.toggle('vc-listening', state.listening);
    fab.classList.toggle('listening', state.listening);
    micBtn.classList.toggle('listening', state.listening);
    micBtn.setAttribute('aria-pressed', state.listening ? 'true' : 'false');
    micBtn.setAttribute('aria-label', state.listening ? 'Yozishni to‘xtatish' : 'Gapirishni boshlash');
    if (state.listening) {
      if (timerEl) { timerEl.hidden = false; timerEl.textContent = '0:00'; }
      startVisuals();
      if (!state.recTimer) {
        state.recTimer = setInterval(function () {
          if (!state.listening) return;
          var sec = state.recStart ? (performance.now() - state.recStart) / 1000 : 0;
          if (timerEl) timerEl.textContent = fmtTime(sec);
        }, 200);
      }
    } else {
      if (timerEl) timerEl.hidden = true;
      if (state.recTimer) { clearInterval(state.recTimer); state.recTimer = 0; }
      stopVisuals();
    }
  }
  function setBusyUI(on) {
    state.busy = !!on;
    fab.classList.toggle('busy', state.busy);
    micBtn.classList.toggle('busy', state.busy);
    box.classList.toggle('vc-busy', state.busy);
  }
  function startVisuals() {
    if (state.fxRaf) cancelAnimationFrame(state.fxRaf);
    state.fxT0 = performance.now();
    var bars = wave ? wave.querySelectorAll('i') : [];
    var reduce = false;
    try { reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) {}
    function frame(now) {
      if (!state.listening) { state.fxRaf = 0; return; }
      var t = (now - state.fxT0) / 1000;
      var base;
      if (state.engineUsed === 'server' && state.an) {
        base = 0.12 + Math.max(0, Math.min(1, state.recSmooth || 0)) * 0.8;
      } else if (reduce) {
        base = 0.45;
      } else {
        // Brauzer streaming paytida ham to'lqin jonli ko'rinsin (nutq kelganda `speechPulse` kuchaytiradi)
        base = 0.24 + 0.1 * Math.sin(t * 3.1) + 0.07 * Math.sin(t * 7.2 + 1.2);
      }
      if (state.speechPulse > 0) {
        base = Math.min(1, base + state.speechPulse * 0.58);
        state.speechPulse *= 0.9;
        if (state.speechPulse < 0.012) state.speechPulse = 0;
      }
      for (var i = 0; i < bars.length; i++) {
        var wobble = reduce ? 0.45 : 0.5 + 0.5 * Math.sin(t * (4.2 + (i % 4) * 0.65) + i * 0.88);
        var h = 0.16 + base * (0.45 + wobble * 0.55);
        if (i === 5 || i === 8) h = Math.min(1, h + 0.1);
        bars[i].style.setProperty('--h', Math.max(0.1, Math.min(1, h)).toFixed(2));
      }
      var lvl = Math.max(0, Math.min(1, base));
      micBtn.style.setProperty('--lvl', lvl.toFixed(2));
      if (wave) wave.style.setProperty('--vc-lvl', lvl.toFixed(2));
      state.fxRaf = requestAnimationFrame(frame);
    }
    state.fxRaf = requestAnimationFrame(frame);
  }
  function stopVisuals() {
    if (state.fxRaf) { cancelAnimationFrame(state.fxRaf); state.fxRaf = 0; }
    state.speechPulse = 0;
    micBtn.style.setProperty('--lvl', '0');
    if (wave) {
      wave.style.setProperty('--vc-lvl', '0');
      var bars = wave.querySelectorAll('i');
      var rest = [0.42, 0.72, 0.55, 0.9, 0.63, 1, 0.5, 0.82, 0.46, 0.74, 0.58, 0.88, 0.48, 0.65, 0.4];
      for (var i = 0; i < bars.length; i++) bars[i].style.setProperty('--h', (rest[i] || 0.5) * 0.35);
    }
  }

  /* ---------- preview / variants ---------- */
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function renderPreview(res) {
    if (!preview) return;
    if (!res) {
      preview.hidden = true;
      preview.className = 'vc-preview';
      choicesEl.hidden = true; choicesEl.innerHTML = '';
      state.choices = [];
      setOverlayAnswer('');
      return;
    }
    preview.hidden = false;
    preview.className = 'vc-preview' + (res.intent === 'UNKNOWN' ? ' preview-unknown' : res.intent === 'HELP' ? ' preview-help' : '');
    previewTitle.textContent = res.title || res.message || res.label || 'Buyruq';
    var sub = res.sub || '';
    if (!sub) {
      if (res.intent === 'NAVIGATE') sub = 'Sahifa: ' + res.label + (res.href ? ' (' + res.href + ')' : '');
      else if (res.intent === 'SEARCH') sub = res.focus ? 'Qidiruv maydoni ochiladi' : 'Qidiruv: ' + res.query + (res.label ? ' · ' + res.label : '');
      else if (res.intent === 'OPEN_DIALOG') sub = res.href ? 'Bo‘lim: ' + res.href : '';
      else if (res.intent === 'THEME') sub = res.mode === 'dark' ? 'Tungi ko‘rinish' : res.mode === 'light' ? 'Kunduzgi ko‘rinish' : 'Mavzu almashtiriladi';
      else if (res.intent === 'HELP') sub = 'Masalan: «Tovarlar sahifasini och», «Mijozlardan Ali qidir», «Yangi tovar», «Orqaga».';
      else if (res.intent === 'UNKNOWN') sub = 'Raqamni ayting yoki quyidagidan tanlang.';
    }
    previewSub.textContent = sub;
    choicesEl.hidden = true; choicesEl.innerHTML = '';
    state.choices = [];
    var line = cleanText(res.title || res.message || res.label || 'Buyruq');
    var subLine = cleanText(sub);
    setOverlayAnswer(line + (subLine ? '\n' + subLine : ''));
  }
  function renderChoices(items, title, sub) {
    if (!items || !items.length) { renderPreview(null); return; }
    preview.hidden = false;
    preview.className = 'vc-preview preview-unknown';
    previewTitle.textContent = title || 'Qaysi birini xohlaysiz?';
    previewSub.textContent = sub || '1–' + items.length + ' raqamini ayting yoki tanlang.';
    // shaffof overlay ham variant matnini ko'rsatadi (menyu emas)
    var oline = cleanText(title || 'Qaysi birini xohlaysiz?');
    var osub = cleanText(sub || '1–' + items.length + ' raqamini ayting yoki tanlang.');
    var listLine = items.map(function (it, i) { return (i + 1) + '. ' + cleanText(it.label || (it.action && it.action.label) || 'Tanlash'); }).join('\n');
    setOverlayAnswer(oline + '\n' + osub + '\n' + listLine);
    choicesEl.hidden = false; choicesEl.innerHTML = '';
    state.choices = items;
    items.forEach(function (it, idx) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'vc-choice';
      b.style.setProperty('--i', String(idx));
      b.innerHTML = '<kbd>' + (idx + 1) + '</kbd><span>' + escapeHtml(it.label || it.action && it.action.label || 'Tanlash') + '</span>';
      b.addEventListener('click', function () { selectChoice(idx); });
      choicesEl.appendChild(b);
    });
  }
  function showActionPreview(res) {
    renderPreview(res);
    if (res.intent === 'NAVIGATE' && res.alternatives && res.alternatives.length) {
      // ba'zida eng yaqin variantlar bir xil darajada bo'ladi — foydalanuvchi tasdiqlasin
      var second = res.alternatives[0];
      if (second && res.confidence - (second.score || 0) < 0.045 && res.confidence < 0.94) {
        var list = [res].concat(res.alternatives.slice(0, 3)).map(function (x) {
          return {
            label: x.label + ' — ' + x.href,
            action: { intent: 'NAVIGATE', href: x.href, label: x.label, confidence: 1, message: '«' + x.label + '» ochiladi' }
          };
        });
        renderChoices(list, 'Qaysi birini xohladingiz?', 'Raqamni ayting yoki tanlang.');
        setStatus('Aniqlashtirish kerak', '');
        return true;
      }
    }
    if (!settings.autoExec) {
      renderChoices([{ label: 'Bajarish', action: res }], res.message || res.label || 'Buyruq', 'Tasdiqlash uchun «1» yoki «bajar» deng.');
      setStatus('Tasdiq kutilmoqda');
      return true;
    }
    return false;
  }
  function showAmbiguous(res) {
    var alts = (res.alternatives || []).filter(function (a) { return a && a.href; });
    if (!alts.length) {
      renderPreview({
        intent: 'HELP', message: res.message || 'Buyruq tushunilmadi',
        sub: 'Masalan: «Tovarlar sahifasini och», «Mijozlardan Ali qidir», «Yangi tovar».'
      });
      setStatus('Tushunilmadi', 'err');
      return;
    }
    var items = alts.slice(0, 4).map(function (a) {
      return {
        label: a.label,
        action: { intent: 'NAVIGATE', href: a.href, label: a.label, confidence: 1, message: '«' + a.label + '» sahifasi ochiladi' }
      };
    });
    renderChoices(items, res.message || 'Qaysi birini xohlaysiz?', 'Raqamni ayting yoki quyidagidan tanlang.');
    setStatus('Aniqlashtirish kerak', '');
  }
  function renderHelp() {
    renderPreview({
      intent: 'HELP', message: 'Ovozli buyruqlar',
      sub: 'Sahifa: «Tovarlar», «Sotuvlar», «Kassalar», «Oshxona hisoboti». Qidiruv: «Mijozlardan Ali qidir», «tovarlardan non». Amallar: «Yangi tovar», «Yangi mijoz», «Qorong‘i mavzu», «Orqaga», «Yuqoriga», «Yangila», «Yop».'
    });
    setStatus('Yordam');
  }
  function quickPreview(text) {
    // Tezkor mahalliy ko'rinish: server javobini kutmasdan bo'lim nomini ko'rsatadi.
    var t = normKey(text);
    if (!t) return;
    if (/(^| )yop( |$)/.test(t) || /^to[’']?xta/.test(t)) return;
    if (/(^| )(qidir|izla|top|search|find)/.test(t)) {
      renderPreview({ intent: 'SEARCH', title: 'Qidiruv tayyorlanmoqda…', sub: '«' + cleanText(text) + '»' });
      return;
    }
    var best = null;
    loadSections().forEach(function (s) {
      var parts = [normKey(s.label)];
      var slug = (s.href.split('?')[0].replace(/\/+$/, '').split('/').pop() || '').replace(/-/g, ' ');
      if (slug) parts.push(normKey(slug));
      parts.forEach(function (p) {
        if (!p) return;
        var pTokens = p.split(' ');
        var qTokens = t.split(' ');
        var hit = 0;
        qTokens.forEach(function (q) {
          if (q.length < 3) return;
          if (pTokens.some(function (pt) { return pt === q || (pt.length >= 4 && q.length >= 4 && (pt.indexOf(q) === 0 || q.indexOf(pt) === 0)); })) hit++;
        });
        var score = hit / Math.max(1, pTokens.length) + (p.indexOf(t) === 0 ? 1 : 0);
        if (score > 0 && (!best || score > best.score)) best = { score: score, item: s };
      });
    });
    if (best && best.score >= 0.65) {
      renderPreview({ intent: 'NAVIGATE', title: 'Ochish: ' + best.item.label, sub: 'Tinglanmoqda… ' + best.item.href });
    }
  }

  /* ---------- tarix ---------- */
  function renderHistory() {
    if (!historyEl || !historyList) return;
    if (!state.history.length) { historyEl.hidden = true; historyList.innerHTML = ''; return; }
    historyEl.hidden = false;
    historyList.innerHTML = '';
    state.history.slice(0, 6).forEach(function (h) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'vc-hitem'; b.title = 'Qayta bajarish: ' + h.text;
      b.innerHTML = '<span>✓</span><span>' + escapeHtml(h.text) + '</span>';
      b.addEventListener('click', function () {
        resetTranscript();
        renderTranscript(h.text, '');
        handleTranscript(h.text, 'history');
      });
      historyList.appendChild(b);
    });
  }
  function pushHistory(text, res) {
    text = cleanText(text);
    if (!text) return;
    state.history = state.history.filter(function (x) { return x.text !== text; });
    state.history.unshift({ text: text, label: (res && (res.label || res.message)) || '' });
    state.history = state.history.slice(0, 8);
    storeHistory();
    renderHistory();
  }

  /* ---------- ovoz egasi: parallel audio monitor, speaker verification ---------- */
  function downsample16k(input, inRate) {
    if (!input || !input.length) return new Float32Array(0);
    if (!inRate || inRate === 16000) return new Float32Array(input);
    var ratio = inRate / 16000;
    var outLen = Math.max(1, Math.floor(input.length / ratio));
    var out = new Float32Array(outLen);
    for (var i = 0; i < outLen; i++) {
      var pos = i * ratio, idx = Math.floor(pos), frac = pos - idx;
      var a = input[idx] || 0, b = input[idx + 1] != null ? input[idx + 1] : a;
      out[i] = a * (1 - frac) + b * frac;
    }
    return out;
  }
  function stopSpeakerMonitor() {
    var s = state.spk;
    if (!s) return;
    s.gen += 1;
    s.active = false;
    if (s.finish) { var finish = s.finish; s.finish = null; try { finish(false); } catch (e) {} }
    if (s.proc) { s.proc.onaudioprocess = null; try { s.proc.disconnect(); } catch (e) {} }
    if (s.source) { try { s.source.disconnect(); } catch (e) {} }
    if (s.sink) { try { s.sink.disconnect(); } catch (e) {} }
    if (s.stream) { try { s.stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); } catch (e) {} }
    if (s.ac) { try { s.ac.close(); } catch (e) {} }
    s.stream = s.ac = s.source = s.proc = s.sink = null;
    s.frames = []; s.total = 0;
  }
  function startSpeakerMonitor(runId) {
    stopSpeakerMonitor();
    var s = state.spk;
    var md = navigator.mediaDevices;
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!window.isSecureContext || !md || !md.getUserMedia || !AC) { s.active = false; return Promise.resolve(false); }
    var gen = s.gen;
    s.active = true;
    return new Promise(function (resolve) {
      var done = false;
      function finish(ok) {
        if (done) return;
        done = true;
        if (s.finish === finish) s.finish = null;
        try { resolve(!!ok); } catch (e) {}
      }
      s.finish = finish;
      md.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
        .then(function (stream) {
          if (gen !== s.gen || !s.active || runId !== state.runId) {
            try { stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); } catch (e) {}
            finish(false);
            return;
          }
          s.stream = stream;
          var ac = null;
          try { ac = new AC(); } catch (e) { ac = null; }
          if (!ac) { stopSpeakerMonitor(); finish(false); return; }
          s.ac = ac; s.rate = ac.sampleRate || 48000;
          try {
            s.source = ac.createMediaStreamSource(stream);
            s.proc = ac.createScriptProcessor(2048, 1, 1);
            s.sink = ac.createGain(); s.sink.gain.value = 0;
            s.source.connect(s.proc); s.proc.connect(s.sink); s.sink.connect(ac.destination);
            s.proc.onaudioprocess = function (ev) {
              if (gen !== s.gen || !s.active) return;
              var input = ev.inputBuffer.getChannelData(0);
              var ds = downsample16k(input, ac.sampleRate || 48000);
              var sum = 0;
              for (var i = 0; i < ds.length; i++) sum += ds[i] * ds[i];
              s.frames.push({ d: ds, rms: Math.sqrt(sum / Math.max(1, ds.length)) });
              s.total += ds.length;
              var maxSamples = 16000 * 10;
              while (s.total > maxSamples && s.frames.length > 1) {
                var f = s.frames.shift(); s.total -= f.d.length;
              }
            };
            if (ac.state === 'suspended') { try { ac.resume(); } catch (e) {} }
            finish(true);
          } catch (e) { stopSpeakerMonitor(); finish(false); }
        })
        .catch(function () {
          if (gen !== s.gen) return;
          s.active = false;
          finish(false);
        });
    });
  }
  function collectSpeakerWav() {
    var s = state.spk;
    if (!s || !s.frames || !s.frames.length) return null;
    var frames = s.frames, peak = 0;
    for (var i = 0; i < frames.length; i++) if (frames[i].rms > peak) peak = frames[i].rms;
    if (peak < 0.004) return null;
    var thr = Math.max(0.004, peak * 0.08);
    var end = frames.length - 1;
    while (end >= 0 && frames[end].rms < thr) end--;
    if (end < 0) return null;
    var start = end, gap = 0, maxGap = 16000 * 0.5, total = 0, maxTotal = 16000 * 10;
    for (var j = end; j >= 0; j--) {
      var f = frames[j];
      if (f.rms >= thr) { start = j; gap = 0; }
      else { gap += f.d.length; if (gap > maxGap) break; }
      total += f.d.length;
      if (total > maxTotal) { start = j + 1; break; }
    }
    start = Math.max(0, start - 2);
    var stop = Math.min(frames.length - 1, end + 4);
    var len = 0;
    for (var k = start; k <= stop; k++) len += frames[k].d.length;
    if (len < 16000 * 0.16) return null;
    var out = new Float32Array(len), off = 0, peakAbs = 0;
    for (var m = start; m <= stop; m++) { out.set(frames[m].d, off); off += frames[m].d.length; }
    for (var q = 0; q < out.length; q++) { var av = out[q] < 0 ? -out[q] : out[q]; if (av > peakAbs) peakAbs = av; }
    if (peakAbs > 0.002 && peakAbs < 0.78) {
      var gain = Math.min(4, 0.78 / peakAbs);
      for (var z = 0; z < out.length; z++) out[z] = Math.max(-1, Math.min(1, out[z] * gain));
    }
    try { return wavBlob(out, 16000); } catch (e) { return null; }
  }
  function setOwnerState(text, tone) {
    if (!ownerStateEl) return;
    ownerStateEl.textContent = text;
    ownerStateEl.className = tone || '';
  }
  function updateOwnerUI() {
    if (!ownerStateEl) return;
    var o = state.owner;
    if (o.recording) return;
    if (o.available === false) {
      setOwnerState('Serverda ovoz egasi modeli mavjud emas', 'err');
      if (ownerTrainBtn) ownerTrainBtn.disabled = true;
      if (ownerResetBtn) ownerResetBtn.hidden = true;
      return;
    }
    if (o.enrolled) {
      setOwnerState('O‘rnatilgan ✓ — boshqa ovozlar e’tiborga olinmaydi', 'ok');
      if (ownerTrainBtn) { ownerTrainBtn.disabled = false; ownerTrainBtn.textContent = 'Qayta o‘rgatish (3 s)'; }
      if (ownerResetBtn) ownerResetBtn.hidden = false;
    } else {
      setOwnerState('O‘rnatilmagan — birinchi gap yoki yozuv orqali o‘rnatiladi', '');
      if (ownerTrainBtn) { ownerTrainBtn.disabled = false; ownerTrainBtn.textContent = 'Ovozimni yozib olish (3 s)'; }
      if (ownerResetBtn) ownerResetBtn.hidden = true;
    }
  }
  function loadOwnerStatus() {
    if (!CFG.owner) return;
    fetch(CFG.owner, { method: 'GET', credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(function (j) {
        if (!j || j.ok === false) return;
        state.owner.available = j.available !== false;
        state.owner.enrolled = !!j.enrolled;
        state.owner.loaded = true;
        updateOwnerUI();
      }).catch(function () {});
  }
  function verifySpeaker(blob) {
    if (!CFG.verify || !blob) return Promise.resolve({ match: true, available: false, skipped: true });
    var fd = new FormData();
    fd.append('file', blob, 'ovoz.wav');
    return fetch(CFG.verify, {
      method: 'POST', credentials: 'same-origin', headers: { 'Accept': 'application/json' }, body: fd
    }).then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(function (j) {
        if (j && j.available === false) return { match: true, available: false };
        if (!j || typeof j.match !== 'boolean') return { match: true, available: false };
        if (j.enrolled !== undefined) {
          state.owner.available = j.available !== false;
          state.owner.enrolled = !!j.enrolled;
          updateOwnerUI();
        }
        return j;
      }).catch(function () { return { match: true, available: false, error: true }; });
  }
  function verifyAndHandle(text, source, audio) {
    if (!audio) { handleTranscript(text, source); return; }
    var tok = ++state.verifyTok;
    setBusyUI(true);
    setStatus('Ovoz egasi tekshirilmoqda…');
    verifySpeaker(audio).then(function (v) {
      if (tok !== state.verifyTok) return;
      if (!state.session) { setBusyUI(false); return; }
      setBusyUI(false);
      if (v && v.match === false) {
        var tkey = normKey(text);
        var shortConfirm = !!(state.pendingActions && state.pendingActions.length &&
          (isConfirmPhrase(tkey) || isDenyPhrase(tkey)) && v.duration && v.duration < 0.85);
        resetTranscript(); renderPreview(null);
        if (shortConfirm) {
          setStatus('Tasdiq uchun «ha, tasdiqlayman» yoki «yo‘q, rad etaman» deb ayting', 'err');
          toast('Tasdiq uchun «ha, tasdiqlayman» yoki «yo‘q, rad etaman» deng', 3600);
        } else {
          setStatus('Boshqa ovoz e’tiborga olinmadi — davom eting', 'ok');
        }
        maybeRestart(200);
        return;
      }
      if (v && v.auto_enrolled) toast('Ovoz egasi sifatida saqlandi — boshqa ovozlar e’tiborga olinmaydi', 3000);
      handleTranscript(text, source);
    });
  }
  function uploadOwnerSample(wav) {
    var fd = new FormData();
    fd.append('file', wav, 'egasi.wav');
    fetch(String(CFG.owner || '/retail-admin/voice/owner').replace(/\/+$/, '') + '/enroll', {
      method: 'POST', credentials: 'same-origin', headers: { 'Accept': 'application/json' }, body: fd
    }).then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(function (j) {
        if (!j || j.ok === false || j.error) {
          state.owner.recording = false;
          setOwnerState((j && j.error) || 'O‘rgatib bo‘lmadi — qayta urining', 'err');
          return;
        }
        state.owner.available = j.available !== false;
        state.owner.enrolled = !!j.enrolled;
        state.owner.recording = false;
        updateOwnerUI();
        toast('Ovoz egasi saqlandi', 2600);
      }).catch(function () {
        state.owner.recording = false;
        setOwnerState('Aloqa xatosi — qayta urining', 'err');
      });
  }
  function recordOwnerSample() {
    if (state.owner.recording) return;
    var md = navigator.mediaDevices;
    if (!window.isSecureContext || !md || !md.getUserMedia || !window.MediaRecorder) {
      toast('Mikrofon uchun xavfsiz manzil va zamonaviy brauzer kerak', 2800);
      return;
    }
    if (state.listening || state.busy) stopListening();
    stopSpeakerMonitor();
    state.owner.recording = true;
    setOwnerState('Yozilmoqda (3 s): «Ha, tasdiqlayman, yo‘q»', '');
    md.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .then(function (stream) {
        var chunks = [], mr = null, type = '';
        var types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
        for (var i = 0; i < types.length; i++) {
          if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(types[i])) { type = types[i]; break; }
        }
        try { mr = type ? new MediaRecorder(stream, { mimeType: type }) : new MediaRecorder(stream); }
        catch (e) {
          try { stream.getTracks().forEach(function (t) { t.stop(); }); } catch (x) {}
          state.owner.recording = false;
          setOwnerState('Ovoz yozib bo‘lmadi — qayta urining', 'err');
          return;
        }
        mr.ondataavailable = function (ev) { if (ev.data && ev.data.size) chunks.push(ev.data); };
        mr.onstop = function () {
          try { stream.getTracks().forEach(function (t) { t.stop(); }); } catch (e) {}
          state.owner.recording = false;
          if (!chunks.length) { setOwnerState('Yozuv bo‘lmadi — qayta urining', 'err'); return; }
          setOwnerState('Ovoz tahlil qilinmoqda…', '');
          var blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
          toWav(blob).then(uploadOwnerSample).catch(function () { setOwnerState('Ovozni tayyorlab bo‘lmadi', 'err'); });
        };
        try { mr.start(200); } catch (e) {
          try { stream.getTracks().forEach(function (t) { t.stop(); }); } catch (x) {}
          state.owner.recording = false;
          setOwnerState('Ovoz yozib bo‘lmadi — qayta urining', 'err');
          return;
        }
        setTimeout(function () { try { if (mr.state !== 'inactive') mr.stop(); } catch (e) {} }, 3000);
      }).catch(function (err) {
        state.owner.recording = false;
        var n = (err && err.name) || '';
        setOwnerState(n === 'NotAllowedError' || n === 'SecurityError' ? 'Mikrofonga ruxsat berilmadi' : 'Mikrofon ochilmadi', 'err');
      });
  }
  function resetOwnerVoice() {
    if (!CFG.owner) return;
    fetch(CFG.owner, { method: 'DELETE', credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(function (j) {
        state.owner.enrolled = !!(j && j.enrolled);
        updateOwnerUI();
        toast('Ovoz egasi o‘chirildi', 2400);
      }).catch(function () { toast('O‘chirib bo‘lmadi', 2400); });
  }

  /* ---------- ovoz manbai: brauzer Streaming ---------- */
  function stopBrowser() {
    if (state.recognition) {
      var r = state.recognition;
      state.recognition = null;
      r.onstart = r.onresult = r.onerror = r.onend = r.onspeechend = null;
      try { r.abort(); } catch (e) {}
    }
  }
  function startBrowser(runId) {
    if (!Rec) { startServer(runId); return; }
    var r;
    try { r = new Rec(); } catch (e) { startServer(runId); return; }
    state.recognition = r;
    state.lastError = ''; state.fallbackTried = false;
    state.finalText = ''; state.interimText = ''; state.finalTimer = null;
    r.lang = langBrowser();
    r.continuous = false;
    r.interimResults = true;
    r.maxAlternatives = 3;
    state.engineUsed = 'browser';
    r.onstart = function () {
      if (runId !== state.runId) return;
      setBusyUI(false);
      setStatus('Tinglanmoqda… gapiring', 'ok');
      setListeningUI(true);
    };
    r.onresult = function (e) {
      if (runId !== state.runId) return;
      var interim = '', finals = '';
      for (var i = e.resultIndex; i < e.results.length; i++) {
        var res = e.results[i];
        var txt = '';
        try { txt = (res[0] && res[0].transcript) || ''; } catch (x) {}
        txt = cleanText(txt);
        if (!txt) continue;
        if (res.isFinal) finals += ' ' + txt; else interim += ' ' + txt;
      }
      if (finals) state.finalText = cleanText(state.finalText + ' ' + finals);
      state.interimText = cleanText(interim);
      state.speechPulse = Math.min(1, (state.speechPulse || 0) + 0.4);
      renderTranscript(state.finalText, state.interimText);
      var live = cleanText(state.finalText + ' ' + state.interimText);
      if (live) quickPreview(live);
      if (finals) {
        clearTimeout(state.finalTimer);
        state.finalTimer = setTimeout(function () {
          state.finalTimer = null;
          if (runId !== state.runId) return;
          var text = cleanText(state.finalText + ' ' + state.interimText);
          if (!text) return;
          finishRun(text, 'browser');
        }, 160);
      }
    };
    r.onerror = function (e) {
      if (runId !== state.runId) return;
      var code = (e && e.error) || '';
      // Brauzer tomonidan kutilmagan uzilish — tinglashni qayta tiklamaymiz, sessiyani o'chiramiz.
      if (code === 'aborted') {
        autoStopSilent('Ovozli boshqaruv o‘chirildi');
        return;
      }
      // Jimlik («no-speech») — qayta tiklanmaydi: ovozli boshqaruv avtomatik o'chadi.
      if (code === 'no-speech') {
        state.lastError = '';
        autoStopSilent('Jimlik — ovozli boshqaruv o‘chirildi');
        return;
      }
      state.lastError = code;
      if ((code === 'network' || code === 'service-not-allowed' || code === 'language-not-supported') &&
          settings.engine === 'auto' && !state.fallbackTried) {
        state.fallbackTried = true;
        stopBrowser();
        stopSpeakerMonitor();
        setListeningUI(false);
        toast('Brauzer tanishi ishlamadi — server orqali urinib ko‘ramiz');
        startServer(runId + 1, true);
        return;
      }
      stopBrowser();
      stopSpeakerMonitor();
      setBusyUI(false);
      setListeningUI(false);
      var msg = code === 'not-allowed' || code === 'service-not-allowed'
        ? 'Mikrofonga ruxsat berilmadi — brauzer manzil qatoridan ruxsat bering'
        : code === 'audio-capture' ? 'Mikrofon topilmadi — ulanganini tekshiring'
        : code === 'language-not-supported' ? 'Bu til brauzerda qo‘llanmaydi — Sozlamalarda «Server» ni tanlang'
        : 'Ovozni tanishda xato — qayta urinib ko‘ring';
      showError(msg);
      speak(msg);
    };
    r.onend = function () {
      if (runId !== state.runId) return;
      if (state.finalTimer) return;
      var text = cleanText(state.finalText + ' ' + state.interimText);
      if (text) { finishRun(text, 'browser'); return; }
      // Natija yo'q — jimlik/oraliq tugadi: qayta tiklamaymiz, avtomatik o'chiramiz.
      autoStopSilent('Jimlik — ovozli boshqaruv o‘chirildi');
    };
    var started = false;
    function beginBrowser() {
      if (started || runId !== state.runId) return;
      started = true;
      try {
        state.recognition = r;
        state.runId = runId;
        r.start();
        setBusyUI(true);
        setStatus('Mikrofon ochilmoqda…');
        setListeningUI(true);
      } catch (err) {
        stopBrowser();
        stopSpeakerMonitor();
        setBusyUI(false);
        setListeningUI(false);
        showError('Mikrofonni ochib bo‘lmadi — qayta urinib ko‘ring');
      }
    }
    // Avval ovoz egasi monitori ochiladi (bir marta ruxsat) — keyin tanish boshlanadi;
    // shunda birinchi qisqa gap ham audio bilan tekshiriladi.
    startSpeakerMonitor(runId).then(function () { beginBrowser(); });
  }

  /* ---------- ovoz manbai: server WAV ---------- */
  function stopServerResources() {
    if (state.raf) { cancelAnimationFrame(state.raf); state.raf = 0; }
    if (state.mr && state.mr.state !== 'inactive') { try { state.mr.stop(); } catch (e) {} }
    state.mr = null;
    if (state.stream) { try { state.stream.getTracks().forEach(function (t) { t.stop(); }); } catch (e) {} }
    state.stream = null;
    if (state.ac) { try { state.ac.close(); } catch (e) {} }
    state.ac = null; state.an = null;
    if (state.serverAbort) { try { state.serverAbort.abort(); } catch (e) {} }
    state.serverAbort = null;
  }
  function startServer(runId, autoFromFallback) {
    stopSpeakerMonitor();
    state.runId = runId;
    state.lastError = ''; state.fallbackTried = !!autoFromFallback;
    state.finalText = ''; state.interimText = ''; state.finalTimer = null;
    state.recChunks = []; state.recPeak = 0; state.recLoudAt = 0; state.recSpoke = false;
    state.recWant = ''; state.recSec = 0; state.recSmooth = 0; state.recBuf = null;
    state.engineUsed = 'server';
    var md = navigator.mediaDevices;
    if (!window.isSecureContext || !md || !md.getUserMedia) {
      setBusyUI(false); setListeningUI(false);
      showError('Ovoz faqat xavfsiz (https) manzilda ishlaydi');
      return;
    }
    if (!window.MediaRecorder) {
      setBusyUI(false); setListeningUI(false);
      showError('Brauzeringiz ovoz yozishni qo‘llamaydi — yangi brauzer oching');
      return;
    }
    setBusyUI(true);
    setStatus('Server tanishi — gapiring…');
    setListeningUI(true);
    state.recStart = performance.now();
    md.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .then(function (stream) {
        if (runId !== state.runId) { stream.getTracks().forEach(function (t) { t.stop(); }); return; }
        state.stream = stream;
        var types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'], type = '';
        for (var i = 0; i < types.length; i++) {
          if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(types[i])) { type = types[i]; break; }
        }
        try { state.mr = type ? new MediaRecorder(stream, { mimeType: type }) : new MediaRecorder(stream); }
        catch (e) { stopServerResources(); setListeningUI(false); showError('Ovoz yozib bo‘lmadi — qayta urinib ko‘ring'); return; }
        state.mr.ondataavailable = function (ev) { if (ev.data && ev.data.size) state.recChunks.push(ev.data); };
        state.mr.onstop = function () { serverStopped(runId); };
        try {
          var AC = window.AudioContext || window.webkitAudioContext;
          state.ac = new AC();
          state.an = state.ac.createAnalyser();
          state.an.fftSize = 1024;
          state.ac.createMediaStreamSource(stream).connect(state.an);
          state.recBuf = new Float32Array(state.an.fftSize);
        } catch (e) { state.an = null; state.ac = null; }
        try { state.mr.start(200); } catch (e) { stopServerResources(); setListeningUI(false); showError('Ovoz yozib bo‘lmadi'); return; }
        setBusyUI(false);
        setStatus('Server tanishi — gapiring…', 'ok');
        serverTick(runId);
      })
      .catch(function (err) {
        if (runId !== state.runId) return;
        stopServerResources(); setListeningUI(false); setBusyUI(false);
        var n = (err && err.name) || '';
        var msg = n === 'NotAllowedError' || n === 'SecurityError'
          ? 'Mikrofonga ruxsat berilmadi — manzil qatoridagi 🔒 dan ruxsat bering'
          : n === 'NotFoundError' || n === 'OverconstrainedError'
            ? 'Mikrofon topilmadi — ulanganini tekshiring'
            : n === 'NotReadableError' || n === 'AbortError'
              ? 'Mikrofon boshqa dasturda band'
              : 'Mikrofonni ochib bo‘lmadi';
        showError(msg);
      });
  }
  function serverTick(runId) {
    if (runId !== state.runId || !state.mr) return;
    var now = performance.now();
    var sec = Math.max(0, (now - state.recStart) / 1000);
    state.recSec = sec;
    if (timerEl) timerEl.textContent = fmtTime(sec);
    var level = 0;
    if (state.an && state.recBuf && state.an.getFloatTimeDomainData) {
      state.an.getFloatTimeDomainData(state.recBuf);
      var sum = 0, pk = 0;
      for (var i = 0; i < state.recBuf.length; i++) {
        var v = state.recBuf[i]; sum += v * v; if (v > pk) pk = v; else if (-v > pk) pk = -v;
      }
      level = Math.sqrt(sum / state.recBuf.length);
      if (pk > state.recPeak) state.recPeak = pk;
      state.recSmooth = state.recSmooth * 0.62 + Math.min(1, level * 8) * 0.38;
    }
    if (level > 0.025) { state.recSpoke = true; state.recLoudAt = now; }
    if (state.recSpoke && state.recLoudAt && now - state.recLoudAt > 1050) { stopServerSend(runId); return; }
    if (!state.recSpoke && sec > 4.5) {
      if (state.session || settings.continuous) { autoStopSilent('Jimlik — ovozli boshqaruv o‘chirildi'); return; }
      stopServerSend(runId); return;
    }
    if (sec >= MAX_SERVER_SECONDS) { stopServerSend(runId); return; }
    state.raf = requestAnimationFrame(function () { serverTick(runId); });
  }
  function stopServerSend(runId) {
    if (runId !== state.runId) return;
    if (state.raf) { cancelAnimationFrame(state.raf); state.raf = 0; }
    state.recWant = 'send';
    state.recSec = Math.max(0, (performance.now() - state.recStart) / 1000);
    setBusyUI(true);
    setStatus('Ovoz matnga aylanmoqda…');
    try { if (state.mr && state.mr.state !== 'inactive') state.mr.stop(); else serverStopped(runId); }
    catch (e) { serverStopped(runId); }
  }
  function serverStopped(runId) {
    if (runId !== state.runId) return;
    if (state.recWant !== 'send') {
      // MediaRecorder kutilmaganda to'xtadi — qayta tiklamaymiz, sessiyani o'chiramiz.
      stopServerResources();
      if (state.session || settings.continuous) autoStopSilent('Ovozli boshqaruv o‘chirildi');
      return;
    }
    var chunks = state.recChunks || []; state.recChunks = [];
    var sec = state.recSec || 0;
    var mime = (state.mr && state.mr.mimeType) || 'audio/webm';
    stopServerResources();
    if (sec < 0.45) {
      setBusyUI(false); setListeningUI(false);
      if (state.session || settings.continuous) { autoStopSilent('Jimlik — ovozli boshqaruv o‘chirildi'); return; }
      showError('Juda qisqa — mikrofonni bosib, buyruqni ayting'); return;
    }
    if (state.recPeak < 0.008) {
      setBusyUI(false); setListeningUI(false);
      if (state.session || settings.continuous) { autoStopSilent('Jimlik — ovozli boshqaruv o‘chirildi'); return; }
      showError(state.recPeak > 0 ? 'Ovoz eshitilmadi — mikrofon ulanganini tekshiring'
                                  : 'Ovoz eshitilmadi — qayta urinib ko‘ring'); return;
    }
    var blob = new Blob(chunks, { type: mime });
    toWav(blob).then(function (wav) { uploadServerAudio(wav, runId); })
      .catch(function () {
        setBusyUI(false); setListeningUI(false);
        if (state.session || settings.continuous) {
          autoStopSilent('Ovozni tayyorlab bo‘lmadi — ovozli boshqaruv o‘chirildi');
          return;
        }
        showError('Ovozni tayyorlab bo‘lmadi — qayta urinib ko‘ring');
      });
  }
  function toWav(blob) {
    var AC = window.AudioContext || window.webkitAudioContext;
    var OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    return blob.arrayBuffer().then(function (buf) {
      var ctx = new AC();
      return new Promise(function (ok, no) { ctx.decodeAudioData(buf, ok, no); })
        .then(function (audio) { try { ctx.close(); } catch (e) {} return audio; }, function (err) { try { ctx.close(); } catch (e) {} throw err; });
    }).then(function (audio) {
      var frames = Math.max(1, Math.ceil(audio.duration * MIC_RATE));
      var off = new OAC(1, frames, MIC_RATE), src = off.createBufferSource();
      src.buffer = audio; src.connect(off.destination); src.start(0);
      return off.startRendering();
    }).then(function (out) { return wavBlob(out.getChannelData(0), MIC_RATE); });
  }
  function wavBlob(data, rate) {
    var n = data.length, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
    function str(o, s) { for (var i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); }
    str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVE'); str(12, 'fmt '); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
    for (var i = 0, o = 44; i < n; i++, o += 2) {
      var s = Math.max(-1, Math.min(1, data[i]));
      v.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return new Blob([buf], { type: 'audio/wav' });
  }
  function uploadServerAudio(blob, runId) {
    if (runId !== state.runId) return;
    var verifyP = verifySpeaker(blob);
    var fd = new FormData();
    fd.append('file', blob, 'buyruq.wav');
    fd.append('lang', langServer());
    state.serverAbort = window.AbortController ? new AbortController() : null;
    fetch(CFG.transcribe, {
      method: 'POST', credentials: 'same-origin', headers: { 'Accept': 'application/json' },
      body: fd, signal: state.serverAbort ? state.serverAbort.signal : undefined
    }).then(function (r) {
      return r.json().catch(function () { return { error: 'Server xatosi (' + r.status + ')' }; });
    }).then(function (j) {
      state.serverAbort = null;
      if (runId !== state.runId) return;
      if (j.error) {
        setBusyUI(false); setListeningUI(false);
        showError(j.error + (j.code === 'VOICE_OFF' || j.error.indexOf('o‘chirilgan') >= 0 ? ' — Sozlamalarda «Brauzer» ni tanlang.' : ''));
        return;
      }
      var text = cleanText(j.text || '');
      if (!text) {
        setBusyUI(false); setListeningUI(false);
        if (state.session || settings.continuous) {
          autoStopSilent('Ovozda buyruq aniqlanmadi — ovozli boshqaruv o‘chirildi');
          return;
        }
        showError('Ovozda buyruq aniqlanmadi — qayta urinib ko‘ring'); return;
      }
      return verifyP.then(function (v) {
        if (runId !== state.runId) return;
        if (v && v.match === false) {
          setBusyUI(false);
          resetTranscript(); renderPreview(null);
          setStatus('Boshqa ovoz e’tiborga olinmadi — davom eting', 'ok');
          maybeRestart(160);
          return;
        }
        if (v && v.auto_enrolled) toast('Ovoz egasi sifatida saqlandi — boshqa ovozlar e’tiborga olinmaydi', 3000);
        finishRun(text, 'server', blob);
      });
    }).catch(function (err) {
      state.serverAbort = null;
      if (runId !== state.runId) return;
      setBusyUI(false); setListeningUI(false);
      if (err && err.name === 'AbortError') return;
      showError('Aloqa xatosi — qayta urinib ko‘ring');
    });
  }

  /* ---------- umumiy hayot tsikli ---------- */
  function stopActive() {
    clearTimeout(state.finalTimer); state.finalTimer = null;
    stopBrowser();
    stopServerResources();
    stopSpeakerMonitor();
  }
  function stopListening(silent) {
    state.runId += 1;
    state.verifyTok += 1;
    if (state.restartTimer) { clearTimeout(state.restartTimer); state.restartTimer = 0; }
    clearTimeout(state.followTimer);
    stopActive();
    setBusyUI(false);
    setListeningUI(false);
    if (!silent) setStatus('To‘xtatildi');
  }
  function finishRun(text, source, audioBlob) {
    var audio = audioBlob || null;
    if (!audio && source === 'browser') {
      try { audio = collectSpeakerWav(); } catch (e) { audio = null; }
    }
    state.runId += 1;
    stopActive();
    setBusyUI(false);
    setListeningUI(false);
    renderTranscript(text, '');
    verifyAndHandle(text, source, audio);
  }
  function autoStopSilent(message) {
    if (state.restartTimer) { clearTimeout(state.restartTimer); state.restartTimer = 0; }
    if (state.session) {
      stopSession();
    } else {
      stopListening(true);
      setListeningUI(false);
      setStatus(message || 'Jimlik — o‘chirildi');
    }
    if (message) toast(message, 2400);
  }
  function maybeRestart(delay) {
    if (!state.session && !settings.continuous) return;
    if (state.navigating || state.aiBusy || state.busy || state.speaking) return;
    if (!state.session && document.querySelector('dialog[open]')) return;
    if (state.restartTimer) { clearTimeout(state.restartTimer); state.restartTimer = 0; }
    state.restartTimer = setTimeout(function () {
      state.restartTimer = 0;
      if (!state.session && !settings.continuous) return;
      if (state.navigating || state.aiBusy || state.busy || state.speaking) return;
      if (!state.session && document.querySelector('dialog[open]')) return;
      // Osilib qolgan eski nutq manbasi bo'lsa startListening uni stopActive() da tozalaydi.
      if (state.listening) setListeningUI(false);
      setBusyUI(false);
      startListening(true);
    }, typeof delay === 'number' ? delay : 260);
  }
  function chooseEngine() {
    if (settings.engine === 'browser') return Rec ? 'browser' : 'server';
    if (settings.engine === 'server') return 'server';
    return Rec ? 'browser' : 'server';
  }
  function startListening(restart) {
    if (state.restartTimer) { clearTimeout(state.restartTimer); state.restartTimer = 0; }
    if (state.listening || state.aiBusy || state.speaking) return;
    if (!state.session) { startSession(true); return; }
    stopBargeVoice();
    if (!restart) { resetTranscript(); renderPreview(null); }
    state.choices = [];
    state.speechPulse = 0;
    var engine = chooseEngine();
    state.runId += 1;
    stopActive();
    setBusyUI(false);
    state.recStart = performance.now();
    setListeningUI(true);
    ensureMotion();
    if (engine === 'browser') {
      setStatus('Mikrofon ochilmoqda…');
      startBrowser(state.runId);
    } else {
      setStatus('Server tanishi — gapiring…');
      startServer(state.runId);
    }
  }
  function showError(msg) {
    renderPreview({ intent: 'UNKNOWN', title: msg, sub: 'Qayta urinish uchun mikrofonni bosing yoki «Yordam» ni oching.' });
    preview.className = 'vc-preview preview-error';
    setOverlayAnswer(msg, 'err');
    setStatus(msg, 'err');
    toast(msg, 3200);
  }
  function stopCommand() {
    // Matn o'qilayotgan paytda "to'xta" (tugma yoki ovoz buyrug'i) — gapirish darhol to'xtaydi
    // va sessiya yopilmaydi: mikrofon yangi gapni tinglashga o'tadi (barge-in).
    if (state.speaking) {
      clearTimeout(state.followTimer);
      if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
      stopSpeaking();
      setBusyUI(false);
      resetCaption(true);
      setOverlayAnswer('');
      state.muted = false;
      if (!state.session) { startSession(true); return; }
      setStatus('Tinglanmoqda… gapiring', 'ok');
      startListening(true);
      return;
    }
    if (state.session) { stopSession(); return; }
    startSession(false);
  }
  function toggleFromFab() { stopCommand(); }

  /* ---------- matn → buyruq ---------- */
  var SELECT_WORDS = {
    '1': 0, 'bir': 0, 'birinchi': 0, 'one': 0, 'первый': 0, 'первая': 0, 'birinchi': 0,
    '2': 1, 'ikki': 1, 'ikkinchi': 1, 'two': 1, 'второй': 1, 'вторая': 1,
    '3': 2, 'uch': 2, 'uchinchi': 2, 'three': 2, 'третий': 2, 'третья': 2,
    '4': 3, 'tort': 3, "to'rt": 3, 'tortinchi': 3, "to'rtinchi": 3, 'four': 3, 'четвертый': 3,
    '5': 4, 'besh': 4, 'beshinchi': 4, 'five': 4, 'пятый': 4,
    'ha': 0, 'bajar': 0, 'bajaring': 0, 'ok': 0, 'okay': 0, 'yes': 0, 'да': 0, 'давай': 0
  };
  function selectionIndex(text) {
    var t = normKey(text);
    if (!t) return -1;
    var toks = t.split(' ');
    if (toks.length === 1 && Object.prototype.hasOwnProperty.call(SELECT_WORDS, toks[0])) return SELECT_WORDS[toks[0]];
    if (toks.length <= 2) {
      for (var i = 0; i < toks.length; i++) {
        if (Object.prototype.hasOwnProperty.call(SELECT_WORDS, toks[i])) return SELECT_WORDS[toks[i]];
      }
    }
    return -1;
  }
  function selectChoice(idx) {
    var item = state.choices[idx];
    if (!item) return;
    var action = item.action || item;
    state.choices = [];
    if (state.open || state.session) {
      renderTranscript(item.label || action.message || '', '');
    }
    executeAction(action);
    if (state.session && !state.navigating) maybeRestart();
  }
  function parseCommand(text) {
    return fetch(CFG.parse, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
      body: JSON.stringify({
        text: text, page: location.pathname, title: document.title,
        sections: loadSections(), locale: settings.lang
      })
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }
  /* ---------- jonli AI suhbati (MX Agent) — mavjud `/ai/send` oqimi; ovoz esa Gapiring v2 (zaxira: brauzer ovozi) ---------- */
  function aiEl(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function aiScroll() { if (aiLog) aiLog.scrollTop = aiLog.scrollHeight; }
  function logUser(text) {
    setHudLine(text);
    setOverlayAnswer('');
    if (!state.aiOn) return;
    if (aiLog) { aiLog.appendChild(aiEl('div', 'vc-ai-msg user', cleanText(text))); aiScroll(); }
  }
  function appendAssistantLine(text) {
    if (!state.aiOn) return null;
    var el = null;
    if (aiLog) {
      el = aiEl('div', 'vc-ai-msg assistant', String(text || ''));
      aiLog.appendChild(el); aiScroll();
    }
    if (!settings.speak) setOverlayAnswer(String(text || ''));
    return el;
  }
  function appendErrorLine(text) {
    setOverlayAnswer(cleanText(text), 'err');
    if (!state.aiOn || !aiLog) return;
    aiLog.appendChild(aiEl('div', 'vc-ai-msg error', cleanText(text)));
    aiScroll();
  }
  function appendSystemLine(text) {
    if (!state.aiOn || !aiLog) return;
    aiLog.appendChild(aiEl('div', 'vc-ai-msg system', cleanText(text)));
    aiScroll();
  }
  function appendStepLine(text, bad) {
    if (!state.aiOn || !aiLog) return;
    aiLog.appendChild(aiEl('div', 'vc-ai-step' + (bad ? ' bad' : ''), cleanText(text)));
    aiScroll();
  }
  function setAiActivity(text) {
    box.classList.toggle('vc-thinking', !!text);
    box.classList.toggle('vc-ai-busy', !!text);
    if (!aiActivity) return;
    if (!text) { aiActivity.hidden = true; return; }
    aiActivityText.textContent = text;
    aiActivity.hidden = false;
  }
  function updateAiChatLabel() {
    if (aiChatEl) aiChatEl.textContent = state.chatId ? ('Suhbat #' + state.chatId) : 'MX Agent';
  }
  function actionStatusText(st) {
    return st === 'PENDING' ? 'Tasdiq kutilmoqda' : st === 'DONE' ? 'Bajarildi' :
      st === 'FAILED' ? 'Bajarilmadi' : st === 'REJECTED' ? 'Rad etildi' : st === 'UNDONE' ? 'Orqaga qaytarildi' : String(st || '');
  }
  function buildVoiceActionCard(ev, st, compact) {
    var card = aiEl('div', 'vc-ai-act ' + (st === 'PENDING' ? 'pending' : (st === 'DONE' ? 'done' : (st === 'FAILED' ? 'fail' : ''))));
    card.setAttribute('data-vc-act', String(ev.id));
    var title = 'Amal: ' + (ev.title || ev.kind || ('#' + ev.id));
    card.appendChild(aiEl('div', 'vc-ai-act-t', title));
    card.appendChild(aiEl('div', 'vc-ai-act-s', actionStatusText(st)));
    if (ev.result) {
      var r = ev.result;
      var txt = r.ok ? (r.message || (r.rows_affected != null ? r.rows_affected + ' ta qator o‘zgardi' : 'Bajarildi')) : (r.error || 'Xato');
      card.appendChild(aiEl('div', 'vc-ai-act-s', (r.ok ? '✓ ' : '✕ ') + txt));
    }
    if (st === 'PENDING') {
      if (!compact) card.appendChild(aiEl('div', 'vc-ai-act-s', 'Tasdiqlamaguningizcha hech narsa o‘zgarmaydi. «Ha» yoki «yo‘q» deng.'));
      var bar = aiEl('div', 'vc-ai-act-b');
      var no = aiEl('button', 'no', 'Rad etish'); no.type = 'button';
      var yes = aiEl('button', 'yes', 'Tasdiqlash'); yes.type = 'button';
      no.addEventListener('click', function () { decideVoiceAction(ev.id, false, 'Rad etish'); });
      yes.addEventListener('click', function () { decideVoiceAction(ev.id, true, 'Tasdiqlash'); });
      bar.appendChild(no); bar.appendChild(yes); card.appendChild(bar);
    }
    return card;
  }
  function renderVoiceActionCard(ev) {
    if (!ev || ev.id == null) return;
    var st = String(ev.status || 'PENDING');
    if (state.aiOn && aiLog) {
      var old = aiLog.querySelector('[data-vc-act="' + ev.id + '"]');
      var card = buildVoiceActionCard(ev, st, false);
      if (old) old.replaceWith(card); else aiLog.appendChild(card);
      aiScroll();
    }
    if (overlayActions) {
      var oCard = overlayActions.querySelector('.vc-ai-act[data-vc-act="' + ev.id + '"]');
      if (st === 'PENDING') {
        var fresh = buildVoiceActionCard(ev, st, true);
        if (oCard) oCard.replaceWith(fresh); else overlayActions.appendChild(fresh);
        overlayActions.hidden = false;
        setOverlayMeta('Tasdiq kutilmoqda — «Ha» yoki «yo‘q» deng');
        syncOverlay();
      } else if (oCard) {
        oCard.remove();
        if (!overlayActions.children.length) overlayActions.hidden = true;
        syncOverlay();
      }
    }
  }
  function refreshAfterAiAction() {
    try {
      if (typeof window.mxReloadList === 'function') window.mxReloadList();
      else if (document.getElementById('inf-more')) document.getElementById('inf-more').dispatchEvent(new CustomEvent('mxs:reload'));
    } catch (e) {}
    toast('Amal bajarildi — sahifadagi ma’lumot yangilanadi', 3600);
  }
  function currentPageContext() {
    var p = location.pathname || '';
    if (!(p === '/retail-admin' || p.indexOf('/retail-admin/') === 0)) return null;
    if (p.indexOf('/retail-admin/ai') === 0 || p.indexOf('/retail-admin/voice') === 0) return null;
    var h = document.querySelector('#main-content h1, #main-content h2, #ui-page-title, .ui-hero h2, main h1, h1');
    var heading = cleanText((h && h.textContent) || document.title || '').slice(0, 160);
    var ref = { kind: 'page', page: p + (location.search || '') };
    if (heading) ref.heading = heading;
    return ref;
  }
  function visibleFields(root) {
    if (!root || !root.querySelectorAll) return '';
    var out = [], nodes = root.querySelectorAll('input, select, textarea');
    for (var i = 0; i < nodes.length && out.length < 12; i++) {
      var el = nodes[i], type = String(el.type || '').toLowerCase();
      if (el.disabled || type === 'hidden' || type === 'password' || type === 'file' || type === 'submit' || type === 'button') continue;
      var name = String(el.name || el.id || el.getAttribute('aria-label') || '').trim();
      if (!name || /(token|pass|parol|secret|sig|otp|api.?key|auth|cookie|session)/i.test(name)) continue;
      if (el.getAttribute('aria-hidden') === 'true') continue;
      var val = (type === 'checkbox' || type === 'radio') ? (el.checked ? 'ha' : 'yoq') :
        (el.tagName === 'SELECT' && el.selectedIndex >= 0 ? String(el.options[el.selectedIndex].text || el.value || '') : String(el.value || ''));
      val = cleanText(val);
      if (!val) continue;
      out.push(name + '=' + val.slice(0, 80));
    }
    return out.join('; ');
  }
  function collectPageView() {
    var p = location.pathname || '';
    if (!(p === '/retail-admin' || p.indexOf('/retail-admin/') === 0)) return '';
    if (p.indexOf('/retail-admin/ai') === 0 || p.indexOf('/retail-admin/voice') === 0) return '';
    try {
      var parts = [];
      var head = document.querySelector('#main-content h1, #main-content h2, #ui-page-title, .ui-hero h2, main h1, h1');
      if (head) {
        var ht = cleanText(head.textContent || '');
        if (ht) parts.push('Sarlavha: ' + ht.slice(0, 180));
      }
      var dialogs = document.querySelectorAll('dialog[open]');
      for (var i = 0; i < dialogs.length && i < 3; i++) {
        var dt = cleanText(dialogs[i].innerText || dialogs[i].textContent || '');
        if (dt) parts.push('Ochiq oyna: ' + dt.slice(0, 1000));
        var df = visibleFields(dialogs[i]);
        if (df) parts.push('Oynadagi maydonlar: ' + df.slice(0, 600));
      }
      var main = document.getElementById('main-content') || document.querySelector('main') || document.body;
      var text = main ? cleanText(main.innerText || main.textContent || '') : '';
      if (text) parts.push('Sahifa matni: ' + text.slice(0, 2200));
      var fields = visibleFields(main);
      if (fields) parts.push('Sahifadagi maydonlar: ' + fields.slice(0, 700));
      return parts.join('\n').slice(0, 4000);
    } catch (e) { return ''; }
  }
  function looksLikeQuestion(text) {
    var raw = String(text || '');
    if (/[?]/.test(raw)) return true;
    var lower = raw.toLowerCase();
    // Ruscha savol so'zlari (kirillcha, normKey dan oldin)
    if (/(^|[^а-яё])(сколько|как|кто|что|где|когда|почему|зачем|какой|какая|какие|какое|чем|можно|ли|связан[а-яё]*|связаться|подключ[а-яё]*|работает|расскажи|покажи|отч[её]т)([^а-яё]|$)/.test(lower)) return true;
    var t = normKey(raw);
    if (!t) return false;
    var words = t.split(' ');
    var markers = {
      qancha: 1, nechta: 1, necha: 1, qanday: 1, qanaqa: 1, nima: 1, nimada: 1, nimani: 1, nimaga: 1, nimalar: 1,
      kim: 1, kimlar: 1, qayerda: 1, qayerga: 1, qayerdan: 1, qachon: 1, nega: 1, nimauchun: 1, bormi: 1, yoqmi: 1,
      buldimi: 1, kerakmi: 1, mumkinmi: 1, qaysi: 1, tushuntir: 1, tushuntirib: 1, tahlil: 1, solishtir: 1,
      hisobot: 1, aytib: 1, ber: 1,
      // «-mi» tushib qolsa ham savolni aniqlash (masalan «bog'lana olasan»)
      boglan: 1, boglana: 1, boglanish: 1, ulan: 1, ulana: 1, ulanish: 1,
      olasan: 1, olasiz: 1, olaman: 1, mumkin: 1, ishlaydi: 1, ishlayapti: 1,
      bilasan: 1, bilasiz: 1, tushunasan: 1, tushunasiz: 1,
      what: 1, how: 1, why: 1, when: 1, where: 1, which: 1, who: 1, whom: 1,
      can: 1, could: 1, do: 1, does: 1, did: 1, is: 1, are: 1, am: 1, was: 1, were: 1,
      will: 1, would: 1, should: 1, may: 1, might: 1, have: 1, has: 1, had: 1
    };
    var notQuestionMi = { bolimi: 1, hajmi: 1, qismi: 1, ismi: 1, rasmi: 1, hukmi: 1, ilmi: 1, tuzumi: 1 };
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (!w) continue;
      if (markers[w]) return true;
      // O'zbekcha so'roq qo'shimchasi: bormi, kerakmi, olasanmi, bog'lanasizmi, ishlaydimi...
      // «bo'limi», «hajmi», «rasmi» kabi ot shakllari savol emas.
      if (w.length >= 3 && /mi$/.test(w) && !notQuestionMi[w]) return true;
    }
    return false;
  }
  function isConfirmPhrase(t) {
    if (/^(ha|xa|bajar|bajaring|tasdiqla|tasdiqlash|mayli|ok|okay|yes|да|давай|подтверждаю|подтверди)(\s+(ha|bajar|tasdiqla|ok|yes))?$/.test(t)) return true;
    // Qisqa «ha» ovozi ishonchli tekshirilmasa — egasi uzunroq tasdiq iborasini aytishi mumkin
    return /^(ha|xa|yes|ok|okay|mayli|bajar|bajaring|tasdiqla|tasdiqlash|да|подтверждаю|подтверди)\s+(tasdiqlayman|tasdiqlash|bajaraman|bajaring|qilaman|qiling|mayli|ha|ok|yes|да|подтверждаю|bajar|tasdiqla)(\s+(ha|ok|yes|да))?$/.test(t);
  }
  function isDenyPhrase(t) {
    if (/^(yoq|yok|rad|rad et|bekor|bekor qil|kerak emas|no|нет|отмена|отмени|не надо)(\s+(et|qil))?$/.test(t)) return true;
    return /^(yoq|yok|no|нет|rad)\s+(rad etaman|rad et|etaman|qilaman|qil|kerak emas)(\s+(et|qil))?$/.test(t);
  }
  function scheduleFollowUp() {
    if (!state.session || state.aiBusy) return;
    if (state.muted || state.listening || state.busy || state.speaking) return;
    clearTimeout(state.followTimer);
    state.followTimer = setTimeout(function () {
      if (!state.session || state.aiBusy) return;
      if (state.muted || state.listening || state.busy || state.speaking) return;
      startListening(true);
    }, 260);
  }
  function finishAiTurn(token) {
    if (token !== state.aiTok || !state.aiBusy) return;
    state.aiBusy = false;
    state.aiAbort = null;
    setBusyUI(false); setAiActivity('');
    var finalText = cleanText(state.aiFinal || state.aiRaw);
    var pending = !!(state.pendingActions && state.pendingActions.length);
    var prompt = pending ? 'Tasdiq kutayotgan amal bor. «Ha» yoki «yo‘q» deng.' : '';
    if (finalText && state.chatId && responseNeedsChat(finalText)) {
      // Uzun / kodli / jadvalli javob faqat to‘liq chatda ko‘rinadi — MX Agent chatiga yo‘naltiramiz
      appendAssistantLine(finalText);
      var handoffId = state.chatId;
      setTimeout(function () { handoffToMxChat('', handoffId); }, 70);
      return;
    }
    if (finalText) {
      if (!state.aiAnswerEl) state.aiAnswerEl = appendAssistantLine(finalText);
      else state.aiAnswerEl.textContent = finalText;
      if (!state.aiError) {
        if (prompt) {
          appendAssistantLine(prompt);
          if (!settings.speak) setOverlayAnswer(finalText + '\n' + prompt);
          speak(finalText + ' ' + prompt, true);
        } else {
          if (!settings.speak) setOverlayAnswer(finalText);
          speak(finalText, true);
        }
        return;
      }
    }
    if (prompt) {
      appendAssistantLine(prompt);
      if (!settings.speak) setOverlayAnswer(prompt);
      speak(prompt, true);
      return;
    }
    if (state.aiError) { speak(state.aiError, true); return; }
    scheduleFollowUp();
  }
  function handleAiEvent(ev, token) {
    if (!ev || !ev.type || token !== state.aiTok) return;
    if (ev.type === 'chat') {
      if (ev.chat_id) { state.chatId = ev.chat_id; ssSet('mx-voice-chat', ev.chat_id); updateAiChatLabel(); }
    } else if (ev.type === 'thinking') {
      setAiActivity('O‘ylayapman…');
    } else if (ev.type === 'delta') {
      state.aiRaw += ev.text || '';
      if (!state.aiAnswerEl) state.aiAnswerEl = appendAssistantLine(state.aiRaw);
      else { state.aiAnswerEl.textContent = state.aiRaw; aiScroll(); }
      if (!settings.speak) setOverlayAnswer(state.aiRaw);
      setAiActivity('Javob yozilmoqda…');
    } else if (ev.type === 'delta_end') {
      if (state.aiAnswerEl && !cleanText(state.aiAnswerEl.textContent)) { state.aiAnswerEl.remove(); state.aiAnswerEl = null; }
    } else if (ev.type === 'assistant') {
      if (ev.text) {
        if (!state.aiAnswerEl || ev.text.length >= state.aiRaw.length) {
          state.aiFinal = ev.text;
          if (state.aiAnswerEl) state.aiAnswerEl.textContent = ev.text;
          else state.aiAnswerEl = appendAssistantLine(ev.text);
        }
      }
      if (ev.error) { state.aiError = cleanText(ev.error); appendErrorLine(state.aiError); toast(state.aiError, 4200); }
      setAiActivity('');
    } else if (ev.type === 'step') {
      appendStepLine(ev.summary || ev.tool || 'Amal bajarildi', ev.error);
      setAiActivity('');
    } else if (ev.type === 'action') {
      renderVoiceActionCard(ev);
      if (ev.status === 'PENDING') {
        if (!state.pendingActions.some(function (a) { return a.id === ev.id; })) state.pendingActions.push({ id: ev.id, title: ev.title || '' });
        setAiActivity('Tasdiq kutilmoqda');
      } else {
        state.pendingActions = state.pendingActions.filter(function (a) { return a.id !== ev.id; });
        if (ev.status === 'DONE') refreshAfterAiAction();
        setAiActivity('');
      }
    } else if (ev.type === 'error') {
      state.aiError = cleanText(ev.message) || 'Xato';
      appendErrorLine(state.aiError); toast(state.aiError, 4200);
      setAiActivity('');
    } else if (ev.type === 'done') {
      if (ev.title && aiChatEl && state.chatId) updateAiChatLabel();
      finishAiTurn(token);
    }
  }
  function streamVoiceAi(url, body, token) {
    var ctrl = window.AbortController ? new AbortController() : null;
    state.aiAbort = ctrl;
    fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/x-ndjson' },
      body: JSON.stringify(body), signal: ctrl ? ctrl.signal : undefined
    }).then(function (resp) {
      if (!resp.ok || !resp.body || (resp.headers.get('content-type') || '').indexOf('ndjson') < 0) {
        return resp.json().catch(function () { return {}; }).then(function (j) {
          throw new Error(j.error || ('Server xatosi (' + resp.status + ')'));
        });
      }
      var reader = resp.body.getReader(), dec = new TextDecoder(), buf = '';
      function pump() {
        return reader.read().then(function (res) {
          if (token !== state.aiTok) return;
          if (res.done) {
            if (buf.trim()) { try { handleAiEvent(JSON.parse(buf), token); } catch (e) {} }
            finishAiTurn(token);
            return;
          }
          buf += dec.decode(res.value, { stream: true });
          var lines = buf.split('\n'); buf = lines.pop();
          lines.forEach(function (line) { if (line.trim()) { try { handleAiEvent(JSON.parse(line), token); } catch (e) {} } });
          return pump();
        });
      }
      return pump();
    }).catch(function (err) {
      if (err && err.name === 'AbortError') return;
      if (token !== state.aiTok) return;
      var msg = cleanText(err && err.message) || 'Aloqa uzildi — qayta urinib ko‘ring';
      state.aiError = msg;
      appendErrorLine(msg); toast(msg, 4200);
      finishAiTurn(token);
    });
  }
  function sendAiTurn(text) {
    if (!state.aiOn || !settings.chat || state.aiBusy) return;
    text = cleanText(text);
    if (!text) return;
    stopListening(); stopSpeaking();
    state.aiTok += 1;
    var token = state.aiTok;
    state.aiBusy = true; state.aiRaw = ''; state.aiFinal = ''; state.aiError = '';
    state.aiAnswerEl = null; state.pendingActions = [];
    setBusyUI(true);
    logUser(text);
    setAiActivity('O‘ylayapman…'); setStatus('O‘ylayapman…', 'ok');
    var body = { text: text, voice: true };
    if (state.chatId) body.chat_id = state.chatId;
    var ctxRef = currentPageContext();
    if (ctxRef) body.context = ctxRef;
    var pv = collectPageView();
    if (pv) body.page_view = pv;
    streamVoiceAi(CFG.send || '/retail-admin/ai/send', body, token);
  }
  function decideVoiceAction(actionId, approve, spoken) {
    if (!state.aiOn || state.aiBusy || !state.chatId) { toast('Tasdiqlash uchun suhbat topilmadi'); return; }
    stopListening(); stopSpeaking();
    state.aiTok += 1;
    var token = state.aiTok;
    state.aiBusy = true; state.aiRaw = ''; state.aiFinal = ''; state.aiError = ''; state.aiAnswerEl = null;
    setBusyUI(true);
    if (spoken) logUser(spoken);
    appendSystemLine(approve ? 'Amal tasdiqlanmoqda…' : 'Amal rad etilmoqda…');
    setAiActivity(approve ? 'Bajarilmoqda…' : 'Rad etilmoqda…');
    setStatus(approve ? 'Bajarilmoqda…' : 'Rad etilmoqda…', 'ok');
    var url = String(CFG.decide || '/retail-admin/ai/actions/').replace(/\/*$/, '/') + actionId + '/decide';
    var body = { chat_id: state.chatId, approve: !!approve };
    streamVoiceAi(url, body, token);
  }
  function clearAiConversation() {
    state.chatId = null; ssSet('mx-voice-chat', '');
    state.pendingActions = []; state.aiTok += 1; state.aiBusy = false;
    state.aiRaw = ''; state.aiFinal = ''; state.aiError = ''; state.aiAnswerEl = null;
    if (aiLog) aiLog.textContent = '';
    setAiActivity(''); setBusyUI(false);
    stopSpeaking();
    updateAiChatLabel();
    clearOverlay();
    setStatus('Yangi suhbat — gapiring');
  }

  /* ---------- yozish / ko'rsatish / tushuntirish so'ralsa — MX Agent chatiga yo'naltirish ---------- */
  var MX_CHAT_WORDS = {
    yoz: 1, yozib: 1, yozing: 1, yozmoq: 1, kod: 1, kodini: 1, kodlar: 1, kodni: 1, dastur: 1, dasturni: 1, dasturini: 1,
    app: 1, appni: 1, applar: 1, ilova: 1, ilovani: 1, sayt: 1, skript: 1, script: 1, html: 1, css: 1, javascript: 1,
    funksiya: 1, jadval: 1, jadvalni: 1, royxat: 1, royxatni: 1, matn: 1, xat: 1, ariza: 1, shablon: 1,
    korsat: 1, korsatib: 1, chiz: 1, diagramma: 1, tushuntir: 1, tushuntirib: 1, batafsil: 1, yoriqnoma: 1,
    misol: 1, namuna: 1, tayyorla: 1, tuzib: 1, tuz: 1, yarat: 1, generatsiya: 1,
    write: 1, code: 1, program: 1, programm: 1, application: 1, function: 1, table: 1, list: 1, show: 1,
    explain: 1, detailed: 1, instructions: 1, example: 1, template: 1, letter: 1, diagram: 1, draw: 1, steps: 1
  };
  var MX_CHAT_PREFIXES = [
    'напиши', 'написа', 'код', 'программ', 'приложен', 'скрипт', 'таблиц', 'список', 'покажи', 'объясни',
    'подробн', 'пошагов', 'инструкц', 'пример', 'шаблон', 'письмо', 'нарисуй', 'схем'
  ];
  function needsMxChat(text) {
    var key = normKey(text);
    if (!key) return false;
    var toks = key.split(' ');
    for (var i = 0; i < toks.length; i++) {
      var t = toks[i];
      if (!t) continue;
      if (MX_CHAT_WORDS[t]) return true;
      for (var j = 0; j < MX_CHAT_PREFIXES.length; j++) {
        if (t.indexOf(MX_CHAT_PREFIXES[j]) === 0) return true;
      }
    }
    return false;
  }
  function responseNeedsChat(text) {
    var raw = String(text || '');
    if (/```/.test(raw)) return true;
    if (/\n\s*\|?\s*:?-{3,}/.test(raw)) return true;
    if (/\|/.test(raw) && raw.split('\n').length >= 2) return true;
    if (raw.length > 520) return true;
    var lines = raw.split('\n').filter(function (x) { return x.trim(); });
    return lines.length >= 6;
  }
  function handoffToMxChat(question, chatId) {
    var q = cleanText(question || '');
    var id = Number(chatId) || 0;
    if (state.session) stopSession();
    else { stopListening(); stopSpeaking(); }
    var api = window.MX_AGENT_CHAT;
    if (api && typeof api.ask === 'function') {
      api.ask(q, id);
      return;
    }
    if (q) window.location.assign('/retail-admin/ai?prefill=' + encodeURIComponent(q));
    else if (id) window.location.assign('/retail-admin/ai?chat=' + id);
  }

  function handleTranscript(text, source) {
    text = cleanText(text);
    if (!text) { setStatus('Tayyor'); return; }
    if (state.choices && state.choices.length) {
      var idx = selectionIndex(text);
      if (idx >= 0 && idx < state.choices.length) { selectChoice(idx); return; }
      state.choices = [];
    }
    var tkey = normKey(text);
    if (state.pendingActions && state.pendingActions.length) {
      if (isConfirmPhrase(tkey)) {
        var act = state.pendingActions[state.pendingActions.length - 1];
        decideVoiceAction(act.id, true, text);
        return;
      }
      if (isDenyPhrase(tkey)) {
        var act2 = state.pendingActions[state.pendingActions.length - 1];
        decideVoiceAction(act2.id, false, text);
        return;
      }
    }
    if (state.session && /^(toxta|toxtat|stop|bas|tugat|bekor qil|bekor et|отмена|стоп|tamam)$/.test(tkey)) {
      stopCommand();
      return;
    }
    if (state.aiOn && settings.chat && needsMxChat(text)) {
      handoffToMxChat(text, state.chatId);
      return;
    }
    if (state.aiOn && settings.chat && looksLikeQuestion(text)) {
      sendAiTurn(text);
      return;
    }
    setStatus('Buyruq tahlil qilinmoqda…');
    var seq = ++state.seq;
    parseCommand(text).then(function (res) {
      if (seq !== state.seq) return;
      if (!res || !res.intent) { showAmbiguous({ message: 'Buyruq tushunilmadi', alternatives: [] }); return; }
      state.lastResult = res;
      if (res.intent === 'UNKNOWN') {
        if (state.aiOn && settings.chat) { sendAiTurn(text); return; }
        renderPreview({ intent: 'UNKNOWN', title: res.message || 'Buyruq tushunilmadi', sub: '' });
        if (res.alternatives && res.alternatives.length) showAmbiguous(res);
        setStatus('Aniqlashtirish kerak');
        speak(res.message || 'Buyruq tushunilmadi', true);
        return;
      }
      if (res.intent === 'HELP') {
        renderPreview({ intent: 'HELP', message: res.message || 'Ovozli buyruqlar', sub: (res.examples || []).slice(0, 6).map(function (x) { return '«' + x + '»'; }).join(' · ') });
        setStatus('Yordam', 'ok');
        speak(res.message || 'Yordam', true);
        return;
      }
      pushHistory(text, res);
      if (state.aiOn && settings.chat) logUser(text);
      if (state.aiOn && settings.chat && res.message) appendSystemLine(res.message);
      var pendingConfirm = showActionPreview(res);
      if (pendingConfirm) {
        speak(res.message || '', true);
        return;
      }
      // yuqori ishonchli buyruqni darhol bajarish; past ishonchda variantlar ko'rsatiladi
      if (res.confidence !== undefined && res.confidence < 0.72 && res.intent !== 'SEARCH') {
        showAmbiguous(res);
        maybeRestart();
        return;
      }
      preview.className = preview.className.replace(' preview-unknown', '') + (res.intent === 'UNKNOWN' ? ' preview-unknown' : '');
      speak(res.message || res.label || '', true);
      executeAction(res);
    }).catch(function () {
      showError('Buyruqni tahlil qilib bo‘lmadi — aloqa yoki server xatosi');
    });
  }

  /* ---------- amallarni bajarish ---------- */
  function basePath(href) {
    var p = String(href || '').split('?')[0].split('#')[0];
    if (!p) p = '/retail-admin';
    p = p.replace(/\/+$/, '');
    return p || '/';
  }
  function samePath(a, b) { return basePath(a) === basePath(b); }
  function findSearchInput() {
    var scope = document.getElementById('main-content') || document;
    var nodes = scope.querySelectorAll('input[name="search"]:not([type="hidden"]), input[name="q"]:not([type="hidden"]), input[type="search"]');
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (el.disabled || el.readOnly) continue;
      if (el.id === 'vc-search') continue;
      var form = el.form;
      if (form && form.id === 'tenant-switch') continue;
      return el;
    }
    return null;
  }
  function visible(el) {
    if (!el) return false;
    if (el.disabled || el.getAttribute('aria-hidden') === 'true') return false;
    var r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    var cs = getComputedStyle(el);
    return cs.visibility !== 'hidden' && cs.display !== 'none';
  }
  function normalizeSearch(s) { return normKey(s); }
  function findDialogButton(action) {
    var hints = (action.button_texts || []).map(normalizeSearch).filter(Boolean);
    if (action.label) hints.push(normalizeSearch(action.label));
    var criteria = '.content button, .content a.btn, .content [role="button"], main button, main a.btn';
    var nodes = [];
    try { nodes = Array.prototype.slice.call(document.querySelectorAll(criteria)); } catch (e) {}
    var best = null;
    nodes.forEach(function (el) {
      if (!visible(el)) return;
      var text = normalizeSearch(el.textContent || el.getAttribute('aria-label') || el.title || '');
      if (!text) return;
      var score = 0;
      hints.forEach(function (h) {
        if (!h) return;
        if (text === h) score = Math.max(score, 1.2);
        else if (text.indexOf(h) >= 0) score = Math.max(score, 1 - Math.abs(text.length - h.length) * 0.005);
        else if (h.indexOf(text) >= 0 && text.length >= 3) score = Math.max(score, 0.7);
      });
      if (score > 0 && (!best || score > best.score)) best = { el: el, score: score };
    });
    return best ? best.el : null;
  }
  function dispatchClick(el) {
    if (!el) return false;
    try { el.click(); return true; } catch (e) {
      try { el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window })); return true; } catch (x) { return false; }
    }
  }
  function openDialogNow(action) {
    var btn = findDialogButton(action);
    if (btn) {
      dispatchClick(btn);
      return true;
    }
    // zaxira: ma'lum `dlg-new` dialogi bo'lsa mavjud `openDlg` orqali ochamiz
    if (/^new_/.test(action.action || '')) {
      var dlg = document.getElementById('dlg-new');
      if (dlg && typeof dlg.showModal === 'function') {
        if (window.openDlg) { try { window.openDlg('dlg-new'); return true; } catch (e) {} }
        if (!dlg.open) { try { dlg.showModal(); return true; } catch (e) {} }
      }
    }
    return false;
  }
  function savePending(action) {
    try {
      sessionStorage.setItem('mxVoice.pending', JSON.stringify({
        path: basePath(action.href), action: action, ts: Date.now()
      }));
    } catch (e) {}
  }
  function runPendingAction() {
    var raw = null;
    try { raw = sessionStorage.getItem('mxVoice.pending'); } catch (e) {}
    if (!raw) return;
    var p = null;
    try { p = JSON.parse(raw); } catch (e) { p = null; }
    if (!p || !p.action || !p.path) return;
    try { sessionStorage.removeItem('mxVoice.pending'); } catch (e) {}
    if (Date.now() - (p.ts || 0) > 90000) return;
    if (!samePath(location.pathname + location.search, p.path)) return;
    setTimeout(function () {
      if (openDialogNow(p.action)) {
        toast((p.action.label || 'Oyna') + ' ochildi');
        var dlg = document.querySelector('dialog[open]');
        if (dlg) {
          var first = dlg.querySelector('input:not([type=hidden]):not([disabled]), select:not([disabled]), textarea:not([disabled])');
          if (first) setTimeout(function () { try { first.focus({ preventScroll: true }); } catch (e) {} }, 80);
        }
      } else {
        toast('Sahifa ochildi, lekin «' + (p.action.label || 'Yangi') + '» tugmasi topilmadi');
      }
    }, 220);
  }
  function navigateTo(href) {
    if (!href) return;
    state.navigating = true;
    window.location.assign(href);
  }
  function executeAction(res) {
    if (!res) return;
    var intent = res.intent;
    if (intent === 'NAVIGATE') {
      setStatus('Ochilmoqda: ' + (res.label || res.href), 'ok');
      var here = (location.pathname + location.search).replace(/\/+$/, '') || '/';
      var want = String(res.href || '').replace(/\/+$/, '') || '/';
      if (here === want) {
        toast('Siz allaqachon «' + (res.label || res.href) + '» sahifasidasiz');
        maybeCloseAfterAction(500);
        return;
      }
      navigateTo(res.href);
      return;
    }
    if (intent === 'SEARCH') {
      executeSearch(res);
      return;
    }
    if (intent === 'OPEN_DIALOG') {
      executeOpenDialog(res);
      return;
    }
    if (intent === 'THEME') {
      var cur = root.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
      var next = res.mode === 'dark' ? 'dark' : res.mode === 'light' ? 'light' : (cur === 'dark' ? 'light' : 'dark');
      if (window.applyAdminTheme) window.applyAdminTheme(next, true);
      else if (window.toggleAdminTheme && next !== cur) window.toggleAdminTheme();
      setStatus(next === 'dark' ? 'Tungi mavzu yoqildi' : 'Kunduzgi mavzu yoqildi', 'ok');
      renderPreview({ intent: 'THEME', message: res.message || 'Mavzu o‘zgardi', sub: next === 'dark' ? 'Tungi ko‘rinish' : 'Kunduzgi ko‘rinish' });
      preview.className = 'vc-preview';
      toast(next === 'dark' ? 'Tungi mavzu yoqildi' : 'Kunduzgi mavzu yoqildi');
      maybeCloseAfterAction(650);
      return;
    }
    if (intent === 'SCROLL') {
      var reduce = false;
      try { reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) {}
      var behavior = reduce ? 'auto' : 'smooth';
      var dir = res.direction || 'down';
      if (dir === 'top') window.scrollTo({ top: 0, behavior: behavior });
      else if (dir === 'bottom') window.scrollTo({ top: document.documentElement.scrollHeight, behavior: behavior });
      else window.scrollBy({ top: (dir === 'up' ? -1 : 1) * Math.round(window.innerHeight * 0.72), behavior: behavior });
      setStatus(res.message || 'Aylantirildi', 'ok');
      renderPreview({ intent: 'SCROLL', message: res.message || 'Sahifa aylantirildi', sub: '' });
      maybeCloseAfterAction(550);
      return;
    }
    if (intent === 'BACK') {
      setStatus('Orqaga qaytilmoqda', 'ok');
      maybeCloseAfterAction(100);
      if (window.history.length > 1) window.history.back();
      else navigateTo('/retail-admin/');
      return;
    }
    if (intent === 'REFRESH') {
      setStatus('Sahifa yangilanmoqda', 'ok');
      window.location.reload();
      return;
    }
    if (intent === 'CLOSE') {
      var dlg = document.querySelector('dialog[open]');
      if (dlg) { try { dlg.close(); } catch (e) {} toast('Yopildi'); }
      else if (state.open) closePanel();
      return;
    }
    if (intent === 'STOP') {
      if (state.speaking) { stopCommand(); return; }
      if (state.session) stopSession();
      else { stopListening(); setStatus('To‘xtatildi'); }
      return;
    }
    if (intent === 'HELP') {
      renderHelp();
      return;
    }
    toast('Bu amal hozircha qo‘llab-quvvatlanmaydi');
  }
  function maybeCloseAfterAction(ms) {
    if (state.session) { clearTimeout(state.followTimer); maybeRestart((ms || 400) + 100); return; }
    if (settings.continuous) { maybeRestart(ms + 100); return; }
    setTimeout(function () { if (state.open && !state.listening) closePanel(); }, ms || 600);
  }
  function executeSearch(res) {
    var query = cleanText(res.query || '');
    var target = basePath(res.href || location.pathname);
    var current = basePath(location.pathname);
    if (!query && res.focus) {
      if (target === current || !res.href) {
        var inp = findSearchInput();
        if (inp) {
          try { inp.focus(); inp.select(); } catch (e) {}
          setStatus('Qidiruv maydoni tayyor — gapirib yoki yozib qidiring', 'ok');
          renderPreview({ intent: 'SEARCH', title: 'Qidiruv maydoni', sub: 'Nima qidirishni ayting yoki yozing.' });
          if (res.href && target !== current) { /* bir xil emas */ }
          return;
        }
      }
      if (res.href && target !== current) { navigateTo(res.href); return; }
      toast('Bu sahifada qidiruv maydoni topilmadi');
      return;
    }
    if (!query) {
      renderPreview({ intent: 'SEARCH', title: 'Qidiruv uchun so‘z ayting', sub: 'Masalan: «Ali Valiyevni qidir».' });
      setStatus('Qidiruv so‘zi kerak');
      return;
    }
    if (target === current) {
      var input = findSearchInput();
      if (input) {
        input.value = query;
        try {
          input.dispatchEvent(new Event('input', { bubbles: true }));
          input.dispatchEvent(new Event('change', { bubbles: true }));
        } catch (e) {}
        var form = input.form;
        if (form && String(form.method || 'get').toLowerCase() === 'get') {
          setStatus('Qidirilmoqda: ' + query, 'ok');
          try { if (form.requestSubmit) form.requestSubmit(); else form.submit(); }
          catch (e) { try { form.submit(); } catch (x) {} }
          return;
        }
        setStatus('Qidiruv: ' + query, 'ok');
        toast('Qidiruv maydoniga yozildi: ' + query);
        maybeCloseAfterAction(700);
        return;
      }
      // maydon yo'q — URL query bilan urinib ko'ramiz
    }
    var url = target + '?' + encodeURIComponent(res.param || 'q') + '=' + encodeURIComponent(query);
    setStatus('Qidirilmoqda: ' + query, 'ok');
    navigateTo(url);
  }
  function executeOpenDialog(res) {
    var target = basePath(res.href || location.pathname);
    var current = basePath(location.pathname);
    if (target === current) {
      if (openDialogNow(res)) {
        setStatus((res.label || 'Oyna') + ' ochildi', 'ok');
        toast((res.label || 'Oyna') + ' ochildi');
      } else {
        showError('Bu sahifada «' + (res.label || 'Yangi') + '» tugmasi topilmadi');
      }
      return;
    }
    savePending(res);
    setStatus((res.label || 'Oyna') + ' ochilmoqda…', 'ok');
    navigateTo(res.href);
  }

  /* ---------- sozlamalar ---------- */
  function syncSettingsUI() {
    if (!settingsEl) return;
    var seg = settingsEl.querySelectorAll('[data-vc-engine]');
    for (var i = 0; i < seg.length; i++) seg[i].classList.toggle('on', seg[i].getAttribute('data-vc-engine') === settings.engine);
    var lang = $('vc-lang'); if (lang) lang.value = settings.lang;
    var ae = $('vc-auto'); if (ae) ae.checked = settings.autoExec !== false;
    var co = $('vc-continuous'); if (co) co.checked = settings.continuous === true;
    var sp = $('vc-speak'); if (sp) sp.checked = settings.speak === true;
    var ch = $('vc-chat'); if (ch) { ch.checked = settings.chat !== false; ch.disabled = !state.aiOn; }
    if (aiBox) aiBox.hidden = !(state.aiOn && settings.chat);
    syncEngineLabel();
    updateOwnerUI();
  }
  function toggleSettings(force) {
    var on = typeof force === 'boolean' ? force : settingsEl.hidden;
    settingsEl.hidden = !on;
    state.settingsOpen = on;
    settingsBtn.setAttribute('aria-expanded', on ? 'true' : 'false');
    if (on) { syncSettingsUI(); loadOwnerStatus(); }
  }
  function bindSettings() {
    if (!settingsEl) return;
    settingsEl.querySelectorAll('[data-vc-engine]').forEach(function (b) {
      b.addEventListener('click', function () {
        var val = b.getAttribute('data-vc-engine');
        if (val === settings.engine) return;
        if (state.listening) stopListening();
        settings.engine = val;
        if (val === 'browser' && !Rec) toast('Bu brauzerda SpeechRecognition yo‘q — server ishlatiladi');
        saveSettings(); syncSettingsUI();
        setStatus('Tanish usuli: ' + engineLabel());
      });
    });
    var lang = $('vc-lang');
    if (lang) lang.addEventListener('change', function () {
      settings.lang = lang.value === 'ru' || lang.value === 'en' ? lang.value : 'uz';
      saveSettings(); syncEngineLabel();
    });
    var ae = $('vc-auto'); if (ae) ae.addEventListener('change', function () { settings.autoExec = ae.checked; saveSettings(); });
    var co = $('vc-continuous'); if (co) co.addEventListener('change', function () { settings.continuous = co.checked; saveSettings(); });
    var sp = $('vc-speak'); if (sp) sp.addEventListener('change', function () { settings.speak = sp.checked; saveSettings(); });
    var ch = $('vc-chat'); if (ch) ch.addEventListener('change', function () {
      settings.chat = ch.checked; saveSettings();
      if (aiBox) aiBox.hidden = !(state.aiOn && settings.chat);
      setStatus(state.aiOn && settings.chat ? 'Jonli suhbat yoqildi' : 'Buyruq rejimi');
    });
    if (ownerTrainBtn) ownerTrainBtn.addEventListener('click', recordOwnerSample);
    if (ownerResetBtn) ownerResetBtn.addEventListener('click', resetOwnerVoice);
  }

  /* ---------- hodisalar ---------- */
  var HOLD_MS = 580, holdTimer = 0, holdFired = false, holdResetTimer = 0;
  function cancelHold() {
    if (holdTimer) { clearTimeout(holdTimer); holdTimer = 0; }
    box.classList.remove('vc-holding');
  }
  function armHoldReset() {
    clearTimeout(holdResetTimer);
    holdResetTimer = setTimeout(function () { holdFired = false; }, 240);
  }
  function triggerHold() {
    holdTimer = 0; holdFired = true;
    box.classList.remove('vc-holding');
    try { if (navigator.vibrate) navigator.vibrate(12); } catch (e) {}
    openVoiceDialog();
  }
  fab.addEventListener('pointerdown', function (e) {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (holdTimer) clearTimeout(holdTimer);
    holdFired = false;
    clearTimeout(holdResetTimer);
    box.classList.remove('vc-holding');
    try { void fab.offsetWidth; } catch (err) {}
    box.classList.add('vc-holding');
    holdTimer = setTimeout(triggerHold, HOLD_MS);
    try { if (fab.setPointerCapture && e.pointerId != null) fab.setPointerCapture(e.pointerId); } catch (err) {}
  });
  fab.addEventListener('pointerup', function () {
    cancelHold();
    if (holdFired) armHoldReset();
  });
  fab.addEventListener('pointercancel', function () { cancelHold(); holdFired = false; clearTimeout(holdResetTimer); });
  fab.addEventListener('pointerleave', function (e) { if (e.pointerType === 'mouse' && holdTimer) cancelHold(); });
  window.addEventListener('blur', function () { cancelHold(); holdFired = false; clearTimeout(holdResetTimer); });
  fab.addEventListener('contextmenu', function (e) { e.preventDefault(); });
  fab.addEventListener('click', function (e) {
    if (holdFired) {
      holdFired = false; clearTimeout(holdResetTimer);
      e.preventDefault(); e.stopPropagation();
      return;
    }
    toggleFromFab();
  });
  micBtn.addEventListener('click', function () {
    if (!state.session) startSession(false);
    else if (state.listening || state.busy) stopListening();
    else startListening();
  });
  closeBtn.addEventListener('click', closePanel);
  settingsBtn.addEventListener('click', function () { toggleSettings(); });
  var helpBtn = $('vc-help'); if (helpBtn) helpBtn.addEventListener('click', renderHelp);
  if (aiBox) aiBox.hidden = !(state.aiOn && settings.chat);
  if (!state.aiOn && aiFullLink) aiFullLink.hidden = true;
  if (aiFullLink && CFG.voice_call) aiFullLink.href = CFG.voice_call;
  // Ovozli boshqaruvda matn kiritish yo'q — faqat gapiriladi.
  if (aiNewBtn) aiNewBtn.addEventListener('click', function () { if (!state.aiBusy) clearAiConversation(); });
  document.querySelectorAll('.vc-example').forEach(function (b) {
    b.addEventListener('click', function () {
      var text = b.getAttribute('data-vc-example') || b.textContent || '';
      if (!state.session) startSession(true);
      resetTranscript(); renderTranscript(text, '');
      handleTranscript(text, 'example');
    });
  });
  document.addEventListener('keydown', function (e) {
    if (e.altKey && !e.ctrlKey && !e.metaKey && (e.key === 'v' || e.key === 'V' || e.code === 'KeyV')) {
      e.preventDefault();
      toggleFromFab();
      return;
    }
    if (e.key === 'Escape') {
      if (state.open) { e.preventDefault(); closePanel(); return; }
      if (state.session && !document.querySelector('dialog[open]')) { e.preventDefault(); stopCommand(); }
    }
  });
  try {
    var layerObs = new MutationObserver(syncHudLayer);
    layerObs.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['open'] });
  } catch (e) {}
  syncHudLayer();
  // mobil/klaviatura: foydalanuvchi dialog ochsa, ovoz paneli yopiq qolsin (faqat ovoz orqali ochilgan bo'lsa)
  document.addEventListener('click', function (e) {
    if (!state.open) return;
    if (e.target.closest && (e.target.closest('#vc') || e.target.closest('dialog[open]'))) return;
    // tashqi bosish panelni yopmaydi (foydalanuvchi buyruqni ko'raverishi mumkin)
  });
  updateAiChatLabel();
  function unlockVoiceAudio() {
    if (state.aiOn) {
      var c = getAudioCtx();
      if (c && c.state === 'suspended') { try { c.resume(); } catch (e) {} }
    }
    try { if (state.spk && state.spk.ac && state.spk.ac.state === 'suspended') state.spk.ac.resume(); } catch (e) {}
  }
  state.reduceMotion = prefersReducedMotion();
  try {
    var rmq = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
    if (rmq && rmq.addEventListener) rmq.addEventListener('change', function () { state.reduceMotion = !!rmq.matches; });
  } catch (e) {}
  box.addEventListener('pointerdown', unlockVoiceAudio);
  document.addEventListener('keydown', unlockVoiceAudio);
  window.addEventListener('pagehide', stopBargeVoice);
  setOpen(false);
  syncSettingsUI();
  bindSettings();
  renderHistory();
  syncFabButton();
  if (state.session) {
    box.classList.add('vc-session-active');
    fab.setAttribute('aria-pressed', 'true');
    syncFabButton();
    setOverlayVisible(true);
    clearOverlay();
    updateAiChatLabel();
    setStatus('Davom etmoqda…');
    ensureMotion();
    setTimeout(function () {
      if (state.session && !state.aiBusy && !state.listening && !state.busy) startListening(true);
    }, 180);
  } else {
    box.classList.remove('vc-session-active');
    setOverlayVisible(false);
    clearOverlay();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', runPendingAction);
  else runPendingAction();

  // Tashqi test/tekshiruv uchun kichik API (ixtiyoriy; sahifa xatti-harakatiga ta'sir qilmaydi)
  window.MX_VOICE_CONTROL = {
    open: startSession, close: closePanel, start: startListening, stop: stopListening,
    stopSession: stopSession, startSession: startSession,
    parseText: handleTranscript, execute: executeAction, settings: settings,
    askAi: sendAiTurn, decide: decideVoiceAction, newChat: clearAiConversation,
    pageView: collectPageView, pageContext: currentPageContext,
    ownerStatus: loadOwnerStatus, ownerTrain: recordOwnerSample, ownerReset: resetOwnerVoice
  };
})();
