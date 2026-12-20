/* 1C markirovka hisoboti — Eski Distr `Getmarksbygroup` ko‘rinishi.
 * Server 1C’dan oladi (`/trade/api/report/marks`); bu yerda filtr, saralash,
 * guruh kartalari va mahsulot oynasi. Excel — `/trade/report/marks.xlsx`. */
(function () {
  var T = window.Trade;
  if (!T || !window.MK_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;

  var S = { groups: [], meta: {}, q: '', group: '', sort: 'name', dir: 1, open: {} };

  function num(v) { return T.qty(v); }

  function load() {
    $('#rpLoading').hidden = false;
    $('#rpError').hidden = true;
    $('#rpEmpty').hidden = true;
    $('#rpGroups').innerHTML = '';
    T.api('/trade/api/report/marks').then(function (d) {
      S.groups = d.groups || [];
      S.meta = d.meta || {};
      S.open = {};
      S.groups.forEach(function (g) { S.open[g.id] = true; });
      fillGroups();
      render();
    }).catch(function (e) {
      $('#rpError').hidden = false;
      $('#rpError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#rpLoading').hidden = true; });
  }

  function fillGroups() {
    var sel = $('#rpGroup');
    if (!sel) return;
    var keep = S.group;
    sel.innerHTML = '<option value="">Barcha partiyalar</option>' + S.groups.map(function (g) {
      return '<option value="' + g.id + '">' + esc(g.name) + '</option>';
    }).join('');
    sel.value = keep;
  }

  function sortProducts(list) {
    var key = S.sort, dir = S.dir;
    return list.slice().sort(function (a, b) {
      var x, y;
      if (key === 'id') { x = a.id; y = b.id; }
      else if (key === 'in') { x = a.in; y = b.in; }
      else if (key === 'out') { x = a.out; y = b.out; }
      else if (key === 'closing') { x = a.closing; y = b.closing; }
      else { x = a.name.toLowerCase(); y = b.name.toLowerCase(); }
      if (x < y) return -1 * dir;
      if (x > y) return 1 * dir;
      return 0;
    });
  }

  function filtered() {
    var words = (S.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    var out = [];
    S.groups.forEach(function (g) {
      if (S.group && String(g.id) !== S.group) return;
      if (!words.length) {
        out.push({ id: g.id, name: g.name, products: sortProducts(g.products) });
        return;
      }
      var groupOk = words.every(function (w) {
        return (g.name + ' ' + g.id).toLowerCase().indexOf(w) >= 0;
      });
      var products = g.products.filter(function (p) {
        if (groupOk) return true;
        var hay = (p.id + ' ' + p.name + ' ' + p.mark + ' ' + p.mark_full).toLowerCase();
        return words.every(function (w) { return hay.indexOf(w) >= 0; });
      });
      if (products.length) out.push({ id: g.id, name: g.name, products: sortProducts(products) });
    });
    return out;
  }

  function productRow(g, p) {
    return '<button type="button" class="tr-rp-row" data-g="' + g.id + '" data-id="' + p.id + '">'
      + '<span class="tr-rp-name"><i>#' + p.id + '</i> ' + esc(p.name) + '</span>'
      + '<span class="tr-rp-mark" title="' + esc(p.mark) + '">' + esc(p.mark || '—') + '</span>'
      + '<span class="num">' + num(p.opening) + '</span>'
      + '<span class="num ok">' + num(p.in) + '</span>'
      + '<span class="num bad">' + num(p.out) + '</span>'
      + '<span class="num strong">' + num(p.closing) + '</span></button>';
  }

  function groupHtml(g) {
    var open = !!S.open[g.id];
    return '<article class="tr-rp-group">'
      + '<button type="button" class="tr-rp-ghead" data-g="' + g.id + '">'
      + '<span class="chev' + (open ? ' open' : '') + '">›</span><b>' + esc(g.name) + '</b>'
      + '<span class="tr-badge">' + g.products.length + '</span></button>'
      + '<div class="tr-rp-body"' + (open ? '' : ' hidden') + '>'
      + '<div class="tr-rp-row tr-rp-head"><span>Mahsulot</span><span>GTIN</span>'
      + '<span class="num">Boshl.</span><span class="num">Kirim</span>'
      + '<span class="num">Chiqim</span><span class="num">Qoldiq</span></div>'
      + g.products.map(function (p) { return productRow(g, p); }).join('')
      + '</div></article>';
  }

  function render() {
    var groups = filtered();
    var products = groups.reduce(function (n, g) { return n + g.products.length; }, 0);
    $('#rpGroups').innerHTML = groups.map(groupHtml).join('');
    $('#rpEmpty').hidden = groups.length > 0;
    var meta = $('#rpMeta');
    if (meta) meta.textContent = groups.length + ' partiya · ' + products + ' mahsulot';
    var km = { groups: S.meta.groups, products: S.meta.products, in: S.meta['in'], out: S.meta.out, closing: S.meta.closing };
    Object.keys(km).forEach(function (k) {
      var el = document.querySelector('[data-rk="' + k + '"]');
      if (el) el.textContent = (k === 'groups' || k === 'products') ? (km[k] || 0) : num(km[k] || 0);
    });
  }

  function openProduct(gid, pid) {
    var g = S.groups.filter(function (x) { return String(x.id) === String(gid); })[0];
    if (!g) return;
    var p = g.products.filter(function (x) { return String(x.id) === String(pid); })[0];
    if (!p) return;
    $('#rpProdName').textContent = p.name || '—';
    $('#rpProdGroup').textContent = g.name;
    $('#rpProdMark').textContent = p.mark || '—';
    $('#rpProdId').textContent = '#' + p.id;
    $('#rpProdOpening').textContent = num(p.opening);
    $('#rpProdIn').textContent = num(p.in);
    $('#rpProdOut').textContent = num(p.out);
    $('#rpProdClosing').textContent = num(p.closing);
    $('#rpProdFull').textContent = p.mark_full || '—';
    var dlg = $('#rpProd');
    if (dlg && !dlg.open) dlg.showModal();
  }

  /* --- hodisalar --- */
  var q = $('#rpQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var gsel = $('#rpGroup');
  if (gsel) gsel.addEventListener('change', function () { S.group = gsel.value; render(); });
  var ssel = $('#rpSort');
  if (ssel) ssel.addEventListener('change', function () { S.sort = ssel.value; render(); });
  var dir = $('#rpDir');
  if (dir) dir.addEventListener('click', function () {
    S.dir = -S.dir;
    dir.textContent = S.dir > 0 ? 'ASC' : 'DESC';
    render();
  });
  var refresh = $('#rpRefresh');
  if (refresh) refresh.addEventListener('click', load);

  var box = $('#rpGroups');
  if (box) {
    box.addEventListener('click', function (e) {
      var head = e.target.closest('.tr-rp-ghead');
      if (head) {
        var gid = head.getAttribute('data-g');
        S.open[gid] = !S.open[gid];
        var body = head.parentElement.querySelector('.tr-rp-body');
        if (body) body.hidden = !S.open[gid];
        var chev = head.querySelector('.chev');
        if (chev) chev.classList.toggle('open', !!S.open[gid]);
        return;
      }
      var row = e.target.closest('.tr-rp-row[data-id]');
      if (row) openProduct(row.getAttribute('data-g'), row.getAttribute('data-id'));
    });
  }

  document.querySelectorAll('dialog.tr-dlg').forEach(function (dlg) {
    dlg.addEventListener('click', function (e) {
      if (e.target === dlg || e.target.closest('[data-close]')) dlg.close();
    });
  });

  load();
})();
