/* Tashqi savdo paneli — umumiy JS (`tr-` prefiksi). */
(function () {
  var side = document.getElementById('trSide');
  function toggle() { if (side) side.classList.toggle('open'); }
  ['trBurger', 'trBurger2'].forEach(function (id) {
    var b = document.getElementById(id);
    if (b) b.addEventListener('click', toggle);
  });
  document.addEventListener('click', function (e) {
    if (!side || !side.classList.contains('open')) return;
    if (side.contains(e.target) || e.target.closest('#trBurger, #trBurger2')) return;
    side.classList.remove('open');
  });

  var meta = document.getElementById('trMeta');
  function theme() {
    var cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', cur);
    try { localStorage.setItem('mx-theme', cur); } catch (e) {}
    if (meta) meta.setAttribute('content', cur === 'dark' ? '#0a0a0b' : '#f4f6fb');
  }
  var tb = document.getElementById('trTheme');
  if (tb) tb.addEventListener('click', theme);

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }
  function money(v) {
    var n = Number(v || 0);
    if (!isFinite(n)) return '0';
    var s = n.toFixed(2).replace(/\.00$/, '');
    var parts = s.split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
    return parts.join('.');
  }
  function qty(v) {
    var n = Number(v || 0);
    var s = n.toFixed(3).replace(/0+$/, '').replace(/\.$/, '');
    return s || '0';
  }
  function dt(v, withTime) {
    if (!v) return '';
    var d = new Date(v);
    if (isNaN(d.getTime())) return String(v);
    var p = function (x) { return String(x).padStart(2, '0'); };
    var out = p(d.getDate()) + '.' + p(d.getMonth() + 1) + '.' + d.getFullYear();
    if (withTime) out += ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
    return out;
  }
  function api(path, opts) {
    opts = opts || {};
    return fetch(path, {
      method: opts.method || 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: opts.body ? { 'Content-Type': 'application/json', 'Accept': 'application/json' } : { 'Accept': 'application/json' },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok || j.error) {
          var detail = j && j.detail;
          if (detail && typeof detail === 'object') detail = detail.message || detail.code || JSON.stringify(detail);
          throw new Error(detail || j.error || ('HTTP ' + r.status));
        }
        return j;
      });
    });
  }

  var live = document.getElementById('trLive');
  var ws = null, retry = 0, handlers = [], wsState = 'connecting';
  function onEvent(fn) { handlers.push(fn); }
  function emit(ev) { handlers.forEach(function (fn) { try { fn(ev); } catch (e) {} }); }
  function connect() {
    if (!window.WebSocket) return;
    var proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    try { ws = new WebSocket(proto + '//' + location.host + '/trade/ws'); } catch (e) { return; }
    ws.onopen = function () {
      retry = 0; wsState = 'online';
      if (live) { live.classList.remove('off'); live.innerHTML = '<i></i> Jonli'; }
    };
    ws.onmessage = function (m) {
      var ev; try { ev = JSON.parse(m.data); } catch (e) { return; }
      if (ev.type === 'ping') { try { ws.send('{"type":"ping"}'); } catch (e) {} return; }
      emit(ev);
    };
    ws.onclose = function () {
      wsState = 'offline';
      if (live) { live.classList.add('off'); live.innerHTML = '<i></i> Uzilgan'; }
      retry = Math.min(15000, 1000 + retry * 1500);
      setTimeout(connect, retry);
    };
  }
  connect();

  window.Trade = { api: api, onEvent: onEvent, esc: esc, money: money, qty: qty, dt: dt,
    ws: function () { return ws; }, status: function () { return wsState; } };

  setTimeout(function () {
    document.querySelectorAll('.tr-flash').forEach(function (f) { f.style.display = 'none'; });
  }, 7000);
})();
