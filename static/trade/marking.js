/* Markirovka sahifasi — `/trade/marking`.
 *
 * Sahifa qayta yuklanmaydi: filtr/qidiruv/sahifa JSON API orqali almashadi,
 * `trade.marking` (yoki sotuv o'zgargani) hodisasi kelganda ro'yxat o'zi
 * yangilanadi. Qabul va hisobdan chiqarish — dialoglar, natijadan keyin ro'yxat
 * joyida yangilanadi. */
(function () {
  var T = window.Trade;
  if (!T) return;
  var B = window.__MK_BOOT || {};
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = T.esc;
  var LABEL = { IN_STOCK: 'Omborda', SOLD: 'Sotilgan', RETURNED: 'Qaytarilgan', WRITTEN_OFF: 'Hisobdan chiqarilgan' };
  var TONE = { IN_STOCK: 'ok', SOLD: 'info', RETURNED: 'warn', WRITTEN_OFF: '' };

  var S = {
    status: B.status || '', q: B.q || '', page: B.page || 1, pages: B.pages || 1,
    per: B.per || 50, total: B.total || 0, can: !!window.MK_CAN_WRITE,
    loading: false, queued: false, prod: null,
  };

  /* ------------------------------------------------------------ toast */
  var toastTimer = null;
  function toast(text, bad) {
    var box = $('#mkToast');
    if (!box) return;
    box.textContent = text;
    box.className = 'tr-toast on' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { box.className = 'tr-toast'; }, bad ? 6000 : 3600);
  }

  /* ------------------------------------------------------------ ro'yxat */
  function when(r) {
    if (r.status === 'WRITTEN_OFF') {
      return esc(T.dt(r.written_off_at, true)) + (r.write_off_author ? '<small>' + esc(r.write_off_author) + '</small>' : '');
    }
    if (r.status === 'SOLD') return esc(T.dt(r.sold_at, true));
    if (r.received_at) return esc(T.dt(r.received_at, true));
    return '—';
  }

  function actions(r) {
    if (!S.can) return '';
    if (r.status === 'IN_STOCK') {
      return '<button class="tr-btn sm" type="button" data-act="write-off" data-code="' + esc(r.code) + '">Chiqim</button>';
    }
    if (r.status === 'WRITTEN_OFF') {
      return '<button class="tr-btn sm ghost" type="button" data-act="restore" data-code="' + esc(r.code) + '">Tiklash</button>';
    }
    return '';
  }

  function rowHtml(r) {
    var extra = '';
    if (r.status === 'WRITTEN_OFF' && r.write_off_reason_label) {
      extra = '<small class="mut mk-wo-why">' + esc(r.write_off_reason_label) + '</small>';
    } else if (r.status === 'SOLD' && r.sale_external_id) {
      extra = '<small class="mut">' + esc(r.sale_external_id) + '</small>';
    }
    return '<tr data-id="' + r.id + '" data-code="' + esc(r.code) + '">'
      + '<td><div class="mk-code-cell"><span class="mk-code" title="' + esc(r.code) + '">' + esc(r.code) + '</span>'
      + '<button class="mk-copy" type="button" data-copy="' + esc(r.code) + '" title="Nusxalash" aria-label="Kodni nusxalash">' + copyIcon() + '</button></div></td>'
      + '<td><span class="nm">' + esc(r.product || '—') + '</span>'
      + (r.external_id ? '<small class="mut">1C: ' + esc(r.external_id) + '</small>' : '')
      + (r.gtin ? '<small class="mut">GTIN ' + esc(r.gtin) + '</small>' : '') + '</td>'
      + '<td class="mut">' + esc(r.warehouse || '—') + '</td>'
      + '<td><span class="tr-badge ' + (TONE[r.status] || '') + '">' + esc(LABEL[r.status] || r.status) + '</span>' + extra + '</td>'
      + '<td class="mut mk-time">' + when(r) + '</td>'
      + '<td class="num">' + actions(r) + '</td></tr>';
  }

  function copyIcon() {
    return '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" '
      + 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.4 13.3 13.4 20.3a2 2 0 0 1-2.8 0L3 12.7V3h9.7l7.7 7.7a2 2 0 0 1 0 2.6z"/><circle cx="7.6" cy="7.6" r="1.4"/></svg>';
  }

  function render(d) {
    S.page = d.page || 1; S.pages = d.pages || 1; S.total = d.total || 0;
    if (d.counts) {
      $$('[data-kpi]').forEach(function (e) { var k = e.getAttribute('data-kpi'); if (k in d.counts) e.textContent = d.counts[k]; });
      $$('[data-chip]').forEach(function (e) { var k = e.getAttribute('data-chip'); if (k in d.counts) e.textContent = d.counts[k]; });
    }
    var rows = d.rows || [];
    var body = $('#mkRows');
    if (body) body.innerHTML = rows.map(rowHtml).join('');
    var empty = $('#mkEmpty');
    if (empty) empty.hidden = rows.length > 0;
    var total = $('#mkTotal');
    if (total) total.textContent = (d.total || 0) + ' ta';
    var label = $('#mkPageLabel');
    if (label) label.textContent = S.page + ' / ' + S.pages;
    var prev = $('#mkPrev'), next = $('#mkNext');
    if (prev) prev.disabled = S.page <= 1;
    if (next) next.disabled = S.page >= S.pages;
    $$('#mkChips .tr-chip').forEach(function (b) { b.classList.toggle('on', (b.getAttribute('data-status') || '') === S.status); });
  }

  function load() {
    if (S.loading) { S.queued = true; return; }
    S.loading = true;
    var qs = '?status=' + encodeURIComponent(S.status) + '&q=' + encodeURIComponent(S.q)
      + '&page=' + S.page + '&per=' + S.per;
    T.api('/trade/api/marking' + qs).then(function (d) {
      render(d);
    }).catch(function (e) {
      toast('Yuklab bo‘lmadi: ' + e.message, true);
    }).then(function () {
      S.loading = false;
      if (S.queued) { S.queued = false; load(); }
    });
  }

  var liveTimer = null;
  function schedule() {
    clearTimeout(liveTimer);
    liveTimer = setTimeout(load, 350);
  }

  /* ------------------------------------------------------------ filtrlar */
  var searchTimer = null;
  var q = $('#mkQ');
  if (q) {
    q.addEventListener('input', function () {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(function () {
        S.q = q.value.trim(); S.page = 1; load();
      }, 300);
    });
  }
  $$('#mkChips .tr-chip, .tr-mk-kpis .tr-kpi').forEach(function (b) {
    b.addEventListener('click', function () {
      S.status = b.getAttribute('data-status') || '';
      S.page = 1;
      load();
    });
  });
  var refresh = $('#mkRefresh');
  if (refresh) refresh.addEventListener('click', function () { load(); toast('Yangilandi'); });
  var prev = $('#mkPrev'), next = $('#mkNext');
  if (prev) prev.addEventListener('click', function () { if (S.page > 1) { S.page--; load(); } });
  if (next) next.addEventListener('click', function () { if (S.page < S.pages) { S.page++; load(); } });

  /* ------------------------------------------------------------ nusxalash va qator amallari */
  var body = $('#mkRows');
  if (body) {
    body.addEventListener('click', function (e) {
      var copy = e.target.closest('[data-copy]');
      if (copy) {
        var code = copy.getAttribute('data-copy') || '';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(code).then(function () { toast('Kod nusxalandi'); },
            function () { toast('Nusxalab bo‘lmadi', true); });
        } else {
          toast(code);
        }
        return;
      }
      var act = e.target.closest('[data-act]');
      if (!act) return;
      var kind = act.getAttribute('data-act');
      openAct(kind, act.getAttribute('data-code') || '');
    });
  }

  /* ------------------------------------------------------------ dialoglar */
  function openDlg(dlg) {
    if (!dlg || typeof dlg.showModal !== 'function') return;
    if (!dlg.open) dlg.showModal();
  }
  $$('dialog.tr-dlg').forEach(function (dlg) {
    dlg.addEventListener('click', function (e) {
      if (e.target === dlg) dlg.close();
      if (e.target.closest('[data-close]')) dlg.close();
    });
  });

  /* --- qabul --- */
  var receiveDlg = $('#mkReceive');
  var openReceive = $('#mkOpenReceive');
  if (openReceive && receiveDlg) openReceive.addEventListener('click', function () {
    $('#mkMsg').hidden = true;
    openDlg(receiveDlg);
    var ta = $('#mkCodes');
    if (ta) setTimeout(function () { ta.focus(); }, 60);
  });

  var codes = $('#mkCodes');
  function codesCount() {
    var n = 0;
    if (codes) {
      var seen = {};
      (codes.value || '').split(/[\s,;]+/).forEach(function (c) { if (c && !seen[c]) { seen[c] = 1; n++; } });
    }
    var lab = $('#mkCodesN');
    if (lab) lab.textContent = n + ' kod';
    return n;
  }
  if (codes) codes.addEventListener('input', codesCount);

  /* tovar tanlash (nomi / 1C kodi) */
  var pq = $('#mkProductQ'), plist = $('#mkProductList'), psel = $('#mkProductSel');
  var pTimer = null;
  function productList(items) {
    if (!plist) return;
    if (!items.length) { plist.hidden = true; plist.innerHTML = ''; return; }
    plist.innerHTML = items.map(function (p) {
      return '<button type="button" class="mk-pick-it" data-pid="' + p.id + '" data-pname="' + esc(p.name) + '">'
        + '<span>' + esc(p.name) + '</span><small>' + (p.external_id ? '1C: ' + esc(p.external_id) : '') + '</small></button>';
    }).join('');
    plist.hidden = false;
  }
  if (pq) {
    pq.addEventListener('input', function () {
      clearTimeout(pTimer);
      var text = pq.value.trim();
      pTimer = setTimeout(function () {
        T.api('/trade/api/marking/products?q=' + encodeURIComponent(text)).then(function (d) {
          productList(d.products || []);
        }).catch(function () {});
      }, 220);
    });
    pq.addEventListener('focus', function () { if (pq.value.trim()) pq.dispatchEvent(new Event('input')); });
  }
  if (plist) plist.addEventListener('click', function (e) {
    var b = e.target.closest('[data-pid]');
    if (!b) return;
    S.prod = { id: parseInt(b.getAttribute('data-pid'), 10), name: b.getAttribute('data-pname') || '' };
    pq.value = '';
    plist.hidden = true;
    if (psel) {
      psel.hidden = false;
      psel.innerHTML = 'Tanlandi: <b>' + esc(S.prod.name) + '</b> <button type="button" class="mk-pick-x" data-clear aria-label="Bekor qilish">×</button>';
    }
  });
  if (psel) psel.addEventListener('click', function (e) {
    if (!e.target.closest('[data-clear]')) return;
    S.prod = null; psel.hidden = true; psel.innerHTML = '';
  });

  var receiveGo = $('#mkReceiveGo');
  if (receiveGo) receiveGo.addEventListener('click', function () {
    var n = codesCount();
    var msg = $('#mkMsg');
    if (!n) {
      if (msg) { msg.hidden = false; msg.className = 'tr-dlg-msg bad'; msg.textContent = 'Kamida bitta kod kiriting'; }
      return;
    }
    receiveGo.disabled = true;
    var payload = { codes: codes.value, gtin: ($('#mkGtin') || {}).value || '' };
    if (S.prod) payload.product_id = S.prod.id;
    var wh = $('#mkWarehouse');
    if (wh && wh.value) payload.warehouse_id = parseInt(wh.value, 10);
    T.api('/trade/api/marking/receive', { method: 'POST', body: payload }).then(function (d) {
      receiveDlg.close();
      toast('Qabul qilindi: ' + d.created + ' yangi, ' + d.updated + ' yangilandi' + (d.duplicates ? ', ' + d.duplicates + ' takror' : ''));
      codes.value = '';
      codesCount();
      S.page = 1;
      load();
    }).catch(function (e) {
      if (msg) { msg.hidden = false; msg.className = 'tr-dlg-msg bad'; msg.textContent = e.message; }
    }).then(function () { receiveGo.disabled = false; });
  });

  /* --- chiqim / tiklash --- */
  var actDlg = $('#mkAct'), act = { mode: 'write-off', code: '' };
  var actTitle = $('#mkActTitle'), actSub = $('#mkActSub'), actCode = $('#mkActCode'),
    actFields = $('#mkActFields'), actMsg = $('#mkActMsg'), actGo = $('#mkActGo');

  function openAct(mode, code) {
    if (!actDlg) return;
    act.mode = mode === 'restore' ? 'restore' : 'write-off';
    act.code = code;
    if (actTitle) actTitle.textContent = act.mode === 'restore' ? 'Kodni omborga qaytarish' : 'Hisobdan chiqarish';
    if (actSub) actSub.textContent = act.mode === 'restore' ? 'Kod yana IN_STOCK bo‘ladi' : 'Kod omborga qaytmaydi — sabab saqlanadi';
    if (actCode) actCode.textContent = code;
    if (actFields) actFields.hidden = act.mode === 'restore';
    if (actMsg) actMsg.hidden = true;
    if (actGo) actGo.textContent = act.mode === 'restore' ? 'Tiklash' : 'Chiqim qilish';
    openDlg(actDlg);
  }

  if (actGo) actGo.addEventListener('click', function () {
    var msg = actMsg;
    actGo.disabled = true;
    var payload = { codes: [act.code] };
    var url = '/trade/api/marking/restore';
    if (act.mode !== 'restore') {
      url = '/trade/api/marking/write-off';
      payload.reason = ($('#mkActReason') || {}).value || '';
      payload.note = ($('#mkActNote') || {}).value || '';
    }
    T.api(url, { method: 'POST', body: payload }).then(function (d) {
      actDlg.close();
      if (act.mode === 'restore') {
        toast(d.restored ? 'Kod omborga qaytarildi' : 'Tiklanmadi: ' + ((d.details[0] || {}).why || ''));
      } else {
        toast(d.written ? 'Kod hisobdan chiqarildi' : 'Chiqarilmadi: ' + ((d.details[0] || {}).why || ''));
      }
      load();
    }).catch(function (e) {
      if (msg) { msg.hidden = false; msg.className = 'tr-dlg-msg bad'; msg.textContent = e.message; }
    }).then(function () { actGo.disabled = false; });
  });

  /* ------------------------------------------------------------ jonli */
  T.onEvent(function (ev) {
    if (!ev || !ev.type) return;
    if (ev.type === 'trade.marking' || ev.type === 'sale.changed' || ev.type === 'changed') schedule();
  });
  setInterval(function () { if (T.status() !== 'online') load(); }, 45000);
})();
