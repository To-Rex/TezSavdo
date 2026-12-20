/* 1C chiqim markirovkasi — Eski Distr `GetInvoicemarksbygroup`.
 * Guruhlar (hujjatlar) bo‘yicha kodlar va mijozlar; jadval/karta ko‘rinishi,
 * filtr, saralash, mahsulot oynasi. Excel — `/trade/report/invoice-marks.xlsx`. */
(function () {
  var T = window.Trade;
  if (!T || !window.MO_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;

  var S = { groups: [], meta: {}, q: '', group: '', sort: 'name', dir: 1, view: 'table', open: {} };

  function load() {
    $('#imLoading').hidden = false;
    $('#imError').hidden = true;
    $('#imEmpty').hidden = true;
    $('#imGroups').innerHTML = '';
    T.api('/trade/api/report/invoice-marks').then(function (d) {
      S.groups = d.groups || [];
      S.meta = d.meta || {};
      S.open = {};
      S.groups.forEach(function (g) { S.open[g.id] = true; });
      fillGroups();
      render();
    }).catch(function (e) {
      $('#imError').hidden = false;
      $('#imError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#imLoading').hidden = true; });
  }

  function fillGroups() {
    var sel = $('#imGroup');
    if (!sel) return;
    var keep = S.group;
    sel.innerHTML = '<option value="">Barcha partiyalar</option>' + S.groups.map(function (g) {
      return '<option value="' + g.id + '">' + esc(g.name) + '</option>';
    }).join('');
    sel.value = keep;
  }

  function sortProducts(list, groupName) {
    var key = S.sort, dir = S.dir;
    return list.slice().sort(function (a, b) {
      var x, y;
      if (key === 'id') { x = a.id; y = b.id; }
      else if (key === 'client') { x = (a.client || '').toLowerCase(); y = (b.client || '').toLowerCase(); }
      else if (key === 'group') { x = groupName.toLowerCase(); y = groupName.toLowerCase(); }
      else { x = (a.name || '').toLowerCase(); y = (b.name || '').toLowerCase(); }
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
      var products = g.products.filter(function (p) {
        if (!words.length) return true;
        var hay = (p.id + ' ' + p.name + ' ' + p.mark + ' ' + p.client + ' ' + p.client_legal + ' ' + g.name).toLowerCase();
        return words.every(function (w) { return hay.indexOf(w) >= 0; });
      });
      if (products.length) out.push({ id: g.id, name: g.name, products: sortProducts(products, g.name) });
    });
    return out;
  }

  function tableHtml(groups) {
    var rows = [];
    groups.forEach(function (g) {
      g.products.forEach(function (p) {
        rows.push('<tr class="tr-im-row" data-g="' + g.id + '" data-id="' + p.id + '">'
          + '<td class="mut">' + esc(g.name) + '</td>'
          + '<td><span class="nm">' + esc(p.name) + '</span><small class="mut">#' + p.id + '</small></td>'
          + '<td><span class="mk-code" title="' + esc(p.mark) + '">' + esc(p.mark || '—') + '</span></td>'
          + '<td>' + esc(p.client || '—') + '</td>'
          + '<td class="mut">' + esc(p.client_legal || '—') + '</td></tr>');
      });
    });
    return '<div class="tr-table-wrap"><table class="tr-table"><thead><tr>'
      + '<th>Guruh</th><th>Mahsulot</th><th>GTIN</th><th>Mijoz</th><th>Yuridik nom</th>'
      + '</tr></thead><tbody>' + rows.join('') + '</tbody></table></div>';
  }

  function productRow(g, p) {
    return '<button type="button" class="tr-rp-row tr-im-pr" data-g="' + g.id + '" data-id="' + p.id + '">'
      + '<span class="tr-rp-name"><i>#' + p.id + '</i> ' + esc(p.name) + '</span>'
      + '<span class="tr-rp-mark" title="' + esc(p.mark) + '">' + esc(p.mark || '—') + '</span>'
      + '<span class="tr-im-client">' + esc(p.client || '—') + '</span>'
      + '<span class="tr-im-legal mut">' + esc(p.client_legal || '') + '</span></button>';
  }

  function cardsHtml(groups) {
    return groups.map(function (g) {
      var open = !!S.open[g.id];
      return '<article class="tr-rp-group">'
        + '<button type="button" class="tr-rp-ghead" data-g="' + g.id + '">'
        + '<span class="chev' + (open ? ' open' : '') + '">›</span><b>' + esc(g.name) + '</b>'
        + '<span class="tr-badge">' + g.products.length + '</span></button>'
        + '<div class="tr-rp-body"' + (open ? '' : ' hidden') + '>'
        + '<div class="tr-rp-row tr-rp-head"><span>Mahsulot</span><span>GTIN</span><span>Mijoz</span><span>Yuridik nom</span></div>'
        + g.products.map(function (p) { return productRow(g, p); }).join('')
        + '</div></article>';
    }).join('');
  }

  function render() {
    var groups = filtered();
    var products = groups.reduce(function (n, g) { return n + g.products.length; }, 0);
    $('#imGroups').innerHTML = S.view === 'table' ? tableHtml(groups) : cardsHtml(groups);
    $('#imEmpty').hidden = groups.length > 0;
    var meta = $('#imMeta');
    if (meta) meta.textContent = groups.length + ' partiya · ' + products + ' mahsulot';
    var km = { groups: S.meta.groups, products: S.meta.products, clients: S.meta.clients };
    Object.keys(km).forEach(function (k) {
      var el = document.querySelector('[data-ik="' + k + '"]');
      if (el) el.textContent = km[k] || 0;
    });
  }

  function openProduct(gid, pid) {
    var g = S.groups.filter(function (x) { return String(x.id) === String(gid); })[0];
    if (!g) return;
    var p = g.products.filter(function (x) { return String(x.id) === String(pid); })[0];
    if (!p) return;
    $('#imProdName').textContent = p.name || '—';
    $('#imProdGroup').textContent = g.name;
    $('#imProdMark').textContent = p.mark || '—';
    $('#imProdClient').textContent = p.client || '—';
    $('#imProdLegal').textContent = p.client_legal || '—';
    $('#imProdClientId').textContent = p.client_id ? '#' + p.client_id : '—';
    $('#imProdFull').textContent = p.mark_full || '—';
    var dlg = $('#imProd');
    if (dlg && !dlg.open) dlg.showModal();
  }

  /* --- hodisalar --- */
  var q = $('#imQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var gsel = $('#imGroup');
  if (gsel) gsel.addEventListener('change', function () { S.group = gsel.value; render(); });
  var ssel = $('#imSort');
  if (ssel) ssel.addEventListener('change', function () { S.sort = ssel.value; render(); });
  var dir = $('#imDir');
  if (dir) dir.addEventListener('click', function () {
    S.dir = -S.dir;
    dir.textContent = S.dir > 0 ? 'ASC' : 'DESC';
    render();
  });
  var view = $('#imView');
  if (view) view.addEventListener('click', function (e) {
    var b = e.target.closest('[data-view]');
    if (!b) return;
    S.view = b.getAttribute('data-view');
    Array.prototype.forEach.call(view.querySelectorAll('[data-view]'), function (x) {
      x.classList.toggle('on', x === b);
    });
    render();
  });
  var refresh = $('#imRefresh');
  if (refresh) refresh.addEventListener('click', load);

  var box = $('#imGroups');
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
      var row = e.target.closest('[data-id]');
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
