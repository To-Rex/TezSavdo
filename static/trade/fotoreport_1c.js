/* 1C foto hisobotlari — Eski Distr: rasmlar / buyurtmalar / rad etilganlar / to‘lovlar.
 * Server 1C’dan oladi (`/trade/api/report/photos?tab=…`); davr, qidiruv, agent filtri.
 * Excel — `/trade/report/photos.xlsx?tab=…&date_from=&date_to=`. */
(function () {
  var T = window.Trade;
  if (!T || !window.PH_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = T.esc;

  function iso(d) {
    var p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  var today = new Date();
  var week = new Date(today.getTime() - 6 * 86400000);

  var S = {
    tab: 'photos', from: iso(week), to: iso(today), q: '', agent: '', status: '',
    rows: {}, data: null, view: [],
  };

  function cacheKey(tab) { return tab + '|' + S.from + '|' + S.to; }

  function load(tab, force) {
    tab = tab || S.tab;
    var key = cacheKey(tab);
    if (!force && S.rows[key]) { S.data = S.rows[key]; render(tab); return; }
    $('#frLoading').hidden = false;
    $('#frError').hidden = true;
    $('#frEmpty').hidden = true;
    T.api('/trade/api/report/photos?tab=' + encodeURIComponent(tab)
      + '&date_from=' + encodeURIComponent(S.from) + '&date_to=' + encodeURIComponent(S.to))
      .then(function (d) {
        S.rows[key] = d.rows || [];
        S.data = S.rows[key];
        render(tab);
      }).catch(function (e) {
        $('#frError').hidden = false;
        $('#frError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
      }).then(function () { $('#frLoading').hidden = true; });
  }

  function show(tab) {
    ['photos', 'orders', 'rejected', 'payments'].forEach(function (k) {
      var pane = { photos: '#frPhotos', orders: '#frOrdersWrap', rejected: '#frRejects', payments: '#frPaymentsWrap' }[k];
      var el = $(pane);
      if (el) el.hidden = k !== tab;
    });
    var st = $('#frStatus');
    if (st) st.hidden = tab !== 'orders';
  }

  function agentOf(r) { return r.user || r.agent || ''; }

  function fillFilters(rows, tab) {
    var sel = $('#frAgent');
    if (sel) {
      var people = Array.from(new Set(rows.map(agentOf).filter(Boolean))).sort(function (a, b) {
        return a.toLowerCase() < b.toLowerCase() ? -1 : 1;
      });
      var keep = S.agent;
      sel.innerHTML = '<option value="">Barcha agentlar</option>' + people.map(function (p) {
        return '<option value="' + esc(p) + '">' + esc(p) + '</option>';
      }).join('');
      sel.value = keep && people.indexOf(keep) >= 0 ? keep : (S.agent = '');
    }
    var st = $('#frStatus');
    if (st && tab === 'orders') {
      var statuses = Array.from(new Set(rows.map(function (r) { return r.status; }).filter(Boolean)));
      var keepS = S.status;
      st.innerHTML = '<option value="">Barcha holatlar</option>' + statuses.map(function (v) {
        return '<option value="' + esc(v) + '">' + esc(v) + '</option>';
      }).join('');
      st.value = keepS && statuses.indexOf(keepS) >= 0 ? keepS : (S.status = '');
    }
  }

  function filtered(tab) {
    var words = (S.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    return (S.data || []).filter(function (r) {
      if (S.agent && agentOf(r) !== S.agent) return false;
      if (tab === 'orders' && S.status && r.status !== S.status) return false;
      if (!words.length) return true;
      var hay = tab === 'photos' ? (r.client + ' ' + r.info + ' ' + r.user)
        : tab === 'orders' ? (r.id + ' ' + r.client + ' ' + r.agent + ' ' + r.status + ' ' + r.comment)
          : tab === 'payments' ? (r.id + ' ' + r.client + ' ' + r.user + ' ' + r.comment)
            : (r.client + ' ' + r.info + ' ' + r.comment + ' ' + r.user);
      hay = (hay || '').toLowerCase();
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
  }

  function money(v) { return T.money(v); }

  function renderPhotos(rows) {
    var grid = $('#frPhotos');
    if (!grid) return;
    grid.innerHTML = rows.map(function (r, i) {
      var img = r.url
        ? '<img src="' + esc(r.url) + '" alt="" loading="lazy">'
        : '<div class="tr-ph-none">Rasm yo‘q</div>';
      return '<article class="tr-fr-card" data-i="' + i + '">' + img
        + '<div class="tr-fr-b"><b>' + esc(r.client || '—') + '</b>'
        + (r.info ? '<span class="tr-badge accent">' + esc(r.info) + '</span>' : '')
        + '<small>' + esc(r.user || '—') + ' · ' + esc(r.date || '') + '</small>'
        + (r.has_location ? '<small class="mut">' + r.lat.toFixed(4) + ', ' + r.lng.toFixed(4) + '</small>' : '')
        + '</div></article>';
    }).join('');
  }

  function renderOrders(rows) {
    var body = $('#frOrders');
    if (!body) return;
    body.innerHTML = rows.map(function (r, i) {
      var prods = (r.products || []).map(function (p) {
        return '<div class="tr-fr-prod"><span>' + esc(p.name) + '</span>'
          + '<span class="num">' + T.qty(p.qty) + ' × ' + money(p.price) + '</span>'
          + '<b class="num">' + money(p.sum) + '</b></div>';
      }).join('');
      return '<tr data-i="' + i + '"><td>#' + r.id + '</td><td class="mut">' + esc(r.date) + '</td>'
        + '<td><span class="nm">' + esc(r.client || '—') + '</span>'
        + (r.delivery ? '<small class="mut">Yetkazish: ' + esc(r.delivery) + '</small>' : '') + '</td>'
        + '<td class="mut">' + esc(r.agent || '—') + '</td>'
        + '<td class="num">' + money(r.sum) + '</td>'
        + '<td>' + (r.status ? '<span class="tr-badge info">' + esc(r.status) + '</span>' : '—') + '</td>'
        + '<td class="num">' + (prods ? '<button type="button" class="tr-btn sm" data-exp="' + i + '" aria-label="Tovar">▾</button>' : '') + '</td></tr>'
        + (prods ? '<tr class="tr-fr-detail" data-d="' + i + '" hidden><td colspan="7">' + prods
          + (r.comment ? '<div class="tr-fr-comment">' + esc(r.comment) + '</div>' : '') + '</td></tr>' : '');
    }).join('');
  }

  function renderRejects(rows) {
    var box = $('#frRejects');
    if (!box) return;
    box.innerHTML = rows.map(function (r) {
      return '<div class="tr-fr-rej"><div class="h"><b>' + esc(r.client || '—') + '</b>'
        + (r.info ? '<span class="tr-badge bad">' + esc(r.info) + '</span>' : '') + '</div>'
        + '<small>' + esc(r.user || '—') + ' · ' + esc(r.date || '')
        + (r.lat || r.lng ? ' · ' + r.lat.toFixed(4) + ', ' + r.lng.toFixed(4) : '') + '</small>'
        + (r.comment ? '<p>' + esc(r.comment) + '</p>' : '') + '</div>';
    }).join('');
  }

  function renderPayments(rows) {
    var body = $('#frPayments');
    if (!body) return;
    body.innerHTML = rows.map(function (r) {
      return '<tr><td>#' + r.id + '</td><td class="mut">' + esc(r.date) + '</td>'
        + '<td><span class="nm">' + esc(r.client || '—') + '</span></td>'
        + '<td class="mut">' + esc(r.user || '—') + '</td>'
        + '<td class="num">' + (r.cash ? money(r.cash) : '—') + '</td>'
        + '<td class="num">' + (r.card ? money(r.card) : '—') + '</td>'
        + '<td class="num">' + (r.click ? money(r.click) : '—') + '</td>'
        + '<td class="mut">' + esc(r.comment || '') + '</td></tr>';
    }).join('');
  }

  function render(tab) {
    tab = tab || S.tab;
    var all = S.data || [];
    fillFilters(all, tab);
    var rows = filtered(tab);
    S.view = rows;
    show(tab);
    $('#frEmpty').hidden = rows.length > 0;
    if (tab === 'photos') renderPhotos(rows);
    else if (tab === 'orders') renderOrders(rows);
    else if (tab === 'rejected') renderRejects(rows);
    else renderPayments(rows);
    var meta = $('#frMeta');
    if (meta) meta.textContent = rows.length + ' ta · ' + S.from + ' – ' + S.to;
    var exp = $('#frExport');
    if (exp) exp.href = '/trade/report/photos.xlsx?tab=' + encodeURIComponent(tab)
      + '&date_from=' + encodeURIComponent(S.from) + '&date_to=' + encodeURIComponent(S.to);
  }

  /* --- sub-tablar --- */
  $$('#frTabs [data-tab]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.tab = b.getAttribute('data-tab') || 'photos';
      $$('#frTabs [data-tab]').forEach(function (x) { x.classList.toggle('on', x === b); });
      S.q = ''; var q = $('#frQ'); if (q) q.value = '';
      S.agent = ''; S.status = '';
      S.data = S.rows[cacheKey(S.tab)] || null;
      if (S.data) render(S.tab); else load(S.tab, false);
    });
  });

  /* --- filtrlar --- */
  var q = $('#frQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(S.tab); });
  var agent = $('#frAgent');
  if (agent) agent.addEventListener('change', function () { S.agent = agent.value; render(S.tab); });
  var status = $('#frStatus');
  if (status) status.addEventListener('change', function () { S.status = status.value; render(S.tab); });
  var from = $('#frFrom'), to = $('#frTo');
  if (from) from.value = S.from;
  if (to) to.value = S.to;
  function dates() {
    S.from = (from && from.value) || S.from;
    S.to = (to && to.value) || S.to;
    S.rows = {};
    load(S.tab, true);
  }
  if (from) from.addEventListener('change', dates);
  if (to) to.addEventListener('change', dates);
  var refresh = $('#frRefresh');
  if (refresh) refresh.addEventListener('click', function () { S.rows = {}; load(S.tab, true); });

  /* --- buyurtma tafsiloti --- */
  var ordersBody = $('#frOrders');
  if (ordersBody) ordersBody.addEventListener('click', function (e) {
    var b = e.target.closest('[data-exp]');
    if (!b) return;
    var i = b.getAttribute('data-exp');
    var row = ordersBody.querySelector('tr[data-d="' + i + '"]');
    if (row) { row.hidden = !row.hidden; b.textContent = row.hidden ? '▾' : '▴'; }
  });

  /* --- rasm oynasi --- */
  var dlg = $('#frPhoto');
  var grid = $('#frPhotos');
  if (grid) grid.addEventListener('click', function (e) {
    var card = e.target.closest('.tr-fr-card');
    if (!card || !dlg) return;
    var r = S.view[parseInt(card.getAttribute('data-i'), 10)];
    if (!r) return;
    $('#frPhotoTitle').textContent = r.client || 'Foto hisobot';
    $('#frPhotoSub').textContent = [r.info, r.user, r.date].filter(Boolean).join(' · ');
    var img = $('#frPhotoImg');
    if (r.url) { img.src = r.url; img.style.display = ''; } else { img.removeAttribute('src'); img.style.display = 'none'; }
    $('#frPhotoInfo').textContent = r.has_location ? (r.lat.toFixed(5) + ', ' + r.lng.toFixed(5)) : '';
    var map = $('#frPhotoMap');
    if (map) {
      if (r.has_location) {
        map.href = 'https://www.google.com/maps?q=' + r.lat + ',' + r.lng;
        map.hidden = false;
      } else { map.hidden = true; }
    }
    if (!dlg.open) dlg.showModal();
  });
  $$('dialog.tr-dlg').forEach(function (d) {
    d.addEventListener('click', function (e) {
      if (e.target === d || e.target.closest('[data-close]')) d.close();
    });
  });

  load('photos', false);
})();
