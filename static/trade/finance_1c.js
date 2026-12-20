/* Moliya — 1C buyurtmalar (`GetlistordersAll`): davr, qidiruv, saralash, tovarlar. */
(function () {
  var T = window.Trade;
  if (!T) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;

  var S = { rows: [], q: '', sort: 'date', dir: -1, from: '', to: '' };

  function iso(d) {
    var p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  var today = new Date();
  S.from = iso(new Date(today.getFullYear(), today.getMonth(), 1));
  S.to = iso(today);

  function money(v) { return T.money(v); }

  function load() {
    $('#finLoading').hidden = false;
    $('#finError').hidden = true;
    $('#finEmpty').hidden = true;
    $('#finWrap').hidden = true;
    T.api('/trade/api/report/finance?date_from=' + encodeURIComponent(S.from)
      + '&date_to=' + encodeURIComponent(S.to)).then(function (d) {
      S.rows = d.rows || [];
      render(d.meta || {});
    }).catch(function (e) {
      $('#finError').hidden = false;
      $('#finError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#finLoading').hidden = true; });
  }

  function filtered() {
    var words = (S.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    var rows = S.rows.filter(function (r) {
      if (!words.length) return true;
      var hay = (r.id + ' ' + r.client + ' ' + r.agent + ' ' + r.status + ' ' + r.comment).toLowerCase();
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
    return rows.slice().sort(function (a, b) {
      var x, y;
      if (S.sort === 'amount') { x = a.sum; y = b.sum; }
      else if (S.sort === 'qty') { x = a.qty; y = b.qty; }
      else if (S.sort === 'client') { x = (a.client || '').toLowerCase(); y = (b.client || '').toLowerCase(); }
      else { x = a.date || ''; y = b.date || ''; }
      if (x < y) return -1 * S.dir;
      if (x > y) return 1 * S.dir;
      return 0;
    });
  }

  function render(meta) {
    var rows = filtered();
    var body = $('#finRows');
    body.innerHTML = rows.map(function (r, i) {
      var prods = (r.products || []).map(function (p) {
        return '<div class="tr-fr-prod"><span>' + esc(p.name) + '</span>'
          + '<span class="num">' + T.qty(p.qty) + ' × ' + money(p.price) + '</span>'
          + '<b class="num">' + money(p.sum) + '</b></div>';
      }).join('');
      return '<tr data-i="' + i + '"><td>#' + r.id + '</td><td class="mut">' + esc(r.date) + '</td>'
        + '<td><span class="nm">' + esc(r.client || '—') + '</span>'
        + (r.comment ? '<small class="mut">' + esc(r.comment) + '</small>' : '') + '</td>'
        + '<td class="mut">' + esc(r.agent || '—') + '</td>'
        + '<td class="num">' + T.qty(r.qty) + '</td>'
        + '<td class="num"><b>' + money(r.sum) + '</b></td>'
        + '<td>' + (r.status ? '<span class="tr-badge info">' + esc(r.status) + '</span>' : '—') + '</td>'
        + '<td class="num">' + (prods ? '<button type="button" class="tr-btn sm" data-exp="' + i + '">▾</button>' : '') + '</td></tr>'
        + (prods ? '<tr class="tr-fr-detail" data-d="' + i + '" hidden><td colspan="8">' + prods + '</td></tr>' : '');
    }).join('');
    $('#finWrap').hidden = rows.length === 0;
    $('#finEmpty').hidden = rows.length > 0;
    var m = meta || {};
    var info = $('#finMeta');
    if (info) info.textContent = (m.orders || 0) + ' buyurtma · ' + S.from + ' – ' + S.to;
    var k = { orders: m.orders, qty: m.qty, amount: m.amount, clients: m.clients };
    Object.keys(k).forEach(function (key) {
      var el = document.querySelector('[data-fk="' + key + '"]');
      if (el) el.textContent = (key === 'amount') ? money(k[key] || 0) : (key === 'qty' ? T.qty(k[key] || 0) : (k[key] || 0));
    });
    var xls = $('#finXls');
    if (xls) xls.href = '/trade/report/finance.xlsx?date_from=' + encodeURIComponent(S.from)
      + '&date_to=' + encodeURIComponent(S.to);
  }

  var from = $('#finFrom'), to = $('#finTo');
  if (from) from.value = S.from;
  if (to) to.value = S.to;
  function dates() {
    S.from = (from && from.value) || S.from;
    S.to = (to && to.value) || S.to;
    load();
  }
  if (from) from.addEventListener('change', dates);
  if (to) to.addEventListener('change', dates);
  var q = $('#finQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var sort = $('#finSort');
  if (sort) sort.addEventListener('change', function () { S.sort = sort.value; render(); });
  var dir = $('#finDir');
  if (dir) dir.addEventListener('click', function () {
    S.dir = -S.dir; dir.textContent = S.dir > 0 ? 'ASC' : 'DESC'; render();
  });
  var refresh = $('#finRefresh');
  if (refresh) refresh.addEventListener('click', load);

  var body = $('#finRows');
  if (body) body.addEventListener('click', function (e) {
    var b = e.target.closest('[data-exp]');
    if (!b) return;
    var i = b.getAttribute('data-exp');
    var row = body.querySelector('tr[data-d="' + i + '"]');
    if (row) { row.hidden = !row.hidden; b.textContent = row.hidden ? '▾' : '▴'; }
  });

  load();
})();
