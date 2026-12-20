/* MX Agent — real vaqtli ovozli suhbat (`/retail-admin/ai/voice`).
   Sahifada faqat ikkita boshqaruv: mikrofonni o'chirish/yoqish va tugatish. Qolgan hammasi avtomatik:
   tinglash (brauzer SpeechRecognition streaming; bo'lmasa/xato bo'lsa server `/ai/voice` + VAD) →
   savolni mavjud `/ai/send` oqimiga yuborish (`voice: true`) → javob Gapiring v2 (mahalliy o'zbekcha TTS,
   `/ai/voice/speak` NDJSON PCM oqimi) bilan jumlama-jumla ijro etiladi (Web Audio); Gapiring bo'lmasa
   brauzer SpeechSynthesis zaxira. Javob tugagach yana tinglash. Yozuvchi yangi yo'l yo'q; ruxsatlar,
   limitlar, suhbat tarixi va vositalar matnli suhbat bilan bir xil. */
(function () {
  'use strict';
  var cfgNode = document.getElementById('vo-state');
  if (!cfgNode) return;
  var CFG = {};
  try { CFG = JSON.parse(cfgNode.textContent || '{}') || {}; } catch (e) { CFG = {}; }

  var $ = function (id) { return document.getElementById(id); };
  var root = $('vo'), statusEl = $('vo-status'), toastEl = $('vo-toast');
  var userEl = $('vo-user'), answerEl = $('vo-answer'), captionsEl = $('vo-captions');
  var activityEl = $('vo-activity'), stepsEl = $('vo-steps');
  var micBtn = $('vo-mic'), micLabel = $('vo-mic-label'), micIcon = $('vo-mic-ic'), finishBtn = $('vo-finish');
  var wave = $('vo-wave'), badgeEl = $('vo-tts-badge'), noteTtsEl = $('vo-note-tts'), liveLabel = $('vo-live-label');
  var fxEl = $('vo-fx');
  var bars = wave ? wave.querySelectorAll('i') : [];

  var SR = window.SpeechRecognition || window.webkitSpeechRecognition || null;
  var SR_LANG = 'uz-UZ', SERVER_LANG = CFG.server_lang || 'uz', MIC_RATE = 16000;
  var SILENCE_MS = 850, SPEECH_END_MS = 420, FALLBACK_SILENCE_MS = 900, FALLBACK_MIN_MS = 420;
  var MAX_CAPTURE_MS = 118000;
  var ICON_MIC = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3M8.5 21h7"/></svg>';
  var ICON_MIC_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l18 18"/><path d="M9 9v2a3 3 0 0 0 4.6 2.6M15 11V6a3 3 0 0 0-5.7-1.3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 10.4 4.6M18.5 11.5a6.5 6.5 0 0 1-.4 2.2"/><path d="M12 18v3M8.5 21h7"/></svg>';

  var state = {
    phase: 'boot', muted: false, ended: false, activeTurn: false, chatId: CFG.chat_id || null,
    forceFallback: false, recognizing: false, recog: null,
    finalText: '', interimText: '', silenceTimer: null, restartTimer: null,
    lastSent: '', lastSentAt: 0, errorCount: 0, lastFinalPiece: '', captureGen: 0,
    listenTimer: 0, lastSubmitted: '', lastSubmittedNorm: '', lastSubmittedAt: 0,
    lastTurnEndedAt: 0, lastSpokenText: '', echoText: '',
    fbActive: false, fbStarting: false, fbRecording: false, fbRaf: 0, mr: null, chunks: [],
    stream: null, ac: null, an: null, fbBuf: null, fbMeasured: false, fbPeak: 0, fbSpeechAt: 0,
    fbLastLoud: 0, fbLoudFrames: 0, micLevel: 0, fbAbort: null,
    streamFinished: false, streamedAny: false, rawText: '', spokenIndex: 0,
    ttsQueue: [], ttsActive: null, ttsTimer: null, ttsBusy: false, ttsAbort: null, ttsToken: 0,
    forceBrowserTts: false, ttsPulse: 0, ttsEngineUsed: 'browser', ttsSampleRate: 24000,
    audioCtx: null, audioNextAt: 0, audioPending: 0, audioSources: [],
    pendingAction: null, abort: null, audioHintShown: false, speechPulse: 0,
    visRaf: 0, lvl: 0, voices: [],
    cap: { active: false, text: '', cum: [0], total: 1, startAt: 0, endAt: 0, done: false, token: 0, est: 1, last: '', browser: false, browserAt: 0, boundary: -1 },
    fxCtx: null, fxW: 0, fxH: 0, fxDpr: 1, fxParticles: [], fxReduced: false
  };

  var STATUS = {
    boot: 'Tayyorlanmoqda…', listening: 'Tinglayapman…', thinking: 'O‘ylayapman…',
    transcribing: 'Tushunyapman…', speaking: 'Gapiryapman…', muted: 'Mikrofon o‘chirilgan',
    error: 'Xatolik', ended: 'Suhbat tugadi'
  };
  var LIVE = {
    boot: 'Jonli', listening: 'Tinglayapti', thinking: 'O‘ylayapti', transcribing: 'Tushunyapti',
    speaking: 'Gapiradi', muted: 'O‘chirilgan', error: 'Xatolik', ended: 'Tugadi'
  };

  function clean(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); }
  function setPhase(phase, text) {
    if (state.ended && phase !== 'ended') return;
    state.phase = phase;
    root.dataset.state = phase;
    statusEl.textContent = text || STATUS[phase] || '';
    if (liveLabel) liveLabel.textContent = LIVE[phase] || 'Jonli';
  }
  function showToast(text) {
    if (!toastEl) return;
    if (!text) { toastEl.hidden = true; toastEl.textContent = ''; return; }
    toastEl.hidden = false; toastEl.textContent = String(text);
  }
  function showError(text, phaseText) {
    showToast(text);
    setPhase('error', phaseText || 'Xatolik');
  }
  function scrollCaptions() { if (captionsEl) captionsEl.scrollTop = captionsEl.scrollHeight; }
  function showUser(text) {
    if (!userEl) return;
    if (!text) { userEl.hidden = true; userEl.textContent = ''; return; }
    userEl.hidden = false; userEl.textContent = text; scrollCaptions();
  }
  function resetAnswer() {
    state.rawText = ''; state.spokenIndex = 0; state.streamedAny = false; state.streamFinished = false;
    state.pendingAction = null;
    resetSpokenCaption();
    if (answerEl) { answerEl.hidden = true; answerEl.textContent = ''; }
    if (activityEl) { activityEl.hidden = true; activityEl.textContent = ''; }
    if (stepsEl) { stepsEl.hidden = true; stepsEl.textContent = ''; }
  }
  function setActivity(text) {
    if (!activityEl) return;
    if (!text) { activityEl.hidden = true; activityEl.textContent = ''; return; }
    activityEl.hidden = false; activityEl.textContent = text;
  }
  function appendStep(text) {
    if (!stepsEl || !text) return;
    var row = document.createElement('div'); row.className = 'vo-step'; row.textContent = String(text);
    if (stepsEl.children.length >= 8) stepsEl.removeChild(stepsEl.firstChild);
    stepsEl.hidden = false; stepsEl.appendChild(row);
    while (stepsEl.children.length > 8) stepsEl.removeChild(stepsEl.firstChild);
  }
  function showAnswer(text) {
    if (!answerEl) return;
    if (!text) { answerEl.hidden = true; answerEl.textContent = ''; return; }
    answerEl.hidden = false; answerEl.textContent = text; scrollCaptions();
  }
  function speechExpected() {
    return !!((CFG.speak && CFG.tts && CFG.tts.available) || speechSupported());
  }
  /* ---------- o'qilayotgan matn: faqat hozir aytilayotgan qism ko'rinadi ---------- */
  function captionCharWeight(ch) {
    if (/\s/.test(ch)) return 0.22;
    if (/[.!?…]/.test(ch)) return 4.8;
    if (/[,;:—–-]/.test(ch)) return 2.2;
    if (/[()"'«»„“]/.test(ch)) return 0.15;
    return 1;
  }
  function resetSpokenCaption() {
    var c = state.cap;
    if (!c) return;
    c.active = false; c.text = ''; c.cum = [0]; c.total = 1; c.startAt = 0; c.endAt = 0;
    c.done = false; c.token = 0; c.est = 1; c.last = ''; c.browser = false; c.browserAt = 0; c.boundary = -1;
  }
  function beginSpokenCaption(text, token) {
    var c = state.cap;
    c.active = true; c.text = String(text || ''); c.cum = [0]; c.total = 0;
    for (var i = 0; i < c.text.length; i++) { c.total += captionCharWeight(c.text.charAt(i)); c.cum.push(c.total); }
    if (c.total <= 0.01) c.total = 1;
    c.startAt = 0; c.endAt = 0; c.done = false; c.token = token;
    c.est = Math.max(0.55, c.total / 15.5); c.last = ''; c.browser = false; c.browserAt = 0; c.boundary = -1;
    if (answerEl) { answerEl.hidden = true; answerEl.textContent = ''; }
  }
  function captionAudio(when, dur, token) {
    var c = state.cap;
    if (!c || !c.active || c.token !== token) return;
    if (!c.startAt) c.startAt = when;
    c.endAt = Math.max(c.endAt, when + dur);
  }
  function captionProgress() {
    var c = state.cap;
    if (!c.active || !c.text) return 0;
    if (c.boundary >= 0) return Math.max(0, Math.min(1, c.boundary / Math.max(1, c.text.length)));
    if (c.browser) {
      if (!c.browserAt) return 0;
      return Math.max(0, Math.min(0.985, ((performance.now() / 1000) - c.browserAt) / c.est));
    }
    if (!c.startAt || !state.audioCtx) return 0;
    var elapsed = (state.audioCtx.currentTime || 0) - c.startAt;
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
    while (idx < text.length && !/\s/.test(text.charAt(idx))) idx++;
    return idx;
  }
  function updateSpokenCaption() {
    var c = state.cap;
    if (!c || !c.active || !c.text || !answerEl) return;
    var idx = captionIndexAt(captionProgress());
    if (idx <= 0) {
      if (c.last) { c.last = ''; answerEl.textContent = ''; answerEl.hidden = true; }
      return;
    }
    var prefix = c.text.slice(0, idx).replace(/\s+/g, ' ').trim();
    if (!prefix) return;
    var words = prefix.split(' ');
    var maxWords = 10;
    var cut = words.length > maxWords;
    if (cut) words = words.slice(-maxWords);
    var out = (cut ? '… ' : '') + words.join(' ');
    if (out !== c.last) {
      c.last = out;
      answerEl.hidden = false; answerEl.textContent = out; scrollCaptions();
    }
  }
  function setTtsBadge(label) {
    if (!label) return;
    if (badgeEl) badgeEl.textContent = label;
    if (noteTtsEl) noteTtsEl.textContent = label + (label.indexOf('Brauzer') === 0 ? ' · zaxira' : ' · mahalliy');
  }
  function ttsLabel() {
    if (CFG.tts && CFG.tts.label) return CFG.tts.label;
    if (CFG.tts && CFG.tts.available) return 'Gapiring v2 · ' + (CFG.tts.voice || 'f1');
    return 'Brauzer ovozi';
  }

  function readinessError() {
    var v = CFG.voice || {};
    if (!v.enabled) return 'Ovozli suhbat o‘chirilgan — administrator MX Agent sozlamasida yoqadi';
    if (!v.available) {
      var hint = CFG.can_manage
        ? 'ChatGPT (OpenAI), Groq yoki Gemini provayderini qo‘shing yoki mahalliy modelni yoqing'
        : 'administrator ChatGPT (OpenAI), Groq yoki Gemini provayderini ulashi kerak';
      return 'Ovozli suhbat uchun manba kerak: ' + hint;
    }
    if (!CFG.ai_ready) return 'AI provayder ulanmagan — Sozlamalarda provayder qo‘shing';
    return '';
  }

  function updateMic() {
    if (!micBtn) return;
    var muted = !!state.muted;
    micBtn.setAttribute('aria-pressed', muted ? 'true' : 'false');
    var label = muted ? 'Mikrofonni yoqish' : 'Mikrofonni o‘chirish';
    micBtn.setAttribute('aria-label', label); micBtn.title = label;
    if (micLabel) micLabel.textContent = label;
    if (micIcon) micIcon.innerHTML = muted ? ICON_MIC_OFF : ICON_MIC;
    root.dataset.mic = muted ? 'off' : 'on';
  }

  /* ---------- minimal fon: ovozga reaksiya qiluvchi ingichka chiziqlar ---------- */
  function fxPalette() {
    var dark = false;
    try { dark = document.documentElement.getAttribute('data-theme') === 'dark'; } catch (e) {}
    var phase = state.phase;
    if (phase === 'error') return dark ? [255, 132, 120] : [161, 38, 28];
    if (phase === 'muted') return dark ? [143, 138, 127] : [122, 117, 106];
    if (phase === 'speaking') return dark ? [253, 186, 116] : [154, 52, 18];
    return dark ? [251, 146, 60] : [194, 65, 12];
  }
  function resizeFx() {
    if (!fxEl) return;
    var r = fxEl.getBoundingClientRect ? fxEl.getBoundingClientRect() : { width: window.innerWidth, height: window.innerHeight };
    state.fxDpr = Math.min(2, window.devicePixelRatio || 1);
    state.fxW = Math.max(1, Math.round(r.width || window.innerWidth || 1));
    state.fxH = Math.max(1, Math.round(r.height || window.innerHeight || 1));
    fxEl.width = Math.round(state.fxW * state.fxDpr);
    fxEl.height = Math.round(state.fxH * state.fxDpr);
    if (state.fxCtx) state.fxCtx.setTransform(state.fxDpr, 0, 0, state.fxDpr, 0, 0);
  }
  function buildParticles() { state.fxParticles = []; }
  function initFx() {
    if (!fxEl) return;
    try { state.fxCtx = fxEl.getContext('2d'); } catch (e) { state.fxCtx = null; return; }
    try { state.fxReduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) {}
    resizeFx();
    window.addEventListener('resize', resizeFx);
  }
  function drawFx(now) {
    var ctx = state.fxCtx;
    if (!ctx || !state.fxW || !state.fxH) return;
    var c = fxPalette(), t = state.fxReduced ? 0 : now / 1000, lvl = state.lvl || 0;
    var phase = state.phase, w = state.fxW, h = state.fxH;
    ctx.clearRect(0, 0, w, h);
    // Minimal "sound field": ingichka gorizontal chiziqlar — ovoz balandligi oshsa cho'zilib tebranadi.
    var lines = 8, speed = phase === 'speaking' ? 1.15 : (phase === 'thinking' || phase === 'transcribing' ? 0.55 : 0.8);
    for (var k = 0; k < lines; k++) {
      var frac = lines === 1 ? 0.5 : k / (lines - 1);
      var base = h * (0.16 + frac * 0.68);
      var center = 1 - Math.abs(frac - 0.5) * 1.5;
      var amp = 2.2 + lvl * (20 + 26 * Math.max(0, center));
      var alpha = 0.028 + lvl * (0.05 + 0.07 * Math.max(0, center));
      var step = Math.max(10, w / 90), phaseK = k * 0.87;
      ctx.beginPath();
      for (var x = 0; x <= w + step; x += step) {
        var y = base
          + Math.sin(x * 0.0046 + t * 0.52 * speed + phaseK) * amp
          + Math.sin(x * 0.0115 - t * 0.82 * speed + phaseK * 1.7) * amp * 0.34;
        if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + Math.max(0, Math.min(1, alpha)).toFixed(3) + ')';
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }

  /* ---------- ko'rinish: ovozga reaksiya qiluvchi gorizontal to'lqin ---------- */
  function updateBars(level, phase) {
    var n = bars.length, t = performance.now() / 1000;
    for (var i = 0; i < n; i++) {
      var mid = 1 - Math.abs(i - (n - 1) / 2) / ((n - 1) / 2);       // markazda balandroq, chetlarda pastroq
      var w = 0.5 + 0.5 * Math.sin(t * (phase === 'speaking' ? 6 : 5) + i * 0.62);
      var h;
      if (phase === 'speaking') {
        h = 0.08 + (0.16 + level * 0.72) * (0.35 + w * 0.65) * (0.4 + mid * 0.6);
      } else if (phase === 'listening') {
        if (state.forceFallback || state.fbActive) h = 0.06 + Math.min(1, Math.max(0, level) * 1.25) * 0.82 * (0.3 + w * 0.7) * (0.42 + mid * 0.58);
        else h = 0.08 + (0.16 + level * 0.4) * (0.35 + w * 0.65) * (0.4 + mid * 0.6);
      } else if (phase === 'thinking' || phase === 'transcribing') {
        h = 0.07 + 0.12 * (0.5 + 0.5 * Math.sin(t * 2.4 + i * 0.45)) * (0.35 + mid * 0.65);
      } else {
        h = 0.06 + 0.05 * Math.sin(t * 1.6 + i * 0.42) * (0.4 + mid * 0.6);
      }
      bars[i].style.setProperty('--h', Math.max(0.05, Math.min(1, h)).toFixed(2));
    }
  }
  function animateVisuals() {
    var phase = state.phase, level = 0, now = performance.now();
    if (phase === 'speaking') {
      state.ttsPulse = Math.max(0, (state.ttsPulse || 0) * 0.9 - 0.004);
      if (state.ttsEngineUsed === 'gapiring' && state.ttsPulse > 0.02) {
        level = 0.24 + state.ttsPulse * 0.72 + 0.07 * Math.sin(now / 155);
      } else {
        level = 0.34 + 0.18 * Math.sin(now / 170) + 0.07 * Math.sin(now / 83);
      }
    } else if (phase === 'listening') {
      state.speechPulse = Math.max(0, (state.speechPulse || 0) * 0.93 - 0.005);
      if (state.forceFallback || state.fbActive) level = Math.min(1, Math.max(0, state.micLevel) * 5.5);
      else level = Math.min(1, 0.16 + state.speechPulse * 0.72 + 0.05 * Math.sin(now / 230));
    } else if (phase === 'thinking' || phase === 'transcribing') {
      level = 0.12 + 0.05 * Math.sin(now / 300);
    }
    state.lvl = Math.max(0, Math.min(1, level));
    root.style.setProperty('--lvl', state.lvl.toFixed(2));
    updateBars(state.lvl, phase);
    drawFx(now);
    updateSpokenCaption();
    state.visRaf = requestAnimationFrame(animateVisuals);
  }

  /* ---------- Web Audio (Gapiring PCM oqimi) ---------- */
  function getAudio() {
    if (state.audioCtx) return state.audioCtx;
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    // Kontekstni 24 kHz da ochamiz — Gapiring PCM ham 24 kHz; har bo'lakni qayta resample qilmaslik uchun
    // bo'laklar bir-biriga sample aniqligida ulanadi (uzilishsiz, ustma-ustliksiz).
    try { state.audioCtx = new AC({ sampleRate: 24000, latencyHint: 'interactive' }); }
    catch (e) { try { state.audioCtx = new AC(); } catch (e2) { state.audioCtx = null; } }
    return state.audioCtx;
  }
  function unlockAudio() {
    var ctx = getAudio();
    if (ctx && ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    if (state.audioHintShown && toastEl && toastEl.textContent.indexOf('Ovozni eshitish') >= 0) { showToast(''); state.audioHintShown = false; }
  }
  function decodePcm16(b64) {
    var bin = atob(String(b64 || ''));
    var n = bin.length >> 1;
    if (!n) return null;
    var out = new Float32Array(n);
    for (var i = 0, j = 0; i < n; i++, j += 2) {
      var v = (bin.charCodeAt(j) | (bin.charCodeAt(j + 1) << 8));
      if (v >= 32768) v -= 65536;
      out[i] = v / 32768;
    }
    return out;
  }
  function onAudioEnded(src) {
    var idx = state.audioSources.indexOf(src);
    if (idx >= 0) state.audioSources.splice(idx, 1);
    state.audioPending = Math.max(0, state.audioPending - 1);
    // Brauzer zaxira ovozi Gapiring qolgan bo'laklari tugashini kutayotgan bo'lsa — shu yerda davom etadi.
    if (!state.ttsBusy && state.audioPending <= 0) pumpSpeech();
  }
  function schedulePcm(b64, sampleRate, token, ctx) {
    if (token !== state.ttsToken || state.ended) return;
    var samples = decodePcm16(b64);
    if (!samples || !samples.length) return;
    var sum = 0, count = 0;
    for (var i = 0; i < samples.length; i += 7) { sum += samples[i] * samples[i]; count += 1; }
    var rms = count ? Math.sqrt(sum / count) : 0;
    state.ttsPulse = Math.max(state.ttsPulse || 0, Math.min(1, rms * 4.6));
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      try { ctx.resume(); } catch (e) {}
      if (!state.audioHintShown) { state.audioHintShown = true; showToast('Ovozni eshitish uchun ekranga bir marta bosing'); }
    }
    var buf;
    try { buf = ctx.createBuffer(1, samples.length, sampleRate || 24000); } catch (e) { return; }
    if (buf.copyToChannel) buf.copyToChannel(samples, 0); else buf.getChannelData(0).set(samples);
    var src = ctx.createBufferSource();
    src.buffer = buf; src.connect(ctx.destination);
    var now = ctx.currentTime || 0;
    // QAT'IY KETMA-KETLIK (uzilishsiz): `audioNextAt` — keyingi bo'lak boshlanishi mumkin bo'lgan eng erta vaqt.
    // Bir gapning bo'laklari bir-biriga SAMPLE ANIQLIGIDA ulanadi (orada sun'iy tanaffus YO'Q — u nutqni
    // uzib-uzib yuborardi); yangi gap esa oldingi gapning audiosi to'liq tugagachgina boshlanadi (pumpSpeech).
    // Vaqt chizig'i faqat oldinga siljiydi — hech qachon orqaga qaytarilmaydi, shuning uchun ustma-ustlik bo'lmaydi.
    // Birinchi bo'lakka "jitter" zaxirasi (280 ms): server bir nechta foydalanuvchi oqimida ham bo'laklarni
    // ulgurib beradi, nutq CPU/tarmoq tebranishlarida uzilmaydi. Keyingi bo'laklar aniq `audioNextAt` dan davom etadi.
    var lead = (state.audioNextAt || 0) > 0 ? 0.02 : 0.28;
    var when = Math.max(now + lead, state.audioNextAt || 0);
    if (state.audioNextAt && when < state.audioNextAt) when = state.audioNextAt;   // qo'shimcha qulf
    var nextAt = when + buf.duration;
    captionAudio(when, buf.duration, token);
    state.audioNextAt = nextAt;                    // faqat oldinga, aniq davomiylik
    state.audioPending += 1;
    state.audioSources.push(src);
    src.onended = function () { onAudioEnded(src); };
    var started = false;
    try { src.start(when); started = true; } catch (e) { try { src.start(); started = true; } catch (e2) {} }
    if (!started) {
      var idx = state.audioSources.indexOf(src);
      if (idx >= 0) state.audioSources.splice(idx, 1);
      state.audioPending = Math.max(0, state.audioPending - 1);
      // Muvaffaqiyatsiz bo'lak keyingi bo'lakni kechiktirmasin — vaqtni faqat oldingi holatga qaytaramiz.
      if (state.audioNextAt === nextAt) state.audioNextAt = when;
      return;
    }
  }

  /* ---------- ovoz (Gapiring / brauzer TTS) ---------- */
  function refreshVoices() {
    try {
      state.voices = (window.speechSynthesis && window.speechSynthesis.getVoices) ? (window.speechSynthesis.getVoices() || []) : [];
    } catch (e) { state.voices = []; }
  }
  function pickVoice() {
    if (!state.voices.length) refreshVoices();
    var best = null, bestScore = 0;
    for (var i = 0; i < state.voices.length; i++) {
      var v = state.voices[i], lang = String(v.lang || '').toLowerCase(), name = String(v.name || ''), score = 0;
      if (lang === 'uz-uz' || lang === 'uz' || lang.indexOf('uz-') === 0) score = 100;
      else if (/o['‘’`ʻ]?zbek|uzbek/i.test(name)) score = 90;
      else if (lang.indexOf('tr-') === 0) score = 15;
      if (score && v.localService) score += 1;
      if (score > bestScore) { bestScore = score; best = v; }
    }
    return bestScore >= 80 ? best : null;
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
  function speechSupported() { return !!(window.speechSynthesis && typeof SpeechSynthesisUtterance !== 'undefined'); }
  function gapiringReady() {
    return !!(CFG.speak && CFG.tts && CFG.tts.available && CFG.tts.engine === 'gapiring' && !state.forceBrowserTts && getAudio());
  }
  function clearTtsTimer() { if (state.ttsTimer) { clearTimeout(state.ttsTimer); state.ttsTimer = null; } }
  function stopSpeaking() {
    state.ttsToken = (state.ttsToken || 0) + 1;
    clearTtsTimer();
    if (state.ttsAbort) { try { state.ttsAbort.abort(); } catch (e) {} state.ttsAbort = null; }
    if (state.audioSources && state.audioSources.length) {
      state.audioSources.forEach(function (src) {
        try { src.onended = null; src.stop(); } catch (e) {}
      });
    }
    state.audioSources = []; state.audioPending = 0; state.audioNextAt = 0;
    state.ttsQueue.length = 0; state.ttsActive = null; state.ttsBusy = false; state.ttsPulse = 0;
    if (state.cap) state.cap.active = false;
    if (window.speechSynthesis) { try { window.speechSynthesis.cancel(); } catch (e) {} }
  }
  function queueSpeech(text) {
    var out = cleanForSpeech(text);
    if (!out) return;
    if (!gapiringReady() && !speechSupported()) return;
    state.ttsQueue.push(out);
    pumpSpeech();
  }
  function playGapiring(text, token) {
    var ctx = getAudio();
    if (!ctx) return Promise.reject(new Error('AudioContext qo‘llanmaydi'));
    beginSpokenCaption(text, token);
    try { if (ctx.state === 'suspended') ctx.resume(); } catch (e) {}
    var ctrl = window.AbortController ? new AbortController() : null;
    state.ttsAbort = ctrl;
    var playedAny = false;
    var cleanup = function () { if (state.ttsAbort === ctrl) state.ttsAbort = null; };
    return fetch(CFG.speak || '/retail-admin/ai/voice/speak', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/x-ndjson' },
      body: JSON.stringify({ text: text, voice: (CFG.tts && CFG.tts.voice) || 'f1' }),
      signal: ctrl ? ctrl.signal : undefined
    }).then(function (resp) {
      if (!resp.ok || !resp.body) {
        return resp.json().catch(function () { return { error: 'Server xatosi (' + resp.status + ')' }; }).then(function (j) {
          var err = new Error(j.error || ('Server xatosi (' + resp.status + ')'));
          err.played = playedAny; throw err;
        });
      }
      var reader = resp.body.getReader(), dec = new TextDecoder(), buf = '';
      function pump() {
        return reader.read().then(function (res) {
          if (res.done) {
            if (buf.trim()) {
              try {
                var tail = JSON.parse(buf);
                if (tail.type === 'audio') { schedulePcm(tail.pcm, state.ttsSampleRate, token, ctx); playedAny = true; }
                else if (tail.type === 'error') { var te = new Error(tail.message || 'Gapiring xatosi'); te.played = playedAny; throw te; }
              } catch (e) { if (e && e.message) throw e; }
            }
            return;
          }
          buf += dec.decode(res.value, { stream: true });
          var lines = buf.split('\n'); buf = lines.pop();
          for (var i = 0; i < lines.length; i++) {
            var line = lines[i].trim(); if (!line) continue;
            var ev;
            try { ev = JSON.parse(line); } catch (e) { continue; }
            if (ev.type === 'start') {
              state.ttsEngineUsed = 'gapiring';
              state.ttsSampleRate = ev.sample_rate || 24000;
              if (ev.said) state.echoText = clean((state.echoText || '') + ' ' + ev.said);
              setTtsBadge('Gapiring ' + String(ev.model || 'large').charAt(0).toUpperCase() + String(ev.model || 'large').slice(1) + ' v2 · ' + (ev.voice || 'f1'));
            } else if (ev.type === 'audio') {
              schedulePcm(ev.pcm, state.ttsSampleRate, token, ctx); playedAny = true;
            } else if (ev.type === 'error') {
              var e2 = new Error(ev.message || 'Gapiring xatosi'); e2.played = playedAny; throw e2;
            }
          }
          return pump();
        });
      }
      return pump();
    }).catch(function (err) {
      if (err && err.name !== 'AbortError') { try { err.played = !!(err.played || playedAny); } catch (e) {} }
      cleanup();
      throw err;
    }).then(function () { cleanup(); }, function (err) { cleanup(); throw err; });
  }
  function pumpSpeech() {
    if (state.ended) return;
    if (state.ttsBusy) return;
    if (!state.ttsQueue.length) {
      if (state.audioPending <= 0) onSpeechIdle();
      return;
    }
    if (gapiringReady()) {
      // Keyingi gapning sintezi oldingi gap ijro etilayotganda boshlanadi (prefetch) — pauza bo'lmasin.
      // Audio esa `audioNextAt` orqali QAT'IY oldingi gap tugagan joydan ulanadi (ustma-ustlik yo'q).
      // Oldingi tugallanmagan so'rov bo'lsa — bekor qilamiz: bir vaqtda faqat bitta TTS so'rovi bo'ladi.
      if (state.ttsAbort) { try { state.ttsAbort.abort(); } catch (e) {} state.ttsAbort = null; }
      var text = state.ttsQueue.shift(), token = state.ttsToken;
      state.ttsBusy = true;
      setPhase('speaking', state.muted ? 'Javob o‘qilmoqda…' : 'Gapiryapman…');
      playGapiring(text, token).then(function () {
        if (token !== state.ttsToken || state.ended) return;
        if (state.cap && state.cap.token === token && state.cap.active) state.cap.done = true;
        state.ttsBusy = false; pumpSpeech();
      }, function (err) {
        if (token !== state.ttsToken || state.ended) return;
        state.ttsBusy = false;
        if (err && err.name === 'AbortError') return;
        var played = !!(err && err.played);
        state.forceBrowserTts = true;
        setTtsBadge('Brauzer ovozi');
        if (!played) {
          showToast('Gapiring ishlamadi — brauzer ovozi ishlatiladi' + (err && err.message ? ': ' + clean(err.message).slice(0, 120) : ''));
          if (speechSupported()) state.ttsQueue.unshift(text);
          else if (state.cap && state.cap.active) { resetSpokenCaption(); showAnswer(text); }
        }
        pumpSpeech();
      });
      return;
    }
    if (!speechSupported()) {
      state.ttsQueue.length = 0;
      if (state.audioPending <= 0) onSpeechIdle();
      return;
    }
    // Gapiring -> brauzer zaxirasiga o'tishda avval eski Web Audio bo'laklari tugashini kutamiz (ustma-ust ovoz bo'lmasin).
    if (state.audioPending > 0) return;
    // Brauzer ovozi ham bir vaqtda faqat bitta gapirishi mumkin — oldingisi tugamaguncha yangisini boshlamaymiz.
    if (window.speechSynthesis && (window.speechSynthesis.speaking || window.speechSynthesis.pending)) {
      setTimeout(pumpSpeech, 80);
      return;
    }
    var message = state.ttsQueue.shift();
    var u;
    var btoken = state.ttsToken;
    try { u = new SpeechSynthesisUtterance(message); } catch (e) { setTimeout(pumpSpeech, 20); return; }
    u.lang = SR_LANG; u.rate = 1.06; u.pitch = 1;
    var v = pickVoice();
    if (v) { u.voice = v; if (v.lang) u.lang = v.lang; }
    state.ttsActive = u; state.ttsBusy = true; state.ttsEngineUsed = 'browser';
    beginSpokenCaption(message, btoken);
    setPhase('speaking', state.muted ? 'Javob o‘qilmoqda…' : 'Gapiryapman…');
    clearTtsTimer();
    // Zaxira taymer: ba'zi brauzerlarda `onend` kelmay qolsa ham navbat davom etadi.
    state.ttsTimer = setTimeout(function () {
      if (state.ttsActive !== u) return;
      state.ttsActive = null; state.ttsBusy = false; clearTtsTimer(); pumpSpeech();
    }, Math.max(8000, message.length * 130 + 4000));
    u.onstart = function () {
      if (state.ttsActive !== u) return;
      if (state.cap && state.cap.active && state.cap.token === btoken) { state.cap.browser = true; state.cap.browserAt = performance.now() / 1000; }
      if (!state.muted) setPhase('speaking', 'Gapiryapman…');
    };
    u.onboundary = function (ev) {
      if (state.ttsActive !== u || !state.cap || !state.cap.active || state.cap.token !== btoken) return;
      var idx = Number(ev && ev.charIndex ? ev.charIndex : 0);
      var len = Number(ev && ev.charLength ? ev.charLength : 0);
      if (!len) { var m = state.cap.text.slice(idx).match(/^[^\s]+/); len = m ? m[0].length : 1; }
      state.cap.boundary = Math.min(state.cap.text.length, idx + len);
      state.cap.last = '';
    };
    u.onend = function () {
      if (state.ttsActive !== u) return;
      if (state.cap && state.cap.active && state.cap.token === btoken) {
        state.cap.done = true;
        if (state.cap.boundary < 0) state.cap.boundary = state.cap.text.length;
      }
      state.ttsActive = null; state.ttsBusy = false; clearTtsTimer(); pumpSpeech();
    };
    u.onerror = function () {
      if (state.ttsActive !== u) return;
      state.ttsActive = null; state.ttsBusy = false; clearTtsTimer(); pumpSpeech();
    };
    try {
      if (window.speechSynthesis.paused) window.speechSynthesis.resume();
      window.speechSynthesis.speak(u);
    } catch (e) { state.ttsActive = null; state.ttsBusy = false; clearTtsTimer(); setTimeout(pumpSpeech, 30); }
  }
  function onSpeechIdle() {
    if (!state.activeTurn || !state.streamFinished || state.ttsBusy || state.ttsQueue.length || state.audioPending > 0) return;
    finishTurn();
  }
  function normText(s) {
    return clean(s).toLowerCase().replace(/[’‘`ʻʼ]/g, "'").replace(/[^a-z0-9'а-яёўқғҳ ]/gi, ' ').replace(/̃/g, '').replace(/\s+/g, ' ').trim();
  }
  function isEchoTranscript(text) {
    var a = normText(text);
    if (!a) return false;
    var now = Date.now();
    // 1) Brauzer tanishi oldingi savolni qayta qaytargan bo'lsa (sessiya qayta boshlanganda uchraydi)
    if (state.lastSubmittedNorm && a === state.lastSubmittedNorm &&
        now - (state.lastTurnEndedAt || state.lastSubmittedAt || 0) < 5000) return true;
    if (state.lastSent && a === normText(state.lastSent) && now - state.lastSentAt < 5000) return true;
    // 2) Mikrofon o'z javobimizni eshitib qaytargan bo'lsa
    var b = normText(state.lastSpokenText || '');
    if (b && a.length >= 8) {
      if (b.indexOf(a) >= 0) return true;
      var words = a.split(' ').filter(function (w) { return w.length >= 3; });
      if (words.length >= 3) {
        var hit = 0;
        for (var i = 0; i < words.length; i++) if (b.indexOf(words[i]) >= 0) hit += 1;
        if (hit / words.length >= 0.8) return true;
      }
    }
    return false;
  }
  function scheduleListening(ms) {
    if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
    if (state.muted || state.ended || state.activeTurn) return;
    state.listenTimer = setTimeout(function () {
      state.listenTimer = 0;
      if (!state.muted && !state.ended && !state.activeTurn) startListening();
    }, ms == null ? 360 : ms);
  }
  function finishTurn() {
    if (!state.activeTurn) return;
    state.activeTurn = false;
    state.abort = null;
    state.lastTurnEndedAt = Date.now();
    if (state.echoText) state.lastSpokenText = state.echoText;
    else if (clean(state.rawText)) state.lastSpokenText = clean(state.rawText);
    if (state.ended) return;
    if (state.muted) { setPhase('muted', 'Mikrofon o‘chirilgan'); return; }
    // TTS oxiri / aks-sado tarqalishiga qisqa pauza — mikrofon o'z ovozimizni eshitmasin.
    scheduleListening(380);
  }

  /* ---------- javob oqimi: BUTUN javob bitta Gapiring so'rovida (prosodiya/emotsiya uzilmasin) ---------- */
  function appendDelta(piece) {
    if (!piece) return;
    state.rawText += piece;
    // Ovozli suhbatda matnning hammasi emas, faqat o'qilayotgan qismi ko'rinadi (TTS o'qish paytida).
    if (!speechExpected()) showAnswer(state.rawText.trim());
  }
  function finishStream() {
    if (state.streamFinished) return;
    state.streamFinished = true;
    if (clean(state.rawText)) {
      state.lastSpokenText = clean(state.rawText);
      // Gaplarga bo'lib yubormaymiz: Gapiring matnni bir butun sifatida oladi (ichida o'zi xavfsiz bo'laklaydi),
      // shuning uchun ohang, urg'u va emotsiya javobning oxirigacha saqlanadi.
      queueSpeech(state.rawText);
    }
    if (state.pendingAction) queueSpeech('Bu amalni bajarish uchun matnli suhbatda tasdiqlashingiz kerak.');
    if (!state.ttsBusy && state.ttsQueue.length === 0 && state.audioPending <= 0) onSpeechIdle(); else pumpSpeech();
  }
  function handleEvent(ev) {
    if (!ev || !ev.type) return;
    if (ev.type === 'chat') { if (ev.chat_id) state.chatId = ev.chat_id; }
    else if (ev.type === 'thinking') { setActivity('O‘ylayapman…'); if (!state.muted && !state.ttsBusy && state.phase !== 'speaking') setPhase('thinking', 'O‘ylayapman…'); }
    else if (ev.type === 'delta') { state.streamedAny = true; setActivity('Javob yozilmoqda…'); appendDelta(ev.text || ''); }
    else if (ev.type === 'step') { setActivity(''); appendStep(ev.summary || ev.tool || 'Amal bajarildi'); }
    else if (ev.type === 'assistant') {
      if (ev.text) {
        if (!state.streamedAny) { state.streamedAny = true; appendDelta(ev.text); }
        else if (ev.text.length > state.rawText.length && ev.text.indexOf(state.rawText) === 0) {
          appendDelta(ev.text.slice(state.rawText.length));
        }
      }
      if (ev.error) { var em = clean(ev.error); showToast(em); queueSpeech(em); }
      setActivity('');
    }
    else if (ev.type === 'error') { setActivity(''); var msg = clean(ev.message) || 'Xato'; showToast(msg); queueSpeech(msg); }
    else if (ev.type === 'action') {
      if (ev.status === 'PENDING') { state.pendingAction = ev.title || true; appendStep('Tasdiq kutilmoqda: ' + (ev.title || ev.kind || 'amal')); }
      else appendStep((ev.status === 'DONE' ? 'Bajarildi: ' : 'Amal: ') + (ev.title || ev.kind || ''));
      setActivity('');
    }
    else if (ev.type === 'done') { setActivity(''); finishStream(); }
  }

  /* ---------- brauzer SpeechRecognition (streaming, tez) ---------- */
  function clearSilence() { if (state.silenceTimer) { clearTimeout(state.silenceTimer); state.silenceTimer = null; } }
  function stopBrowserRecognition() {
    state.recognizing = false; clearSilence(); clearTimeout(state.restartTimer);
    var r = state.recog; state.recog = null;
    if (!r) return;
    r.onstart = r.onresult = r.onerror = r.onend = r.onspeechend = null;
    try { r.stop(); } catch (e) {}
    try { r.abort(); } catch (e) {}
  }
  function clearCaptured() {
    state.captureGen += 1;
    state.finalText = ''; state.interimText = ''; state.lastFinalPiece = ''; clearSilence();
  }
  function scheduleFinalize(ms) {
    clearSilence();
    var gen = state.captureGen;
    state.silenceTimer = setTimeout(function () {
      state.silenceTimer = null;
      // Eski capture (masalan, oldingi savol) taymeri kech qolib kelsa — e'tiborsiz qoldiramiz.
      if (gen !== state.captureGen) return;
      if (state.muted || state.ended || state.activeTurn) return;
      var text = clean(state.finalText + ' ' + state.interimText);
      if (!text) return;
      var now = Date.now();
      if (isEchoTranscript(text)) {
        clearCaptured(); stopBrowserRecognition(); showUser(''); showToast(''); scheduleListening(220); return;
      }
      if (text === state.lastSent && now - state.lastSentAt < 3000) { clearCaptured(); stopBrowserRecognition(); scheduleListening(220); return; }
      state.lastSent = text; state.lastSentAt = now;
      clearCaptured();
      stopBrowserRecognition();
      sendTurn(text);
    }, ms || SILENCE_MS);
  }
  function onRecResult(ev) {
    if (state.muted || state.ended || state.activeTurn) return;
    state.speechPulse = 1;
    var finals = '', interim = '';
    for (var i = ev.resultIndex; i < ev.results.length; i++) {
      var res = ev.results[i]; if (!res) continue;
      var t = (res[0] && res[0].transcript) || '';
      if (res.isFinal) finals += ' ' + t; else interim += ' ' + t;
    }
    var f = clean(finals);
    if (f && normText(f) !== normText(state.lastFinalPiece)) { state.finalText = clean(state.finalText + ' ' + f); state.lastFinalPiece = f; }
    state.interimText = clean(interim);
    var shown = clean(state.finalText + ' ' + state.interimText);
    if (shown) { showUser(shown); scheduleFinalize(SILENCE_MS); }
  }
  function onRecError(ev) {
    var code = (ev && ev.error) || '';
    clearTimeout(state.restartTimer);
    if (code === 'no-speech' || code === 'aborted') return;
    if (code === 'not-allowed') {
      stopBrowserRecognition(); state.muted = true; updateMic();
      showError('Mikrofonga ruxsat berilmadi — manzil qatoridagi 🔒 belgisidan mikrofonga ruxsat bering');
      setPhase('muted', 'Mikrofon o‘chirilgan'); return;
    }
    if (code === 'language-not-supported' || code === 'service-not-allowed' || code === 'network' || code === 'audio-capture') {
      state.forceFallback = true; stopBrowserRecognition();
      if (!state.muted && !state.ended && !state.activeTurn) startFallbackListening();
      return;
    }
    state.errorCount += 1;
    stopBrowserRecognition();
    if (state.errorCount >= 2) { state.forceFallback = true; if (!state.muted && !state.ended && !state.activeTurn) startFallbackListening(); return; }
    if (!state.muted && !state.ended && !state.activeTurn) state.restartTimer = setTimeout(startBrowserRecognition, 500);
  }
  function startBrowserRecognition() {
    clearTimeout(state.restartTimer); state.restartTimer = null;
    if (state.muted || state.ended || state.activeTurn || state.recognizing) return;
    if (state.silenceTimer) return;                     // finalizatsiya kutilmoqda — yangi sessiya ochmaymiz
    if (!SR) { state.forceFallback = true; startFallbackListening(); return; }
    var r;
    try { r = new SR(); } catch (e) { state.forceFallback = true; startFallbackListening(); return; }
    state.captureGen += 1;
    state.recog = r; state.recognizing = true; state.finalText = ''; state.interimText = ''; state.lastFinalPiece = '';
    r.lang = SR_LANG; r.continuous = true; r.interimResults = true; r.maxAlternatives = 1;
    r.onstart = function () { if (state.recog !== r) return; if (!state.muted && !state.activeTurn) setPhase('listening', 'Tinglayapman…'); };
    r.onresult = function (ev) { if (state.recog === r) onRecResult(ev); };
    r.onspeechend = function () { if (state.recog !== r) return; if (clean(state.finalText + ' ' + state.interimText)) scheduleFinalize(SPEECH_END_MS); };
    r.onerror = function (ev) { if (state.recog === r) onRecError(ev); };
    r.onend = function () {
      if (state.recog !== r) return;
      state.recog = null; state.recognizing = false;
      if (!state.muted && !state.ended && !state.activeTurn && !state.forceFallback) {
        if (state.silenceTimer) { /* taymerdagi matn yuboriladi */ }
        else if (clean(state.finalText + ' ' + state.interimText)) scheduleFinalize(SPEECH_END_MS);
        else state.restartTimer = setTimeout(startBrowserRecognition, 140);
      }
    };
    try { r.start(); } catch (e) { state.recog = null; state.recognizing = false; state.forceFallback = true; startFallbackListening(); }
  }

  /* ---------- server transkripsiyasi: VAD + WAV ---------- */
  function releaseFallbackStream() {
    if (state.stream) { state.stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); state.stream = null; }
    if (state.ac) { try { state.ac.close(); } catch (e) {} state.ac = null; }
    state.an = null; state.fbBuf = null; state.fbMeasured = false;
  }
  function stopFallback() {
    if (state.fbRaf) { cancelAnimationFrame(state.fbRaf); state.fbRaf = 0; }
    state.fbActive = false; state.fbStarting = false; state.fbRecording = false;
    state.fbLoudFrames = 0; state.micLevel = 0;
    var mr = state.mr; state.mr = null;
    if (mr) {
      mr.ondataavailable = mr.onstop = null;
      try { if (mr.state !== 'inactive') mr.stop(); } catch (e) {}
    }
    if (state.fbAbort) { try { state.fbAbort.abort(); } catch (e) {} state.fbAbort = null; }
    state.chunks = [];
    releaseFallbackStream();
  }
  function micErrorMessage(err) {
    var n = (err && err.name) || '';
    if (n === 'NotAllowedError' || n === 'SecurityError') return 'Mikrofonga ruxsat berilmadi — manzil qatoridagi 🔒 belgisidan mikrofonga ruxsat bering';
    if (n === 'NotFoundError' || n === 'OverconstrainedError') return 'Mikrofon topilmadi — ulanganini tekshiring';
    if (n === 'NotReadableError' || n === 'AbortError') return 'Mikrofon boshqa dasturda band — o‘sha dasturni yopib, qayta urinib ko‘ring';
    return 'Mikrofonni ochib bo‘lmadi';
  }
  function setupAudio(stream) {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      state.ac = new AC();
      state.an = state.ac.createAnalyser();
      state.an.fftSize = 1024;
      state.ac.createMediaStreamSource(stream).connect(state.an);
      state.fbBuf = new Float32Array(state.an.fftSize);
      state.fbMeasured = !!state.an.getFloatTimeDomainData;
    } catch (e) { state.an = null; state.fbBuf = null; state.fbMeasured = false; }
  }
  function readLevel() {
    if (!state.an || !state.fbMeasured || !state.fbBuf) return -1;
    state.an.getFloatTimeDomainData(state.fbBuf);
    var sum = 0, pk = 0;
    for (var i = 0; i < state.fbBuf.length; i++) {
      var v = state.fbBuf[i]; sum += v * v; if (v > pk) pk = v; else if (-v > pk) pk = -v;
    }
    if (pk > state.fbPeak) state.fbPeak = pk;
    return Math.sqrt(sum / state.fbBuf.length);
  }
  function startFallbackListening() {
    if (state.muted || state.ended || state.activeTurn || state.fbActive || state.fbStarting) return;
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
      showError('Bu brauzerda ovoz yozish qo‘llanmaydi — Chrome, Edge yoki Safari’ning yangi versiyasini oching');
      setPhase('error', 'Brauzer qo‘llamaydi'); return;
    }
    setPhase('listening', 'Tinglayapman…');
    state.fbStarting = true;
    navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .then(function (stream) {
        state.fbStarting = false;
        if (state.muted || state.ended || state.activeTurn) { stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); return; }
        state.stream = stream; setupAudio(stream); startFallbackCycle();
      })
      .catch(function (err) {
        state.fbStarting = false;
        if ((err && err.name) === 'NotAllowedError') {
          state.muted = true; updateMic();
          showError(micErrorMessage(err)); setPhase('muted', 'Mikrofon o‘chirilgan');
        } else {
          showError(micErrorMessage(err)); setPhase('error', 'Mikrofon xatosi');
        }
      });
  }
  function startFallbackCycle() {
    if (state.muted || state.ended || state.activeTurn || !state.stream) return;
    var mr;
    try { mr = new MediaRecorder(state.stream); } catch (e) { showError('Ovoz yozib bo‘lmadi'); setPhase('error', 'Yozib bo‘lmadi'); return; }
    state.mr = mr; state.chunks = []; state.fbRecording = false; state.fbActive = true;
    state.fbSpeechAt = 0; state.fbLastLoud = 0; state.fbLoudFrames = 0; state.fbPeak = 0; state.micLevel = 0;
    if (!state.fbMeasured) {
      stopFallback();
      showError('Mikrofon darajasini aniqlab bo‘lmadi — boshqa brauzerda urinib ko‘ring');
      setPhase('error', 'Mikrofon xatosi'); return;
    }
    mr.ondataavailable = function (e) { if (e.data && e.data.size) state.chunks.push(e.data); };
    mr.onstop = function () { if (state.mr !== mr) return; state.mr = null; onFallbackStopped(mr); };
    state.fbRaf = requestAnimationFrame(fallbackTick);
  }
  function fallbackTick(now) {
    if (!state.fbActive || state.muted || state.ended || !state.mr) return;
    var level = readLevel(), mr = state.mr;
    if (level < 0) {
      stopFallback();
      showError('Mikrofon darajasini aniqlab bo‘lmadi — boshqa brauzerda urinib ko‘ring');
      setPhase('error', 'Mikrofon xatosi'); return;
    }
    state.micLevel = level;
    if (!state.fbRecording) {
      if (level >= 0.045) state.fbLoudFrames += 1; else state.fbLoudFrames = 0;
      if (state.fbLoudFrames >= 3) {
        state.fbLoudFrames = 0; state.chunks = []; state.fbPeak = 0;
        state.fbSpeechAt = now; state.fbLastLoud = now;
        try { mr.start(200); state.fbRecording = true; } catch (e) {
          showError('Ovoz yozib bo‘lmadi'); setPhase('error', 'Yozib bo‘lmadi'); return;
        }
      }
    } else {
      var sec = (now - state.fbSpeechAt) / 1000;
      if (level >= 0.03) state.fbLastLoud = now;
      if (now - state.fbLastLoud >= FALLBACK_SILENCE_MS || sec >= MAX_CAPTURE_MS / 1000) {
        state.fbActive = false; if (state.fbRaf) cancelAnimationFrame(state.fbRaf); state.fbRaf = 0;
        try { mr.stop(); } catch (e) { state.mr = null; onFallbackStopped(mr); }
        return;
      }
    }
    state.fbRaf = requestAnimationFrame(fallbackTick);
  }
  function onFallbackStopped(mr) {
    state.fbRecording = false;
    var chunks = state.chunks || []; state.chunks = [];
    var dur = state.fbSpeechAt ? (performance.now() - state.fbSpeechAt) / 1000 : 0;
    var measured = state.fbMeasured, peak = state.fbPeak;
    releaseFallbackStream();
    if (state.muted || state.ended || state.activeTurn) return;
    if (!chunks.length || dur < FALLBACK_MIN_MS || (measured && peak < 0.01)) {
      startFallbackListening(); return;
    }
    var blob = new Blob(chunks, { type: (mr && mr.mimeType) || 'audio/webm' });
    setPhase('transcribing', 'Tushunyapman…');
    toWav(blob).then(postStt).then(function (text) {
      if (state.muted || state.ended || state.activeTurn) return;
      if (!clean(text)) throw new Error('Gap aniqlanmadi — aniqroq gapirib, qayta urinib ko‘ring');
      if (isEchoTranscript(text)) { showUser(''); showToast(''); scheduleListening(260); return; }
      sendTurn(text);
    }).catch(function (err) {
      if (state.ended) return;
      if (state.muted) { setPhase('muted', 'Mikrofon o‘chirilgan'); return; }
      var msg = (err && err.message) ? err.message : 'Ovozni matnga aylantirib bo‘lmadi';
      showToast(msg); setPhase('listening', 'Tinglayapman…');
      setTimeout(function () { if (!state.muted && !state.ended && !state.activeTurn) startFallbackListening(); }, 600);
    });
  }
  function postStt(wav) {
    var fd = new FormData();
    fd.append('file', wav, 'savol.wav');
    fd.append('lang', SERVER_LANG);
    if (CFG.provider_id != null) fd.append('provider_id', String(CFG.provider_id));
    return fetch(CFG.stt || '/retail-admin/ai/voice', {
      method: 'POST', credentials: 'same-origin', headers: { 'Accept': 'application/json' }, body: fd
    }).then(function (r) {
      return r.json().catch(function () { return { error: 'Server xatosi (' + r.status + ')' }; }).then(function (j) {
        if (!r.ok || j.error) throw new Error(j.error || 'Server xatosi (' + r.status + ')');
        return j.text || '';
      });
    });
  }
  function toWav(blob) {
    var AC = window.AudioContext || window.webkitAudioContext, OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    return blob.arrayBuffer().then(function (buf) {
      var ctx = new AC();
      return new Promise(function (ok, no) { ctx.decodeAudioData(buf, ok, no); })
        .then(function (a) { try { ctx.close(); } catch (e) {} return a; }, function (e) { try { ctx.close(); } catch (x) {} throw e; });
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
    str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVE'); str(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
    for (var i = 0, o = 44; i < n; i++, o += 2) {
      var s = Math.max(-1, Math.min(1, data[i]));
      v.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return new Blob([buf], { type: 'audio/wav' });
  }

  /* ---------- loop ---------- */
  function startListening() {
    if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
    if (state.muted || state.ended || state.activeTurn) return;
    if (state.silenceTimer) return;
    var err = readinessError();
    if (err) { showError(err, 'Ovozli suhbat tayyor emas'); return; }
    showToast('');
    if (state.forceFallback || !SR) startFallbackListening();
    else startBrowserRecognition();
  }
  function stopListening() {
    if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
    stopBrowserRecognition();
    stopFallback();
    clearCaptured();
  }
  function sendTurn(text) {
    text = clean(text);
    if (!text || state.activeTurn || state.ended || state.muted) return;
    state.lastSubmitted = text; state.lastSubmittedNorm = normText(text); state.lastSubmittedAt = Date.now();
    state.echoText = '';
    showUser(text);
    showToast('');
    stopListening();
    resetAnswer();
    stopSpeaking();
    state.activeTurn = true;
    setPhase('thinking', 'O‘ylayapman…');
    state.abort = window.AbortController ? new AbortController() : null;
    var body = {
      chat_id: state.chatId, text: text, voice: true,
      provider_id: CFG.provider_id, model: CFG.model
    };
    fetch(CFG.send || '/retail-admin/ai/send', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/x-ndjson' },
      body: JSON.stringify(body), signal: state.abort ? state.abort.signal : undefined
    }).then(function (resp) {
      if (!resp.ok || !resp.body || (resp.headers.get('content-type') || '').indexOf('ndjson') < 0) {
        return resp.json().catch(function () { return { error: 'Server xatosi (' + resp.status + ')' }; })
          .then(function (j) { throw new Error(j.error || 'Xato'); });
      }
      var reader = resp.body.getReader(), dec = new TextDecoder(), buf = '';
      function pump() {
        return reader.read().then(function (res) {
          if (res.done) {
            if (buf.trim()) { try { handleEvent(JSON.parse(buf)); } catch (e) {} }
            finishStream(); return;
          }
          buf += dec.decode(res.value, { stream: true });
          var lines = buf.split('\n'); buf = lines.pop();
          lines.forEach(function (line) { if (!line.trim()) return; try { handleEvent(JSON.parse(line)); } catch (e) {} });
          return pump();
        });
      }
      return pump();
    }).catch(function (err) {
      if (state.ended) return;
      if (err && err.name === 'AbortError') { state.streamFinished = true; finishTurn(); return; }
      var msg = clean(err && err.message) || 'Aloqa uzildi — qayta urinib ko‘ring';
      showToast(msg);
      queueSpeech(msg);
      finishStream();
    });
  }
  function toggleMute() {
    if (state.ended) return;
    unlockAudio();
    if (state.muted) {
      state.muted = false; updateMic(); showToast('');
      if (state.listenTimer) { clearTimeout(state.listenTimer); state.listenTimer = 0; }
      if (!state.activeTurn) startListening();
      else if (state.phase === 'muted') setPhase(state.ttsBusy ? 'speaking' : 'thinking', state.ttsBusy ? 'Gapiryapman…' : 'O‘ylayapman…');
    } else {
      state.muted = true; updateMic(); stopListening();
      if (!state.activeTurn || state.phase === 'listening') setPhase('muted', 'Mikrofon o‘chirilgan');
    }
  }
  function finishCall() {
    if (state.ended) return;
    state.ended = true; state.muted = true; state.activeTurn = false;
    updateMic(); stopListening(); stopSpeaking(); clearTimeout(state.restartTimer); clearTimeout(state.silenceTimer); clearTimeout(state.listenTimer); state.listenTimer = 0;
    if (state.abort) { try { state.abort.abort(); } catch (e) {} state.abort = null; }
    setPhase('ended', 'Suhbat tugadi');
    var target = (CFG && CFG.back) || '/retail-admin/ai';
    try { window.location.assign(target); } catch (e) { window.location.href = target; }
  }

  function init() {
    updateMic();
    setTtsBadge(ttsLabel());
    if (noteTtsEl && CFG.tts && CFG.tts.available && !CFG.tts.loaded) noteTtsEl.textContent = ttsLabel() + ' · tayyorlanmoqda…';
    for (var i = 0; i < bars.length; i++) bars[i].style.setProperty('--h', (0.22 + 0.14 * Math.sin(i * 0.7)).toFixed(2));
    if (window.speechSynthesis) {
      refreshVoices();
      try { if (window.speechSynthesis.addEventListener) window.speechSynthesis.addEventListener('voiceschanged', refreshVoices); } catch (e) {}
    }
    if (micBtn) micBtn.addEventListener('click', toggleMute);
    if (finishBtn) finishBtn.addEventListener('click', finishCall);
    root.addEventListener('pointerdown', unlockAudio);
    document.addEventListener('keydown', unlockAudio);
    window.addEventListener('pagehide', function () {
      state.ended = true; state.muted = true;
      stopListening(); stopSpeaking();
    });
    initFx();
    state.visRaf = requestAnimationFrame(animateVisuals);
    var err = readinessError();
    if (err) {
      updateMic();
      showError(err, 'Ovozli suhbat tayyor emas');
      setPhase('error', 'Ovozli suhbat tayyor emas');
      return;
    }
    setPhase('boot', 'Tayyorlanmoqda…');
    setTimeout(function () { if (!state.ended && !state.muted) startListening(); }, 80);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
