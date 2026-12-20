/* MX Manager — masofaviy shablon muharriri (panel ichida, jonli kanal orqali).
   Dasturning JSON modeli bilan ishlaydi: GET/POST/PUT/DELETE /api/templates. Har o'zgarishda
   canvas (mm → px) yangilanadi, «Saqlash» dan keyin serverning ANIQ PNG preview'i olinadi.
   Dizayn: mxe- sinflari — panelning global uslublariga tegmaydi. */
(function () {
  'use strict';
  var CFG = window.MX_EDITOR || {};
  var D = CFG.device || {};
  var API = CFG.api || '';
  var WRITE = !!CFG.writable;
  var body = document.getElementById('mx-body');
  if (!body || !D.id) return;

  var E = { tpl: null, sel: null, scale: 0, dirty: false, saving: false, sample: null,
            prevUrl: null, fonts: null, variables: null, keyTarget: null, styleClip: null,
            side: 'tools', aiHistory: [], aiProposal: null, aiBusy: false, aiUndo: null,
            aiFx: null, aiFxRaf: 0, aiFxTimers: [], aiDirtyBefore: null,
            editor: false, drag: null };

  var TYPE_LABEL = { text: 'Matn', price: 'Narx', barcode: 'Shtrix', qr: 'QR', line: 'Chiziq',
                     rect: 'Ramka', image: 'Rasm', raw: 'EZPL' };
  var WHEN = [['', 'Doim'], ['discount', 'Chegirma bo‘lsa'], ['no_discount', 'Chegirmasiz'],
              ['promo', 'Aksiya bo‘lsa'], ['no_promo', 'Aksiyasiz'], ['tiers', 'Pog‘onali narx bo‘lsa'],
              ['no_tiers', 'Pog‘onali narxsiz'], ['filled', 'Bo‘sh bo‘lmasa']];
  var SYMBOLS = ['auto', 'code128', 'ean13', 'ean8', 'upca', 'code39', 'itf', 'itf14', 'codabar'];
  var OVERFLOW = ['clip', 'wrap', 'shrink', 'ellipsis'];
  var ALIGN = ['left', 'center', 'right'];
  var VALIGN = ['top', 'middle', 'bottom'];
  var CURRENCY_POS = ['right', 'below', 'none'];
  var TAIL = ['same', 'small', 'raised'];
  var ECL = ['L', 'M', 'Q', 'H'];
  var PAPERS = [['A4', 210, 297], ['A3', 297, 420], ['A5', 148, 210], ['A6', 105, 148],
                ['Letter', 215.9, 279.4], ['Legal', 215.9, 355.6]];

  function esc(v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function num(v) { var n = Number(v); return isFinite(n) ? n : 0; }
  function fx(v) { return (Math.round(num(v) * 100) / 100).toString(); }
  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function imgSrc(b64) {
    var s = String(b64 || '');
    var mime = s.indexOf('/9j/') === 0 ? 'image/jpeg' : 'image/png';
    return 'data:' + mime + ';base64,' + s;
  }
  function newId() { var s = ''; for (var i = 0; i < 8; i++) s += '0123456789abcdef'[Math.floor(Math.random() * 16)]; return s; }
  function toast(text, kind) {
    var old = document.querySelector('.mxe-toast'); if (old) old.remove();
    var t = document.createElement('div'); t.className = 'mxe-toast ' + (kind || '');
    t.textContent = text || ''; document.body.appendChild(t);
    setTimeout(function () { if (t.parentNode) t.remove(); }, kind === 'err' ? 5200 : 2600);
  }
  function say(text, kind) { if (window.mxSay) window.mxSay(text, kind); }
  function get(path) {
    if (window.mxGetDev) return window.mxGetDev(path);
    return fetch(API + path, { credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status)); return j; }); });
  }
  function send(path, method, payload) {
    if (window.mxSendDev) return window.mxSendDev(path, method || 'POST', payload || {});
    return fetch(API + path, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Method': method || 'POST' },
      body: JSON.stringify(payload || {}) }).then(function (r) {
        return r.json().then(function (j) { if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status)); return j; });
      });
  }
  function fetchDev(path, opts) {
    if (window.mxDevFetch) return window.mxDevFetch(path, opts || {});
    return fetch(API + '/' + path, Object.assign({ credentials: 'same-origin' }, opts || {}));
  }

  /* ------------------------------------------------------------------ model */
  function blankTemplate() {
    return { name: 'Yangi shablon', width_mm: 58, height_mm: 40, gap_mm: 3, dpi: 203,
             darkness: -1, speed: -1, default_mode: '', orientation: 'portrait', rotation: 0,
             elements: [], variables: {}, created: Date.now() / 1000, updated: Date.now() / 1000,
             description: '', kind: 'label', sheet: {}, price_amount: 0, price_unit: 'g', price_round: 0 };
  }
  function defaultProps(type) {
    if (type === 'text') return { text: 'Matn', font: 'DejaVu Sans', font_size: 12, bold: false,
      font_weight: '', align: 'left', valign: 'top', overflow: 'clip', max_lines: 0, line_spacing: 1.2,
      letter_spacing: 0, padding: 0, uppercase: false, underline: false, min_font_size: 4,
      italic: false, strikethrough: false, text_case: '', stroke_width: 0, border: 0,
      color: '#000000', bg_color: '', opacity: 100, tier_sep: '→', tier_currency: '', tier_gap: ' · ' };
    if (type === 'price') return { value: '{{price}}', currency: '{{currency_label}}', font: 'DejaVu Sans',
      font_size: 32, currency_size: 12, currency_pos: 'right', currency_gap: 2, tail_mode: 'same',
      tail_scale: 1, separator: ' ', decimals: 'auto', bold: true, align: 'left', valign: 'top',
      inverse: false, color: '#000000', bg_color: '', opacity: 100 };
    if (type === 'barcode') return { data: '{{barcode}}', symbology: 'auto', show_text: true,
      text_position: '', text_size: 8, module: 0, quiet_zone: 0, color: '#000000', bg_color: '', opacity: 100 };
    if (type === 'qr') return { data: '{{external_id}}', ecl: 'M', quiet_zone: 0, color: '#000000', bg_color: '', opacity: 100 };
    if (type === 'line') return { thickness: 0.5, style: 'solid', dash_mm: 1, color: '#000000', opacity: 100 };
    if (type === 'rect') return { thickness: 0.5, style: 'solid', dash_mm: 1, radius_mm: 0, filled: false,
      color: '#000000', fill_color: '', opacity: 100 };
    if (type === 'image') return { path: '', data_base64: '', source: '', keep_aspect: true, fit: '',
      invert: false, flip_h: false, flip_v: false, mono: 'auto', threshold: 160, gray: false, opacity: 100 };
    if (type === 'raw') return { commands: '' };
    return {};
  }
  function newElement(type) {
    var sizes = { text: [30, 6], price: [36, 13], barcode: [40, 14], qr: [16, 16], line: [30, 0.6],
                  rect: [30, 20], image: [20, 20], raw: [20, 6] };
    var wh = sizes[type] || [20, 8];
    return { type: type, id: newId(), name: '', x: 2, y: 2, w: wh[0], h: wh[1], rotation: 0,
             locked: false, visible: true, when: '', slot: 0, group: '', props: defaultProps(type) };
  }
  function updateTplField(key, value) { E.tpl[key] = value; }
  function normalizeModel(t) {
    if (!t || typeof t !== 'object') throw new Error('obyekt kerak');
    if (!Array.isArray(t.elements)) t.elements = [];
    t.elements = t.elements.filter(function (e) { return e && typeof e === 'object'; });
    t.elements.forEach(function (e) {
      if (!e.id) e.id = newId();
      if (!e.props || typeof e.props !== 'object' || Array.isArray(e.props)) e.props = {};
      if (!e.type) e.type = 'text';
    });
    return t;
  }
  function selection() { return E.tpl ? (E.tpl.elements || []).filter(function (e) { return e.id === E.sel; })[0] : null; }

  /* ------------------------------------------------------------------ load / open */
  function loadTemplate(id) {
    body.innerHTML = '<div class="mx-loading"><span class="mx-spin"></span><span>Shablon yuklanmoqda…</span></div>';
    get('/templates/' + encodeURIComponent(id)).then(function (j) {
      E.tpl = normalizeModel(j.template || j); E.sel = E.tpl.elements[0] ? E.tpl.elements[0].id : null;
      E.dirty = false; E.scale = 0; E.prevUrl = null; E.editor = true; window.mxEditorOpen = true;
      loadAIHistory();
      E.aiUndo = null; E.aiDirtyBefore = null; cmpClose();
      renderEditor();
      setTimeout(refreshPreview, 60);
    }).catch(function (e) { toast(e.message || e, 'err');
      if (window.mxTab) window.mxTab('templates'); });
  }
  window.mxEditTemplate = function (id) { if (id) loadTemplate(id); };
  window.mxEditorDirty = function () { return !!(E.editor && E.dirty); };
  window.mxEditorStatus = function (online) {
    var pill = document.querySelector('.mxe-top .mx-pill');
    if (!pill) return;
    pill.className = 'mx-pill ' + (online ? 'ok' : 'mute');
    pill.textContent = online ? 'Jonli kanal' : 'HTTP zaxira';
  };
  window.mxNewTemplate = function () {
    if (!WRITE) return;
    E.tpl = blankTemplate(); E.sel = null; E.dirty = false; E.scale = 0; E.prevUrl = null;
    E.editor = true; window.mxEditorOpen = true;
    loadAIHistory();
    E.aiHistory = []; E.aiProposal = null; E.aiUndo = null; E.aiDirtyBefore = null; cmpClose();
    saveAIHistory();
    renderEditor();
  };

  /* ------------------------------------------------------------------ editor shell */
  function renderEditor() {
    if (!E.tpl) return;
    var t = E.tpl;
    body.innerHTML = '<div class="mxe">' +
      '<div class="mxe-top">' +
        '<button class="mxe-btn" data-mxe="back">← Shablonlar</button>' +
        '<div class="grow"><input class="mxe-name" id="mxe-name" maxlength="180" value="' + esc(t.name || '') + '" placeholder="Shablon nomi"></div>' +
        '<span class="mxe-dirty" id="mxe-dirty">● Saqlanmagan</span>' +
        '<span class="mx-pill ' + (D.online ? 'ok' : 'mute') + '">' + (D.online ? 'Jonli kanal' : 'HTTP zaxira') + '</span>' +
        '<button class="mxe-btn" data-mxe="json">JSON</button>' +
        '<button class="mxe-btn" data-mxe="preview">Aniq ko‘rinish</button>' +
        '<button class="mxe-btn pri" data-mxe="save"' + (WRITE ? '' : ' disabled') + '>Saqlash</button>' +
        '<button class="mxe-btn" data-mxe="print"' + (WRITE ? '' : ' disabled') + '>Chop etish</button>' +
      '</div>' +
      '<div class="mxe-grid"><div class="mxe-main">' +
        '<div class="mxe-canvas-wrap"><div id="mxe-stage" class="mxe-stage"></div></div>' +
        '<div class="mxe-tools"><span>O‘lcham: ' + fx(t.width_mm) + ' × ' + fx(t.height_mm) + ' mm</span>' +
          '<span style="flex:1"></span><button class="mxe-btn" data-mxe="zoom-out">−</button>' +
          '<span id="mxe-zoom"></span><button class="mxe-btn" data-mxe="zoom-in">+</button>' +
          '<button class="mxe-btn" data-mxe="fit">Moslash</button>' +
          '<button class="mxe-btn" data-mxe="ai-compare" id="mxe-cmp-open" hidden>Avval / Keyin</button>' +
          '<button class="mxe-btn" data-mxe="ai-undo" id="mxe-ai-undo" hidden>↶ AI o‘zgarishi</button></div>' +
      '</div><aside class="mxe-side">' +
        '<div class="mxe-side-tabs">' +
          '<button type="button" class="mxe-sidtab" data-side="tools">Shablon sozlamalari</button>' +
          '<button type="button" class="mxe-sidtab" data-side="ai">AI yordamchi</button>' +
        '</div>' +
        '<div class="mxe-tools-pane" id="mxe-tools-pane">' +
          '<section class="mxe-sec"><h3>Shablon sozlamalari</h3><div class="mxe-fields" id="mxe-tpl-fields"></div></section>' +
          '<section class="mxe-sec"><h3>Elementlar <span class="n" id="mxe-el-count"></span></h3>' +
            '<div class="mxe-add" id="mxe-add"></div><div class="mxe-list" id="mxe-list"></div></section>' +
          '<section class="mxe-sec"><h3>Tanlangan element</h3><div id="mxe-inspector"></div></section>' +
          '<div class="mxe-prev-wrap"><div class="mxe-prev-head"><span>Aniq ko‘rinish (server)</span>' +
            '<small id="mxe-prev-state">—</small></div><div class="mxe-prev" id="mxe-prev">' +
            '<div class="note">Shablon saqlangach serverning aniq PNG ko‘rinishi shu yerda chiqadi.</div>' +
          '</div></div>' +
          '<section class="mxe-sec" id="mxe-json-sec" hidden><h3>JSON (to‘liq model)</h3>' +
            '<div class="mxe-json"><textarea id="mxe-json" spellcheck="false"></textarea></div>' +
            '<div class="mxe-actions"><button class="mxe-btn pri" data-mxe="json-apply">Qo‘llash</button>' +
            '<button class="mxe-btn" data-mxe="json-copy">Nusxalash</button></div></section>' +
        '</div>' +
        '<div class="mxe-ai-pane" id="mxe-ai-pane" hidden>' +
          '<div class="mxe-ai">' +
            '<div class="mxe-ai-head"><div><b>AI etiketka yordamchisi</b>' +
              '<small>Faqat shu shablon uchun — omborchi ham bemalol ishlatadi</small></div>' +
              '<span class="mx-pill mute" id="mxe-ai-state">AI</span>' +
              '<button type="button" class="mxe-btn" data-mxe="ai-clear" style="height:26px;padding:0 8px;font-size:10.5px">Tarixni tozalash</button></div>' +
            '<div class="mxe-ai-msgs" id="mxe-ai-msgs"></div>' +
            '<div class="mxe-ai-chips" id="mxe-ai-chips">' +
              '<button type="button" data-ai-chip="58×40 narx etiketkasi yarat: nom, narx va shtrix-kod">58×40 narx etiketkasi</button>' +
              '<button type="button" data-ai-chip="Faqat nom va narx qolsin, hammasi toza va yirik bo‘lsin">Faqat nom va narx</button>' +
              '<button type="button" data-ai-chip="Narxni kattaroq qil, nomni ikki qatorga sig‘dir">Narxni kattaroq</button>' +
              '<button type="button" data-ai-chip="A4 varaq shabloni qil: tovar nomi, narxi va shtrix-kodi">A4 varaq</button>' +
            '</div>' +
            '<div class="mxe-ai-input"><textarea id="mxe-ai-text" rows="2" placeholder="Masalan: 58×40 narx etiketkasi yarat: nom, narx, shtrix-kod"></textarea>' +
              '<button type="button" class="mxe-btn pri" data-mxe="ai-send">Yuborish</button></div>' +
            '<div class="mxe-ai-note">AI natijani darhol kanvasda ko‘rsatadi — yoqmasa «Bekor qilish» bosilsa avvalgi holat qaytadi.</div>' +
          '</div>' +
        '</div>' +
        '<datalist id="mxe-fonts"></datalist>' +
      '</aside></div></div>';
    var name = document.getElementById('mxe-name');
    if (name) {
      name.addEventListener('input', function () { E.tpl.name = name.value; markDirty(); });
    }
    renderTplFields(); renderAdd(); renderList(); renderInspector(); renderCanvas();
    renderAIChat();
    applySide(E.side || 'tools');
    updateDirty();
    syncAIBtns();
  }

  function applySide(side) {
    E.side = side === 'ai' ? 'ai' : 'tools';
    Array.prototype.forEach.call(document.querySelectorAll('.mxe-sidtab'), function (b) {
      b.classList.toggle('on', b.getAttribute('data-side') === E.side);
    });
    var tools = document.getElementById('mxe-tools-pane');
    var ai = document.getElementById('mxe-ai-pane');
    if (tools) tools.hidden = E.side === 'ai';
    if (ai) ai.hidden = E.side !== 'ai';
    if (E.side === 'ai') renderAIChat();
  }
  function aiText(text) {
    return esc(text || '').replace(/\n/g, '<br>');
  }
  function renderAIChat() {
    var box = document.getElementById('mxe-ai-msgs'); if (!box) return;
    var st = document.getElementById('mxe-ai-state');
    if (st) {
      st.textContent = E.aiBusy ? 'O‘ylayapti…' : 'AI';
      st.className = 'mx-pill ' + (E.aiBusy ? 'warn' : 'mute');
    }
    var h = '';
    if (!E.aiHistory.length && !E.aiProposal) {
      h += '<div class="mxe-ai-hint">Etiketkani oddiy so‘z bilan ayting — AI natijani <b>darhol kanvasda</b> ko‘rsatadi. ' +
        'Masalan: «58×40 narx etiketkasi yarat: nom, narx va shtrix-kod». Yoqsa «Qoldirish», yoqmasa «Bekor qilish».</div>';
    }
    E.aiHistory.forEach(function (m) {
      h += '<div class="mxe-ai-msg ' + (m.role === 'user' ? 'user' : 'ai') +
        (m.error ? ' err' : (m.warn ? ' warn' : '')) + '">' +
        '<div class="mxe-ai-bubble">' + aiText(m.text) + '</div></div>';
    });
    if (E.aiProposal) {
      h += '<div class="mxe-ai-prop"><b>' + (WRITE ? 'O‘zgarish kanvasda ko‘rsatildi' : 'Taklif tayyor') + '</b>' +
        '<p>' + aiText(E.aiProposal.summary || (WRITE ? 'Yangi ko‘rinish darhol chizildi.' : 'Ko‘rish uchun taklif.')) +
          (WRITE ? ' — yoqsa «Qoldirish», yoqmasa «Bekor qilish».' : '.') + '</p>' +
        '<div class="mxe-act"><button type="button" class="mxe-btn pri" data-mxe="ai-apply"' +
          (WRITE ? '' : ' disabled') + '>Qoldirish</button>' +
        '<button type="button" class="mxe-btn" data-mxe="ai-cancel">Bekor qilish</button>' +
        '<button type="button" class="mxe-btn" data-mxe="ai-compare">Avval / Keyin</button></div>' +
        (WRITE ? '<div class="mxe-ai-note">Saqlash — yuqoridagi «Saqlash» tugmasida.</div>'
               : '<div class="mxe-ai-note">Faqat ko‘rish huquqi — o‘zgartirish uchun administratorga murojaat qiling.</div>') +
        '</div>';
    }
    if (E.aiBusy) h += '<div class="mxe-ai-msg ai"><div class="mxe-ai-bubble mxe-ai-typing">' +
      '<span></span><span></span><span></span></div></div>';
    box.innerHTML = h;
    box.scrollTop = box.scrollHeight;
  }
  function aiTemplateForSend() {
    var tpl = clone(E.tpl || {});
    (tpl.elements || []).forEach(function (e) {
      if (e && e.props) { delete e.props.data_base64; delete e.props.path; }
    });
    return tpl;
  }
  function sendAI(text) {
    text = String(text || '').trim();
    if (!text || E.aiBusy) return;
    var ta = document.getElementById('mxe-ai-text');
    if (ta) ta.value = '';
    var priorHistory = E.aiHistory.filter(function (m) { return !m.error; }).slice(-20).map(function (m) {
      return { role: m.role === 'user' ? 'user' : 'assistant', content: m.text };
    });
    E.aiHistory.push({ role: 'user', text: text });
    E.aiProposal = null;
    E.aiBusy = true;
    saveAIHistory();
    renderAIChat();
    aiFxThinking();
    fetch('/retail-admin/mxmanager/template-ai', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
      body: JSON.stringify({ device_id: D.id, template: aiTemplateForSend(), message: text,
                             history: priorHistory })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok || j.error) throw new Error(j.error || ('HTTP ' + r.status));
        return j;
      });
    }).then(function (j) {
      E.aiBusy = false;
      if (j.template) {
        var before = clone(E.tpl);
        aiFxStop();
        E.aiUndo = before; E.aiDirtyBefore = !!E.dirty;
        E.aiProposal = { template: j.template, summary: j.summary || j.reply || '',
                         model: j.model || '', provider: j.provider || '' };
        if (WRITE) {
          // natija DARHOL kanvasda — qo‘lda tasdiqlash kartasi o‘rniga jonli ko‘rinish
          E.tpl = mergeAITemplate(j.template);
          E.sel = E.tpl.elements[0] ? E.tpl.elements[0].id : null;
          E.scale = 0;
          markDirty();
          var nm = document.getElementById('mxe-name');
          if (nm) nm.value = E.tpl.name || '';
          renderTplFields(); renderList(); renderInspector(); renderCanvas(); updateDirty(); syncAIBtns();
        }
        aiFxPreview(j.template, before);
        E.aiHistory.push({ role: 'assistant',
                           text: (j.summary || j.reply || 'Taklif tayyor.') +
                             '  ·  Kanvasda ko‘rsatildi' + (j.model ? '  ·  ' + j.model : '') });
      } else {
        E.aiHistory.push({ role: 'assistant', warn: !!j.unchanged,
                           text: j.reply || 'Yana aniqroq ayting.' });
        aiFxStop();
      }
      saveAIHistory();
      renderAIChat();
    }).catch(function (e) {
      E.aiBusy = false;
      aiFxStop();
      E.aiHistory.push({ role: 'assistant', error: true,
                         text: (e.message || String(e)) + ' — administrator «MX Agent → Provayderlar»ni tekshirsin.' });
      saveAIHistory();
      renderAIChat();
    });
  }
  function mergeAITemplate(proposal) {
    var out = clone(proposal || {});
    var cur = E.tpl || {};
    var old = {};
    (cur.elements || []).forEach(function (e) { if (e && e.id) old[e.id] = e; });
    out.id = cur.id; out.created = cur.created;
    (out.elements || []).forEach(function (e) {
      if (!e || !e.props) return;
      var prev = old[e.id];
      if (e.type === 'image' && prev && prev.props) {
        if (!e.props.data_base64) e.props.data_base64 = prev.props.data_base64 || '';
        if (!e.props.path) e.props.path = prev.props.path || '';
      }
    });
    return normalizeModel(out);
  }
  function restoreAIBefore() {
    if (E.aiUndo) E.tpl = clone(E.aiUndo);
    E.aiUndo = null; E.aiProposal = null; cmpClose(); aiFxStop();
    E.dirty = !!E.aiDirtyBefore;
    E.aiDirtyBefore = null;
    E.sel = E.tpl.elements[0] ? E.tpl.elements[0].id : null;
    E.scale = 0;
    var nm = document.getElementById('mxe-name'); if (nm) nm.value = E.tpl.name || '';
    renderTplFields(); renderList(); renderInspector(); renderCanvas(); updateDirty(); syncAIBtns();
  }
  function applyAI() {
    if (!E.aiProposal) return;
    aiFxStop();
    if (!WRITE) { toast('Faqat ko‘rish huquqi', 'err'); return; }
    E.aiProposal = null;
    cmpClose();
    saveAIHistory();
    if (E.side === 'ai') renderAIChat();
    syncAIBtns();
    applySide('tools');
    toast('O‘zgarish qoldirildi — «Avval / Keyin» bilan solishtirib, «Saqlash»ni bosing', 'ok');
  }
  function cancelAI() {
    if (!E.aiProposal && !E.aiUndo) return;
    restoreAIBefore();
    E.aiHistory.push({ role: 'assistant', text: 'AI o‘zgarishi bekor qilindi — shablon avvalgi holatiga qaytdi.' });
    saveAIHistory();
    renderAIChat();
    toast('Bekor qilindi — avvalgi holat qaytdi', 'ok');
  }
  function undoAI() {
    if (!E.aiUndo) return;
    restoreAIBefore();
    E.aiHistory.push({ role: 'assistant', text: 'AI o‘zgarishi qaytarildi — avvalgi holat tiklandi.' });
    saveAIHistory();
    renderAIChat();
    toast('Avvalgi holat tiklandi', 'ok');
  }

  function aiHistoryKey() {
    return 'mxm-ai-' + D.id + '-' + ((E.tpl && E.tpl.id) || 'new');
  }
  function loadAIHistory() {
    try {
      var raw = localStorage.getItem(aiHistoryKey());
      var list = raw ? JSON.parse(raw) : [];
      E.aiHistory = Array.isArray(list) ? list.filter(function (m) {
        return m && (m.role === 'user' || m.role === 'assistant') && typeof m.text === 'string';
      }).slice(-40) : [];
    } catch (e) { E.aiHistory = []; }
    E.aiProposal = null;
  }
  function saveAIHistory() {
    try { localStorage.setItem(aiHistoryKey(), JSON.stringify((E.aiHistory || []).slice(-40))); } catch (e) {}
  }

  /* ------------------------------------------------------------ AI kanvas animatsiyasi */
  var AI_CURSOR_SVG = '<svg viewBox="0 0 12 18" aria-hidden="true"><path d="M1 1 L1 14.2 L4.4 10.9 L6.9 16.6 L9.4 15.5 L6.9 9.9 L11.2 9.4 Z"></path></svg>';

  function aiFxClearTimers() {
    (E.aiFxTimers || []).forEach(function (id) { clearTimeout(id); });
    E.aiFxTimers = [];
    if (E.aiFxRaf && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(E.aiFxRaf);
    E.aiFxRaf = 0; E.aiFx = null;
  }
  function aiFxStop() {
    aiFxClearTimers();
    var fx = document.getElementById('mxe-ai-fx');
    if (fx && fx.parentNode) fx.parentNode.removeChild(fx);
  }
  function aiFxLater(fn, ms) {
    var id = setTimeout(function () {
      E.aiFxTimers = (E.aiFxTimers || []).filter(function (x) { return x !== id; });
      fn();
    }, ms);
    E.aiFxTimers = E.aiFxTimers || [];
    E.aiFxTimers.push(id);
    return id;
  }
  function aiFxHud(fx, text) {
    var hud = document.getElementById('mxe-ai-hud');
    if (!hud) {
      hud = document.createElement('div');
      hud.id = 'mxe-ai-hud'; hud.className = 'mxe-ai-hud';
      fx.appendChild(hud);
    }
    hud.innerHTML = '<span class="dot"></span><b>' + esc(text) + '</b><span class="dot"></span>';
    return hud;
  }
  function aiFxCursor(label) {
    var c = document.createElement('div');
    c.className = 'mxe-ai-cur';
    c.innerHTML = AI_CURSOR_SVG + '<span>' + esc(label) + '</span>';
    return c;
  }
  function aiFxThinking() {
    aiFxStop();
    if (!E.tpl) return;
    var stage = document.getElementById('mxe-stage');
    if (!stage) return;
    var w = Math.max(60, stage.clientWidth || 200), h = Math.max(40, stage.clientHeight || 120);
    var fx = document.createElement('div');
    fx.id = 'mxe-ai-fx'; fx.className = 'mxe-ai-fx thinking';
    stage.appendChild(fx);
    aiFxHud(fx, 'Etiketka skanerlanmoqda…');
    var grid = document.createElement('div');
    grid.className = 'mxe-ai-grid';
    fx.appendChild(grid);
    var scan = document.createElement('div');
    scan.className = 'mxe-ai-scan';
    fx.appendChild(scan);
    var beam = document.createElement('div');
    beam.className = 'mxe-ai-beam';
    fx.appendChild(beam);
    var frame = document.createElement('div');
    frame.className = 'mxe-ai-frame';
    frame.innerHTML = '<span></span><span></span><span></span><span></span>';
    fx.appendChild(frame);
    var names = ['Joylashuv', 'Matn', 'Narx', 'Dizayn'];
    var cursors = names.map(function (n, i) {
      var el = aiFxCursor('AI · ' + n);
      fx.appendChild(el);
      return { el: el, x: w * (0.18 + i * 0.2), y: h * (0.32 + (i % 2) * 0.28),
               tx: Math.random() * w, ty: Math.random() * h };
    });
    function place(c) { c.el.style.transform = 'translate(' + c.x.toFixed(1) + 'px,' + c.y.toFixed(1) + 'px)'; }
    cursors.forEach(place);
    if (typeof requestAnimationFrame !== 'function') return;
    function tick() {
      if (!document.getElementById('mxe-ai-fx')) return;
      cursors.forEach(function (c) {
        var dx = c.tx - c.x, dy = c.ty - c.y;
        var d = Math.sqrt(dx * dx + dy * dy);
        if (d < 5) { c.tx = Math.random() * w; c.ty = Math.random() * h; }
        else { c.x += dx / d * 1.7; c.y += dy / d * 1.7; }
        place(c);
      });
      E.aiFxRaf = requestAnimationFrame(tick);
    }
    E.aiFxRaf = requestAnimationFrame(tick);
  }
  function aiFxChanged(a, b) {
    if (!a || !b) return true;
    if (String(a.type) !== String(b.type)) return true;
    var keys = ['x', 'y', 'w', 'h', 'visible', 'locked', 'rotation', 'when', 'slot'];
    for (var i = 0; i < keys.length; i++) {
      var av = a[keys[i]] == null ? '' : a[keys[i]], bv = b[keys[i]] == null ? '' : b[keys[i]];
      if (String(av) !== String(bv)) return true;
    }
    return JSON.stringify(a.props || {}) !== JSON.stringify(b.props || {});
  }
  function aiFxLabel(el) {
    var nm = String((el && el.name) || '').trim();
    if (nm) return nm;
    return TYPE_LABEL[el && el.type] || (el && el.type) || 'Element';
  }
  function aiFxPreview(proposal, before) {
    aiFxStop();
    if (!E.tpl || !proposal) return;
    var stage = document.getElementById('mxe-stage');
    if (!stage) return;
    var s = currentScale();
    var prev = before || E.tpl;
    var oldMap = {}, newMap = {};
    (prev.elements || []).forEach(function (e) { if (e && e.id) oldMap[e.id] = e; });
    (proposal.elements || []).forEach(function (e) { if (e && e.id) newMap[e.id] = e; });
    var actions = [];
    (proposal.elements || []).forEach(function (e) {
      if (!e || !e.id) return;
      if (!oldMap[e.id]) actions.push({ kind: 'new', el: e });
      else if (aiFxChanged(oldMap[e.id], e)) actions.push({ kind: 'move', el: e });
    });
    (prev.elements || []).forEach(function (e) {
      if (e && e.id && !newMap[e.id]) actions.push({ kind: 'del', el: e });
    });
    if (!actions.length) return;
    var fx = document.createElement('div');
    fx.id = 'mxe-ai-fx'; fx.className = 'mxe-ai-fx';
    stage.appendChild(fx);
    aiFxHud(fx, 'AI ' + actions.length + ' ta o‘zgarish kiritdi');
    var homes = [[10, Math.max(10, stage.clientHeight - 26)],
                 [Math.max(10, stage.clientWidth - 92), Math.max(10, stage.clientHeight - 26)],
                 [Math.max(10, stage.clientWidth - 92), 26]];
    var cursors = ['AI · Dizayn', 'AI · Joylashuv', 'AI · Matn'].map(function (label, i) {
      var node = aiFxCursor(label);
      node.style.transform = 'translate(' + homes[i][0] + 'px,' + homes[i][1] + 'px)';
      fx.appendChild(node);
      return node;
    });
    var reduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    var step = reduced ? 30 : 260;
    actions.slice(0, 14).forEach(function (a, i) {
      aiFxLater(function () {
        var el = a.el || {};
        var x = num(el.x) * s, y = num(el.y) * s;
        var w = Math.max(2, num(el.w) * s), h = Math.max(2, num(el.h) * s);
        var mark = document.createElement('div');
        mark.className = 'mxe-ai-mark ' + a.kind;
        mark.style.left = x + 'px'; mark.style.top = y + 'px';
        mark.style.width = w + 'px'; mark.style.height = h + 'px';
        if (y < 20) mark.className += ' low';
        var inner = '<i>' + esc((a.kind === 'del' ? 'Olib tashlandi · '
          : (a.kind === 'new' ? 'Yangi · ' : 'O‘zgardi · ')) + aiFxLabel(el)) + '</i>';
        if (a.kind !== 'del' && (el.type === 'text' || el.type === 'price') && el.props) {
          var txt = String(el.type === 'price' ? (el.props.value || '') : (el.props.text || '')).slice(0, 90);
          var fs = num(el.type === 'price' ? (el.props.font_size || 24) : (el.props.font_size || 10)) * 25.4 / 72 * s;
          if (txt) inner += '<span class="tx" style="font-size:' + Math.max(3, fs).toFixed(1) + 'px">' + esc(txt) + '</span>';
        }
        mark.innerHTML = inner;
        fx.appendChild(mark);
        if (!reduced) {
          var cursor = cursors[i % cursors.length];
          cursor.style.transition = 'transform .45s cubic-bezier(.22,.9,.24,1)';
          cursor.style.transform = 'translate(' + (x + Math.min(40, w * 0.6)) + 'px,' +
            (y + Math.min(26, h * 0.7)) + 'px)';
        }
      }, i * step);
    });
    aiFxLater(function () {
      var hud = document.getElementById('mxe-ai-hud');
      if (hud) hud.innerHTML = '<span class="dot"></span><b>Tekshirib, «Qo‘llash»ni bosing</b><span class="dot"></span>';
      fx.classList.add('done');
    }, actions.length * step + 220);
    aiFxLater(function () { aiFxStop(); }, actions.length * step + 3600);
  }

  /* ------------------------------------------------------------ avval / keyin taqqoslash */
  function cmpClose() {
    var box = document.getElementById('mxe-compare');
    if (box && box.parentNode) box.parentNode.removeChild(box);
    document.body.classList.remove('mxe-cmp-on');
  }
  function cmpSet(pct) {
    pct = Math.max(0, Math.min(100, num(pct)));
    var side = document.getElementById('mxe-cmp-new');
    var line = document.getElementById('mxe-cmp-line');
    var range = document.getElementById('mxe-cmp-range');
    if (side) side.style.clipPath = 'inset(0 0 0 ' + pct + '%)';
    if (line) line.style.left = pct + '%';
    if (range && num(range.value) !== pct) range.value = pct;
  }
  function aiCompare() {
    if (!E.aiUndo) { toast('Taqqoslash uchun avvalgi holat yo‘q', 'err'); return; }
    var wrap = document.querySelector('.mxe-canvas-wrap');
    if (!wrap) return;
    cmpClose();
    var s = currentScale();
    var oldT = E.aiUndo, newT = E.tpl || {};
    var ow = Math.max(20, num(oldT.width_mm) * s), oh = Math.max(20, num(oldT.height_mm) * s);
    var nw = Math.max(20, num(newT.width_mm) * s), nh = Math.max(20, num(newT.height_mm) * s);
    var box = document.createElement('div');
    box.id = 'mxe-compare'; box.className = 'mxe-cmp';
    box.innerHTML =
      '<div class="mxe-cmp-head"><b>Avval va keyin</b><span>Chiziqni suring — farqni ko‘rasiz</span>' +
        '<button type="button" class="mxe-btn" data-mxe="compare-close">Yopish</button></div>' +
      '<div class="mxe-cmp-view" style="width:' + Math.max(ow, nw) + 'px;height:' + Math.max(oh, nh) + 'px">' +
        '<div class="mxe-cmp-side" style="width:' + ow + 'px;height:' + oh + 'px">' +
          stageMarkup(oldT, s, false) + '</div>' +
        '<div class="mxe-cmp-side" id="mxe-cmp-new" style="width:' + nw + 'px;height:' + nh + 'px;' +
          'clip-path:inset(0 0 0 50%)">' + stageMarkup(newT, s, false) + '</div>' +
        '<div class="mxe-cmp-line" id="mxe-cmp-line" style="left:50%"></div>' +
        '<span class="mxe-cmp-tag l">Avval</span><span class="mxe-cmp-tag r">Keyin · AI</span>' +
      '</div>' +
      '<input type="range" min="0" max="100" value="50" class="mxe-cmp-range" id="mxe-cmp-range" ' +
        'aria-label="Avval va keyin holat">' +
      '<div class="mxe-cmp-hint">Chapda — avvalgi holat, o‘ngda — AI natijasi. Chiziqni suring yoki slayderni yurgizing.</div>';
    document.body.appendChild(box);
    document.body.classList.add('mxe-cmp-on');
    var slider = box.querySelector('#mxe-cmp-range');
    if (slider) slider.oninput = function () { cmpSet(slider.value); };
    var closeBtn = box.querySelector('[data-mxe="compare-close"]');
    if (closeBtn) closeBtn.onclick = function () { cmpClose(); };
    box.onclick = function (ev) { if (ev.target === box) cmpClose(); };
    var view = box.querySelector('.mxe-cmp-view');
    if (view) {
      view.onpointerdown = function (ev) {
        var r = view.getBoundingClientRect();
        if (r.width) cmpSet((ev.clientX - r.left) / r.width * 100);
      };
    }
    cmpSet(50);
  }
  function syncAIBtns() {
    var c = document.getElementById('mxe-cmp-open');
    var u = document.getElementById('mxe-ai-undo');
    if (c) c.hidden = !E.aiUndo;
    if (u) u.hidden = !E.aiUndo;
  }

  var DEFAULT_SHEET = { paper: 'A4', page_orientation: 'portrait', margin_top_mm: 10, margin_right_mm: 10,
    margin_bottom_mm: 10, margin_left_mm: 10, columns: 0, rows: 0, gap_x_mm: 4, gap_y_mm: 4,
    direction: 'row', align: 'center', cut_marks: true, block_border: false, dpi: 0,
    label_width_mm: 0, label_height_mm: 0, page_width_mm: 0, page_height_mm: 0,
    background: '', block_fill: '', mark_color: '#000000' };
  function sheetSettings() {
    if (!E.tpl.sheet || typeof E.tpl.sheet !== 'object') E.tpl.sheet = {};
    Object.keys(DEFAULT_SHEET).forEach(function (k) {
      if (!(k in E.tpl.sheet)) E.tpl.sheet[k] = DEFAULT_SHEET[k];
    });
    return E.tpl.sheet;
  }
  function paperSize(name, orientation) {
    var q = PAPERS.filter(function (x) { return x[0] === name; })[0];
    if (!q) return null;
    return orientation === 'landscape' ? [q[2], q[1]] : [q[1], q[2]];
  }
  function tText(label, attr, val, full) {
    return '<label class="mxe-f' + (full ? ' full' : '') + '"><span>' + esc(label) + '</span>' +
      '<input ' + attr + ' value="' + esc(val == null ? '' : val) + '"></label>';
  }
  function tNum(label, attr, val, step) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><input type="number" step="' + (step || 1) + '" ' +
      attr + ' value="' + esc(fx(val)) + '"></label>';
  }
  function tSelect(label, attr, opts, val) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><select ' + attr + '>' +
      opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' +
        (String(val) === String(o[0]) ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join('') +
      '</select></label>';
  }
  function tCheck(label, attr, val) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><span class="chk">' +
      '<input type="checkbox" ' + attr + (val ? ' checked' : '') + '></span></label>';
  }
  function tGroup(title) { return '<div class="mxe-f full mxe-grp"><span>' + esc(title) + '</span></div>'; }
  function sheetColor(label, key, val, allowNone) {
    var v = String(val == null ? '' : val);
    var hex = /^#[0-9a-fA-F]{6}$/.test(v) ? v : '#000000';
    return '<label class="mxe-f"><span>' + esc(label) + '</span><div class="mxe-color">' +
      '<input type="color" data-sheet-color="' + esc(key) + '" value="' + esc(hex) + '">' +
      '<input type="text" data-sheet-color="' + esc(key) + '" value="' + esc(v) + '" placeholder="#000000">' +
      (allowNone ? '<button type="button" class="mxe-btn mxe-color-x" data-sheet-clear="' + esc(key) +
        '" title="Rangsiz">×</button>' : '') + '</div></label>';
  }
  function templateVariableNames() {
    var names = Object.keys(E.tpl.variables || {});
    var builtins = (E.variables && E.variables.builtins) || ['date', 'time', 'datetime', 'year', 'month', 'day', 'counter'];
    (E.tpl.elements || []).forEach(function (e) {
      var p = e.props || {};
      ['text', 'value', 'data', 'commands', 'currency'].forEach(function (k) {
        var txt = String(p[k] == null ? '' : p[k]);
        var re = /\{\{\s*([^{}]+?)\s*\}\}/g, m;
        while ((m = re.exec(txt))) {
          var name = m[1];
          if (names.indexOf(name) < 0 && builtins.indexOf(name) < 0) names.push(name);
        }
      });
    });
    return names;
  }
  function setKind(kind) {
    var t = E.tpl;
    if (t.kind === kind) return;
    if (kind === 'sheet') {
      var s = sheetSettings();
      if (!(t.elements || []).some(function (e) { return int(e.slot) > 0; })) {
        (t.elements || []).forEach(function (e) { e.slot = 1; });
      }
      var size = paperSize(s.paper, s.page_orientation);
      if (size && (num(t.width_mm) !== size[0] || num(t.height_mm) !== size[1])) {
        s.label_width_mm = num(t.width_mm); s.label_height_mm = num(t.height_mm);
        t.width_mm = size[0]; t.height_mm = size[1];
      }
      t.kind = 'sheet';
    } else {
      var sh = sheetSettings();
      sh.page_width_mm = num(t.width_mm); sh.page_height_mm = num(t.height_mm);
      if (num(sh.label_width_mm) > 0 && num(sh.label_height_mm) > 0) {
        t.width_mm = num(sh.label_width_mm); t.height_mm = num(sh.label_height_mm);
      } else {
        t.width_mm = Math.min(num(t.width_mm), 220); t.height_mm = Math.min(num(t.height_mm), 400);
      }
      t.kind = 'label';
    }
    E.scale = 0; markDirty(); renderTplFields(); renderCanvas(); renderInspector();
    var meta = body.querySelector('.mxe-tools span');
    if (meta) meta.textContent = 'O‘lcham: ' + fx(t.width_mm) + ' × ' + fx(t.height_mm) + ' mm';
  }
  function setPaper(name, orientation) {
    var t = E.tpl, s = sheetSettings();
    if (orientation) s.page_orientation = orientation;
    if (name) s.paper = name;
    var size = paperSize(s.paper, s.page_orientation);
    if (size) { t.width_mm = size[0]; t.height_mm = size[1]; }
    else if (orientation === 'landscape' || orientation === 'portrait') {
      var tmp = t.width_mm; t.width_mm = t.height_mm; t.height_mm = tmp;
    }
    E.scale = 0; markDirty(); renderTplFields(); renderCanvas();
    var meta = body.querySelector('.mxe-tools span');
    if (meta) meta.textContent = 'O‘lcham: ' + fx(t.width_mm) + ' × ' + fx(t.height_mm) + ' mm';
  }
  function renderTplFields() {
    var box = document.getElementById('mxe-tpl-fields'); if (!box) return;
    var t = E.tpl, sheet = t.kind === 'sheet';
    var s = sheet ? sheetSettings() : null;
    var h = tSelect('Turi', 'data-tpl="kind"', [['label', 'Etiketka (Godex)'], ['sheet', 'Varaq (A4 / A3, oddiy printer)']], t.kind);
    if (sheet) {
      var papers = PAPERS.map(function (q) { return [q[0], q[0] + ' · ' + q[1] + '×' + q[2] + ' mm']; });
      papers.push(['custom', 'Boshqa o‘lcham']);
      h += tSelect('Qog‘oz', 'data-paper="1"', papers, s.paper || 'custom') +
        tSelect('Qog‘oz yo‘nalishi', 'data-sheet="page_orientation"', [['portrait', 'To‘g‘ri'], ['landscape', 'Yoniga']], s.page_orientation) +
        tNum('Eni (mm)', 'data-tpl="width_mm"', t.width_mm, 0.5) +
        tNum('Bo‘yi (mm)', 'data-tpl="height_mm"', t.height_mm, 0.5) +
        tGroup('Chekkalar') +
        tNum('Tepa (mm)', 'data-sheet="margin_top_mm"', s.margin_top_mm, 1) +
        tNum('O‘ng (mm)', 'data-sheet="margin_right_mm"', s.margin_right_mm, 1) +
        tNum('Past (mm)', 'data-sheet="margin_bottom_mm"', s.margin_bottom_mm, 1) +
        tNum('Chap (mm)', 'data-sheet="margin_left_mm"', s.margin_left_mm, 1) +
        tGroup('Bloklar to‘ri') +
        tNum('Ustunlar (0 = avto)', 'data-sheet="columns"', s.columns, 1) +
        tNum('Qatorlar (0 = avto)', 'data-sheet="rows"', s.rows, 1) +
        tNum('Oraliq X (mm)', 'data-sheet="gap_x_mm"', s.gap_x_mm, 0.5) +
        tNum('Oraliq Y (mm)', 'data-sheet="gap_y_mm"', s.gap_y_mm, 0.5) +
        tSelect('Tartib', 'data-sheet="direction"', [['row', 'Qatorma-qator'], ['column', 'Ustunma-ustun']], s.direction) +
        tSelect('Joylashuv', 'data-sheet="align"', [['center', 'Markazda'], ['start', 'Chap yuqorida']], s.align) +
        tCheck('Kesish belgilari', 'data-sheet="cut_marks"', s.cut_marks) +
        tCheck('Blok ramkasi', 'data-sheet="block_border"', s.block_border) +
        tGroup('Varaq ranglari') +
        sheetColor('Fon', 'background', s.background, true) +
        sheetColor('Blok ichi', 'block_fill', s.block_fill, true) +
        sheetColor('Belgilar rangi', 'mark_color', s.mark_color, false) +
        tSelect('Sifat (DPI)', 'data-sheet="dpi"', [['0', 'Printer sozlamasi'], ['150', '150'], ['203', '203'], ['300', '300'], ['600', '600']], s.dpi) +
        '<div class="mxe-f full mxe-actions-row"><button type="button" class="mxe-btn" data-sheet-act="add">+ Blok</button>' +
        '<button type="button" class="mxe-btn" data-sheet-act="arrange">To‘rga joylash</button>' +
        '<button type="button" class="mxe-btn" data-sheet-act="apply">Dizaynni bloklarga qo‘yish</button></div>' +
        '<p class="mxe-note full">Varaq shabloni oddiy printerga chiqadi; har elementga «Blok» raqami beriladi.</p>';
    } else {
      h += tNum('Eni (mm)', 'data-tpl="width_mm"', t.width_mm, 0.5) +
        tNum('Bo‘yi (mm)', 'data-tpl="height_mm"', t.height_mm, 0.5) +
        tNum('Oraliq (mm)', 'data-tpl="gap_mm"', t.gap_mm, 0.5) +
        tSelect('Yo‘nalish', 'data-tpl="orientation"', [['portrait', 'To‘g‘ri'], ['landscape', 'Yoniga']], t.orientation) +
        tSelect('Burilish', 'data-tpl="rotation"', [['0', '0°'], ['90', '90°'], ['180', '180°'], ['270', '270°']], t.rotation) +
        tSelect('Standart rejim', 'data-tpl="default_mode"', [['', 'Avto'], ['ezpl', 'EZPL buyruqlar'], ['bitmap', 'Bitmap (rasm)']], t.default_mode) +
        tNum('Qoralik (-1 = avto)', 'data-tpl="darkness"', t.darkness, 1) +
        tNum('Tezlik (-1 = avto)', 'data-tpl="speed"', t.speed, 1) +
        '<p class="mxe-note full">Etiketka {w} × {h} mm. Yoniga rejimda dizayn 90° burilib chiqadi.</p>'.replace('{w}', fx(t.width_mm)).replace('{h}', fx(t.height_mm));
    }
    h += tText('Izoh', 'data-tpl="description"', t.description || '', true);
    h += tGroup('Narx miqdori') +
      tNum('Miqdor (0 = 1 birlik)', 'data-tpl="price_amount"', t.price_amount, 1) +
      tSelect('Birlik', 'data-tpl="price_unit"', [['g', 'gramm (g)'], ['kg', 'kilogramm (kg)'], ['pcs', 'dona']], t.price_unit) +
      tSelect('Yaxlitlash', 'data-tpl="price_round"', [['0', 'Avtomatik'], ['10', '10'], ['100', '100'], ['1000', '1000']], t.price_round) +
      '<p class="mxe-note full">0 — narx 1 birlik uchun chiqadi. 100 g / 1.5 kg / 10 dona kiritilsa, narx shu miqdorga hisoblanadi.</p>';
    var names = templateVariableNames();
    if (names.length) {
      h += tGroup('Ma’lumotlar (shablon o‘zgaruvchilari)');
      names.forEach(function (n) {
        h += tText('{{' + n + '}}', 'data-var="' + esc(n) + '"', (t.variables || {})[n] || '', true);
      });
    }
    box.innerHTML = h;
    box.onclick = function (ev) {
      var t2 = ev.target.closest && ev.target.closest('[data-sheet-act]');
      if (t2) { ev.preventDefault(); sheetAction(t2.getAttribute('data-sheet-act')); return; }
      var c2 = ev.target.closest && ev.target.closest('[data-sheet-clear]');
      if (c2) {
        ev.preventDefault(); s[c2.getAttribute('data-sheet-clear')] = '';
        markDirty(); renderTplFields(); return;
      }
    };
    box.oninput = box.onchange = function (ev) {
      var e = ev.target;
      if (!e || !e.getAttribute) return;
      if (e.hasAttribute('data-paper')) { setPaper(e.value, null); return; }
      if (e.hasAttribute('data-sheet-act')) { sheetAction(e.getAttribute('data-sheet-act')); return; }
      if (e.hasAttribute('data-sheet-color')) {
        var sk = e.getAttribute('data-sheet-color'); s[sk] = e.value; markDirty(); renderCanvas(); return;
      }
      if (e.hasAttribute('data-sheet-clear')) {
        s[e.getAttribute('data-sheet-clear')] = ''; markDirty(); renderTplFields(); return;
      }
      if (e.hasAttribute('data-sheet')) {
        var skey = e.getAttribute('data-sheet');
        var sv = e.type === 'checkbox' ? e.checked : e.value;
        if (e.type === 'number') sv = num(sv);
        sheetSettings()[skey] = sv;
        if (skey === 'page_orientation') { setPaper(null, sv); return; }
        markDirty(); renderCanvas(); return;
      }
      if (e.hasAttribute('data-var')) {
        t.variables = t.variables || {};
        t.variables[e.getAttribute('data-var')] = e.value;
        markDirty(); renderCanvas(); return;
      }
      if (!e.hasAttribute('data-tpl')) return;
      var k = e.getAttribute('data-tpl');
      var v = e.type === 'checkbox' ? e.checked : e.value;
      if (['width_mm', 'height_mm', 'gap_mm', 'rotation', 'darkness', 'speed', 'price_amount', 'price_round'].indexOf(k) >= 0) v = num(v);
      if (k === 'kind') { setKind(v); return; }
      if (k === 'price_unit') v = String(v);
      t[k] = v;
      if (sheet && (k === 'width_mm' || k === 'height_mm')) s.paper = 'custom';
      markDirty();
      if (['width_mm', 'height_mm', 'orientation'].indexOf(k) >= 0) { E.scale = 0; renderCanvas(); }
      var meta = body.querySelector('.mxe-tools span');
      if (meta) meta.textContent = 'O‘lcham: ' + fx(t.width_mm) + ' × ' + fx(t.height_mm) + ' mm';
    };
  }
  function sheetAction(what) {
    if (!E.tpl || !E.tpl.id) { toast('Avval shablonni saqlang', 'err'); return; }
    send('/templates/' + encodeURIComponent(E.tpl.id) + '/blocks/' + what, 'POST', {}).then(function (j) {
      if (j.template) { E.tpl = normalizeModel(j.template); E.sel = null; E.scale = 0; markDirty(); renderEditor(); }
      toast('Bajarildi', 'ok');
    }).catch(function (e) {
      toast('Dastur amalni bajarmadi: ' + (e.message || e), 'err');
    });
  }

  function renderAdd() {
    var box = document.getElementById('mxe-add'); if (!box) return;
    if (!WRITE) { box.innerHTML = '<span class="mxe-note">Faqat ko‘rish — tahrirlash uchun ruxsat yo‘q.</span>'; return; }
    box.innerHTML = Object.keys(TYPE_LABEL).map(function (type) {
      return '<button class="mxe-btn" data-add="' + type + '">+ ' + TYPE_LABEL[type] + '</button>';
    }).join('');
    box.querySelectorAll('[data-add]').forEach(function (b) {
      b.addEventListener('click', function () { addElement(b.getAttribute('data-add')); });
    });
  }

  function renderList() {
    var box = document.getElementById('mxe-list'); if (!box) return;
    var e = document.getElementById('mxe-el-count'); if (e) e.textContent = (E.tpl.elements || []).length;
    var rows = (E.tpl.elements || []).map(function (el, i) {
      var label = elementLabel(el);
      return '<div class="mxe-row ' + (el.id === E.sel ? 'on ' : '') + (el.visible === false ? 'off' : '') +
        '" data-sel="' + esc(el.id) + '" title="' + esc(label) + '">' +
        '<span class="t">' + esc(TYPE_LABEL[el.type] || el.type) + '</span>' +
        '<span class="nm">' + esc(label) + '</span>' +
        '<button class="x" data-vis="' + esc(el.id) + '" title="Ko‘rinishi">' +
          (el.visible === false ? '◌' : '◉') + '</button></div>';
    }).join('');
    box.innerHTML = rows || '<div class="mxe-empty">Element yo‘q — yuqoridagi tugmalar bilan qo‘shing.</div>';
    box.querySelectorAll('[data-sel]').forEach(function (r) {
      r.addEventListener('click', function (ev) {
        if (ev.target.closest('[data-vis]')) return;
        E.sel = r.getAttribute('data-sel'); renderList(); renderInspector(); renderCanvas();
      });
    });
    box.querySelectorAll('[data-vis]').forEach(function (b) {
      b.addEventListener('click', function (ev) {
        ev.stopPropagation(); var el = byId(b.getAttribute('data-vis'));
        if (!el || !WRITE) return; el.visible = el.visible === false; markDirty(); renderList(); renderCanvas();
      });
    });
  }

  function elementLabel(el) {
    var p = el.props || {};
    if (el.name) return el.name;
    if (el.type === 'text') return String(p.text || 'Matn').replace(/\s+/g, ' ').slice(0, 34);
    if (el.type === 'price') return String(p.value || 'Narx').slice(0, 34);
    if (el.type === 'barcode' || el.type === 'qr') return String(p.data || TYPE_LABEL[el.type]).slice(0, 34);
    if (el.type === 'image') return p.source === 'product' ? 'Tovar rasmi' : (p.data_base64 ? 'Rasm' : 'Rasm (bo‘sh)');
    if (el.type === 'raw') return String(p.commands || 'EZPL').slice(0, 30);
    return TYPE_LABEL[el.type] || el.type;
  }
  function byId(id) { return (E.tpl.elements || []).filter(function (e) { return e.id === id; })[0]; }

  /* ------------------------------------------------------------------ canvas */
  function fitScale() {
    var wrap = document.querySelector('.mxe-canvas-wrap');
    var maxW = Math.max(220, (wrap ? wrap.clientWidth : 560) - 30);
    var maxH = 430;
    var t = E.tpl;
    return Math.max(0.35, Math.min(12, Math.min(maxW / Math.max(10, num(t.width_mm)), maxH / Math.max(10, num(t.height_mm)))));
  }
  function currentScale() { if (!E.scale) E.scale = fitScale(); return E.scale; }

  function stageMarkup(t, s, selectable) {
    var html = '';
    (t.elements || []).forEach(function (el) {
      var p = el.props || {};
      var x = num(el.x) * s, y = num(el.y) * s, w = Math.max(1, num(el.w) * s), h = Math.max(1, num(el.h) * s);
      if (el.type === 'line') h = Math.max(2, h);
      var cls = 'mxe-el ' + el.type + (selectable !== false && el.id === E.sel ? ' on' : '') +
        (el.visible === false ? ' hidden' : '') + (el.locked ? ' locked' : '');
      var block = (t.kind === 'sheet' && num(el.slot) > 0) ? ' · blok ' + num(el.slot) : '';
      var style = 'left:' + x + 'px;top:' + y + 'px;width:' + w + 'px;height:' + h + 'px;' +
        (el.rotation ? 'transform:rotate(' + num(el.rotation) + 'deg);' : '');
      if (p.color && (el.type === 'text' || el.type === 'price' || el.type === 'raw')) style += 'color:' + p.color + ';';
      if (p.bg_color) style += 'background:' + p.bg_color + ';';
      if (p.opacity != null && num(p.opacity) < 100) style += 'opacity:' + Math.max(0, num(p.opacity) / 100) + ';';
      if (el.type === 'rect' && p.fill_color) style += 'background:' + p.fill_color + ';';
      if (el.type === 'text' || el.type === 'price') {
        // pt → mm → px, so the canvas is close to the printed result at the current zoom
        var fs = num(el.type === 'price' ? p.font_size || 24 : p.font_size || 10);
        style += 'font-family:\'' + String(p.font || 'DejaVu Sans').replace(/'/g, '') + '\',sans-serif;' +
          'font-size:' + Math.max(4, fs * 25.4 / 72 * s) + 'px;' +
          'text-align:' + (p.align || 'left') + ';white-space:pre-wrap;';
        if (p.bold) style += 'font-weight:700;';
        if (p.italic) style += 'font-style:italic;';
        if (p.underline) style += 'text-decoration:underline;';
        if (p.uppercase) style += 'text-transform:uppercase;';
      }
      var inner = '';
      if (el.type === 'text') inner = '<span class="mxe-tag">' + esc(TYPE_LABEL[el.type]) + esc(block) + '</span>' + esc(p.text || '');
      else if (el.type === 'price') inner = '<span class="mxe-tag">' + esc(TYPE_LABEL[el.type]) + esc(block) + '</span>' + esc(p.value || '');
      else if (el.type === 'barcode' || el.type === 'qr') inner = '<span class="mxe-tag">' + esc(TYPE_LABEL[el.type]) + esc(block) + '</span>';
      else if (el.type === 'image') {
        inner = (p.data_base64 ? '<img alt="" src="' + esc(imgSrc(p.data_base64)) + '">' : '<span class="mxe-tag">Rasm</span>');
      } else if (el.type === 'raw') inner = '<span class="mxe-tag">EZPL</span>';
      html += '<div class="' + esc(cls) + '" data-el="' + esc(el.id) + '" style="' + esc(style) + '">' + inner +
        (selectable !== false && el.id === E.sel && WRITE ? '<span class="mxe-handle" data-handle="1"></span>' : '') + '</div>';
    });
    return html;
  }

  function renderCanvas() {
    var stage = document.getElementById('mxe-stage'); if (!stage || !E.tpl) return;
    var t = E.tpl, s = currentScale();
    stage.style.width = Math.max(20, num(t.width_mm) * s) + 'px';
    stage.style.height = Math.max(20, num(t.height_mm) * s) + 'px';
    var z = document.getElementById('mxe-zoom'); if (z) z.textContent = Math.round(s * 100) + '%';
    stage.innerHTML = stageMarkup(t, s, true);
    stage.onpointerdown = onStageDown;
  }

  function onStageDown(ev) {
    if (!WRITE) return;
    var handle = ev.target.closest && ev.target.closest('[data-handle]');
    var node = ev.target.closest && ev.target.closest('[data-el]');
    if (!node) { E.sel = null; renderList(); renderInspector(); renderCanvas(); return; }
    var id = node.getAttribute('data-el'), el = byId(id); if (!el || el.locked) return;
    ev.preventDefault();
    if (E.sel !== id) { E.sel = id; renderList(); renderInspector(); renderCanvas(); }
    var s = currentScale();
    E.drag = { id: id, mode: handle ? 'resize' : 'move', sx: ev.clientX, sy: ev.clientY,
               x: num(el.x), y: num(el.y), w: num(el.w), h: num(el.h), s: s };
    document.addEventListener('pointermove', onStageMove);
    document.addEventListener('pointerup', onStageUp, { once: true });
  }
  function onStageMove(ev) {
    var d = E.drag; if (!d) return;
    var el = byId(d.id); if (!el) return;
    var dx = (ev.clientX - d.sx) / d.s, dy = (ev.clientY - d.sy) / d.s;
    if (d.mode === 'resize') {
      el.w = Math.max(0.25, Math.round((d.w + dx) * 10) / 10);
      el.h = Math.max(el.type === 'line' ? 0.1 : 0.25, Math.round((d.h + dy) * 10) / 10);
    } else {
      el.x = Math.round((d.x + dx) * 10) / 10;
      el.y = Math.round((d.y + dy) * 10) / 10;
    }
    // move inside the label (negative positions are allowed by the desktop, but hard to reach here)
    el.x = Math.max(-20, Math.min(num(E.tpl.width_mm) + 20, el.x));
    el.y = Math.max(-20, Math.min(num(E.tpl.height_mm) + 20, el.y));
    var node = document.querySelector('[data-el="' + el.id + '"]');
    if (node) {
      node.style.left = (el.x * d.s) + 'px'; node.style.top = (el.y * d.s) + 'px';
      node.style.width = Math.max(1, el.w * d.s) + 'px';
      node.style.height = Math.max(el.type === 'line' ? 2 : 1, el.h * d.s) + 'px';
    }
    syncGeomInputs(el); markDirty();
  }
  function onStageUp() {
    document.removeEventListener('pointermove', onStageMove);
    E.drag = null;
  }
  function syncGeomInputs(el) {
    ['x', 'y', 'w', 'h'].forEach(function (k) {
      var inp = body.querySelector('[data-k="' + k + '"]');
      if (inp && document.activeElement !== inp) inp.value = fx(el[k]);
    });
  }

  function loadVariables() {
    if (E.variables) return Promise.resolve(E.variables);
    function local() {
      return fetch('/static/mxmanager/variables.json', { credentials: 'same-origin' })
        .then(function (r) { return r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)); })
        .catch(function () { return { variables: [], builtins: [] }; });
    }
    var p;
    try { p = get('/variables'); } catch (e) { p = Promise.reject(e); }
    return p.then(function (j) { E.variables = j || {}; return E.variables; })
      .catch(function () { return local().then(function (j) { E.variables = j; return j; }); });
  }
  function keyEntries() {
    var out = [], seen = {};
    Object.keys((E.tpl && E.tpl.variables) || {}).forEach(function (name) {
      if (!seen[name]) { seen[name] = 1; out.push({ key: name, desc: 'Shablon o‘zgaruvchisi' }); }
    });
    ((E.variables || {}).variables || []).forEach(function (v) {
      if (!seen[v.key]) {
        seen[v.key] = 1;
        out.push({ key: v.key, desc: (v.uz || v.en || '') + (v.sample ? '  ·  ' + v.sample : '') });
      }
    });
    ((E.variables || {}).builtins || []).forEach(function (k) {
      if (!seen[k]) { seen[k] = 1; out.push({ key: k, desc: k }); }
    });
    return out;
  }
  function insertKey(key) {
    var target = E.keyTarget;
    if (!target || !key) { toast('Avval matn maydonini bosing', 'err'); return; }
    var token = '{{' + key + '}}';
    var start = typeof target.selectionStart === 'number' ? target.selectionStart : String(target.value || '').length;
    var end = typeof target.selectionEnd === 'number' ? target.selectionEnd : start;
    target.value = String(target.value || '').slice(0, start) + token + String(target.value || '').slice(end);
    try { target.dispatchEvent(new Event('input', { bubbles: true })); } catch (e) { /* older DOM */ }
    try { target.focus(); target.setSelectionRange(start + token.length, start + token.length); } catch (e) {}
  }
  function renderKeys() {
    var entries = keyEntries();
    return '<div class="mxe-keys">' +
      '<h3>Kalitlar (ma’lumotlar)</h3>' +
      '<p class="mxe-note">Bosing — matnga {{kalit}} qo‘shiladi. Tovar kalitlari katalogdan, «Kelganlar» kalitlari kassadan, sana/vaqt chop etishda to‘ldiriladi.</p>' +
      '<input type="search" class="mxe-key-search" placeholder="Kalit qidirish…" autocomplete="off">' +
      '<div class="mxe-key-list">' + entries.map(function (x) {
        return '<button type="button" class="mxe-key-item" data-key="' + esc(x.key) + '" data-text="' +
          esc((x.key + ' ' + x.desc).toLowerCase()) + '"><code>' + esc('{{' + x.key + '}}') + '</code>' +
          '<span>' + esc(x.desc || '') + '</span></button>';
      }).join('') + '</div></div>';
  }

  /* ------------------------------------------------------------------ inspector */
  function fNum(label, key, val, step) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><input type="number" step="' + (step || 1) +
      '" data-k="' + esc(key) + '" value="' + esc(fx(val)) + '"></label>';
  }
  function fText(label, key, val, full) {
    return '<label class="mxe-f' + (full ? ' full' : '') + '"><span>' + esc(label) + '</span>' +
      '<input data-k="' + esc(key) + '" value="' + esc(val == null ? '' : val) + '"></label>';
  }
  function fSelect(label, key, opts, val) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><select data-k="' + esc(key) + '">' +
      opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(val) === String(o[0]) ? ' selected' : '') + '>' +
        esc(o[1]) + '</option>'; }).join('') + '</select></label>';
  }
  function pText(label, key, val, full) {
    return '<label class="mxe-f' + (full ? ' full' : '') + '"><span>' + esc(label) + '</span>' +
      '<input ' + (key === 'font' ? 'list="mxe-fonts" ' : '') + 'data-p="' + esc(key) + '" value="' +
      esc(val == null ? '' : val) + '"></label>';
  }
  function pNum(label, key, val, step) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><input type="number" step="' + (step || 1) +
      '" data-p="' + esc(key) + '" value="' + esc(fx(val)) + '"></label>';
  }
  function pSelect(label, key, opts, val) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><select data-p="' + esc(key) + '">' +
      opts.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(val) === String(o[0]) ? ' selected' : '') + '>' +
        esc(o[1]) + '</option>'; }).join('') + '</select></label>';
  }
  function pCheck(label, key, val) {
    return '<label class="mxe-f"><span>' + esc(label) + '</span><span class="chk">' +
      '<input type="checkbox" data-p="' + esc(key) + '"' + (val ? ' checked' : '') + '></span></label>';
  }
  function pArea(label, key, val) {
    return '<label class="mxe-f full"><span>' + esc(label) + '</span><textarea data-p="' + esc(key) + '">' +
      esc(val == null ? '' : val) + '</textarea></label>';
  }

  function pGroup(title) {
    return '<div class="mxe-f full mxe-grp"><span>' + esc(title) + '</span></div>';
  }
  function pColor(label, key, val, allowNone) {
    var v = String(val == null ? '' : val);
    var hex = /^#[0-9a-fA-F]{6}$/.test(v) ? v : '#000000';
    return '<label class="mxe-f"><span>' + esc(label) + '</span><div class="mxe-color">' +
      '<input type="color" data-p="' + esc(key) + '" value="' + esc(hex) + '" title="' + esc(label) + '">' +
      '<input type="text" data-p="' + esc(key) + '" value="' + esc(v) + '" placeholder="#000000">' +
      (allowNone ? '<button type="button" class="mxe-btn mxe-color-x" data-clear="' + esc(key) +
        '" title="Rangsiz">×</button>' : '') +
      '</div></label>';
  }
  function alignRow() {
    var defs = [['left', '⇤', 'Chapga'], ['hcenter', '↔', 'Gorizontal markaz'], ['right', '⇥', 'O‘ngga'],
                ['top', '⇧', 'Yuqoriga'], ['vcenter', '↕', 'Vertikal markaz'], ['bottom', '⇩', 'Pastga'],
                ['center', '✛', 'Markazga']];
    return '<div class="mxe-f full"><span>Etiketkaga nisbatan</span><div class="mxe-align">' +
      defs.map(function (d) {
        return '<button type="button" class="mxe-btn" data-align="' + d[0] + '" title="' + esc(d[2]) + '">' +
          d[1] + '</button>';
      }).join('') + '</div></div>';
  }
  function colorFields(type, p) {
    if (!E.tpl || E.tpl.kind !== 'sheet') return '';
    var keys = { text: ['color', 'bg_color', 'stroke_color', 'border_color'],
                 price: ['color', 'bg_color'], barcode: ['color', 'bg_color'], qr: ['color', 'bg_color'],
                 line: ['color'], rect: ['color', 'fill_color'], image: [] }[type] || [];
    var h = '<div class="mxe-f full mxe-grp"><span>Ranglar (varaq)</span></div>';
    keys.forEach(function (k) {
      var labels = { color: 'Rang', bg_color: 'Fon rangi', stroke_color: 'Kontur rangi',
                     border_color: 'Ramka rangi', fill_color: 'Ichini bo‘yash' };
      h += pColor(labels[k] || k, k, p[k], k !== 'color');
    });
    h += pNum('Ko‘rinuvchanlik (%)', 'opacity', p.opacity == null ? 100 : p.opacity, 1);
    return h;
  }
  function fitButtons() {
    return '<div class="mxe-f full"><span>Kenglik</span><div class="mxe-align">' +
      '<button type="button" class="mxe-btn" data-fit="text">Kenglikni matnga moslash</button>' +
      '<button type="button" class="mxe-btn" data-fit="full">Butun kenglik</button></div></div>';
  }

  function renderInspector() {
    var box = document.getElementById('mxe-inspector'); if (!box) return;
    var el = selection();
    if (!el) { box.innerHTML = '<div class="mxe-empty">Elementni tanlang yoki yangisini qo‘shing.</div>'; return; }
    var p = el.props || {}, type = el.type;
    var h = '<div class="mxe-fields">' +
      fText('Nomi', 'name', el.name, true) +
      '<div class="mxe-f full"><span>Uslub</span><div class="mxe-align">' +
        '<button type="button" class="mxe-btn" data-mxe="style-copy">Uslubni nusxalash</button>' +
        '<button type="button" class="mxe-btn" data-mxe="style-paste">Uslubni qo‘yish</button></div></div>' +
      pGroup('Joylashuv') +
      fNum('X (mm)', 'x', el.x, 0.5) + fNum('Y (mm)', 'y', el.y, 0.5) +
      fNum('Kenglik (mm)', 'w', el.w, 0.5) + fNum('Balandlik (mm)', 'h', el.h, 0.5) +
      fSelect('Burilish', 'rotation', [['0', '0°'], ['90', '90°'], ['180', '180°'], ['270', '270°']], el.rotation) +
      (E.tpl.kind === 'sheet' ? fNum('Blok (0 = har sahifada)', 'slot', el.slot || 0, 1) : '') +
      '<label class="mxe-f"><span>Qulf</span><span class="chk"><input type="checkbox" data-k="locked"' + (el.locked ? ' checked' : '') + '> qulflangan</span></label>' +
      '<label class="mxe-f"><span>Ko‘rinadi (chop etiladi)</span><span class="chk"><input type="checkbox" data-k="visible"' + (el.visible !== false ? ' checked' : '') + '> ko‘rinadi</span></label>' +
      fSelect('Ko‘rsatish sharti', 'when', WHEN, el.when || '') +
      alignRow();

    if (type === 'text') {
      h += pGroup('Matn') + pArea('Matn', 'text', p.text) +
        pGroup('Shrift') +
        pText('Shrift', 'font', p.font) + pNum('O‘lcham (pt)', 'font_size', p.font_size, 1) +
        pText('Qalinlik', 'font_weight', p.font_weight) + pCheck('Qalin', 'bold', p.bold) +
        pCheck('Kursiv', 'italic', p.italic) + pCheck('Tagiga chizish', 'underline', p.underline) +
        pGroup('Matn sig‘masa') +
        pSelect('Sig‘masa', 'overflow', [['clip', 'Kesiladi'], ['wrap', 'Keyingi qatorga'],
                  ['shrink', 'Kichraytiriladi'], ['ellipsis', '… bilan']], p.overflow) +
        pNum('Maks. qator', 'max_lines', p.max_lines, 1) + pNum('Eng kichik shrift (pt)', 'min_font_size', p.min_font_size, 0.5) +
        pNum('Qator oralig‘i', 'line_spacing', p.line_spacing, 0.05) +
        pNum('Harf oralig‘i (pt)', 'letter_spacing', p.letter_spacing, 0.5) +
        pNum('Ichki chekka (mm)', 'padding', p.padding, 0.5) +
        pGroup('Uslub') +
        pSelect('Harf holati', 'text_case', [['', 'Yozilganidek'], ['upper', 'KATTA HARF'],
                  ['lower', 'kichik harf'], ['title', 'Har So‘z Bosh Harf']], p.text_case || (p.uppercase ? 'upper' : '')) +
        pCheck('Ustidan chizish', 'strikethrough', p.strikethrough) +
        pSelect('Chizish uslubi', 'strike_style', [['line', 'Chiziq'], ['thick', 'Qalin'],
                  ['double', 'Ikki chiziq'], ['diagonal', 'Qiya'], ['cross', 'Xoch (X)']], p.strike_style || 'line') +
        pNum('Chiziq qalinligi', 'strike_weight', p.strike_weight, 0.25) +
        pNum('Kontur (pt)', 'stroke_width', p.stroke_width, 0.1) + pNum('Ramka (mm)', 'border', p.border, 0.1) +
        pCheck('Teskari (oq/qora)', 'inverse', p.inverse) +
        pGroup('Joylashuv') +
        pSelect('Tekislash', 'align', [['left', 'Chap'], ['center', 'Markaz'], ['right', 'O‘ng']], p.align) +
        pSelect('Vertikal', 'valign', [['top', 'Yuqori'], ['middle', 'O‘rta'], ['bottom', 'Past']], p.valign) +
        pSelect('EZPL shrift', 'ezpl_font_mode', [['ttf', 'TrueType (AT)'], ['internal', 'Ichki bitmap (A-H)']], p.ezpl_font_mode || 'ttf') +
        fitButtons() +
        pGroup('Pog‘onali narx ko‘rinishi') +
        pText('Miqdor ↔ narx', 'tier_sep', p.tier_sep == null ? '→' : p.tier_sep) +
        pText('Narx yonidagi so‘z', 'tier_currency', p.tier_currency) +
        pText('Pog‘onalar orasidagi belgi', 'tier_gap', p.tier_gap == null ? ' · ' : p.tier_gap);
    } else if (type === 'price') {
      h += pGroup('Narx') + pText('Narx', 'value', p.value, true) + pText('Valyuta matni', 'currency', p.currency) +
        pGroup('Shrift') +
        pText('Shrift', 'font', p.font) + pNum('Raqam o‘lchami (pt)', 'font_size', p.font_size, 1) +
        pText('Qalinlik', 'font_weight', p.font_weight) + pCheck('Qalin', 'bold', p.bold) +
        pNum('Valyuta o‘lchami (pt)', 'currency_size', p.currency_size, 1) +
        pSelect('Valyuta joyi', 'currency_pos', [['right', 'Yonida'], ['below', 'Ostida'], ['none', 'Yo‘q']], p.currency_pos) +
        pGroup('Raqam') +
        pSelect('Oxirgi 3 xona', 'tail_mode', [['same', 'Bir xil'], ['small', 'Kichik'], ['raised', 'Kichik, yuqorida']], p.tail_mode) +
        pNum('Oxirgi 3 xona o‘lchami', 'tail_scale', p.tail_scale, 0.05) +
        pSelect('Minglar ajratgichi', 'separator', [[' ', 'Bo‘shliq (2 134 239)'], ['.', 'Nuqta (2.134.239)'],
                  [',', 'Vergul (2,134,239)'], ['', 'Yo‘q (2134239)']], p.separator == null ? ' ' : p.separator) +
        pSelect('Kasr', 'decimals', [['auto', 'Avto (.00 tashlanadi)'], ['0', '0'], ['2', '2']], p.decimals == null ? 'auto' : p.decimals) +
        pGroup('Uslub') +
        pCheck('Teskari (oq/qora)', 'inverse', p.inverse) + pCheck('Ustidan chizish', 'strikethrough', p.strikethrough) +
        pSelect('Chizish uslubi', 'strike_style', [['line', 'Chiziq'], ['thick', 'Qalin'], ['double', 'Ikki chiziq'],
                  ['diagonal', 'Qiya'], ['cross', 'Xoch (X)']], p.strike_style || 'line') +
        pNum('Chiziq qalinligi', 'strike_weight', p.strike_weight, 0.25) +
        pSelect('EZPL shrift', 'ezpl_font_mode', [['ttf', 'TrueType (AT)'], ['internal', 'Ichki bitmap (A-H)']], p.ezpl_font_mode || 'ttf') +
        pGroup('Joylashuv') +
        pSelect('Tekislash', 'align', [['left', 'Chap'], ['center', 'Markaz'], ['right', 'O‘ng']], p.align) +
        pSelect('Vertikal', 'valign', [['top', 'Yuqori'], ['middle', 'O‘rta'], ['bottom', 'Past']], p.valign);
    } else if (type === 'barcode') {
      var bp = p.text_position || (p.show_text === false ? 'none' : 'below');
      h += pGroup('Shtrix-kod') + pText('Ma’lumot', 'data', p.data, true) +
        pSelect('Turi', 'symbology', [['auto', 'Avto (ma’lumotga qarab)'], ['code128', 'Code 128'], ['ean13', 'EAN-13'],
                  ['ean8', 'EAN-8'], ['upca', 'UPC-A'], ['code39', 'Code 39'], ['itf', 'Interleaved 2 of 5'],
                  ['itf14', 'ITF-14'], ['codabar', 'Codabar']], p.symbology || 'auto') +
        pNum('Modul (0=avto)', 'module', p.module, 1) +
        pSelect('Raqamlar', 'text_position', [['below', 'Pastda'], ['above', 'Yuqorida'], ['none', 'Ko‘rsatilmaydi']], bp) +
        pNum('Raqam shrifti (pt)', 'text_size', p.text_size, 0.5) +
        pNum('Bo‘sh chekka (mm)', 'quiet_zone', p.quiet_zone, 0.5);
    } else if (type === 'qr') {
      h += pGroup('QR kod') + pArea('Ma’lumot', 'data', p.data) +
        pSelect('Xatoni tuzatish', 'ecl', [['L', 'L'], ['M', 'M'], ['Q', 'Q'], ['H', 'H']], p.ecl || 'M') +
        pNum('Bo‘sh chekka (mm)', 'quiet_zone', p.quiet_zone, 0.5);
    } else if (type === 'line') {
      h += pGroup('Chiziq') + pNum('Qalinlik (mm)', 'thickness', p.thickness, 0.1) +
        pSelect('Chiziq turi', 'style', [['solid', 'Yaxlit'], ['dashed', 'Chiziqcha'], ['dotted', 'Nuqtali']], p.style) +
        pNum('Chiziqcha uzunligi (mm)', 'dash_mm', p.dash_mm, 0.1);
    } else if (type === 'rect') {
      h += pGroup('To‘rtburchak') + pNum('Qalinlik (mm)', 'thickness', p.thickness, 0.1) +
        pNum('Burchak radiusi (mm)', 'radius_mm', p.radius_mm, 0.5) +
        pSelect('Chiziq turi', 'style', [['solid', 'Yaxlit'], ['dashed', 'Chiziqcha'], ['dotted', 'Nuqtali']], p.style) +
        pNum('Chiziqcha uzunligi (mm)', 'dash_mm', p.dash_mm, 0.1) +
        pCheck('Ichi to‘ldirilgan (qora quti)', 'filled', p.filled);
    } else if (type === 'image') {
      var fitv = p.fit || (p.keep_aspect === false ? 'stretch' : 'contain');
      h += pGroup('Rasm') +
        pSelect('Rasm manbai', 'source', [['', 'Shu fayl (logotip, belgi)'], ['product', 'Tovar rasmi (katalogdan)']], p.source || '') +
        '<label class="mxe-f full"><span>Rasm fayli</span><input type="file" accept="image/*" data-imgfile></label>' +
        pText('Fayl yo‘li', 'path', p.path, true) +
        pSelect('Joylashuv', 'fit', [['contain', 'Sig‘dirish (nisbat saqlanadi)'], ['cover', 'To‘ldirish (chekkasi kesiladi)'],
                  ['stretch', 'Cho‘zish']], fitv) +
        pCheck('Gorizontal aks', 'flip_h', p.flip_h) + pCheck('Vertikal aks', 'flip_v', p.flip_v) +
        pCheck('Negativ (ranglar teskari)', 'invert', p.invert) +
        pSelect('Oq-qoraga o‘tkazish', 'mono', [['auto', 'Printer sozlamasi'], ['threshold', 'Chegara bo‘yicha'],
                  ['dither', 'Dither (nuqtalar)']], p.mono || 'auto') +
        pNum('Chegara (0–255)', 'threshold', p.threshold, 1) +
        (E.tpl.kind === 'sheet' ? pCheck('Kulrang (rangsiz chop)', 'gray', p.gray) : '');
    } else if (type === 'raw') {
      h += pGroup('EZPL') + pArea('EZPL buyruqlar', 'commands', p.commands);
    }
    h += colorFields(type, p);
    h += '</div><div class="mxe-actions"><button class="mxe-btn" data-mxe="el-dup">Nusxa</button>' +
      '<button class="mxe-btn" data-mxe="el-del" style="color:var(--bad)">O‘chirish</button>' +
      '<button class="mxe-btn" data-mxe="el-up">↑</button><button class="mxe-btn" data-mxe="el-down">↓</button></div>';
    if (type === 'text' || type === 'price' || type === 'barcode' || type === 'qr') {
      h += renderKeys();
    }
    box.innerHTML = h;
    box.oninput = onInspectorInput;
    box.onchange = onInspectorInput;
    var im = box.querySelector('[data-imgfile]');
    if (im) im.addEventListener('change', function () { loadImage(im); });
    var ksearch = box.querySelector('.mxe-key-search');
    if (ksearch) ksearch.addEventListener('input', function () {
      var q = ksearch.value.trim().toLowerCase();
      Array.prototype.forEach.call(box.querySelectorAll('.mxe-key-item'), function (b) {
        b.style.display = !q || (b.getAttribute('data-text') || '').indexOf(q) >= 0 ? '' : 'none';
      });
    });
    if (!E.variables) {
      loadVariables().then(function () {
        if (E.editor && selection() && E.sel === el.id) renderInspector();
      });
    }
    if (!E.fonts) loadFonts();
  }

  function onInspectorInput(ev) {
    var el = selection(); if (!el) return;
    var t = ev.target;
    if (t.hasAttribute('data-k')) {
      var k = t.getAttribute('data-k');
      var v = t.type === 'checkbox' ? t.checked : t.value;
      if (['x', 'y', 'w', 'h', 'rotation'].indexOf(k) >= 0) v = num(v);
      if (k === 'name') el.name = String(v);
      else if (k === 'visible' || k === 'locked') el[k] = !!v;
      else if (k === 'when') el.when = String(v);
      else if (k === 'slot') el.slot = Math.max(0, Math.round(num(v)));
      else el[k] = v;
      markDirty();
      if (['x', 'y', 'w', 'h', 'rotation', 'visible', 'locked', 'slot'].indexOf(k) >= 0) renderCanvas();
      if (k === 'name') renderList();
    } else if (t.hasAttribute('data-p')) {
      var key = t.getAttribute('data-p');
      var val = t.type === 'checkbox' ? t.checked : t.value;
      if (t.type === 'number') val = num(val);
      if (!el.props) el.props = {};
      el.props[key] = val;
      if (key === 'overflow') el.props.wrap = val === 'wrap';
      if (key === 'text_case') el.props.uppercase = val === 'upper';
      if (key === 'text_position') el.props.show_text = val !== 'none';
      if (key === 'fit') el.props.keep_aspect = val !== 'stretch';
      if (key === 'thickness' && el.type === 'line') {
        if (num(el.w) >= num(el.h)) el.h = Math.max(0.1, num(val));
        else el.w = Math.max(0.1, num(val));
      }
      markDirty(); renderCanvas();
      if (key === 'text' || key === 'value') renderList();
    }
  }

  function alignElement(how) {
    var el = selection(), t = E.tpl; if (!el || !t || el.locked) return;
    var w = int(el.rotation) % 180 === 90 ? el.h : el.w;
    var h = int(el.rotation) % 180 === 90 ? el.w : el.h;
    if (how === 'left') el.x = 0;
    else if (how === 'right') el.x = Math.max(0, num(t.width_mm) - num(w));
    else if (how === 'hcenter' || how === 'center') el.x = Math.max(0, (num(t.width_mm) - num(w)) / 2);
    if (how === 'top') el.y = 0;
    else if (how === 'bottom') el.y = Math.max(0, num(t.height_mm) - num(h));
    else if (how === 'vcenter' || how === 'center') el.y = Math.max(0, (num(t.height_mm) - num(h)) / 2);
    el.x = Math.round(el.x * 100) / 100; el.y = Math.round(el.y * 100) / 100;
    markDirty(); renderInspector(); renderCanvas();
  }
  function fitElement(which) {
    var el = selection(), t = E.tpl; if (!el || !t) return;
    if (which === 'full') {
      var margin = Math.min(num(el.x), 1);
      el.x = Math.round(margin * 100) / 100;
      el.w = Math.round(Math.max(2, num(t.width_mm) - 2 * margin) * 100) / 100;
    } else if (el.type === 'text') {
      var p = el.props || {};
      var c = document.createElement('canvas').getContext('2d');
      var size = num(p.font_size || 12);
      c.font = (p.italic ? 'italic ' : '') + (p.bold ? '700 ' : '400 ') +
        size * 96 / 72 + 'px ' + (p.font || 'sans-serif');
      var lines = String(p.text || '').split('\n');
      var widest = Math.max.apply(null, lines.map(function (ln) {
        return c.measureText(ln.replace(/\{\{[^}]+\}\}/g, '0000')).width;
      }).concat([0]));
      var mm = widest * 25.4 / 96 + 2 * num(p.padding || 0) + 0.6;
      el.w = Math.round(Math.max(2, Math.min(mm, num(t.width_mm) - num(el.x))) * 100) / 100;
    }
    markDirty(); renderInspector(); renderCanvas();
  }
  function copyStyle() {
    var el = selection(); if (!el) return;
    var skip = ['text', 'value', 'data', 'commands', 'path', 'data_base64', 'source'];
    var props = {};
    Object.keys(el.props || {}).forEach(function (k) { if (skip.indexOf(k) < 0) props[k] = el.props[k]; });
    E.styleClip = { type: el.type, props: props };
    toast('Uslub nusxalandi (' + (TYPE_LABEL[el.type] || el.type) + ')', 'ok');
  }
  function pasteStyle() {
    var el = selection(); if (!el || !E.styleClip) { toast('Avval biror elementning uslubini nusxalang', 'err'); return; }
    if (E.styleClip.type !== el.type) { toast('Uslub faqat shu turdagi elementga qo‘yiladi', 'err'); return; }
    el.props = el.props || {};
    Object.keys(E.styleClip.props).forEach(function (k) { el.props[k] = E.styleClip.props[k]; });
    markDirty(); renderInspector(); renderCanvas();
    toast('Uslub qo‘yildi', 'ok');
  }
  function int(v) { var n = parseInt(v, 10); return isFinite(n) ? n : 0; }

  function addElement(type) {
    if (!WRITE) return;
    var el = newElement(type);
    // put the new element in a free-ish spot
    var n = (E.tpl.elements || []).length;
    el.x = Math.min(2 + (n % 3) * 4, Math.max(0, num(E.tpl.width_mm) - 10));
    el.y = Math.min(2 + (n % 5) * 3, Math.max(0, num(E.tpl.height_mm) - 6));
    E.tpl.elements = E.tpl.elements || []; E.tpl.elements.push(el); E.sel = el.id;
    markDirty(); renderList(); renderInspector(); renderCanvas();
  }
  function loadFonts() {
    get('/fonts').then(function (j) {
      E.fonts = (j.fonts || []).map(function (f) { return f.name; });
      var dl = document.getElementById('mxe-fonts');
      if (dl) dl.innerHTML = E.fonts.map(function (n) { return '<option value="' + esc(n) + '"></option>'; }).join('');
    }).catch(function () { E.fonts = []; });
  }
  function loadImage(input) {
    var f = input.files && input.files[0]; if (!f) return;
    if (f.size > 8 * 1024 * 1024) { toast('Rasm 8 MB dan katta', 'err'); return; }
    var el = selection(); if (!el) return;
    var r = new FileReader();
    r.onload = function () {
      var img = new Image();
      img.onload = function () {
        var max = 1000, w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
        var k = Math.min(1, max / Math.max(1, w), max / Math.max(1, h));
        var c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k));
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        var png = c.toDataURL('image/png');
        // a photo as PNG can be huge — fall back to JPEG for the label (white background)
        if (png.length > 3.4 * 1024 * 1024) {
          var ctx = c.getContext('2d');
          ctx.globalCompositeOperation = 'destination-over';
          ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, c.width, c.height);
          png = c.toDataURL('image/jpeg', 0.9);
        }
        el.props.data_base64 = png.slice(png.indexOf(',') + 1);
        el.props.path = ''; el.props.source = '';
        markDirty(); renderCanvas(); renderInspector();
        toast('Rasm yuklandi — «Saqlash»ni bosing', 'ok');
      };
      img.onerror = function () { toast('Rasm o‘qilmadi', 'err'); };
      img.src = String(r.result || '');
    };
    r.readAsDataURL(f);
  }

  /* ------------------------------------------------------------------ preview / save */
  function markDirty() { E.dirty = true; updateDirty(); }
  function updateDirty() {
    var d = document.getElementById('mxe-dirty');
    if (d) d.classList.toggle('on', !!E.dirty);
  }
  function refreshPreview() {
    var box = document.getElementById('mxe-prev'); if (!box) return;
    var id = E.tpl && E.tpl.id;
    if (!id) { box.innerHTML = '<div class="note">Yangi shablon — avval «Saqlash»ni bosing.</div>'; return; }
    var st = document.getElementById('mxe-prev-state'); if (st) st.textContent = 'yuklanmoqda…';
    function finish(blob) {
      if (E.prevUrl) { try { URL.revokeObjectURL(E.prevUrl); } catch (e) {} }
      E.prevUrl = URL.createObjectURL(blob);
      box.innerHTML = '<img alt="" src="' + E.prevUrl + '">';
      if (st) st.textContent = 'serverdagi aniq ko‘rinish';
    }
    function fallback() {
      var img = new Image();
      var url = window.mxPreviewSrc ? window.mxPreviewSrc(id, 2.5, '&r=' + Date.now()) : (API + '/templates/' + encodeURIComponent(id) + '/preview?scale=2.5&r=' + Date.now());
      img.onload = function () { box.innerHTML = ''; box.appendChild(img); if (st) st.textContent = 'serverdagi aniq ko‘rinish'; };
      img.onerror = function () { if (st) st.textContent = 'ko‘rinish olinmadi'; };
      img.src = url;
    }
    if (!E.sample) {
      get('/products?limit=1').then(function (j) {
        var p = (j.products || [])[0]; E.sample = (p && p.variables) || {};
      }).catch(function () { E.sample = {}; }).then(post);
    } else post();
    function post() {
      var sample = E.sample && Object.keys(E.sample).length ? E.sample : {};
      fetchDev('templates/' + encodeURIComponent(id) + '/preview', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'image/png' },
        body: JSON.stringify({ data: sample, scale: 2.5 })
      }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        var ct = (r.headers.get('content-type') || '');
        if (ct.indexOf('image/') !== 0) throw new Error('rasm emas');
        return r.blob();
      }).then(finish).catch(fallback);
    }
  }

  function saveTemplate() {
    if (!WRITE) { toast('Faqat ko‘rish huquqi', 'err'); return Promise.reject(new Error('readonly')); }
    if (!E.tpl.name || !String(E.tpl.name).trim()) { toast('Shablon nomini yozing', 'err'); return Promise.reject(new Error('name')); }
    if (E.saving) return Promise.reject(new Error('saving'));
    var tpl = clone(E.tpl);
    var isNew = !tpl.id;
    if (isNew) delete tpl.id;
    // the live channel carries one frame; keep room for the JSON envelope
    if (JSON.stringify(tpl).length > 7.5 * 1024 * 1024) {
      toast('Shablon juda katta — rasmlarni kichraytiring (jami 8 MB gacha)', 'err');
      return Promise.reject(new Error('too-large'));
    }
    E.saving = true;
    var path = isNew ? '/templates' : '/templates/' + encodeURIComponent(tpl.id);
    return send(path, isNew ? 'POST' : 'PUT', tpl).then(function (j) {
      E.saving = false;
      if (j.template) {
        E.tpl = j.template;
        if (isNew && j.template.id) {
          try {
            var oldKey = 'mxm-ai-' + D.id + '-new', newKey = 'mxm-ai-' + D.id + '-' + j.template.id;
            var rawHist = localStorage.getItem(oldKey);
            if (rawHist) { localStorage.setItem(newKey, rawHist); localStorage.removeItem(oldKey); }
          } catch (e2) {}
        }
      }
      E.dirty = false;
      if (E.aiUndo) E.aiDirtyBefore = true;   // saqlangandan keyin qaytarish — yangi o‘zgarish
      updateDirty();
      var nm = document.getElementById('mxe-name'); if (nm) nm.value = E.tpl.name || '';
      toast('Saqlandi', 'ok'); refreshPreview();
      return j;
    }).catch(function (e) {
      E.saving = false; toast('Saqlanmadi: ' + (e.message || e), 'err'); throw e;
    });
  }

  /* ------------------------------------------------------------------ events */
  document.addEventListener('keydown', function (ev) {
    if (ev && ev.key === 'Escape') cmpClose();
  });
  body.addEventListener('input', function (ev) {
    if (ev.target && ev.target.id === 'mxe-cmp-range') cmpSet(ev.target.value);
  });
  body.addEventListener('focusin', function (ev) {
    if (!E.editor) return;
    var t = ev.target;
    if (t && t.hasAttribute && t.hasAttribute('data-p') &&
        ['text', 'value', 'data'].indexOf(t.getAttribute('data-p')) >= 0) {
      E.keyTarget = t;
    }
  });
  body.addEventListener('click', function (ev) {
    if (!E.editor) return;
    var sb = ev.target.closest && ev.target.closest('[data-side]');
    if (sb) { ev.preventDefault(); applySide(sb.getAttribute('data-side')); return; }
    var chip = ev.target.closest && ev.target.closest('[data-ai-chip]');
    if (chip) { ev.preventDefault(); sendAI(chip.getAttribute('data-ai-chip')); return; }
    var kb = ev.target.closest && ev.target.closest('[data-key]');
    if (kb) { ev.preventDefault(); insertKey(kb.getAttribute('data-key')); return; }
    var ab = ev.target.closest && ev.target.closest('[data-align]');
    if (ab) { ev.preventDefault(); alignElement(ab.getAttribute('data-align')); return; }
    var fb = ev.target.closest && ev.target.closest('[data-fit]');
    if (fb) { ev.preventDefault(); fitElement(fb.getAttribute('data-fit')); return; }
    var cb = ev.target.closest && ev.target.closest('[data-clear]');
    if (cb && WRITE) {
      ev.preventDefault();
      var elc = selection(); if (elc) {
        elc.props = elc.props || {}; elc.props[cb.getAttribute('data-clear')] = '';
        markDirty(); renderInspector(); renderCanvas();
      }
      return;
    }
    var b = ev.target.closest && ev.target.closest('[data-mxe]'); if (!b) return;
    var act = b.getAttribute('data-mxe');
    if (act === 'style-copy') { copyStyle(); return; }
    if (act === 'style-paste') { pasteStyle(); return; }
    if (act === 'ai-send') {
      var ai = document.getElementById('mxe-ai-text');
      sendAI(ai ? ai.value : '');
      return;
    }
    if (act === 'ai-apply') { applyAI(); return; }
    if (act === 'ai-cancel') { cancelAI(); return; }
    if (act === 'ai-compare') { aiCompare(); return; }
    if (act === 'ai-undo') { undoAI(); return; }
    if (act === 'compare-close') { cmpClose(); return; }
    if (act === 'ai-clear') {
      E.aiHistory = []; E.aiProposal = null; saveAIHistory(); renderAIChat();
      toast('AI tarixi tozalandi', 'ok'); return;
    }
    if (act === 'back') {
      if (E.dirty && !confirm('Saqlanmagan o‘zgarishlar bor. Chiqilsinmi?')) return;
      aiFxStop(); cmpClose();
      E.editor = false; window.mxEditorOpen = false;
      if (window.mxTab) window.mxTab('templates');
    } else if (act === 'save') { saveTemplate().catch(function () {}); }
    else if (act === 'preview') {
      if (E.dirty) { saveTemplate().catch(function () {}); } else refreshPreview();
    } else if (act === 'print') {
      var go = E.dirty ? saveTemplate() : Promise.resolve();
      go.then(function () { if (window.mxPrintTpl && E.tpl.id) window.mxPrintTpl(E.tpl.id); })
        .catch(function () {});
    } else if (act === 'json') {
      var sec = document.getElementById('mxe-json-sec');
      if (sec) { sec.hidden = !sec.hidden; if (!sec.hidden) { var ta = document.getElementById('mxe-json'); if (ta) ta.value = JSON.stringify(E.tpl, null, 2); } }
    } else if (act === 'json-apply') {
      try {
        var obj = JSON.parse(document.getElementById('mxe-json').value);
        E.tpl = normalizeModel(obj); E.sel = E.tpl.elements[0] ? E.tpl.elements[0].id : null; E.scale = 0;
        markDirty(); renderEditor();
      } catch (e) { toast('JSON xato: ' + e.message, 'err'); }
    } else if (act === 'json-copy') {
      var ta2 = document.getElementById('mxe-json');
      if (ta2) { ta2.select(); try { document.execCommand('copy'); toast('Nusxalandi', 'ok'); } catch (e) {} }
    } else if (act === 'zoom-in' || act === 'zoom-out' || act === 'fit') {
      if (act === 'fit') E.scale = fitScale();
      else E.scale = Math.max(0.35, Math.min(20, currentScale() * (act === 'zoom-in' ? 1.2 : 0.8)));
      renderCanvas();
    } else if (act === 'el-del') {
      var el = selection(); if (!el) return;
      E.tpl.elements = (E.tpl.elements || []).filter(function (x) { return x.id !== el.id; });
      E.sel = null; markDirty(); renderList(); renderInspector(); renderCanvas();
    } else if (act === 'el-dup') {
      var el2 = selection(); if (!el2) return;
      var cp = clone(el2); cp.id = newId(); cp.x = num(cp.x) + 2; cp.y = num(cp.y) + 2;
      E.tpl.elements.push(cp); E.sel = cp.id; markDirty(); renderList(); renderInspector(); renderCanvas();
    } else if (act === 'el-up' || act === 'el-down') {
      var el3 = selection(); if (!el3) return;
      var list = E.tpl.elements, i = list.findIndex(function (x) { return x.id === el3.id; });
      var j = act === 'el-up' ? i - 1 : i + 1;
      if (i >= 0 && j >= 0 && j < list.length) { var tmp = list[i]; list[i] = list[j]; list[j] = tmp; markDirty(); renderList(); renderCanvas(); }
    }
  });

  document.addEventListener('keydown', function (ev) {
    if (!E.editor) return;
    if (ev.target && ev.target.id === 'mxe-ai-text' && (ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
      ev.preventDefault(); sendAI(ev.target.value); return;
    }
    if ((ev.ctrlKey || ev.metaKey) && String(ev.key).toLowerCase() === 's') {
      ev.preventDefault(); saveTemplate().catch(function () {}); return;
    }
    var t = ev.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return;
    var el = selection();
    if (!el || !WRITE) return;
    if (ev.key === 'Delete' || ev.key === 'Backspace') {
      ev.preventDefault();
      E.tpl.elements = (E.tpl.elements || []).filter(function (x) { return x.id !== el.id; });
      E.sel = null; markDirty(); renderList(); renderInspector(); renderCanvas(); return;
    }
    var step = ev.shiftKey ? 2 : 0.5, moved = false;
    if (ev.key === 'ArrowLeft') { el.x = num(el.x) - step; moved = true; }
    else if (ev.key === 'ArrowRight') { el.x = num(el.x) + step; moved = true; }
    else if (ev.key === 'ArrowUp') { el.y = num(el.y) - step; moved = true; }
    else if (ev.key === 'ArrowDown') { el.y = num(el.y) + step; moved = true; }
    if (moved) {
      ev.preventDefault(); syncGeomInputs(el); markDirty(); renderCanvas();
    }
  });

  function downloadBlob(blob, name) {
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = String(name || 'shablon').replace(/[\\/:*?"<>|]+/g, '_');
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1200);
  }
  window.mxExportTpl = function (id, name) {
    get('/templates/' + encodeURIComponent(id)).then(function (j) {
      var t = j.template || j;
      downloadBlob(new Blob([JSON.stringify(t, null, 2)], { type: 'application/json' }),
                   (name || t.name || id) + '.json');
      say('Shablon yuklab olindi', 'ok');
    }).catch(function (e) { say(e.message, 'err'); });
  };
  window.mxTplPdf = function (id, name) {
    fetchDev('templates/' + encodeURIComponent(id) + '/pdf', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'application/pdf' },
      body: JSON.stringify({})
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      var ct = r.headers.get('content-type') || '';
      if (ct.indexOf('pdf') < 0) throw new Error('PDF olinmadi');
      return r.blob();
    }).then(function (b) { downloadBlob(b, (name || id) + '.pdf'); say('PDF yuklab olindi', 'ok'); })
      .catch(function (e) { say('PDF: ' + e.message, 'err'); });
  };
  window.mxImportTpl = function (input) {
    if (!WRITE) { say('Faqat ko‘rish huquqi', 'err'); return; }
    var f = input.files && input.files[0]; if (!f) return;
    if (f.size > 8 * 1024 * 1024) { say('Fayl 8 MB dan katta', 'err'); input.value = ''; return; }
    var r = new FileReader();
    r.onload = function () {
      var obj;
      try { obj = JSON.parse(String(r.result || '')); }
      catch (e) { say('JSON xato: ' + e.message, 'err'); input.value = ''; return; }
      if (!obj || typeof obj !== 'object' || Array.isArray(obj)) {
        say('JSON obyekt bo‘lishi kerak', 'err'); input.value = ''; return;
      }
      var id = obj.id ? String(obj.id) : '';
      var path = id ? '/templates/' + encodeURIComponent(id) : '/templates';
      send(path, id ? 'PUT' : 'POST', obj).then(function () {
        say('Shablon yuklandi', 'ok'); input.value = '';
        if (window.mxTab) window.mxTab('templates');
      }).catch(function (e) { say(e.message, 'err'); input.value = ''; });
    };
    r.readAsText(f);
  };
  window.mxDeleteTpl = function (id) {
    if (!WRITE) { toast('Faqat ko‘rish huquqi', 'err'); return; }
    if (!confirm('Shablon o‘chirilsinmi? Dasturdagi fayl ham o‘chadi.')) return;
    send('/templates/' + encodeURIComponent(id), 'DELETE', {}).then(function () {
      toast('O‘chirildi', 'ok'); if (window.mxTab) window.mxTab('templates');
    }).catch(function (e) { toast(e.message, 'err'); });
  };
  window.mxDuplicateTpl = function (id) {
    if (!WRITE) return;
    get('/templates/' + encodeURIComponent(id)).then(function (j) {
      var t = clone(j.template || j); delete t.id; t.name = (t.name || 'Shablon') + ' (nusxa)';
      return send('/templates', 'POST', t);
    }).then(function () { toast('Nusxa yaratildi', 'ok'); if (window.mxTab) window.mxTab('templates'); })
      .catch(function (e) { toast(e.message, 'err'); });
  };
})();
