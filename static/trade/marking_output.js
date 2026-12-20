/* Markirovka chiqim — `/trade/marking-output`.
 *
 * Ikki rejim: skanerlash (kodlarni tekshirib chiqarish) va ro'yxatdan tanlash.
 * Tarix tabida chiqarilgan kodlar (sabab, kim, qachon) va «Tiklash».
 * Hammasi JSON API bilan — sahifa qayta yuklanmaydi; `trade.marking` hodisasi
 * kelganda ro'yxatlar o'zi yangilanadi. */
(function () {
  var T = window.Trade;
  if (!T) return;
  var B = window.__MO_BOOT || {};
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = T.esc;
  var LABELS = { IN_STOCK: 'Omborda', SOLD: 'Sotilgan', RETURNED: 'Qaytarilgan', WRITTEN_OFF: 'Hisobdan chiqarilgan' };
  var TONE = { IN_STOCK: 'ok', SOLD: 'info', RETURNED: 'warn', WRITTEN_OFF: '' };

  var S = {
    tab: window.MO_ONEC_READY ? 'onec' : 'write', mode: 'scan', can: !!window.MO_CAN_WRITE,
    q: B.q || '', page: B.stock_page || 1, pages: B.stock_pages || 1, per: 50,
    hist: { q: '', reason: B.reason || '', period: B.history_period || '30d', page: 1, pages: B.history_pages || 1, total: B.history_total || 0 },
    sel: {}, ready: 0, busy: false,
  };

  var toastTimer = null;
  function toast(text, bad) {
    var box = $('#moToast');
    if (!box) return;
    box.textContent = text;
    box.className = 'tr-toast on' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { box.className = 'tr-toast'; }, bad ? 6000 : 3600);
  }

  function kpis(d) {
    var k = (d && d.kpis) || {};
    $$('[data-kpi]').forEach(function (e) {
      var key = e.getAttribute('data-kpi');
      if (key in k) e.textContent = k[key];
      else if (d && d.counts && key in d.counts) e.textContent = d.counts[key];
    });
  }

  /* ------------------------------------------------------------ stock ro'yxati */
  function stockRow(r) {
    var checked = S.sel[r.id] ? ' checked' : '';
    return '<tr data-id="' + r.id + '" data-code="' + esc(r.code) + '">'
      + '<td><input type="checkbox" class="mo-ck" value="' + r.id + '"' + checked + ' aria-label="Tanlash"></td>'
      + '<td><span class="mk-code" title="' + esc(r.code) + '">' + esc(r.code) + '</span></td>'
      + '<td><span class="nm">' + esc(r.product || '—') + '</span>'
      + (r.external_id ? '<small class="mut">1C: ' + esc(r.external_id) + '</small>' : '') + '</td>'
      + '<td class="mut">' + esc(r.warehouse || '—') + '</td>'
      + '<td class="mut">' + esc(T.dt(r.received_at, true)) + '</td></tr>';
  }

  function renderStock(d) {
    S.page = d.page || 1; S.pages = d.pages || 1;
    var rows = d.rows || [];
    var body = $('#moRows');
    if (body) body.innerHTML = rows.map(stockRow).join('');
    var empty = $('#moEmpty');
    if (empty) empty.hidden = rows.length > 0;
    var label = $('#moPageLabel');
    if (label) label.textContent = S.page + ' / ' + S.pages;
    var prev = $('#moPrev'), next = $('#moNext');
    if (prev) prev.disabled = S.page <= 1;
    if (next) next.disabled = S.page >= S.pages;
    var all = $('#moAll');
    if (all) all.checked = false;
    kpis(d);
    updateSel();
  }

  function loadStock() {
    var qs = '?status=IN_STOCK&q=' + encodeURIComponent(S.q) + '&page=' + S.page + '&per=' + S.per;
    return T.api('/trade/api/marking' + qs).then(renderStock).catch(function (e) {
      toast('Ro‘yxat yuklanmadi: ' + e.message, true);
    });
  }

  /* ------------------------------------------------------------ tanlov */
  function updateSel() {
    var n = Object.keys(S.sel).length;
    var lab = $('#moSelN');
    if (lab) lab.textContent = n + ' tanlandi';
    var go = $('#moListGo');
    if (go) {
      go.disabled = !n || S.busy;
      go.textContent = n ? 'Tanlanganlarni chiqarish (' + n + ')' : 'Tanlanganlarni chiqarish';
    }
  }

  var rowsBox = $('#moRows');
  if (rowsBox) rowsBox.addEventListener('change', function (e) {
    var ck = e.target.closest('.mo-ck');
    if (!ck) return;
    var id = parseInt(ck.value, 10);
    if (ck.checked) S.sel[id] = true; else delete S.sel[id];
    updateSel();
  });

  var allBox = $('#moAll');
  if (allBox) allBox.addEventListener('change', function () {
    $$('.mo-ck').forEach(function (ck) {
      ck.checked = allBox.checked;
      var id = parseInt(ck.value, 10);
      if (allBox.checked) S.sel[id] = true; else delete S.sel[id];
    });
    updateSel();
  });

  /* ------------------------------------------------------------ skanerlash */
  function codesNow() {
    var seen = {}, out = [];
    var ta = $('#moCodes');
    ((ta && ta.value) || '').split(/[\s,;]+/).forEach(function (c) { if (c && !seen[c]) { seen[c] = 1; out.push(c); } });
    var lab = $('#moCount');
    if (lab) lab.textContent = out.length + ' kod';
    return out;
  }

  var codesEl = $('#moCodes');
  if (codesEl) codesEl.addEventListener('input', function () { codesNow(); $('#moPreview').hidden = true; S.ready = 0; syncGo(); });

  function previewRow(r) {
    return '<div class="mk-pv ' + (r.known ? (r.status === 'IN_STOCK' ? 'ok' : 'skip') : 'bad') + '">'
      + '<span class="mk-code">' + esc(r.code) + '</span>'
      + '<span class="mk-pv-p">' + esc(r.product || '—') + '</span>'
      + '<span class="tr-badge ' + (TONE[r.status] || '') + '">' + esc(r.status_label || '') + '</span></div>';
  }

  var checkBtn = $('#moCheck');
  if (checkBtn) checkBtn.addEventListener('click', function () {
    var codes = codesNow();
    if (!codes.length) { toast('Kod kiriting', true); return; }
    checkBtn.disabled = true;
    T.api('/trade/api/marking/preview', { method: 'POST', body: { codes: codes } }).then(function (d) {
      var box = $('#moPreview');
      var rows = d.rows || [];
      S.ready = d.ready || 0;
      if (box) {
        box.hidden = false;
        box.innerHTML = '<div class="mk-pv-head">Tekshirildi: ' + d.total + ' kod · <b>' + S.ready + '</b> chiqimga tayyor'
          + (d.unknown.length ? ' · ' + d.unknown.length + ' topilmadi' : '') + '</div>' + rows.map(previewRow).join('');
      }
      syncGo();
      if (!S.ready) toast('Chiqimga tayyor kod yo‘q', true);
    }).catch(function (e) { toast(e.message, true); }).then(function () { checkBtn.disabled = false; });
  });

  var clearBtn = $('#moClear');
  if (clearBtn) clearBtn.addEventListener('click', function () {
    if (codesEl) codesEl.value = '';
    $('#moPreview').hidden = true;
    S.ready = 0; codesNow(); syncGo();
  });

  function syncGo() {
    var go = $('#moWriteGo');
    if (go) {
      go.disabled = !S.ready || S.busy;
      go.textContent = S.ready ? 'Chiqim qilish (' + S.ready + ')' : 'Chiqim qilish';
    }
  }

  function reasonAndNote() {
    return { reason: ($('#moReason') || {}).value || '', note: ($('#moNote') || {}).value || '' };
  }

  function afterWrite(d) {
    var bad = (d.details || []).filter(function (x) { return !x.ok; })[0];
    var msg = 'Chiqarildi: ' + d.written + ' kod' + (d.skipped ? ' · ' + d.skipped + ' o‘tkazib yuborildi' : '');
    if (!d.written && bad) msg = 'Chiqarilmadi: ' + bad.code.slice(0, 14) + '… — ' + bad.why;
    else if (bad) msg += ' (' + bad.why + ')';
    toast(msg, !d.written && !!bad);
  }

  var writeGo = $('#moWriteGo');
  if (writeGo) writeGo.addEventListener('click', function () {
    var codes = codesNow();
    if (!codes.length || S.busy) return;
    var r = reasonAndNote();
    S.busy = true; syncGo();
    T.api('/trade/api/marking/write-off', { method: 'POST', body: { codes: codes, reason: r.reason, note: r.note } })
      .then(function (d) {
        afterWrite(d);
        if (codesEl) codesEl.value = '';
        $('#moPreview').hidden = true;
        S.ready = 0; codesNow();
        loadStock(); loadHistory();
      }).catch(function (e) { toast(e.message, true); })
      .then(function () { S.busy = false; syncGo(); });
  });

  /* ------------------------------------------------------------ tanlanganlarni chiqarish */
  var listGo = $('#moListGo');
  if (listGo) listGo.addEventListener('click', function () {
    var ids = Object.keys(S.sel).map(Number);
    if (!ids.length || S.busy) return;
    var r = reasonAndNote();
    S.busy = true; updateSel();
    T.api('/trade/api/marking/write-off', { method: 'POST', body: { ids: ids, reason: r.reason, note: r.note } })
      .then(function (d) {
        afterWrite(d);
        S.sel = {};
        loadStock(); loadHistory();
      }).catch(function (e) { toast(e.message, true); })
      .then(function () { S.busy = false; updateSel(); });
  });

  /* ------------------------------------------------------------ tarix */
  function historyRow(r) {
    return '<tr data-code="' + esc(r.code) + '">'
      + '<td><span class="mk-code" title="' + esc(r.code) + '">' + esc(r.code) + '</span></td>'
      + '<td><span class="nm">' + esc(r.product || '—') + '</span>'
      + (r.external_id ? '<small class="mut">1C: ' + esc(r.external_id) + '</small>' : '') + '</td>'
      + '<td><span class="tr-badge">' + esc(r.write_off_reason_label || '—') + '</span>'
      + (r.write_off_note ? '<small class="mut">' + esc(r.write_off_note) + '</small>' : '') + '</td>'
      + '<td class="mut">' + esc(T.dt(r.written_off_at, true))
      + (r.write_off_author ? '<small>' + esc(r.write_off_author) + '</small>' : '') + '</td>'
      + '<td class="num">' + (S.can ? '<button class="tr-btn sm ghost" type="button" data-restore="' + esc(r.code) + '">Tiklash</button>' : '') + '</td></tr>';
  }

  function renderHistory(d) {
    S.hist.page = d.page || 1; S.hist.pages = d.pages || 1; S.hist.total = d.total || 0;
    var rows = d.rows || [];
    var body = $('#mhRows');
    if (body) body.innerHTML = rows.map(historyRow).join('');
    var empty = $('#mhEmpty');
    if (empty) empty.hidden = rows.length > 0;
    var total = $('#mhTotal');
    if (total) total.textContent = (d.total || 0) + ' ta';
    var label = $('#mhPageLabel');
    if (label) label.textContent = S.hist.page + ' / ' + S.hist.pages;
    var prev = $('#mhPrev'), next = $('#mhNext');
    if (prev) prev.disabled = S.hist.page <= 1;
    if (next) next.disabled = S.hist.page >= S.hist.pages;
    kpis(d);
  }

  function loadHistory() {
    var qs = '?status=WRITTEN_OFF&period=' + encodeURIComponent(S.hist.period)
      + '&reason=' + encodeURIComponent(S.hist.reason) + '&q=' + encodeURIComponent(S.hist.q)
      + '&page=' + S.hist.page + '&per=25';
    return T.api('/trade/api/marking' + qs).then(renderHistory).catch(function (e) {
      toast('Tarix yuklanmadi: ' + e.message, true);
    });
  }

  /* ------------------------------------------------------------ tablar / rejim */
  $$('#moTabs [data-tab]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.tab = b.getAttribute('data-tab') || 'write';
      $$('#moTabs [data-tab]').forEach(function (x) { x.classList.toggle('on', x === b); });
      var onec = document.getElementById('moOnec');
      if (onec) onec.hidden = S.tab !== 'onec';
      $('#moWrite').hidden = S.tab !== 'write';
      $('#moHistory').hidden = S.tab !== 'history';
      if (S.tab === 'history') loadHistory();
    });
  });
  $$('#moMode [data-mode]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.mode = b.getAttribute('data-mode') || 'scan';
      $$('#moMode [data-mode]').forEach(function (x) { x.classList.toggle('on', x === b); });
      $('#moScan').hidden = S.mode !== 'scan';
      $('#moList').hidden = S.mode !== 'list';
      if (S.mode === 'list') loadStock();
    });
  });

  var q = $('#moQ'), qTimer = null;
  if (q) q.addEventListener('input', function () {
    clearTimeout(qTimer);
    qTimer = setTimeout(function () { S.q = q.value.trim(); S.page = 1; S.sel = {}; loadStock(); }, 300);
  });

  var prev = $('#moPrev'), next = $('#moNext');
  if (prev) prev.addEventListener('click', function () { if (S.page > 1) { S.page--; S.sel = {}; loadStock(); } });
  if (next) next.addEventListener('click', function () { if (S.page < S.pages) { S.page++; S.sel = {}; loadStock(); } });

  var hq = $('#mhQ'), hqTimer = null;
  if (hq) hq.addEventListener('input', function () {
    clearTimeout(hqTimer);
    hqTimer = setTimeout(function () { S.hist.q = hq.value.trim(); S.hist.page = 1; loadHistory(); }, 300);
  });
  var hr = $('#mhReason');
  if (hr) hr.addEventListener('change', function () { S.hist.reason = hr.value; S.hist.page = 1; loadHistory(); });
  $$('#mhPeriod [data-period]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.hist.period = b.getAttribute('data-period') || '30d';
      $$('#mhPeriod [data-period]').forEach(function (x) { x.classList.toggle('on', x === b); });
      S.hist.page = 1; loadHistory();
    });
  });
  var hprev = $('#mhPrev'), hnext = $('#mhNext');
  if (hprev) hprev.addEventListener('click', function () { if (S.hist.page > 1) { S.hist.page--; loadHistory(); } });
  if (hnext) hnext.addEventListener('click', function () { if (S.hist.page < S.hist.pages) { S.hist.page++; loadHistory(); } });

  /* --- tiklash: ikki bosish (tasdiq) --- */
  var histBody = $('#mhRows'), restoreTimer = null, restoreBtn = null;
  if (histBody) histBody.addEventListener('click', function (e) {
    var b = e.target.closest('[data-restore]');
    if (!b || !S.can) return;
    var code = b.getAttribute('data-restore') || '';
    if (restoreBtn !== b) {
      if (restoreBtn) { restoreBtn.textContent = 'Tiklash'; clearTimeout(restoreTimer); }
      restoreBtn = b; b.textContent = 'Tasdiqlash?';
      restoreTimer = setTimeout(function () { if (restoreBtn === b) b.textContent = 'Tiklash'; restoreBtn = null; }, 3200);
      return;
    }
    clearTimeout(restoreTimer);
    b.disabled = true;
    T.api('/trade/api/marking/restore', { method: 'POST', body: { codes: [code] } }).then(function (d) {
      toast(d.restored ? 'Kod omborga qaytarildi' : 'Tiklanmadi: ' + ((d.details[0] || {}).why || ''), !d.restored);
      restoreBtn = null;
      loadHistory(); loadStock();
    }).catch(function (err) { toast(err.message, true); b.disabled = false; });
  });

  /* ------------------------------------------------------------ jonli */
  var liveTimer = null;
  T.onEvent(function (ev) {
    if (!ev || !ev.type) return;
    if (ev.type !== 'trade.marking' && ev.type !== 'sale.changed' && ev.type !== 'changed') return;
    clearTimeout(liveTimer);
    liveTimer = setTimeout(function () {
      if (S.tab === 'history') loadHistory();
      else if (S.mode === 'list') loadStock();
      else loadStock();
    }, 400);
  });
  setInterval(function () {
    if (T.status() === 'online') return;
    if (S.tab === 'history') loadHistory(); else loadStock();
  }, 45000);
})();
