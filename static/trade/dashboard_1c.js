/* Bosh sahifa — 1C hisoboti: sotuv (kategoriya/agentlar) + mijoz hisoboti. */
(function () {
  var T = window.Trade;
  if (!T || !window.DB_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;

  var S = { from: '', to: '', data: null, open: {} };

  function iso(d) {
    var p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  var today = new Date();
  S.from = iso(new Date(today.getFullYear(), today.getMonth(), 1));
  S.to = iso(today);

  function money(v) { return T.money(v); }

  function load() {
    $('#dbLoading').hidden = false;
    $('#dbError').hidden = true;
    $('#dbCats').innerHTML = '';
    $('#dbAgents').innerHTML = '';
    $('#dbRepAgents').innerHTML = '';
    T.api('/trade/api/report/dashboard?date_from=' + encodeURIComponent(S.from)
      + '&date_to=' + encodeURIComponent(S.to)).then(function (d) {
      S.data = d;
      S.open = {};
      (d.sales.sales || []).forEach(function (c) { S.open[c.id] = true; });
      render();
    }).catch(function (e) {
      $('#dbError').hidden = false;
      $('#dbError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#dbLoading').hidden = true; });
  }

  function categoryHtml(c) {
    var open = !!S.open[c.id];
    var rows = (c.products || []).map(function (p) {
      return '<tr><td><span class="nm">' + esc(p.name || '—') + '</span></td>'
        + '<td class="mut">' + esc(p.unit || '') + '</td>'
        + '<td class="num">' + T.qty(p.qty) + '</td>'
        + '<td class="num"><b>' + money(p.sum) + '</b></td>'
        + '<td class="num">' + (p.sum_pct ? p.sum_pct.toFixed(1) + '%' : '—') + '</td></tr>';
    }).join('');
    return '<article class="tr-rp-group">'
      + '<button type="button" class="tr-rp-ghead" data-g="' + c.id + '">'
      + '<span class="chev' + (open ? ' open' : '') + '">›</span><b>' + esc(c.name) + '</b>'
      + '<span class="tr-rp-a-stats"><span>Summa <b>' + money(c.sum) + '</b></span>'
      + '<span>Soni <b>' + T.qty(c.qty) + '</b></span>'
      + '<span>' + (c.sum_pct ? c.sum_pct.toFixed(1) + '%' : '') + '</span></span></button>'
      + '<div class="tr-rp-body"' + (open ? '' : ' hidden') + '><div class="tr-table-wrap"><table class="tr-table">'
      + '<thead><tr><th>Tovar</th><th>Birlik</th><th class="num">Soni</th><th class="num">Summa</th>'
      + '<th class="num">%</th></tr></thead><tbody>' + rows + '</tbody></table></div></div></article>';
  }

  function render() {
    var d = S.data || { sales: {}, report: {} };
    var s = d.sales || {};
    var r = d.report || {};
    $('#dbCats').innerHTML = (s.sales || []).map(categoryHtml).join('')
      || '<div class="tr-empty"><b>Ma’lumot yo‘q</b>Bu davrda sotuv bo‘lmagan.</div>';

    var agentRows = (s.agents || []).map(function (a) {
      return '<tr><td><span class="nm">' + esc(a.name || '—') + '</span></td>'
        + '<td class="num">' + T.qty(a.qty) + '</td>'
        + '<td class="num"><b>' + money(a.sum) + '</b></td>'
        + '<td class="num">' + (a.orders || 0) + '</td>'
        + '<td class="num">' + (a.clients || 0) + '</td>'
        + '<td class="num">' + money(a.average) + '</td></tr>';
    }).join('');
    $('#dbAgents').innerHTML = agentRows;
    $('#dbAgentsEmpty').hidden = (s.agents || []).length > 0;

    var repRows = (r.agents || []).map(function (a) {
      return '<tr><td><span class="nm">' + esc(a.name || '—') + '</span></td>'
        + '<td class="num">' + money(a.okb) + '</td>'
        + '<td class="num">' + money(a.akb) + '</td>'
        + '<td class="num">' + (a.result >= 0 ? '<span class="tr-badge ok">' : '<span class="tr-badge bad">') + money(a.result) + '</span></td>'
        + '<td class="num">' + T.qty(a.qty) + '</td>'
        + '<td class="num"><b>' + money(a.sum) + '</b></td></tr>';
    }).join('');
    $('#dbRepAgents').innerHTML = repRows;
    $('#dbRepEmpty').hidden = (r.agents || []).length > 0;

    var meta = $('#dbMeta');
    if (meta) meta.textContent = S.from + ' – ' + S.to;
    var resPct = Number(s.result || 0);
    var k = {
      total_sum: money(s.total_sum || 0), total_qty: T.qty(s.total_qty || 0),
      orders: s.orders || 0, clients: s.clients || 0, average: money(s.average || 0),
      returned_sum: money(s.returned_sum || 0), okb: money(r.okb || 0),
      akb: money(r.akb || 0), result: resPct.toFixed(1) + '%',
    };
    Object.keys(k).forEach(function (key) {
      var el = document.querySelector('[data-dbk="' + key + '"]');
      if (el) el.textContent = k[key];
    });
  }

  var from = $('#dbFrom'), to = $('#dbTo');
  if (from) from.value = S.from;
  if (to) to.value = S.to;
  function dates() {
    S.from = (from && from.value) || S.from;
    S.to = (to && to.value) || S.to;
    load();
  }
  if (from) from.addEventListener('change', dates);
  if (to) to.addEventListener('change', dates);
  var refresh = $('#dbRefresh');
  if (refresh) refresh.addEventListener('click', load);

  var box = $('#dbCats');
  if (box) box.addEventListener('click', function (e) {
    var head = e.target.closest('.tr-rp-ghead');
    if (!head) return;
    var id = head.getAttribute('data-g');
    S.open[id] = !S.open[id];
    var body = head.parentElement.querySelector('.tr-rp-body');
    if (body) body.hidden = !S.open[id];
    var chev = head.querySelector('.chev');
    if (chev) chev.classList.toggle('open', !!S.open[id]);
  });

  load();
})();
