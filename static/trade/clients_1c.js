/* 1C mijozlar guruhlari + akt sverka — Eski Distr `GetClientsbyGroup` / `akt_sverka`. */
(function () {
  var T = window.Trade;
  if (!T || !window.CU_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = T.esc;

  var S = { groups: [], meta: {}, q: '', group: '', sort: 'name', dir: 1, client: null, docs: [] };

  function iso(d) {
    var p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  var today = new Date();
  var monthStart = iso(new Date(today.getFullYear(), today.getMonth(), 1));

  function load() {
    $('#clLoading').hidden = false;
    $('#clError').hidden = true;
    $('#clEmpty').hidden = true;
    $('#clGroups').innerHTML = '';
    T.api('/trade/api/report/clients').then(function (d) {
      S.groups = d.groups || [];
      S.meta = d.meta || {};
      fillGroups();
      render();
    }).catch(function (e) {
      $('#clError').hidden = false;
      $('#clError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#clLoading').hidden = true; });
  }

  function fillGroups() {
    var sel = $('#clGroup');
    if (!sel) return;
    var keep = S.group;
    sel.innerHTML = '<option value="">Barcha guruhlar</option>' + S.groups.map(function (g) {
      return '<option value="' + g.id + '">' + esc(g.name) + '</option>';
    }).join('');
    sel.value = keep;
  }

  function filtered() {
    var words = (S.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    var out = [];
    S.groups.forEach(function (g) {
      if (S.group && String(g.id) !== S.group) return;
      var clients = g.clients.filter(function (c) {
        if (!words.length) return true;
        var hay = (c.name + ' ' + c.legal + ' ' + c.inn + ' ' + c.phone + ' ' + c.agent).toLowerCase();
        return words.every(function (w) { return hay.indexOf(w) >= 0; });
      });
      if (!clients.length) return;
      clients = clients.slice().sort(function (a, b) {
        var x, y;
        if (S.sort === 'debt') { x = a.debt_uzs; y = b.debt_uzs; }
        else if (S.sort === 'last') { x = a.last_sale || ''; y = b.last_sale || ''; }
        else { x = (a.name || '').toLowerCase(); y = (b.name || '').toLowerCase(); }
        if (x < y) return -1 * S.dir;
        if (x > y) return 1 * S.dir;
        return 0;
      });
      out.push({ id: g.id, name: g.name, clients: clients });
    });
    return out;
  }

  function money(v) { return T.money(v); }

  function groupHtml(g) {
    var rows = g.clients.map(function (c) {
      var debt = c.debt_uzs ? '<span class="tr-badge bad">' + money(c.debt_uzs) + '</span>'
        : (c.debt_usd ? '<span class="tr-badge warn">$' + money(c.debt_usd) + '</span>' : '<span class="mut">0</span>');
      return '<tr class="tr-cl-row" data-g="' + g.id + '" data-id="' + c.id + '">'
        + '<td><span class="nm">' + esc(c.name) + '</span>' + (c.legal ? '<small class="mut">' + esc(c.legal) + '</small>' : '') + '</td>'
        + '<td class="mut">' + esc(c.inn || '—') + '</td>'
        + '<td>' + esc(c.phone || '—') + '</td>'
        + '<td class="mut">' + esc(c.agent || '—') + '</td>'
        + '<td class="num">' + debt + '</td>'
        + '<td class="mut">' + esc(c.last_sale || '—') + '</td></tr>';
    }).join('');
    return '<article class="tr-rp-group">'
      + '<div class="tr-rp-ghead static"><span class="chev open">›</span><b>' + esc(g.name) + '</b>'
      + '<span class="tr-badge">' + g.clients.length + '</span></div>'
      + '<div class="tr-table-wrap"><table class="tr-table tr-cl-table"><thead><tr>'
      + '<th>Mijoz</th><th>INN</th><th>Telefon</th><th>Agent</th><th class="num">Qarz</th><th>Oxirgi sotuv</th>'
      + '</tr></thead><tbody>' + rows + '</tbody></table></div></article>';
  }

  function render() {
    var groups = filtered();
    var clients = groups.reduce(function (n, g) { return n + g.clients.length; }, 0);
    $('#clGroups').innerHTML = groups.map(groupHtml).join('');
    $('#clEmpty').hidden = groups.length > 0;
    var meta = $('#clMeta');
    if (meta) meta.textContent = groups.length + ' guruh · ' + clients + ' mijoz';
    var k = { groups: S.meta.groups, clients: S.meta.clients, with_debt: S.meta.with_debt, debt_uzs: S.meta.debt_uzs };
    Object.keys(k).forEach(function (key) {
      var el = document.querySelector('[data-ck="' + key + '"]');
      if (el) el.textContent = (key === 'debt_uzs') ? money(k[key] || 0) : (k[key] || 0);
    });
  }

  function findClient(gid, cid) {
    var g = S.groups.filter(function (x) { return String(x.id) === String(gid); })[0];
    if (!g) return null;
    var c = g.clients.filter(function (x) { return String(x.id) === String(cid); })[0];
    return c ? { group: g, client: c } : null;
  }

  function openClient(gid, cid) {
    var found = findClient(gid, cid);
    if (!found) return;
    var c = found.client;
    S.client = c;
    $('#clName').textContent = c.name || 'Mijoz';
    $('#clGroupName').textContent = found.group.name;
    $('#clLegal').textContent = c.legal || '—';
    $('#clInn').textContent = c.inn || '—';
    $('#clPhone').textContent = c.phone || '—';
    $('#clAgent').textContent = c.agent || '—';
    $('#clDebt').textContent = money(c.debt_uzs) + (c.debt_usd ? ' / $' + money(c.debt_usd) : '');
    $('#clLast').textContent = c.last_sale || '—';
    $('#clCat').textContent = c.category || '—';
    $('#clStatus').textContent = c.status || '—';
    var from = $('#clAktFrom'), to = $('#clAktTo');
    if (from) from.value = monthStart;
    if (to) to.value = iso(today);
    $('#clAktDocs').innerHTML = '';
    $('#clAktWrap').hidden = true;
    $('#clAktEmpty').hidden = true;
    $('#clAktMsg').hidden = true;
    $('#clAktTotals').innerHTML = '';
    var dlg = $('#clClient');
    if (dlg && !dlg.open) dlg.showModal();
    loadAkt();
  }

  function aktRange() {
    var from = ($('#clAktFrom') || {}).value || monthStart;
    var to = ($('#clAktTo') || {}).value || iso(today);
    return { from: from, to: to };
  }

  function aktExport() {
    if (!S.client) return;
    var r = aktRange();
    var a = $('#clAktXls');
    if (a) a.href = '/trade/report/akt-sverka.xlsx?client_id=' + S.client.id
      + '&date_from=' + encodeURIComponent(r.from) + '&date_to=' + encodeURIComponent(r.to);
  }

  function loadAkt() {
    if (!S.client) return;
    var r = aktRange();
    aktExport();
    $('#clAktMsg').hidden = true;
    $('#clAktWrap').hidden = true;
    $('#clAktEmpty').hidden = true;
    $('#clAktTotals').innerHTML = '';
    $('#clAktLoad').disabled = true;
    T.api('/trade/api/report/akt-sverka?client_id=' + S.client.id
      + '&date_from=' + encodeURIComponent(r.from) + '&date_to=' + encodeURIComponent(r.to))
      .then(function (d) {
        S.docs = d.docs || [];
        var t = d.totals || {};
        $('#clAktTotals').innerHTML =
          '<div><span>Hujjatlar</span><b>' + (t.docs || 0) + '</b></div>'
          + '<div><span>Debet</span><b>' + money(t.debt || 0) + '</b></div>'
          + '<div><span>Kredit</span><b>' + money(t.credit || 0) + '</b></div>'
          + '<div class="bad"><span>Qoldiq</span><b>' + money(t.balance || 0) + '</b></div>';
        if (!S.docs.length) { $('#clAktEmpty').hidden = false; return; }
        $('#clAktWrap').hidden = false;
        $('#clAktDocs').innerHTML = S.docs.map(function (d, i) {
          var det = (d.details || []).map(function (x) {
            return '<div class="tr-fr-prod"><span>' + esc(x.base || '—') + '</span>'
              + '<span class="num">' + T.qty(x.qty) + ' × ' + money(x.price) + '</span>'
              + '<b class="num">' + money(x.debt || x.credit) + '</b></div>';
          }).join('');
          return '<tr data-i="' + i + '"><td>' + esc(d.id) + '</td><td class="mut">' + esc(d.date) + '</td>'
            + '<td class="mut">' + esc(d.type) + '</td><td class="num ok">' + money(d.debt) + '</td>'
            + '<td class="num bad">' + money(d.credit) + '</td><td class="num strong">' + money(d.balance) + '</td>'
            + '<td class="num">' + (det ? '<button type="button" class="tr-btn sm" data-exp="' + i + '">▾</button>' : '') + '</td></tr>'
            + (det ? '<tr class="tr-fr-detail" data-d="' + i + '" hidden><td colspan="7">' + det + '</td></tr>' : '');
        }).join('');
      }).catch(function (e) {
        $('#clAktMsg').hidden = false;
        $('#clAktMsg').className = 'tr-akt-msg bad';
        $('#clAktMsg').textContent = 'Akt sverka olinmadi: ' + e.message;
      }).then(function () { $('#clAktLoad').disabled = false; });
  }

  /* --- hodisalar --- */
  var q = $('#clQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var gsel = $('#clGroup');
  if (gsel) gsel.addEventListener('change', function () { S.group = gsel.value; render(); });
  var ssel = $('#clSort');
  if (ssel) ssel.addEventListener('change', function () { S.sort = ssel.value; render(); });
  var dir = $('#clDir');
  if (dir) dir.addEventListener('click', function () {
    S.dir = -S.dir; dir.textContent = S.dir > 0 ? 'ASC' : 'DESC'; render();
  });
  var refresh = $('#clRefresh');
  if (refresh) refresh.addEventListener('click', load);

  var box = $('#clGroups');
  if (box) box.addEventListener('click', function (e) {
    var row = e.target.closest('.tr-cl-row');
    if (row) openClient(row.getAttribute('data-g'), row.getAttribute('data-id'));
  });

  var loadBtn = $('#clAktLoad');
  if (loadBtn) loadBtn.addEventListener('click', loadAkt);
  ['#clAktFrom', '#clAktTo'].forEach(function (sel) {
    var el = $(sel);
    if (el) el.addEventListener('change', function () { aktExport(); });
  });
  var docsBox = $('#clAktDocs');
  if (docsBox) docsBox.addEventListener('click', function (e) {
    var b = e.target.closest('[data-exp]');
    if (!b) return;
    var i = b.getAttribute('data-exp');
    var row = docsBox.querySelector('tr[data-d="' + i + '"]');
    if (row) { row.hidden = !row.hidden; b.textContent = row.hidden ? '▾' : '▴'; }
  });

  $$('dialog.tr-dlg').forEach(function (dlg) {
    dlg.addEventListener('click', function (e) {
      if (e.target === dlg || e.target.closest('[data-close]')) dlg.close();
    });
  });

  load();
})();
