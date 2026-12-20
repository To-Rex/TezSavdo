/* Qurilmalarni faollashtirish — 1C `GetListQueryActivation` / `ActivationDevice`. */
(function () {
  var T = window.Trade;
  if (!T || !window.DV_ONEC_READY) return;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = T.esc;
  var canWrite = !!window.DV_CAN_WRITE;

  var S = { rows: [], meta: {}, q: '', filter: 'all', busy: {} };

  var toastTimer = null;
  function toast(text, bad) {
    var box = $('#dvToast');
    if (!box) return;
    box.textContent = text;
    box.className = 'tr-toast on' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { box.className = 'tr-toast'; }, bad ? 6000 : 3400);
  }

  function load() {
    $('#dvLoading').hidden = false;
    $('#dvError').hidden = true;
    $('#dvEmpty').hidden = true;
    $('#dvWrap').hidden = true;
    T.api('/trade/api/report/activation').then(function (d) {
      S.rows = d.rows || [];
      S.meta = d.meta || {};
      render();
    }).catch(function (e) {
      $('#dvError').hidden = false;
      $('#dvError').innerHTML = '<b>1C javob bermadi</b>' + esc(e.message);
    }).then(function () { $('#dvLoading').hidden = true; });
  }

  function filtered() {
    var words = (S.q || '').toLowerCase().split(/\s+/).filter(Boolean);
    return S.rows.filter(function (r) {
      if (S.filter === 'pending' && r.registered) return false;
      if (S.filter === 'approved' && !r.registered) return false;
      if (!words.length) return true;
      var hay = (r.user + ' ' + r.branch + ' ' + r.device_id + ' ' + r.system + ' ' + r.date).toLowerCase();
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
  }

  function render() {
    var rows = filtered();
    var body = $('#dvRows');
    body.innerHTML = rows.map(function (r) {
      var badge = r.registered
        ? '<span class="tr-badge ok">Tasdiqlangan</span>'
        : '<span class="tr-badge warn">Kutilmoqda</span>';
      var act = (!r.registered && canWrite)
        ? '<button type="button" class="tr-btn sm pri" data-approve="' + esc(r.id) + '">Tasdiqlash</button>' : '';
      return '<tr data-id="' + esc(r.id) + '"><td class="mut">' + esc(r.date || '—') + '</td>'
        + '<td class="mut">' + esc(r.branch || '—') + '</td>'
        + '<td><span class="nm">' + esc(r.user || '—') + '</span></td>'
        + '<td><span class="mk-code" title="' + esc(r.device_id) + '">' + esc(r.device_id || '—') + '</span></td>'
        + '<td class="mut">' + esc(r.system || '—') + '</td>'
        + '<td>' + badge + '</td><td class="num">' + act + '</td></tr>';
    }).join('');
    $('#dvWrap').hidden = rows.length === 0;
    $('#dvEmpty').hidden = rows.length > 0;
    var meta = $('#dvMeta');
    if (meta) meta.textContent = rows.length + ' so‘rov';
    var k = { total: S.meta.total, pending: S.meta.pending, approved: S.meta.approved };
    Object.keys(k).forEach(function (key) {
      var el = document.querySelector('[data-dvk="' + key + '"]');
      if (el) el.textContent = k[key] || 0;
    });
  }

  function approve(id) {
    if (!id || S.busy[id]) return false;
    S.busy[id] = true;
    T.api('/trade/report/activation', { method: 'POST', body: { id: id } }).then(function () {
      toast('Qurilma tasdiqlandi');
      var row = S.rows.filter(function (r) { return String(r.id) === String(id); })[0];
      if (row) row.registered = true;
      S.meta.pending = Math.max(0, (S.meta.pending || 1) - 1);
      S.meta.approved = (S.meta.approved || 0) + 1;
      render();
    }).catch(function (e) {
      toast('Tasdiqlanmadi: ' + e.message, true);
    }).then(function () { delete S.busy[id]; });
    return true;
  }

  var q = $('#dvQ');
  if (q) q.addEventListener('input', function () { S.q = q.value.trim(); render(); });
  var chips = $('#dvChips');
  if (chips) chips.addEventListener('click', function (e) {
    var b = e.target.closest('[data-f]');
    if (!b) return;
    S.filter = b.getAttribute('data-f') || 'all';
    Array.prototype.forEach.call(chips.querySelectorAll('[data-f]'), function (x) {
      x.classList.toggle('on', x === b);
    });
    render();
  });
  var refresh = $('#dvRefresh');
  if (refresh) refresh.addEventListener('click', load);
  var body = $('#dvRows');
  if (body) body.addEventListener('click', function (e) {
    var b = e.target.closest('[data-approve]');
    if (!b) return;
    b.disabled = true;
    if (!approve(b.getAttribute('data-approve'))) b.disabled = false;
  });

  load();
})();
