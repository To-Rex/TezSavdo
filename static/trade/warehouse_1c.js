/* 1C ombor — Eski Distr `Getproductsbygroup`. */
(function () {
  var T = window.Trade;
  if (!T || !window.WH_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;

  var S = { groups: [], meta: {}, q: '', group: '', sort: 'name', dir: 1, open: {} };

  function load() {
    $('#whLoading').hidden = false;
    $('#whError').hidden = true;
    $('#whEmpty').hidden = true;
    $('#whGroups').innerHTML = '';
    T.api('/trade/api/report/warehouse').then(function (d) {
      S.groups = d.groups || [];
      S.meta = d.meta || {};
      S.open = {};
      S.groups.forEach(function (g) { S.open[g.id] = true; });
      fillGroups();
      render();
    }).catch(function (e) {
      $('#whError').hidden = false;
      $('#whError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#whLoading').hidden = true; });
  }

  function fillGroups() {
    var sel = $('#whGroup');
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
      var products = g.products.filter(function (p) {
        if (!words.length) return true;
        var hay = (p.name + ' ' + p.articul + ' ' + p.brand + ' ' + p.category + ' ' + p.store).toLowerCase();
        return words.every(function (w) { return hay.indexOf(w) >= 0; });
      });
      if (!products.length) return;
      products = products.slice().sort(function (a, b) {
        var x, y;
        if (S.sort === 'qty') { x = a.qty; y = b.qty; }
        else if (S.sort === 'price') { x = a.price; y = b.price; }
        else { x = (a.name || '').toLowerCase(); y = (b.name || '').toLowerCase(); }
        if (x < y) return -1 * S.dir;
        if (x > y) return 1 * S.dir;
        return 0;
      });
      out.push({ id: g.id, name: g.name, products: products });
    });
    return out;
  }

  function money(v) { return T.money(v); }

  function groupHtml(g) {
    var open = !!S.open[g.id];
    var rows = g.products.map(function (p) {
      return '<tr><td><span class="nm">' + esc(p.name) + '</span>'
        + (p.articul ? '<small class="mut">Artikul: ' + esc(p.articul) + '</small>' : '') + '</td>'
        + '<td class="mut">' + esc(p.unit || '—') + '</td>'
        + '<td class="num"><b>' + T.qty(p.qty) + '</b></td>'
        + '<td class="num">' + (p.bron ? T.qty(p.bron) : '—') + '</td>'
        + '<td class="num">' + (p.marking ? T.qty(p.marking) : '—') + '</td>'
        + '<td class="mut">' + esc(p.store || '—') + '</td>'
        + '<td class="num">' + money(p.price) + ' <small class="mut">' + esc(p.currency || '') + '</small></td></tr>';
    }).join('');
    return '<article class="tr-rp-group">'
      + '<button type="button" class="tr-rp-ghead" data-g="' + g.id + '"><span class="chev' + (open ? ' open' : '') + '">›</span>'
      + '<b>' + esc(g.name) + '</b><span class="tr-badge">' + g.products.length + '</span></button>'
      + '<div class="tr-rp-body"' + (open ? '' : ' hidden') + '><div class="tr-table-wrap"><table class="tr-table">'
      + '<thead><tr><th>Tovar</th><th>Birlik</th><th class="num">Qoldiq</th><th class="num">Bron</th>'
      + '<th class="num">Markirovka</th><th>Ombor</th><th class="num">Narx</th></tr></thead><tbody>'
      + rows + '</tbody></table></div></div></article>';
  }

  function render() {
    var groups = filtered();
    var products = groups.reduce(function (n, g) { return n + g.products.length; }, 0);
    $('#whGroups').innerHTML = groups.map(groupHtml).join('');
    $('#whEmpty').hidden = groups.length > 0;
    var meta = $('#whMeta');
    if (meta) meta.textContent = groups.length + ' guruh · ' + products + ' tovar';
    var k = { groups: S.meta.groups, products: S.meta.products, stores: S.meta.stores, qty: S.meta.qty, amount: S.meta.amount };
    Object.keys(k).forEach(function (key) {
      var el = document.querySelector('[data-wk="' + key + '"]');
      if (el) el.textContent = (key === 'amount') ? money(k[key] || 0) : (key === 'qty' ? T.qty(k[key] || 0) : (k[key] || 0));
    });
  }

  var q = $('#whQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var gsel = $('#whGroup');
  if (gsel) gsel.addEventListener('change', function () { S.group = gsel.value; render(); });
  var ssel = $('#whSort');
  if (ssel) ssel.addEventListener('change', function () { S.sort = ssel.value; render(); });
  var dir = $('#whDir');
  if (dir) dir.addEventListener('click', function () {
    S.dir = -S.dir; dir.textContent = S.dir > 0 ? 'ASC' : 'DESC'; render();
  });
  var refresh = $('#whRefresh');
  if (refresh) refresh.addEventListener('click', load);

  var box = $('#whGroups');
  if (box) box.addEventListener('click', function (e) {
    var head = e.target.closest('.tr-rp-ghead');
    if (!head) return;
    var gid = head.getAttribute('data-g');
    S.open[gid] = !S.open[gid];
    var body = head.parentElement.querySelector('.tr-rp-body');
    if (body) body.hidden = !S.open[gid];
    var chev = head.querySelector('.chev');
    if (chev) chev.classList.toggle('open', !!S.open[gid]);
  });

  load();
})();
