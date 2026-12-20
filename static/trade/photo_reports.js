/* Fotohisobotlar — `/trade/photo-reports`.
 *
 * Yetkazilgan buyurtmalar va kuryer yuborgan rasmlar. Filtrlar, «Ko‘proq
 * yuklash», rasmni kattalashtirib ko‘rish (◀ ▶, Esc). `trade.photos` yoki
 * umumiy `changed` hodisasi kelganda ro'yxat o'zi yangilanadi. */
(function () {
  var T = window.Trade;
  if (!T) return;
  var B = window.__PH_BOOT || {};
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = T.esc;
  var LABEL = { DONE: 'Fotohisobot bor', PENDING: 'Kutilmoqda', NONE: 'So‘ralmagan' };
  var TONE = { DONE: 'ok', PENDING: 'warn', NONE: '' };

  var S = {
    status: B.status || '', period: B.period || '7d', courier: B.courier || '', q: B.q || '',
    page: B.page || 1, pages: B.pages || 1, total: B.total || 0, rows: [], byId: {},
    loading: false, queued: false,
  };
  // Boshlang'ich qatorlar serverdan (boot) — rasm oynasi ularni ham topadi.
  S.rows = (B.rows || []).slice();
  S.byId = {};
  S.rows.forEach(function (r) { S.byId[r.id] = r; });

  var toastTimer = null;
  function toast(text, bad) {
    var box = $('#phToast');
    if (!box) return;
    box.textContent = text;
    box.className = 'tr-toast on' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { box.className = 'tr-toast'; }, bad ? 6000 : 3600);
  }

  function icon(name) {
    if (name === 'camera') {
      return '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" '
        + 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8h3l2-3h8l2 3h3v11H3z"/><circle cx="12" cy="13.5" r="3.4"/></svg>';
    }
    return '';
  }

  function card(r) {
    var thumbs = (r.photos || []).slice(0, 4).map(function (p) {
      return '<img src="' + esc(p.thumb_url) + '" alt="" loading="lazy">';
    }).join('');
    if (!thumbs) thumbs = '<div class="tr-ph-none">' + icon('camera') + '<span>Rasm yo‘q</span></div>';
    var more = (r.photos || []).length > 4 ? '<span class="tr-ph-more">+' + ((r.photos || []).length - 4) + '</span>' : '';
    return '<article class="tr-ph-card" data-id="' + r.id + '" tabindex="0" role="button" aria-label="Buyurtma #' + r.id + '">'
      + '<div class="tr-ph-thumbs">' + thumbs + more + '</div>'
      + '<div class="tr-ph-body">'
      + '<div class="tr-ph-top"><b>#' + r.id + (r.client ? ' · ' + esc(r.client) : '') + '</b>'
      + '<span class="tr-badge ' + (TONE[r.status] || '') + '">' + esc(LABEL[r.status] || r.status) + '</span></div>'
      + '<div class="tr-ph-addr">' + esc(r.address || 'Manzil ko‘rsatilmagan') + '</div>'
      + '<div class="tr-ph-meta">' + esc(r.courier || '—') + ' · ' + esc(T.dt(r.delivered_at, true))
      + ' · ' + (r.photo_count || 0) + ' rasm</div>'
      + '</div></article>';
  }

  function renderKpis(d) {
    var k = d.kpis || {};
    $$('[data-kpi]').forEach(function (e) {
      var key = e.getAttribute('data-kpi');
      if (!(key in k)) return;
      e.textContent = (key === 'coverage' && (k[key] === null || k[key] === undefined)) ? '—'
        : (key === 'coverage' ? k[key] + '%' : k[key]);
    });
    var counts = d.counts || {};
    $$('[data-chip]').forEach(function (e) {
      var key = e.getAttribute('data-chip');
      if (key === 'ALL' && 'delivered' in k) e.textContent = k.delivered;
      else if (key in counts) e.textContent = counts[key];
    });
  }

  function render(d, append) {
    S.page = d.page || 1; S.pages = d.pages || 1; S.total = d.total || 0;
    var rows = d.rows || [];
    if (append) S.rows = S.rows.concat(rows); else S.rows = rows;
    S.byId = {};
    S.rows.forEach(function (r) { S.byId[r.id] = r; });
    var grid = $('#phGrid');
    if (grid) grid.innerHTML = S.rows.map(card).join('');
    var empty = $('#phEmpty');
    if (empty) empty.hidden = S.rows.length > 0;
    var total = $('#phTotal');
    if (total) total.textContent = S.total + ' ta';
    var more = $('#phMore');
    if (more) more.hidden = S.page >= S.pages;
    renderKpis(d);
  }

  function load(reset) {
    if (S.loading) { S.queued = true; return; }
    S.loading = true;
    if (reset) S.page = 1;
    var qs = '?period=' + encodeURIComponent(S.period) + '&status=' + encodeURIComponent(S.status)
      + '&courier=' + encodeURIComponent(S.courier) + '&q=' + encodeURIComponent(S.q) + '&page=' + S.page;
    T.api('/trade/api/photo-reports' + qs).then(function (d) {
      render(d, !reset && S.page > 1);
      if (!reset && S.page > 1) $('#phMore').hidden = S.page >= S.pages;
    }).catch(function (e) {
      toast('Yuklab bo‘lmadi: ' + e.message, true);
    }).then(function () {
      S.loading = false;
      if (S.queued) { S.queued = false; load(false); }
    });
  }

  /* ------------------------------------------------------------ filtrlar */
  $$('[data-status]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.status = b.getAttribute('data-status') || '';
      $$('[data-status]').forEach(function (x) { x.classList.toggle('on', (x.getAttribute('data-status') || '') === S.status); });
      load(true);
    });
  });
  $$('#phPeriod [data-period]').forEach(function (b) {
    b.addEventListener('click', function () {
      S.period = b.getAttribute('data-period') || '7d';
      $$('#phPeriod [data-period]').forEach(function (x) { x.classList.toggle('on', x === b); });
      load(true);
    });
  });
  var courier = $('#phCourier');
  if (courier) courier.addEventListener('change', function () { S.courier = courier.value; load(true); });
  var q = $('#phQ'), qTimer = null;
  if (q) q.addEventListener('input', function () {
    clearTimeout(qTimer);
    qTimer = setTimeout(function () { S.q = q.value.trim(); load(true); }, 300);
  });
  var refresh = $('#phRefresh');
  if (refresh) refresh.addEventListener('click', function () { load(true); toast('Yangilandi'); });
  var moreBtn = $('#phMore');
  if (moreBtn) moreBtn.addEventListener('click', function () { S.page++; load(false); });

  /* ------------------------------------------------------------ rasm ko‘rish */
  var dlg = $('#phViewer'), viewer = { photos: [], i: 0, order: null };
  function showPhoto() {
    var p = viewer.photos[viewer.i];
    if (!p) return;
    var img = $('#phvImg');
    if (img) img.src = p.url;
    var count = $('#phvCount');
    if (count) count.textContent = (viewer.i + 1) + ' / ' + viewer.photos.length;
    var cap = $('#phvCap');
    if (cap) cap.textContent = p.caption || '';
    var prev = $('#phvPrev'), next = $('#phvNext');
    if (prev) prev.disabled = viewer.i <= 0;
    if (next) next.disabled = viewer.i >= viewer.photos.length - 1;
  }

  function openViewer(r) {
    viewer = { photos: r.photos || [], i: 0, order: r };
    var title = $('#phvTitle'), sub = $('#phvSub'), img = $('#phvImg');
    if (title) title.textContent = 'Buyurtma #' + r.id + (r.client ? ' · ' + r.client : '');
    if (sub) sub.textContent = [r.address, r.courier, T.dt(r.delivered_at, true)].filter(Boolean).join(' · ');
    if (!viewer.photos.length) {
      if (img) img.removeAttribute('src');
      if ($('#phvCount')) $('#phvCount').textContent = '';
      if ($('#phvCap')) $('#phvCap').textContent = 'Bu buyurtmaga rasm yuborilmagan';
    } else {
      showPhoto();
    }
    if (dlg && typeof dlg.showModal === 'function' && !dlg.open) dlg.showModal();
  }

  var grid = $('#phGrid');
  if (grid) {
    grid.addEventListener('click', function (e) {
      var c = e.target.closest('.tr-ph-card');
      if (!c) return;
      var r = S.byId[parseInt(c.getAttribute('data-id'), 10)];
      if (r) openViewer(r);
    });
    grid.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      var c = e.target.closest('.tr-ph-card');
      if (!c) return;
      e.preventDefault();
      var r = S.byId[parseInt(c.getAttribute('data-id'), 10)];
      if (r) openViewer(r);
    });
  }

  if (dlg) {
    dlg.addEventListener('click', function (e) {
      if (e.target === dlg || e.target.closest('[data-close]')) dlg.close();
    });
    document.addEventListener('keydown', function (e) {
      if (!dlg.open) return;
      if (e.key === 'ArrowLeft' && viewer.i > 0) { viewer.i--; showPhoto(); }
      if (e.key === 'ArrowRight' && viewer.i < viewer.photos.length - 1) { viewer.i++; showPhoto(); }
    });
    $('#phvPrev').addEventListener('click', function () { if (viewer.i > 0) { viewer.i--; showPhoto(); } });
    $('#phvNext').addEventListener('click', function () { if (viewer.i < viewer.photos.length - 1) { viewer.i++; showPhoto(); } });
  }

  /* ------------------------------------------------------------ jonli */
  var liveTimer = null;
  T.onEvent(function (ev) {
    if (!ev || !ev.type) return;
    if (ev.type !== 'trade.photos' && ev.type !== 'changed' && ev.type !== 'status_update') return;
    if (dlg && dlg.open) return;                 // rasm ko‘rilayotganda ro'yxatni buzmaymiz
    clearTimeout(liveTimer);
    liveTimer = setTimeout(function () { load(true); }, 500);
  });
  setInterval(function () {
    if (T.status() === 'online') return;
    if (dlg && dlg.open) return;
    load(true);
  }, 30000);
})();
