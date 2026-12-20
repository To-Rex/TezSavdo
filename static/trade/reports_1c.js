/* 1C hisobot: agent → guruh → mijoz (Eski Distr `get_report_by_client`). */
(function () {
  var T = window.Trade;
  if (!T || !window.RP_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;

  var S = { data: null, q: '', from: '', to: '', open: {} };

  function iso(d) {
    var p = function (x) { return String(x).padStart(2, '0'); };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }
  var today = new Date();
  S.from = iso(new Date(today.getFullYear(), today.getMonth(), 1));
  S.to = iso(today);

  function money(v) { return T.money(v); }

  function load() {
    $('#rp2Loading').hidden = false;
    $('#rp2Error').hidden = true;
    $('#rp2Empty').hidden = true;
    $('#rp2Agents').innerHTML = '';
    var url = '/trade/api/report/client-report?date_from=' + encodeURIComponent(S.from)
      + '&date_to=' + encodeURIComponent(S.to);
    T.api(url).then(function (d) {
      S.data = d;
      S.open = {};
      (d.agents || []).forEach(function (a) { S.open['a' + a.id] = true; (a.groups || []).forEach(function (g) { S.open['g' + a.id + '-' + g.id] = true; }); });
      render();
    }).catch(function (e) {
      $('#rp2Error').hidden = false;
      $('#rp2Error').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#rp2Loading').hidden = true; });
  }

  function filteredAgents() {
    if (!S.data) return [];
    var words = (S.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    var out = [];
    (S.data.agents || []).forEach(function (a) {
      if (!words.length) { out.push(a); return; }
      var agentOk = words.every(function (w) { return (a.name || '').toLowerCase().indexOf(w) >= 0; });
      var groups = [];
      (a.groups || []).forEach(function (g) {
        var clients = (g.clients || []).filter(function (c) {
          if (agentOk) return true;
          var hay = (c.name + ' ' + g.name).toLowerCase();
          return words.every(function (w) { return hay.indexOf(w) >= 0; });
        });
        if (clients.length) groups.push({ id: g.id, name: g.name, clients: clients, qty: g.qty, sum: g.sum, okb: g.okb, akb: g.akb, result: g.result });
      });
      if (groups.length || (agentOk && !words.length)) out.push(Object.assign({}, a, { groups: groups }));
    });
    return out;
  }


  function groupHtml(a, g) {
    var key = 'g' + a.id + '-' + g.id;
    var open = !!S.open[key];
    var rows = (g.clients || []).map(function (c) {
      return '<tr><td><span class="nm">' + esc(c.name) + '</span></td>'
        + '<td class="num">' + T.qty(c.qty) + '</td>'
        + '<td class="num"><b>' + money(c.sum) + '</b></td>'
        + '<td class="num">' + (c.sum_pct ? c.sum_pct.toFixed(1) + '%' : '—') + '</td>'
        + '<td class="num">' + (c.visits || 0) + '</td>'
        + '<td class="num">' + (c.payments || 0) + '</td>'
        + '<td class="num">' + (c.orders || 0) + '</td>'
        + '<td class="num">' + (c.photos || 0) + '</td>'
        + '<td class="num">' + (c.returned || 0) + '</td></tr>';
    }).join('');
    return '<div class="tr-rp-group flat">'
      + '<button type="button" class="tr-rp-ghead" data-key="' + key + '">'
      + '<span class="chev' + (open ? ' open' : '') + '">›</span><b>' + esc(g.name) + '</b>'
      + '<span class="tr-badge">' + (g.clients || []).length + '</span></button>'
      + '<div class="tr-rp-body"' + (open ? '' : ' hidden') + '><div class="tr-table-wrap"><table class="tr-table">'
      + '<thead><tr><th>Mijoz</th><th class="num">Soni</th><th class="num">Summa</th><th class="num">%</th>'
      + '<th class="num">Tashrif</th><th class="num">To‘lov</th><th class="num">Buyurtma</th>'
      + '<th class="num">Foto</th><th class="num">Qaytarilgan</th></tr></thead><tbody>'
      + rows + '</tbody></table></div></div></div>';
  }

  function agentHtml(a) {
    var key = 'a' + a.id;
    var open = !!S.open[key];
    return '<article class="tr-rp-group tr-rp-agent">'
      + '<button type="button" class="tr-rp-ghead" data-key="' + key + '">'
      + '<span class="chev' + (open ? ' open' : '') + '">›</span><b>' + esc(a.name || '—') + '</b>'
      + '<span class="tr-rp-a-stats">'
      + '<span>Soni <b>' + T.qty(a.qty) + '</b></span>'
      + '<span>Summa <b>' + money(a.sum) + '</b></span>'
      + '<span>AKB <b>' + money(a.akb) + '</b></span>'
      + '</span></button>'
      + '<div class="tr-rp-body"' + (open ? '' : ' hidden') + '>'
      + (a.groups || []).map(function (g) { return groupHtml(a, g); }).join('')
      + '</div></article>';
  }

  function render() {
    var agents = filteredAgents();
    var d = S.data || {};
    $('#rp2Agents').innerHTML = agents.map(agentHtml).join('');
    $('#rp2Empty').hidden = agents.length > 0;
    var meta = $('#rp2Meta');
    if (meta) meta.textContent = agents.length + ' agent · ' + S.from + ' – ' + S.to;
    var k = { okb: d.okb, akb: d.akb, result: d.result, orders: d.orders, photos: d.photos, rejected: d.rejected, returned: d.returned };
    Object.keys(k).forEach(function (key) {
      var el = document.querySelector('[data-r2="' + key + '"]');
      if (el) el.textContent = (key === 'orders' || key === 'photos' || key === 'rejected' || key === 'returned')
        ? (k[key] || 0) : money(k[key] || 0);
    });
    var xls = $('#rp2Xls');
    if (xls) xls.href = '/trade/report/client-report.xlsx?date_from=' + encodeURIComponent(S.from)
      + '&date_to=' + encodeURIComponent(S.to);
  }

  var from = $('#rp2From'), to = $('#rp2To');
  if (from) from.value = S.from;
  if (to) to.value = S.to;
  function dates() {
    S.from = (from && from.value) || S.from;
    S.to = (to && to.value) || S.to;
    load();
  }
  if (from) from.addEventListener('change', dates);
  if (to) to.addEventListener('change', dates);
  var q = $('#rp2Q');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var refresh = $('#rp2Refresh');
  if (refresh) refresh.addEventListener('click', load);

  var box = $('#rp2Agents');
  if (box) box.addEventListener('click', function (e) {
    var head = e.target.closest('.tr-rp-ghead');
    if (!head) return;
    var key = head.getAttribute('data-key');
    S.open[key] = !S.open[key];
    var body = head.parentElement.querySelector('.tr-rp-body');
    if (body) body.hidden = !S.open[key];
    var chev = head.querySelector('.chev');
    if (chev) chev.classList.toggle('open', !!S.open[key]);
  });

  load();
})();
