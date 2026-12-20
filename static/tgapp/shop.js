/* Do'kon ilovasi (Telegram Mini App) — mijoz mobil ilovasi bilan bir xil imkoniyatlar.
 *
 * Kirish: Telegram `initData` → POST /api/v1/telegram/shop/{bot}/session → mijoz tokeni (xotirada, saqlanmaydi).
 * Keyin mobil ilova API'si: katalog, bannerlar, tavsiyalar, sevimlilar, buyurtma, buyurtmalar, balans, keshbek,
 * manzillar, profil, korporativ xodimlar / yetkazib beruvchilar. Qo'shimcha: kassa QR, qarzlar (muddati bilan),
 * xaridlar tarixi. Savat va tanlangan do'kon — brauzer xotirasida (kompaniya bo'yicha, bo'lmasa ham ishlaydi).
 *
 * Ko'rinish minimalistik: chiziqli ikonlar (emoji yo'q), oq fon, yumshoq kartalar; tovar rasmida «+» tugmasi,
 * pastda suzuvchi «Savatga o'tish» paneli, buyurtmada bitta tushunarli holat kartasi. Uslublar — shop.css.
 */
(function () {
  'use strict';

  var tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  var app = document.getElementById('app');
  var BOT = parseInt(app.getAttribute('data-bot'), 10) || 0;
  var params = new URLSearchParams(location.search);
  var START_PAGE = params.get('p') || '';
  var API = '/api/v1';
  var PAGE = 40;

  var S = {
    token: null, account: null, company: null, bot: null,
    branches: [], branchId: null, cart: {}, favs: {}, tab: 'shop', stack: [], cat: null, display: null,
    balance: null, addresses: null, checkout: { mode: 'delivery', addressId: null, text: '', note: '', save: true, lat: null, lng: null },
    avatarKey: null, avatarSrc: null, avatarObjUrl: null, avatarPromise: null, avatarPromiseUrl: null
  };
  var timers = [];

  // ---------------------------------------------------------------- ikonlar (24×24, chiziqli)
  var ICONS = {
    home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M9.5 20v-6h5v6"/>',
    grid: '<rect x="4" y="4" width="7" height="7" rx="1.6"/><rect x="13" y="4" width="7" height="7" rx="1.6"/><rect x="4" y="13" width="7" height="7" rx="1.6"/><rect x="13" y="13" width="7" height="7" rx="1.6"/>',
    bag: '<path d="M5 8h14l-1 12H6L5 8Z"/><path d="M9 8V7a3 3 0 0 1 6 0v1"/>',
    receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z"/><path d="M9 8h6M9 12h6"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    heart: '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10Z"/>',
    chevR: '<path d="m9 6 6 6-6 6"/>',
    chevD: '<path d="m6 9 6 6 6-6"/>',
    chevL: '<path d="m15 6-6 6 6 6"/>',
    pin: '<path d="M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21Z"/><circle cx="12" cy="9.5" r="2.5"/>',
    qr: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 14h3v3h-3zM20.5 14v.01M14 20.5v.01M20.5 20.5V18"/>',
    wallet: '<path d="M3 7a2 2 0 0 1 2-2h13v4"/><path d="M3 7v10a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V9H5a2 2 0 0 1-2-2Z"/><path d="M16.5 14h.01"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    gift: '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M5 12v8h14v-8M12 8v12"/><path d="M12 8C10.5 4.5 6 4.5 7 8M12 8c1.5-3.5 6-3.5 5 0"/>',
    store: '<path d="M4 9 5.5 4h13L20 9"/><path d="M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0A2.7 2.7 0 0 0 20 9"/><path d="M5 12v8h14v-8"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17.5" cy="9" r="2.5"/><path d="M17 14.5a5 5 0 0 1 4.5 5"/>',
    truck: '<path d="M3 6h11v10H3zM14 9h4l3 3.5V16h-7"/><circle cx="7.5" cy="18" r="1.8"/><circle cx="17" cy="18" r="1.8"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    box: '<path d="m12 3 9 4.5v9L12 21l-9-4.5v-9L12 3Z"/><path d="m3 7.5 9 4.5 9-4.5M12 12v9"/>',
    cash: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/>',
    undo: '<path d="M8 8 4 12l4 4"/><path d="M4 12h11a5 5 0 0 1 0 10h-3"/>',
    note: '<path d="M4 5h16v11H9l-5 4V5Z"/>',
    flame: '<path d="M12 3c1 3.5 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .5 2 1.5 2.5 2 2.5 0-3-1-5.5 1-8.5Z"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="9" cy="10" r="2"/><path d="m4 18 5-5 4 4 3-3 4 4"/>',
    zoomIn: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M11 8v6M8 11h6"/>',
    zoomOut: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5M8 11h6"/>',
    expand: '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>',
    camera: '<path d="M4 8.5h3.1L8.7 6h6.6l1.6 2.5H20v10.5H4V8.5Z"/><circle cx="12" cy="13.3" r="3.2"/>',
    alert: '<path d="M12 3 2.5 20h19L12 3Z"/><path d="M12 10v4M12 17h.01"/>'
  };
  function ic(name, cls) {
    return '<svg class="ic' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[name] || '') + '</svg>';
  }

  // ---------------------------------------------------------------- yordamchilar
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(n) {
    n = Math.round(Number(n) || 0);
    var s = String(Math.abs(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
    return (n < 0 ? '−' : '') + s;
  }
  function round3(v) { return Math.round(Number(v) * 1000) / 1000; }
  function qtyText(q) { return String(round3(q)).replace('.', ','); }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function fmtDate(iso, time) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    var s = pad(d.getDate()) + '.' + pad(d.getMonth() + 1) + '.' + d.getFullYear();
    return time ? s + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) : s;
  }
  function tid() { return S.company ? S.company.tenant_id : null; }
  function mem(key, val) {
    try {
      if (val === undefined) { var raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : null; }
      if (val === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(val));
    } catch (e) { /* xotira yo'q — ishlayveradi */ }
    return null;
  }
  function haptic(kind) {
    try {
      if (!tg || !tg.HapticFeedback) return;
      if (kind === 'ok') tg.HapticFeedback.notificationOccurred('success');
      else if (kind === 'error') tg.HapticFeedback.notificationOccurred('error');
      else tg.HapticFeedback.impactOccurred(kind || 'light');
    } catch (e) { /* bezak */ }
  }
  var toastTimer = null;
  function toast(msg) {
    var t = document.getElementById('toast');
    t.textContent = msg;
    t.classList.add('in');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('in'); }, 2200);
  }
  function confirmBox(msg, cb) {
    if (tg && tg.showConfirm) { try { tg.showConfirm(msg, function (ok) { if (ok) cb(); }); return; } catch (e) { /* eski versiya */ } }
    if (window.confirm(msg)) cb();
  }
  function alertBox(msg) {
    if (tg && tg.showAlert) { try { tg.showAlert(msg); return; } catch (e) { /* eski versiya */ } }
    window.alert(msg);
  }
  function debounce(fn, ms) {
    var t = null;
    return function () { var a = arguments, self = this; clearTimeout(t); t = setTimeout(function () { fn.apply(self, a); }, ms); };
  }
  function isWeighted(p) { return !!(p && (p.is_weighted || p.w || /^(kg|кг|kilo)/i.test(p.unit || ''))); }
  function stepOf(p) { return isWeighted(p) ? 0.5 : 1; }
  function unitOf(p) { return isWeighted(p) ? 'kg' : (p && p.unit) || 'dona'; }
  function on(root, sel, ev, fn) {
    root.addEventListener(ev, function (e) {
      var el = e.target.closest(sel);
      if (el && root.contains(el)) fn(e, el);
    });
  }
  function every(ms, fn) { var id = setInterval(fn, ms); timers.push(id); return id; }
  function stopTimers() { timers.forEach(clearInterval); timers = []; }
  function scheme() {
    var s = tg && tg.colorScheme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-scheme', s);
  }

  // ---------------------------------------------------------------- API
  // Server xatoni umumiy formatda qaytaradi: {"detail": "matn", "error": {"code", "message", "details"}} — kod `error` da
  function failure(r, d, fallback) {
    var det = d && d.detail, env = (d && d.error) || {};
    var msg = typeof det === 'string' ? det : (det && det.message) || env.message || (d && d.message) || fallback;
    var err = new Error(msg);
    err.status = r.status; err.code = env.code || (det && det.code) || null; err.details = env.details || {};
    return err;
  }
  var authing = null;
  function login(quiet) {
    if (authing) return authing;
    var body = { init_data: tg.initData, prompt: !quiet };
    authing = fetch(API + '/telegram/shop/' + BOT + '/session', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw failure(r, d, 'Kirib bo\'lmadi');
        return d;
      });
    }).then(function (d) {
      S.token = d.access_token; S.account = d.account; S.bot = d.bot || {};
      S.company = d.company;                 // bot bitta kompaniyaniki — do'kon shu
      applyDisplay(d.display);               // ko'rinish sozlamasi (kalit bo'lmasa — hammasi ko'rinadi)
      loadAvatar();
      authing = null;
      return d;
    }, function (e) { authing = null; throw e; });
    return authing;
  }
  function api(path, opts) {
    opts = opts || {};
    var headers = { 'Accept': 'application/json' };
    if (S.token) headers.Authorization = 'Bearer ' + S.token;
    var init = { method: opts.method || 'GET', headers: headers };
    if (opts.form !== undefined) { init.body = opts.form; }
    else if (opts.body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    return fetch(API + path, init).then(function (r) {
      if (r.status === 401 && !opts.retried) {
        return login().then(function () { opts.retried = true; return api(path, opts); });
      }
      var ct = r.headers.get('content-type') || '';
      var parse = ct.indexOf('json') >= 0 ? r.json() : r.text();
      return parse.then(function (data) {
        if (!r.ok) throw failure(r, data, 'Xato (' + r.status + ')');
        return data;
      });
    }, function () { throw new Error('Internet aloqasi yo\'q — qayta urinib ko\'ring'); });
  }

  // ---------------------------------------------------------------- savat va xotira
  function cartKey() { return 'mx-tg-cart-' + BOT + '-' + tid(); }
  function loadCart() {
    var c = mem(cartKey());
    S.cart = c && typeof c === 'object' ? c : {};
  }
  function saveCart() { mem(cartKey(), S.cart); drawBadge(); drawCartBar(); }
  function cartCount() { return Object.keys(S.cart).length; }
  function cartTotal() {
    var t = 0;
    Object.keys(S.cart).forEach(function (k) { var l = S.cart[k]; t += (Number(l.price) || 0) * (Number(l.qty) || 0); });
    return t;
  }
  function snap(p) {
    return { ext: p.external_id, name: p.name, unit: p.unit, w: isWeighted(p) ? 1 : 0, price: p.price, old: p.old_price,
             img: p.thumb_url || p.image_url || null, qty: 0 };
  }
  function setQty(p, qty) {
    var ext = p.external_id || p.ext;
    qty = round3(qty);
    if (qty <= 0) { delete S.cart[ext]; }
    else {
      var line = S.cart[ext] || snap(p);
      if (p.price != null) { line.price = p.price; line.old = p.old_price != null ? p.old_price : line.old; }
      line.qty = qty;
      S.cart[ext] = line;
    }
    saveCart();
  }
  function qtyOf(ext) { return S.cart[ext] ? Number(S.cart[ext].qty) || 0 : 0; }
  function branchKey() { return 'mx-tg-branch-' + BOT + '-' + tid(); }

  // ---------------------------------------------------------------- navigatsiya
  var mbHandler = null;
  function mainButton(text, fn) {
    if (!tg || !tg.MainButton) return false;
    try {
      if (mbHandler) tg.MainButton.offClick(mbHandler);
      mbHandler = fn;
      tg.MainButton.setText(text);
      tg.MainButton.onClick(mbHandler);
      tg.MainButton.enable();
      tg.MainButton.show();
      return true;
    } catch (e) { return false; }
  }
  function mainButtonOff() {
    if (!tg || !tg.MainButton) return;
    try {
      if (mbHandler) { tg.MainButton.offClick(mbHandler); mbHandler = null; }
      if (tg.MainButton.hideProgress) tg.MainButton.hideProgress();
      tg.MainButton.hide();
    } catch (e) { /* bezak */ }
  }
  function mainBusy(busy) {
    if (!tg || !tg.MainButton) return;
    try { if (busy) { tg.MainButton.showProgress(false); tg.MainButton.disable(); } else { tg.MainButton.hideProgress(); tg.MainButton.enable(); } } catch (e) { /* bezak */ }
  }
  function view() { return document.getElementById('view'); }
  function show(tab) { S.tab = tab; S.stack = []; render(); }
  function push(title, fn) { S.stack.push({ title: title, render: fn }); render(); }
  function goBack() {
    if (closeSheet()) return;
    if (S.stack.length) { S.stack.pop(); render(); }
  }
  function render() {
    stopTimers();
    mainButtonOff();
    var tabs = document.querySelectorAll('.tabs button');
    var tabNav = document.querySelector('.tabs');
    var prevTabIdx = tabNav ? tabNav.style.getPropertyValue('--i') : '';
    for (var i = 0; i < tabs.length; i++) {
      var active = tabs[i].getAttribute('data-tab') === S.tab;
      tabs[i].classList.toggle('on', active);
      tabs[i].setAttribute('aria-selected', active ? 'true' : 'false');
      if (active && tabNav) {
        if (prevTabIdx !== '' && String(i) !== String(prevTabIdx)) {
          tabNav.classList.remove('morph');
          void tabNav.offsetWidth;
          tabNav.classList.add('morph');
          clearTimeout(tabNav._mt);
          tabNav._mt = setTimeout(function () { tabNav.classList.remove('morph'); }, 400);
        }
        tabNav.style.setProperty('--i', i);      // tanlangan bo'lim shisha kapsulasi shu o'ringa suyuq sirpanadi
      }
    }
    app.classList.remove('kb');
    app.classList.remove('pdp');
    if (tg && tg.BackButton) { try { if (S.stack.length) tg.BackButton.show(); else tg.BackButton.hide(); } catch (e) { /* bezak */ } }
    // Har ko'rinish yangi konteynerda: oldingi ko'rinishning tinglovchilari va kech kelgan javoblari unga tegmaydi
    var old = view(), v = old.cloneNode(false);
    old.parentNode.replaceChild(v, old);
    window.scrollTo(0, 0);
    drawCartBar();
    var top = S.stack[S.stack.length - 1];
    if (top) { top.render(v); syncFavBadges(); return; }
    ({ shop: viewShop, categories: viewCategories, cart: viewCart, orders: viewOrders, account: viewAccount })[S.tab](v);
    syncFavBadges();
  }
  // Yuqori panel: ichki sahifada «orqaga» o'qi (Telegram'ning o'z tugmasi bilan birga), sarlavha
  // (ixtiyoriy kichik izoh bilan), o'ngda qo'shimcha va sevimlilar tugmasi.
  function favCount() { return Object.keys(S.favs || {}).length; }
  function favButton() {
    var n = favCount();
    return '<button type="button" class="abtn" data-nav="favorites" aria-label="Sevimlilar" title="Sevimlilar">' +
      ic('heart') + '<i class="fcount' + (n ? '' : ' hide') + '">' + (n > 99 ? '99+' : String(n)) + '</i></button>';
  }
  function pageHead(title, extra, opts) {
    opts = opts || {};
    return '<header class="appbar' + (S.stack.length ? ' inner' : '') + '">' +
      (S.stack.length ? '<button class="back" data-nav="back" aria-label="Orqaga">' + ic('chevL') + '</button>' : '') +
      '<div class="ah"><h1>' + esc(title) + '</h1>' + (opts.sub ? '<small>' + esc(opts.sub) + '</small>' : '') + '</div>' +
      (extra || '') + (opts.fav === false ? '' : favButton()) + '</header>';
  }
  // Sevimlilar sonini (yuqori paneldagi nishon) joyida yangilaydi — sahifa qayta chizilmaydi
  function syncFavBadges() {
    var n = favCount();
    var list = document.querySelectorAll('[data-nav="favorites"] .fcount');
    for (var i = 0; i < list.length; i++) {
      list[i].textContent = n > 99 ? '99+' : String(n);
      list[i].classList.toggle('hide', n === 0);
    }
  }
  function loading() { return '<div class="wait"><div class="spin"></div></div>'; }
  function emptyBox(icon, title, text, btn, act) {
    return '<div class="empty"><div class="em">' + ic(icon) + '</div><h3>' + esc(title) + '</h3><p>' + esc(text) + '</p>' +
      (btn ? '<button class="btn" data-act="' + act + '">' + esc(btn) + '</button>' : '') + '</div>';
  }
  function fatal(icon, title, text, btn, fn) {
    app.classList.remove('has-bar');
    app.innerHTML = '<div class="boot"><div class="em">' + ic(icon) + '</div><h3>' + esc(title) + '</h3><p>' + esc(text) + '</p>' +
      (btn ? '<button class="btn" id="fatal-btn" style="margin-top:8px">' + esc(btn) + '</button>' : '') + '</div>';
    if (btn) document.getElementById('fatal-btn').onclick = fn;
  }
  function drawBadge() {
    var b = document.querySelector('.tabs .badge');
    if (!b) return;
    var n = cartCount();
    b.textContent = n > 99 ? '99+' : String(n);
    b.classList.toggle('hide', n === 0);
  }
  // Suzuvchi «Savatga o'tish» paneli — tovar tanlanadigan joylarda (do'kon, sevimlilar), savat bo'sh bo'lmasa
  function drawCartBar() {
    var bar = document.getElementById('cartbar');
    if (!bar) return;
    var top = S.stack[S.stack.length - 1];
    var wanted = cartCount() > 0 && (top ? top.title === 'favorites' : S.tab === 'shop');
    bar.classList.toggle('in', wanted);
    app.classList.toggle('has-bar', wanted);
    if (wanted) {
      bar.innerHTML = '<span class="n num">' + cartCount() + '</span><span class="t">Savatga o\'tish</span><b class="num">' + money(cartTotal()) + ' so\'m</b>';
    }
  }

  // ---------------------------------------------------------------- pastdan oyna
  var sheetState = null;
  function openSheet(html, bind) {
    closeSheet(true);
    var root = document.getElementById('sheet-root');
    root.innerHTML = '<div class="sheet-bg"></div><div class="sheet" role="dialog"><div class="grip"></div>' +
      '<button class="sx" aria-label="Yopish">' + ic('x') + '</button>' + html + '</div>';
    var bg = root.querySelector('.sheet-bg'), sh = root.querySelector('.sheet');
    bg.onclick = function () { closeSheet(); };
    root.querySelector('.sx').onclick = function () { closeSheet(); };
    requestAnimationFrame(function () { bg.classList.add('in'); sh.classList.add('in'); });
    sheetState = { root: root };
    if (tg && tg.BackButton) { try { tg.BackButton.show(); } catch (e) { /* bezak */ } }
    if (bind) bind(sh);
    return sh;
  }
  function closeSheet(silent) {
    if (!sheetState) return false;
    var root = sheetState.root;
    sheetState = null;
    var bg = root.querySelector('.sheet-bg'), sh = root.querySelector('.sheet');
    if (silent) { root.innerHTML = ''; }
    else {
      if (bg) bg.classList.remove('in');
      if (sh) sh.classList.remove('in');
      setTimeout(function () { if (!sheetState) root.innerHTML = ''; }, 260);
    }
    if (tg && tg.BackButton && !S.stack.length) { try { tg.BackButton.hide(); } catch (e) { /* bezak */ } }
    return true;
  }

  // ---------------------------------------------------------------- ishga tushish
  function boot() {
    scheme();
    if (!tg || !tg.initData) {
      fatal('phone', 'Telegram ichida oching', 'Bu do\'kon ilovasi Telegram bot orqali ochiladi: botdagi «Do\'kon» tugmasini bosing.');
      return;
    }
    try { tg.ready(); tg.expand(); } catch (e) { /* bezak */ }
    try { if (tg.disableVerticalSwipes) tg.disableVerticalSwipes(); } catch (e) { /* eski versiya */ }
    try { if (tg.setHeaderColor) tg.setHeaderColor('bg_color'); if (tg.setBackgroundColor) tg.setBackgroundColor('bg_color'); } catch (e) { /* eski versiya */ }
    try { if (tg.BackButton) tg.BackButton.onClick(goBack); } catch (e) { /* eski versiya */ }
    try { if (tg.onEvent) tg.onEvent('themeChanged', scheme); } catch (e) { /* eski versiya */ }
    on(app, '[data-nav="back"]', 'click', function () { goBack(); });
    on(app, '[data-nav="favorites"]', 'click', function () { haptic('light'); push('favorites', viewFavorites); });
    on(app, '#cartbar', 'click', function () { haptic('light'); show('cart'); });
    on(app, '.tabs button', 'click', function (e, b) { haptic('light'); show(b.getAttribute('data-tab')); });
    // Yuqori panel: sahifa aylantirilganda ostida ingichka chiziq (html.scrolled)
    window.addEventListener('scroll', function () { document.documentElement.classList.toggle('scrolled', window.scrollY > 6); }, { passive: true });
    // Telefonda maydonga yozilayotganda (klaviatura ochiq) pastki panel yashiriladi — yozuv ustini to'smaydi
    if (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) {
      var typing = function (el) { return !!el && (el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !/^(checkbox|radio|date)$/.test(el.type))); };
      document.addEventListener('focusin', function (e) { if (typing(e.target)) app.classList.add('kb'); });
      document.addEventListener('focusout', function () { setTimeout(function () { if (!typing(document.activeElement)) app.classList.remove('kb'); }, 60); });
    }
    login().then(startCompany).catch(function (e) {
      if (e.code === 'NOT_LINKED') needPhone(e);
      else if (e.code === 'CONFIRM_REQUIRED') needConfirm(e);
      else if (e.code === 'ACCOUNT_BLOCKED') fatal('alert', 'Hisob faol emas', e.message || '', 'Yopish', closeApp);
      else fatal('alert', 'Ochib bo\'lmadi', e.message || 'Xato', 'Qayta urinish', function () { location.reload(); });
    });
  }
  function closeApp() { try { tg.close(); } catch (x) { /* bezak */ } }

  // Raqam ulashilmagan (egasining qarori: kirish faqat raqam ulashish bilan, kod yo'q). Sahifa nima qilish kerakligini
  // uch qadamda aytadi; Telegram qo'llasa «Raqamni ulashish» shu yerning o'zida bosiladi (Telegram'ning o'z oynasi,
  // kontakt botga boradi — bot bog'laydi, ilova natijani kutib o'zi ochiladi). Bo'lmasa — botga qaytish: bot chatga
  // o'sha tugmani allaqachon yuborgan (`routes.session` → `bot.prompt_contact`).
  var onbWatch = null;
  function needPhone(e) {
    var det = e.details || {};
    app.classList.remove('has-bar');
    var canAsk = !!(tg.requestContact && (!tg.isVersionAtLeast || tg.isVersionAtLeast('6.9')));
    var bot = det.bot ? '@' + det.bot : 'Bot';
    var steps = canAsk
      ? ['Pastdagi <b>«Raqamni ulashish»</b> tugmasini bosing', 'Telegram so\'raganda ulashishni <b>tasdiqlang</b>', 'Do\'kon o\'zi ochiladi']
      : ['<b>«Botga qaytish»</b> tugmasini bosing', 'Chat pastidagi <b>«📱 Raqamni ulashish»</b> tugmasini bosing', '<b>«Do\'kon»</b> ni qayta oching'];
    var fallback = esc(bot) + ' chatida <b>«📱 Raqamni ulashish»</b> tugmasi turibdi — botga qaytib uni bosing.';
    app.innerHTML = '<div class="onb"><div class="em">' + ic('phone') + '</div>' +
      '<h1>Telefon raqamingizni ulashing</h1>' +
      '<p>Do\'konga kirish uchun raqamingizni bir marta ulashing. SMS kod kerak emas — raqamni Telegram tasdiqlaydi.</p>' +
      '<ol class="steps">' + steps.map(function (t) { return '<li><span>' + t + '</span></li>'; }).join('') + '</ol>' +
      '<div class="onb-act">' + (canAsk ? '<button class="btn block" id="onb-share">' + ic('phone') + 'Raqamni ulashish</button>' : '') +
      '<button class="btn block' + (canAsk ? ' plain' : '') + '" id="onb-back">Botga qaytish</button></div>' +
      '<p class="onb-note" id="onb-note">' + (canAsk ? 'Tugma ishlamasa: ' + fallback : fallback) + '</p></div>';
    var share = document.getElementById('onb-share'), note = document.getElementById('onb-note'), busy = false;
    document.getElementById('onb-back').onclick = closeApp;
    function enter() { stopWatch(); return startCompany(); }
    function stopWatch() { if (onbWatch) { document.removeEventListener('visibilitychange', onbWatch); onbWatch = null; } }
    // Raqam ulashildi — bot bog'laguncha bir necha soniya kutiladi (so'rov faqat o'qiydi)
    function waitLinked(tries) {
      login(true).then(enter, function (err) {
        if (err.code === 'NOT_LINKED' && tries > 0) { setTimeout(function () { waitLinked(tries - 1); }, 1200); return; }
        if (err.code === 'CONFIRM_REQUIRED') { stopWatch(); needConfirm(err); return; }   // raqam yetdi — do'konda tasdiq kerak
        busy = false;
        if (share) { share.disabled = false; share.innerHTML = ic('phone') + 'Raqamni ulashish'; }
        if (note) note.innerHTML = err.code === 'NOT_LINKED' ? 'Raqam hali yetib kelmadi. ' + fallback : esc(err.message || 'Xato');
        haptic('error');
      });
    }
    if (share) share.onclick = function () {
      if (busy) return;
      try {
        tg.requestContact(function (sent) {
          if (!sent) { toast('Raqam ulashilmadi'); return; }
          busy = true; share.disabled = true; share.innerHTML = '<span class="spin sm"></span>Tekshirilmoqda…';
          waitLinked(10);
        });
      } catch (x) { if (note) note.innerHTML = fallback; }
    };
    // Botga o'tib raqam ulashib qaytsa (ilova yopilmagan) — o'zi ochiladi
    stopWatch();
    onbWatch = function () {
      if (document.hidden || busy || !document.getElementById('onb-back')) return;
      login(true).then(enter, function (err) { if (err.code === 'CONFIRM_REQUIRED') { stopWatch(); needConfirm(err); } /* aks holda hali ulanmagan */ });
    };
    document.addEventListener('visibilitychange', onbWatch);
  }

  // Raqam ulashilgan, lekin kompaniya yangi mijozni DO'KONDA tasdiqlaydi: kassir shu QR ni skanerlamaguncha do'kon
  // ochilmaydi (server token bermaydi — `CONFIRM_REQUIRED`). QR javobning o'zida keladi (1 daqiqa amal qiladi): sahifa
  // uni o'zi yangilab turadi va har yangilashda holatni ham tekshiradi — kassa skanerlagach do'kon o'zi ochiladi.
  var confTimer = null;
  function needConfirm(e) {
    var det = e.details || {};
    app.classList.remove('has-bar');
    app.innerHTML = '<div class="onb conf"><div class="em">' + ic('store') + '</div>' +
      '<h1>Do\'konda tasdiqlang</h1>' +
      '<p>' + (det.company ? '<b>' + esc(det.company) + '</b> — u' : 'U') + 'lanishni yakunlash uchun do\'konda kassirga shu QR kodni ko\'rsating. Kassir skanerlagach do\'kon o\'zi ochiladi.</p>' +
      '<div class="qrcard" id="conf-qr"><div class="spin"></div></div>' +
      '<p class="onb-note" id="conf-note">&nbsp;</p>' +
      '<div class="onb-act"><button class="btn block" id="conf-check">' + ic('check') + 'Tekshirish</button>' +
      '<button class="btn block plain" id="onb-back">Botga qaytish</button></div></div>';
    var box = document.getElementById('conf-qr'), note = document.getElementById('conf-note'), btn = document.getElementById('conf-check');
    var left = 0, busy = false;
    function stop() { if (confTimer) { clearInterval(confTimer); confTimer = null; } }
    function draw(d) {
      var svg = String((d && d.qr_svg) || '');
      var at = svg.indexOf('<svg');
      box.innerHTML = at >= 0 ? svg.slice(at) : '<p class="muted">QR olinmadi — «Tekshirish» ni bosing</p>';
      left = Math.max(10, (parseInt(d && d.expires_in, 10) || 60) - 15);
    }
    // Holatni tekshirish: tasdiqlangan bo'lsa kirish ochiladi, aks holda javobdagi yangi QR chiziladi
    function check(manual) {
      if (busy) return;
      busy = true;
      if (manual) { btn.disabled = true; btn.innerHTML = '<span class="spin sm"></span>Tekshirilmoqda…'; }
      login(true).then(function () { stop(); haptic('success'); return startCompany(); }, function (err) {
        busy = false;
        if (manual) { btn.disabled = false; btn.innerHTML = ic('check') + 'Tekshirish'; }
        if (!document.getElementById('conf-qr')) return;
        if (err.code === 'CONFIRM_REQUIRED') {
          draw(err.details || {});
          if (manual) { toast('Hali tasdiqlanmagan — kassirga QR ni ko\'rsating'); haptic('light'); }
        } else if (err.code === 'NOT_LINKED') { stop(); needPhone(err); }
        else if (err.code === 'ACCOUNT_BLOCKED') { stop(); fatal('alert', 'Hisob faol emas', err.message || '', 'Yopish', closeApp); }
        else { left = 10; note.textContent = err.message || 'Internet aloqasi yo\'q — qayta urinilmoqda'; }
      });
    }
    draw(det);
    btn.onclick = function () { check(true); };
    document.getElementById('onb-back').onclick = function () { stop(); closeApp(); };
    stop();
    confTimer = setInterval(function () {
      if (!document.getElementById('conf-qr')) { stop(); return; }
      if (document.hidden || busy) return;
      left -= 1;
      if (left <= 0) { note.textContent = 'Yangilanmoqda…'; check(false); return; }
      note.textContent = 'QR ' + left + ' soniyadan keyin yangilanadi';
    }, 1000);
  }

  function startCompany() {
    loadCart();
    S.cat = null; S.balance = null; S.addresses = null; S.favs = {};
    app.innerHTML = '<div id="view"></div><button class="cartbar" id="cartbar" aria-label="Savatga o\'tish"></button>' +
      '<div class="navfade" aria-hidden="true"></div>' +
      '<nav class="tabs" aria-label="Bo\'limlar"><span class="ind" aria-hidden="true"></span>' +
      tabBtn('shop', 'home', S.company.business_type === 'KITCHEN' ? 'Menyu' : 'Do\'kon') +
      tabBtn('categories', 'grid', 'Kategoriyalar') +
      tabBtn('cart', 'bag', 'Savat', '<span class="badge hide"></span>') +
      tabBtn('account', 'user', 'Hisobim') + '</nav>';
    drawBadge();
    return api('/mobile/companies/' + tid() + '/branches').then(function (d) {
      S.branches = d.branches || [];
      var saved = mem(branchKey());
      var ids = S.branches.map(function (b) { return b.id; });
      S.branchId = saved && ids.indexOf(saved) >= 0 ? saved : (d.default_branch_id || (ids[0] || null));
    }).catch(function () { S.branches = []; S.branchId = null; }).then(function () {
      // Sevimlilar soni yuqori panelda darhol to'g'ri ko'rinsin (fon so'rov; xatosi jim)
      api('/mobile/favorites?limit=300' + (S.branchId ? '&branch_id=' + S.branchId : '')).then(function (d) {
        (d.favorites || []).forEach(function (f) { if (f.tenant_id === tid()) S.favs[f.product_external_id] = 1; });
        syncFavBadges();
      }).catch(function () { /* sevimlilarsiz ham ishlaydi */ });
      var p = START_PAGE; START_PAGE = '';
      var m = /^order-(\d+)$/.exec(p);
      var cm = /^cat-(\d+)$/.exec(p);
      if (m) { S.tab = 'account'; S.stack = []; render(); push('order', function (v) { viewOrder(v, +m[1]); }); }
      else if (cm) { var cs = catState(); cs.mode = 'all'; cs.category = +cm[1]; show('shop'); }
      else if (p === 'orders') { show('account'); push('Buyurtmalar', viewOrders); }
      else if (p === 'account' || p === 'cart' || p === 'categories') show(p);
      else show('shop');
    });
  }
  function tabBtn(tab, icon, label, extra) {
    return '<button data-tab="' + tab + '"><span class="ti">' + ic(icon) + (extra || '') + '</span><span class="tl">' + esc(label) + '</span></button>';
  }
  function branchName(id) {
    for (var i = 0; i < S.branches.length; i++) if (S.branches[i].id === id) return S.branches[i].name;
    return '';
  }
  function setBranch(id) {
    S.branchId = id; mem(branchKey(), id); S.cat = null;
    toast('Do\'kon: ' + branchName(id));
  }

  // ---------------------------------------------------------------- tovar kartasi
  // Admin «Do'kon ilovasida ko'rinish» sozlamasi: server javobidagi `display` (qo'shimcha maydon).
  // Kalit yozilmagan / javob kelmagan bo'lsa — ko'rinadi (eski xatti-harakat).
  function showIn(where, key) {
    var part = S.display && S.display[where];
    return !part || part[key] !== false;
  }
  function applyDisplay(d) {
    if (!d || typeof d !== 'object') return;
    S.display = {
      card: d.card && typeof d.card === 'object' ? d.card : {},
      pdp: d.pdp && typeof d.pdp === 'object' ? d.pdp : {}
    };
  }
  function priceHtml(p, big) {
    if (!showIn('card', 'price')) return '';
    var sale = showIn('card', 'old_price') && p.old_price && p.old_price > p.price;
    var unit = isWeighted(p) && showIn('card', 'unit') ? '/kg' : '';
    return '<div class="price' + (sale ? ' sale' : '') + (big ? ' big' : '') + '"><b class="num">' + money(p.price) + '</b>' +
      '<span class="cur">so\'m' + unit + '</span>' +
      (sale ? '<s class="num">' + money(p.old_price) + '</s>' : '') + '</div>';
  }
  // Rasm ustidagi boshqaruv: savatda yo'q — dumaloq «+»; bor — «− miqdor +»
  function qtyCtl(p) {
    var q = qtyOf(p.external_id);
    if (!q) return '<button class="add" data-act="add" aria-label="Savatga qo\'shish">' + ic('plus') + '</button>';
    return '<div class="stp"><button data-act="dec" aria-label="Kamaytirish">' + ic('minus') + '</button><span class="num">' + qtyText(q) +
      (isWeighted(p) ? ' kg' : '') + '</span><button data-act="inc" aria-label="Ko\'paytirish">' + ic('plus') + '</button></div>';
  }
  function tagsHtml(p) {
    var out = '';
    if (showIn('card', 'old_price') && p.old_price && p.old_price > p.price) out += '<span class="tag">−' + Math.round((1 - p.price / p.old_price) * 100) + '%</span>';
    if (showIn('card', 'labels')) (p.labels || []).slice(0, 2).forEach(function (l) { out += '<span class="tag alt">' + esc(l) + '</span>'; });
    return out ? '<div class="tags">' + out + '</div>' : '';
  }
  function cardHtml(p, i) {
    // Karta surati: `thumb` — markazdan kesilgan kvadrat (oq hoshiyasiz),
    // shuning uchun `cover` bilan kartani to'liq qoplaydi. `image_url` —
    // 400×400 «card» varianti kesilmagan (shaffof hoshiya) — zaxira.
    // Admin «Do'kon ilovasida ko'rinish»da surat/narxni ham o'chirishi mumkin.
    var img = showIn('card', 'image') ? (p.thumb_url || p.image_large_url || p.image_url) : null;
    var facts = showIn('card', 'highlights') ? (p.highlights || []).slice(0, 2).join(' · ') : '';
    var fav = '<button class="fav' + (S.favs[p.external_id] ? ' on' : '') + '" data-act="fav" aria-label="Sevimli">' + ic('heart') + '</button>';
    if (!showIn('card', 'image')) {
      // Suratsiz karta: rasm o'rniga ixcham yuqori qator (sevimli + savat), keyin matn.
      return '<article class="pc noimg" data-i="' + i + '">' +
        '<div class="pinfo" data-act="open">' +
          '<div class="pc-top">' + fav + '<div class="qty">' + qtyCtl(p) + '</div></div>' +
          tagsHtml(p) +
          (showIn('card', 'brand') && p.brand_name ? '<div class="br">' + esc(p.brand_name) + '</div>' : '') +
          priceHtml(p) + '<div class="nm">' + esc(p.name) + '</div>' +
          (facts ? '<div class="hl">' + esc(facts) + '</div>' : '') +
        '</div></article>';
    }
    return '<article class="pc" data-i="' + i + '">' +
      '<div class="pic' + (img ? '' : ' empty') + '" data-act="open">' + (img ? '<img loading="lazy" alt="" src="' + esc(img) + '">' : ic('image')) +
      tagsHtml(p) + fav + '<div class="qty">' + qtyCtl(p) + '</div></div>' +
      '<div class="pinfo" data-act="open">' +
        (showIn('card', 'brand') && p.brand_name ? '<div class="br">' + esc(p.brand_name) + '</div>' : '') +
        priceHtml(p) + '<div class="nm">' + esc(p.name) + '</div>' +
        (facts ? '<div class="hl">' + esc(facts) + '</div>' : '') +
      '</div></article>';
  }
  function skeleton(n) {
    var out = '';
    for (var i = 0; i < n; i++) out += '<div class="skc"><div class="sk sq"></div><div class="sk l1"></div><div class="sk l2"></div></div>';
    return out;
  }
  function refreshCard(card, p) {
    var q = card.querySelector('.qty');
    if (q) q.innerHTML = qtyCtl(p);
    var fav = card.querySelector('.fav');
    if (fav) fav.classList.toggle('on', !!S.favs[p.external_id]);
  }
  // Tovar kartalari bilan ishlash (katalog, tavsiyalar, sevimlilar) — `items` ro'yxatidan indeks bo'yicha
  function bindCards(root, items) {
    on(root, '.pc [data-act]', 'click', function (e, el) {
      e.stopPropagation();
      var card = el.closest('.pc');
      var p = items()[+card.getAttribute('data-i')];
      if (!p) return;
      var act = el.getAttribute('data-act');
      if (act === 'open') { openProduct(p, function () { refreshCard(card, p); }); return; }
      if (act === 'fav') { toggleFav(p, function () { refreshCard(card, p); }); return; }
      var q = qtyOf(p.external_id), st = stepOf(p);
      if (act === 'add') { setQty(p, st); haptic('light'); }
      else if (act === 'inc') { setQty(p, q + st); haptic('light'); }
      else if (act === 'dec') { setQty(p, q - st); haptic('light'); }
      refreshCard(card, p);
    });
  }
  function toggleFav(p, done) {
    api('/mobile/favorites/toggle', { method: 'POST', body: { tenant_id: tid(), product_external_id: p.external_id } }).then(function (d) {
      if (d.favorite) S.favs[p.external_id] = 1; else delete S.favs[p.external_id];
      syncFavBadges();
      haptic('light');
      toast(d.favorite ? 'Sevimlilarga qo\'shildi' : 'Sevimlilardan olib tashlandi');
      if (done) done();
    }).catch(function (e) { toast(e.message); });
  }
  // ---------------------------------------------------------------- tovar sahifasi (PDP)
  function picsFrom(list, fallback) {
    var arr = (list || []).map(function (i) { return i && (i.image_large_url || i.image_url || i.thumb_url); }).filter(Boolean);
    if (!arr.length && fallback) {
      var one = fallback.image_large_url || fallback.image_url || fallback.thumb_url;
      if (one) arr = [one];
    }
    return arr.filter(function (u, i) { return arr.indexOf(u) === i; });
  }
  function productPics(p) { return picsFrom(p.images, p); }

  // ---------------------------------------------------------------- PDP: modellar va ranglar
  // [mx-color-filter:start] — sof funksiyalar (Node testi: tests/test_shop_miniapp.py)
  function colorKey(name) { return String(name == null ? '' : name).trim().toLowerCase(); }
  function pictureUrl(img) { return (img && (img.image_large_url || img.image_url || img.thumb_url)) || ''; }
  // Rasmning ranglari ichidan tanlangan rangga mos suratlar (tartib saqlanadi, takror yo'q)
  function picsForColor(images, colorName) {
    if (!colorName) return [];
    var wanted = colorKey(colorName), out = [];
    (images || []).forEach(function (img) {
      var names = (img && img.colors) || [];
      for (var i = 0; i < names.length; i++) {
        if (colorKey(names[i]) !== wanted) continue;
        var u = pictureUrl(img);
        if (u && out.indexOf(u) < 0) out.push(u);
        break;
      }
    });
    return out;
  }
  // Surat qaysi rangga tegishli (birinchi rang) — galereya varaqlanganda ko'rsatish uchun
  function colorOfPicture(images, url) {
    if (!url) return '';
    var found = '';
    (images || []).forEach(function (img) {
      if (found || pictureUrl(img) !== url) return;
      var names = (img && img.colors) || [];
      for (var i = 0; i < names.length; i++) {
        if (colorKey(names[i])) { found = String(names[i]).trim(); return; }
      }
    });
    return found;
  }
  // Rang chiplari: server `color_variants` (hex bilan) + rasmlardagi qolgan ranglar
  function colorList(variants, images) {
    var out = [], seen = {};
    function add(name, hex) {
      name = String(name == null ? '' : name).trim();
      var key = colorKey(name);
      if (!name || seen[key]) return;
      seen[key] = 1;
      out.push({ name: name, hex: hex || '' });
    }
    (variants || []).forEach(function (v) { if (v) add(v.name, v.hex); });
    (images || []).forEach(function (img) {
      ((img && img.colors) || []).forEach(function (name) { add(name, ''); });
    });
    return out;
  }
  // [mx-color-filter:end]

  function productThumb(p) {
    var u = p && (p.thumb_url || p.image_url);
    if (u) return u;
    var first = p && (p.images || [])[0];
    return pictureUrl(first);
  }
  function modelThumb(m) {
    var imgs = (m && m.images) || [];
    var u = imgs.length ? pictureUrl(imgs[0]) : '';
    return u || (m && (m.thumb_url || m.image_url)) || '';
  }
  function modelMeta(m) {
    if (m && m.stock != null) return m.stock > 0 ? qtyText(m.stock) + ' dona' : 'Tugagan';
    var n = (m && m.colors || []).length;
    return n ? n + ' rang' : '';
  }

  // Model tanlagich — Uzum uslubida: suratli kartalar, gorizontal skroll; «Barchasi» — tovar surati.
  function pdpModels(models, selected, product) {
    if (!models || !models.length) return '';
    var selName = selected == null ? 'Barchasi'
      : ((models[selected] && models[selected].name) || 'Model');
    var all = productThumb(product);
    var html = '<section class="pdp-models" id="pdp-models">' +
      '<div class="pdp-pick-h"><span>Model</span><b>' + esc(selName) + '</b></div>' +
      '<div class="pdp-models-row" role="group" aria-label="Model">' +
      '<button type="button" class="pdp-model pdp-mtile' + (selected == null ? ' on' : '') +
        '" data-m="" aria-pressed="' + (selected == null ? 'true' : 'false') + '">' +
        '<span class="mt-img' + (all ? '' : ' no') + '">' +
          (all ? '<img alt="" loading="lazy" src="' + esc(all) + '">' : ic('image')) +
        '</span><span class="mt-txt"><b class="mt-nm">Barchasi</b><small>hamma modellar</small></span></button>';
    models.forEach(function (m, i) {
      var on = selected === i, u = modelThumb(m), meta = modelMeta(m);
      html += '<button type="button" class="pdp-model pdp-mtile' + (on ? ' on' : '') + '" data-m="' + i +
        '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="mt-img' + (u ? '' : ' no') + '">' +
          (u ? '<img alt="" loading="lazy" src="' + esc(u) + '">' : ic('image')) +
        '</span><span class="mt-txt"><b class="mt-nm">' + esc(m.name || ('Model ' + (i + 1))) + '</b>' +
        (meta ? '<small>' + esc(meta) + '</small>' : '') + '</span></button>';
    });
    return html + '</div></section>';
  }
  function pdpModelMeta(sel) {
    if (!sel) return '';
    var bits = [];
    if (sel.stock != null) {
      bits.push(sel.stock > 0 ? 'Mavjud: ' + esc(qtyText(sel.stock)) + ' dona' : 'Tugagan');
    }
    return bits.length ? '<div class="pdp-mmeta">' + bits.join('<span>·</span>') + '</div>' : '';
  }
  function pdpDescriptions(short, html) {
    var out = '';
    if (short) out += '<p class="pdp-sub">' + esc(short) + '</p>';
    if (html) out += '<details class="pdp-full"><summary>Batafsil tavsif</summary><div class="pdp-html">' + html + '</div></details>';
    return out;
  }
  function bindModels(v, p, loaded) {
    var chips = v.querySelectorAll('.pdp-model');
    for (var i = 0; i < chips.length; i++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          var raw = btn.getAttribute('data-m');
          var wasOn = btn.classList.contains('on');
          var idx = (raw === '' || wasOn) ? null : +raw;
          viewProduct(v, p, { loaded: loaded, modelIndex: idx });
          haptic('light');
        });
      })(chips[i]);
    }
  }
  // Rang chiplari: tanlanganda galereya faqat shu rangning suratlariga filtrlanadi.
  // Qayta bosilsa — filtr tozalanadi (barcha suratlar).
  function pdpColors(colors, active) {
    if (!colors || colors.length < 2) return '';
    var on = colorKey(active), label = '';
    for (var i = 0; i < colors.length; i++) {
      if (colorKey(colors[i].name) === on) { label = colors[i].name; break; }
    }
    return '<div class="pdp-colors-wrap" id="pdp-colors-wrap">' +
      '<div class="pdp-pick-h"><span>Rang</span><b data-color-name>' + esc(label || 'Barchasi') + '</b></div>' +
      '<div class="pdp-colors" role="group" aria-label="Rang">' +
      colors.map(function (c) {
        var isOn = !!on && colorKey(c.name) === on;
        var dot = c.hex ? ' style="--sw:' + esc(c.hex) + '"' : '';
        return '<button type="button" class="pdp-color' + (isOn ? ' on' : '') + '" data-color="' + esc(c.name) +
          '" aria-pressed="' + (isOn ? 'true' : 'false') + '">' +
          '<i aria-hidden="true"' + dot + '></i><span>' + esc(c.name) + '</span></button>';
      }).join('') + '</div></div>';
  }
  function bindColors(v, ctx) {
    var chips = v.querySelectorAll('.pdp-color');
    for (var i = 0; i < chips.length; i++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          if (ctx && ctx.setColor) ctx.setColor(btn.getAttribute('data-color'));
          haptic('light');
        });
      })(chips[i]);
    }
  }

  function openProduct(p) {
    var needDetail = p.has_models || p.has_description;
    push(p.name || 'Tovar', function (v) {
      if (!needDetail) { viewProduct(v, p); return; }
      v.innerHTML = '<div class="pdp-top">' +
          '<button type="button" class="pdp-back" data-nav="back" aria-label="Orqaga">' + ic('chevL') + '</button>' +
          '<span class="pdp-cat">Tovar</span></div>' +
        '<div class="pdp-boot"><span class="spin"></span></div>';
      api('/telegram/shop/products?tenant_id=' + tid() + '&codes=' + encodeURIComponent(p.external_id) +
          (S.branchId ? '&branch_id=' + S.branchId : '')).then(function (d) {
        applyDisplay(d.display);
        var full = (d.products || [])[0];
        viewProduct(v, full || p, { loaded: !!full });
      }).catch(function () { viewProduct(v, p); });
    });
  }

  function pdpGallery(pics, allowMany) {
    if (!pics.length) return '<div class="pdp-gal-wrap"><div class="pdp-noimg">' + ic('image') + '</div></div>';
    var many = !!allowMany && pics.length > 1;
    if (!many) pics = pics.slice(0, 1);       // galereya o'chirilgan — faqat asosiy surat
    var html = '<div class="pdp-gal-wrap"><div class="pdp-gal" id="pdp-gal">' +
      pics.map(function (u, i) { return '<img alt="" data-idx="' + i + '"' + (i ? ' loading="lazy"' : '') + ' src="' + esc(u) + '">'; }).join('') +
      '</div><button type="button" class="pdp-zoom-btn" id="pdp-zoom-btn" aria-label="Kattalashtirish">' + ic('zoomIn') + '</button>' +
      (many ? '<div class="pdp-dots" id="pdp-dots">' + pics.map(function (u, i) {
        return '<i' + (i ? '' : ' class="on"') + '></i>'; }).join('') + '</div>' : '') + '</div>';
    if (many) html += '<div class="pdp-thumbs" id="pdp-thumbs">' + pics.map(function (u, i) {
      return '<button type="button" data-i="' + i + '" class="' + (i ? '' : 'on') + '" aria-label="Rasm ' + (i + 1) + '"><img alt="" loading="lazy" src="' +
        esc(u) + '"></button>';
    }).join('') + '</div>';
    return html;
  }

  // Tovar suratini to'liq ekranda kattalashtirib ko'rish (pinch-to-zoom, 2× bosish, g'ildirak, surish va varaqlash)
  function openLightbox(pics, startIdx) {
    if (!pics || !pics.length) return;
    var old = document.getElementById('mx-lightbox');
    if (old) old.remove();
    var idx = Math.max(0, Math.min(startIdx || 0, pics.length - 1));
    var scale = 1, tx = 0, ty = 0;
    var MIN_S = 1, MAX_S = 4;

    var el = document.createElement('div');
    el.id = 'mx-lightbox';
    el.className = 'lb';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-modal', 'true');
    el.setAttribute('aria-label', 'Suratni kattalashtirish');
    el.innerHTML =
      '<div class="lb-top">' +
        '<div class="lb-pill"><span class="lb-count" id="lb-count"></span></div>' +
        '<div class="lb-pill">' +
          '<button type="button" class="lb-btn" data-lb="out" aria-label="Kichiklashtirish">' + ic('zoomOut') + '</button>' +
          '<button type="button" class="lb-zoom-pct" data-lb="reset" id="lb-pct" aria-label="Asl o\'lcham">100%</button>' +
          '<button type="button" class="lb-btn" data-lb="in" aria-label="Kattalashtirish">' + ic('zoomIn') + '</button>' +
          '<button type="button" class="lb-btn" data-lb="close" aria-label="Yopish">' + ic('x') + '</button>' +
        '</div>' +
      '</div>' +
      '<div class="lb-stage" id="lb-stage">' +
        (pics.length > 1 ? '<button type="button" class="lb-nav prev" data-lb="prev" aria-label="Oldingi">' + ic('chevL') + '</button>' : '') +
        '<img class="lb-img" id="lb-img" alt="" draggable="false">' +
        (pics.length > 1 ? '<button type="button" class="lb-nav next" data-lb="next" aria-label="Keyingi">' + ic('chevR') + '</button>' : '') +
      '</div>' +
      '<div class="lb-hint" id="lb-hint">Ikki marta bosing yoki ikki barmoq bilan yaqinlashtiring</div>' +
      (pics.length > 1 ? '<div class="lb-thumbs" id="lb-thumbs">' + pics.map(function (u, i) {
        return '<button type="button" data-i="' + i + '" aria-label="Rasm ' + (i + 1) + '"><img alt="" src="' + esc(u) + '"></button>';
      }).join('') + '</div>' : '');

    document.body.appendChild(el);
    var prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    var imgEl = el.querySelector('#lb-img');
    var stage = el.querySelector('#lb-stage');
    var countEl = el.querySelector('#lb-count');
    var pctEl = el.querySelector('#lb-pct');
    var prevBtn = el.querySelector('[data-lb="prev"]');
    var nextBtn = el.querySelector('[data-lb="next"]');
    var thBtns = el.querySelectorAll('#lb-thumbs button');
    var hintEl = el.querySelector('#lb-hint');
    var hintTimer = setTimeout(function () { if (hintEl) hintEl.classList.add('fade'); }, 2600);

    function clampPan() {
      if (scale <= 1.01) { tx = 0; ty = 0; return; }
      var rect = stage.getBoundingClientRect();
      var maxX = (rect.width * (scale - 1)) / 2;
      var maxY = (rect.height * (scale - 1)) / 2;
      tx = Math.max(-maxX, Math.min(maxX, tx));
      ty = Math.max(-maxY, Math.min(maxY, ty));
    }
    function apply(dragging) {
      clampPan();
      imgEl.classList.toggle('drag', !!dragging);
      imgEl.style.transform = 'translate3d(' + tx.toFixed(1) + 'px,' + ty.toFixed(1) + 'px,0) scale(' + scale.toFixed(3) + ')';
      if (pctEl) pctEl.textContent = Math.round(scale * 100) + '%';
    }
    function setZoom(next, cx, cy, dragging) {
      var prev = scale;
      scale = Math.max(MIN_S, Math.min(MAX_S, next));
      if (scale <= 1.01) { scale = 1; tx = 0; ty = 0; }
      else if (cx != null && cy != null && prev !== scale) {
        var r = stage.getBoundingClientRect();
        var ox = cx - (r.left + r.width / 2);
        var oy = cy - (r.top + r.height / 2);
        var ratio = scale / prev;
        tx = ox - (ox - tx) * ratio;
        ty = oy - (oy - ty) * ratio;
      }
      apply(dragging);
    }
    function go(i) {
      idx = Math.max(0, Math.min(pics.length - 1, i));
      scale = 1; tx = 0; ty = 0;
      imgEl.src = pics[idx];
      if (countEl) countEl.textContent = (idx + 1) + ' / ' + pics.length;
      if (prevBtn) prevBtn.classList.toggle('off', idx === 0);
      if (nextBtn) nextBtn.classList.toggle('off', idx === pics.length - 1);
      for (var k = 0; k < thBtns.length; k++) thBtns[k].classList.toggle('on', k === idx);
      apply(false);
    }
    function close() {
      clearTimeout(hintTimer);
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = prevOverflow;
      el.classList.remove('in');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 200);
    }
    function onKey(e) {
      if (e.key === 'Escape') close();
      else if (e.key === 'ArrowLeft' && idx > 0) go(idx - 1);
      else if (e.key === 'ArrowRight' && idx < pics.length - 1) go(idx + 1);
      else if (e.key === '+' || e.key === '=') setZoom(scale + 0.5);
      else if (e.key === '-') setZoom(scale - 0.5);
      else if (e.key === '0') setZoom(1);
    }
    document.addEventListener('keydown', onKey);

    el.addEventListener('click', function (e) {
      var act = e.target.closest && e.target.closest('[data-lb]');
      if (act) {
        var k = act.getAttribute('data-lb');
        if (k === 'close') close();
        else if (k === 'in') setZoom(scale + 0.6);
        else if (k === 'out') setZoom(scale - 0.6);
        else if (k === 'reset') setZoom(scale > 1.05 ? 1 : 2.2);
        else if (k === 'prev' && idx > 0) go(idx - 1);
        else if (k === 'next' && idx < pics.length - 1) go(idx + 1);
        haptic('light');
        return;
      }
      var th = e.target.closest && e.target.closest('#lb-thumbs button');
      if (th) { go(+th.getAttribute('data-i')); haptic('light'); return; }
      if (e.target === stage && scale <= 1.01) close();
    });

    // Sichqoncha g'ildiragi bilan zoom
    stage.addEventListener('wheel', function (e) {
      e.preventDefault();
      var delta = e.deltaY < 0 ? 0.35 : -0.35;
      setZoom(scale + delta, e.clientX, e.clientY, true);
    }, { passive: false });

    // Ikki marta bosish (desktop)
    imgEl.addEventListener('dblclick', function (e) {
      e.preventDefault();
      setZoom(scale > 1.1 ? 1 : 2.5, e.clientX, e.clientY, false);
    });

    // Sichqoncha bilan surish (kattalashtirilgan holatda)
    var mDrag = false, mx = 0, my = 0;
    imgEl.addEventListener('mousedown', function (e) {
      if (scale <= 1.01) return;
      e.preventDefault();
      mDrag = true; mx = e.clientX; my = e.clientY;
    });
    window.addEventListener('mousemove', function (e) {
      if (!mDrag) return;
      tx += e.clientX - mx; ty += e.clientY - my;
      mx = e.clientX; my = e.clientY;
      apply(true);
    });
    window.addEventListener('mouseup', function () { mDrag = false; });

    // Sensorli: ikki barmoq (pinch-to-zoom), bir barmoq (pan / swipe / pastga yopish), ikki marta teginish
    var pinchDist = 0, pinchScale = 1, lastTap = 0;
    var tStartX = 0, tStartY = 0, tLastX = 0, tLastY = 0, tMoved = false, tSwipe = false;
    function dist(ts) {
      var dx = ts[0].clientX - ts[1].clientX, dy = ts[0].clientY - ts[1].clientY;
      return Math.sqrt(dx * dx + dy * dy);
    }
    stage.addEventListener('touchstart', function (e) {
      if (e.touches.length === 2) {
        pinchDist = dist(e.touches); pinchScale = scale; tSwipe = false;
      } else if (e.touches.length === 1) {
        tStartX = tLastX = e.touches[0].clientX;
        tStartY = tLastY = e.touches[0].clientY;
        tMoved = false; tSwipe = (scale <= 1.01);
      }
    }, { passive: true });
    stage.addEventListener('touchmove', function (e) {
      if (e.touches.length === 2 && pinchDist > 0) {
        e.preventDefault();
        var d = dist(e.touches);
        var cx = (e.touches[0].clientX + e.touches[1].clientX) / 2;
        var cy = (e.touches[0].clientY + e.touches[1].clientY) / 2;
        setZoom(pinchScale * (d / pinchDist), cx, cy, true);
        tMoved = true;
      } else if (e.touches.length === 1) {
        var nx = e.touches[0].clientX, ny = e.touches[0].clientY;
        if (Math.abs(nx - tStartX) > 6 || Math.abs(ny - tStartY) > 6) tMoved = true;
        if (scale > 1.01) {
          e.preventDefault();
          tx += nx - tLastX; ty += ny - tLastY;
          tLastX = nx; tLastY = ny;
          apply(true);
        }
      }
    }, { passive: false });
    stage.addEventListener('touchend', function (e) {
      if (e.touches.length < 2) pinchDist = 0;
      if (e.touches.length === 0) {
        if (!tMoved) {
          var now = Date.now();
          if (now - lastTap < 280) {
            setZoom(scale > 1.1 ? 1 : 2.5, tStartX, tStartY, false);
            lastTap = 0;
          } else lastTap = now;
        } else if (tSwipe && scale <= 1.01 && e.changedTouches && e.changedTouches[0]) {
          var dx = e.changedTouches[0].clientX - tStartX;
          var dy = e.changedTouches[0].clientY - tStartY;
          if (Math.abs(dx) > 52 && Math.abs(dx) > Math.abs(dy)) {
            if (dx < 0 && idx < pics.length - 1) go(idx + 1);
            else if (dx > 0 && idx > 0) go(idx - 1);
          } else if (dy > 90 && Math.abs(dy) > Math.abs(dx)) {
            close();
          }
        }
      }
    }, { passive: true });

    go(idx);
    requestAnimationFrame(function () { el.classList.add('in'); });
  }

  // Rasm tasmasi: barmoq bilan varaqlash; nuqtalar va kichik rasmlar joriy rasmni ko'rsatadi (bosilsa — o'sha rasmga).
  // Rasmga yoki kattalashtirish tugmasiga bosilsa — to'liq ekranli zoom oynasi ochiladi.
  // Rang tanlovi alohida: chip bosilsa galereya filtrlanadi (pdpColors/bindColors).
  function bindGallery(v) {
    var gal = v.querySelector('#pdp-gal');
    if (!gal) return;
    var dots = v.querySelectorAll('#pdp-dots i'), thumbs = v.querySelectorAll('#pdp-thumbs button');
    var imgs = gal.querySelectorAll('img');
    var zoomBtn = v.querySelector('#pdp-zoom-btn');
    var picUrls = [];
    for (var p = 0; p < imgs.length; p++) picUrls.push(imgs[p].getAttribute('src'));
    var lock = false;
    function at() { return Math.round(gal.scrollLeft / Math.max(1, gal.clientWidth)); }
    function mark(i) {
      for (var k = 0; k < dots.length; k++) dots[k].classList.toggle('on', k === i);
      for (var j = 0; j < thumbs.length; j++) thumbs[j].classList.toggle('on', j === i);
    }
    gal.addEventListener('scroll', function () { if (!lock) mark(at()); }, { passive: true });
    for (var i = 0; i < thumbs.length; i++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          var k = +btn.getAttribute('data-i');
          lock = true;
          try { gal.scrollTo({ left: k * gal.clientWidth, behavior: 'smooth' }); } catch (e) { gal.scrollLeft = k * gal.clientWidth; }
          mark(k);
          setTimeout(function () { lock = false; mark(at()); }, 340);
        });
      })(thumbs[i]);
    }
    for (var m = 0; m < imgs.length; m++) {
      (function (im, k) {
        im.addEventListener('click', function () { openLightbox(picUrls, k); haptic('light'); });
      })(imgs[m], m);
    }
    if (zoomBtn) {
      zoomBtn.addEventListener('click', function () { openLightbox(picUrls, at()); haptic('light'); });
    }
  }
  function pdpPrice(p) {
    if (!showIn('pdp', 'price')) return '';
    var sale = showIn('pdp', 'old_price') && p.old_price && p.old_price > p.price;
    return '<div class="pdp-price"><b class="num">' + money(p.price) + '</b><span class="cur">so\'m</span>' +
      (sale ? '<s class="num">' + money(p.old_price) + '</s><span class="off">−' + Math.round((1 - p.price / p.old_price) * 100) + '%</span>' : '') +
      (showIn('pdp', 'unit') ? '<span class="unit">/ ' + esc(unitOf(p)) + '</span>' : '') + '</div>';
  }
  function pdpTags(p) {
    if (!showIn('pdp', 'labels')) return '';
    var out = '';
    (p.labels || []).forEach(function (l) { out += '<span class="tag alt">' + esc(l) + '</span>'; });
    return out ? '<div class="tags pdp-tags">' + out + '</div>' : '';
  }
  function pdpFacts(p) {
    if (!showIn('pdp', 'highlights')) return '';
    var list = p.highlights || [];
    if (!list.length) return '';
    return '<div class="pdp-facts">' + list.map(function (f) { return '<span>' + esc(f) + '</span>'; }).join('') + '</div>';
  }
  // Tavsiflar: server guruhlab, ko'rsatishga tayyor qatorlar bilan yuboradi ({"label","value","group"})
  function drawSpecs(box, list) {
    if (!box) return;
    if (!list || !list.length) { box.innerHTML = ''; return; }
    var order = [], by = {};
    list.forEach(function (s) {
      var g = s.group || 'Ma\'lumotlar';
      if (!by[g]) { by[g] = []; order.push(g); }
      by[g].push(s);
    });
    box.innerHTML = order.map(function (g) {
      return '<div class="pdp-group"><h2>' + esc(g) + '</h2><dl>' + by[g].map(function (s) {
        return '<div class="row"><dt>' + esc(s.label) + '</dt><dd>' + esc(s.value) + '</dd></div>';
      }).join('') + '</dl></div>';
    }).join('');
  }
  function viewProduct(v, p, opts) {
    opts = opts || {};
    app.classList.add('pdp');
    var models = p.models || [];
    var selIndex = (opts.modelIndex == null ? null : opts.modelIndex);
    var sel = (selIndex != null && models[selIndex]) ? models[selIndex] : null;
    var modelImages = sel ? (sel.images || []) : (p.images || []);
    var basePics = picsFrom(modelImages, sel || p);
    var colorChoices = colorList(sel ? (sel.color_variants || []) : (p.color_variants || []), modelImages);
    var activeColor = opts.color || null;
    if (activeColor && !colorChoices.some(function (c) { return colorKey(c.name) === colorKey(activeColor); })) activeColor = null;
    var colorPics = activeColor ? picsForColor(modelImages, activeColor) : [];
    var pics = colorPics.length ? colorPics : basePics;
    var galleryMany = showIn('pdp', 'gallery');
    var specRows = sel ? sel.specs : p.specs;
    var shortDesc = (sel && sel.description) || p.description || '';
    var fullHtml = (sel && sel.description_html) || p.description_html || '';
    var w = isWeighted(p), q = qtyOf(p.external_id);
    var brand = showIn('pdp', 'brand') && p.brand_name;
    var eyebrow = brand ? p.brand_name : (p.category_name || 'Tovar');
    v.innerHTML = '<div class="pdp-top">' +
        '<button type="button" class="pdp-back" data-nav="back" aria-label="Orqaga">' + ic('chevL') + '</button>' +
        '<span class="pdp-cat">' + esc(eyebrow) + '</span>' +
        '<button type="button" class="pdp-fav' + (S.favs[p.external_id] ? ' on' : '') + '" aria-label="Sevimli">' + ic('heart') + '</button>' +
      '</div>' + (showIn('pdp', 'image') ? '<div id="pdp-media">' + pdpGallery(pics, galleryMany) + '</div>' : '') +
      '<main class="pdp-main">' +
        (brand ? '<div class="pdp-brand">' + (p.brand_image_url ? '<img class="pdp-blogo" alt="" src="' + esc(p.brand_image_url) + '">' : '') + '<span>' + esc(p.brand_name) + '</span></div>' : '') +
        '<h1 class="pdp-name">' + esc(p.name) + '</h1>' +
        pdpModels(models, selIndex, p) + pdpModelMeta(sel) +
        (showIn('pdp', 'image') ? pdpColors(colorChoices, activeColor) : '') + pdpPrice(p) + pdpTags(p) + pdpFacts(sel && sel.highlights ? sel : p) +
        (w ? '<div class="pdp-qty"><input type="number" inputmode="decimal" min="0.1" step="0.1" id="pdp-qty" aria-label="Miqdor" placeholder="Miqdor"><span>kg</span></div>' : '') +
        (showIn('pdp', 'specs') ? '<section class="pdp-specs" id="pdp-specs">' +
          ((specRows && specRows.length) || opts.loaded ? '' : '<div class="pdp-specs-empty">Ma\'lumotlar yuklanmoqda…</div>') +
          '</section>' : '') +
        pdpDescriptions(shortDesc, fullHtml) +
        (showIn('pdp', 'note') ? '<p class="pdp-note">Narx va mavjudlik tanlangan do\'kon bo\'yicha. Kassada to\'lov QR-kod orqali tasdiqlanadi.</p>' : '') +
      '</main>' +
      '<div class="pdp-cta" id="pdp-cta"></div>';
    bindGallery(v);
    if (showIn('pdp', 'image')) {
      bindColors(v, { setColor: function (name) {
        var key = colorKey(name);
        activeColor = (key && key === colorKey(activeColor)) ? null : name;
        var filtered = activeColor ? picsForColor(modelImages, activeColor) : [];
        var use = filtered.length ? filtered : basePics;
        var media = v.querySelector('#pdp-media');
        if (media) {
          media.innerHTML = pdpGallery(use, galleryMany);
          bindGallery(v);
        }
        var label = v.querySelector('[data-color-name]');
        if (label) label.textContent = activeColor || 'Barchasi';
        var chips = v.querySelectorAll('.pdp-color');
        for (var ci = 0; ci < chips.length; ci++) {
          var on = !!activeColor && colorKey(chips[ci].getAttribute('data-color')) === colorKey(activeColor);
          chips[ci].classList.toggle('on', on);
          chips[ci].setAttribute('aria-pressed', on ? 'true' : 'false');
        }
        haptic('light');
      } });
    }
    bindModels(v, p, !!opts.loaded);
    var specBox = v.querySelector('#pdp-specs');
    if (specBox && specRows && specRows.length) drawSpecs(specBox, specRows);
    var favBtn = v.querySelector('.pdp-fav');
    favBtn.onclick = function () { toggleFav(p, function () { favBtn.classList.toggle('on', !!S.favs[p.external_id]); }); };

    // Pastdagi panel: savatdagi soni (0 bo'lsa — 1 taklif qilinadi), «Savatga qo'shish» / «Tayyor · sum»
    var cta = v.querySelector('#pdp-cta');
    function sumOf(qt) { return money(Math.round((Number(p.price) || 0) * qt * 1000) / 1000); }
    function drawCta() {
      var q2 = qtyOf(p.external_id);
      var paid = q2 ? (showIn('pdp', 'price')
        ? 'Tayyor · <span class="sum num">' + sumOf(q2) + '</span> so\'m'
        : 'Savatda · ' + qtyText(q2) + (w ? ' kg' : '')) : 'Savatga qo\'shish';
      cta.innerHTML = '<div class="stp"><button type="button" data-act="dec" aria-label="Kamaytirish">' + ic('minus') + '</button>' +
        '<span class="num">' + (q2 ? qtyText(q2) + (w ? ' kg' : '') : '1') + '</span>' +
        '<button type="button" data-act="inc" aria-label="Ko\'paytirish">' + ic('plus') + '</button></div>' +
        '<button type="button" class="btn" data-act="add">' + ic('bag') + paid + '</button>';
      var inp = v.querySelector('#pdp-qty');
      if (inp && document.activeElement !== inp) inp.value = q2 ? String(q2) : '';
    }
    drawCta();
    on(cta, '[data-act]', 'click', function (e, el) {
      var a = el.getAttribute('data-act'), st = stepOf(p), q2 = qtyOf(p.external_id);
      if (a === 'inc') { setQty(p, (q2 || 0) + st); haptic('light'); }
      else if (a === 'dec') { setQty(p, Math.max(0, (q2 || 0) - st)); haptic('light'); }
      else if (a === 'add') {
        setQty(p, (q2 || 0) + st);
        haptic('ok');
        toast('Savatga qo\'shildi');
      }
      drawCta();
    });
    var inp = v.querySelector('#pdp-qty');
    if (inp) inp.addEventListener('input', function () {
      var val = parseFloat(String(inp.value).replace(',', '.'));
      setQty(p, val > 0 ? round3(val) : 0);
      drawCta();
    });

    // To'liq ma'lumotlar (brend, kafolat, o'lcham, ishlab chiqarilgan davlat, material…) — bitta so'rov.
    // "Batafsil ma'lumotlar" o'chirilgan bo'lsa so'rov ham yuborilmaydi (keraksiz trafik yo'q).
    if (!opts.loaded && showIn('pdp', 'specs')) {
      api('/telegram/shop/products?tenant_id=' + tid() + '&codes=' + encodeURIComponent(p.external_id) +
          (S.branchId ? '&branch_id=' + S.branchId : '')).then(function (d) {
        applyDisplay(d.display);
        var full = (d.products || [])[0], box = document.getElementById('pdp-specs');
        if (!box || !full) return;
        if (!showIn('pdp', 'specs')) { box.innerHTML = ''; return; }
        drawSpecs(box, full.specs);
      }).catch(function () {
        var box = document.getElementById('pdp-specs');
        if (box) box.innerHTML = '';
      });
    }
  }

  // ---------------------------------------------------------------- Do'kon (katalog)
  function catState() {
    if (!S.cat || S.cat.tid !== tid() || S.cat.branch !== S.branchId) {
      S.cat = { tid: tid(), branch: S.branchId, q: '', category: null, mode: 'all', items: [], lastId: null, hasMore: true,
                loading: false, categories: [], banners: null, err: null };
    }
    return S.cat;
  }
  function normFav(f) {
    return { external_id: f.product_external_id, name: f.name, unit: f.unit, price: f.price, old_price: f.old_price,
             image_url: f.image_url, image_large_url: f.image_large_url, thumb_url: f.thumb_url, images: f.images || [],
             color_variants: f.color_variants || [], has_models: !!f.has_models, has_description: !!f.has_description,
             labels: [], brand_name: f.brand_name || null, highlights: f.highlights || [] };
  }
  // Kategoriyalar: minimalistik ro'yxat (list) — rasm, ikonka, pastel fon va mahsulot soni bilan.
  function viewCategories(v) {
    v.innerHTML = pageHead('Kategoriyalar', '', {sub: 'Bo\'limlar bo\'yicha tanlang'}) +
      '<div class="catlist" id="catlist">' + skeleton(4) + '</div>';
    var c = catState();
    function draw() {
      var box = v.querySelector('#catlist');
      if (!box) return;
      var byId = {};
      c.categories.forEach(function (k) { byId[k.id] = k.name; });
      var quick = '<div class="catlist-card">' +
        '<button class="catrow" data-cat="" style="--i:0"><span class="cim all">' + ic('grid') + '</span>' +
          '<span class="cinfo"><span class="cn">Barcha tovarlar</span><span class="cs">To\'liq katalog</span></span>' +
          '<span class="cgo">' + ic('chevR') + '</span></button>' +
        '<button class="catrow" data-cat="sale" style="--i:1"><span class="cim all">' + ic('flame') + '</span>' +
          '<span class="cinfo"><span class="cn">Chegirmalar</span><span class="cs">Aksiya va maxsus narxlar</span></span>' +
          '<span class="cgo">' + ic('chevR') + '</span></button>' +
        '</div>';
      var rows = '';
      c.categories.forEach(function (k, i) {
        var tone = k.color ? ' style="--i:' + (i + 2) + ';--cc:' + esc(k.color) + '"' : ' style="--i:' + (i + 2) + '"';
        var art;
        if (k.image_url) {
          art = '<img loading="lazy" alt="" src="' + esc(k.image_url) + '">' +
            (k.icon_svg ? '<span class="cim-icb" aria-hidden="true"><svg class="ic" viewBox="0 0 24 24">' + k.icon_svg + '</svg></span>' : '');
        } else if (k.icon_svg) {
          art = '<svg class="ic cat-ic" viewBox="0 0 24 24" aria-hidden="true">' + k.icon_svg + '</svg>';
        } else {
          art = '<b>' + esc((k.name || '?').charAt(0).toUpperCase()) + '</b>';
        }
        var subParts = [];
        if (k.parent_id && byId[k.parent_id]) subParts.push(byId[k.parent_id]);
        if (typeof k.product_count === 'number' && k.product_count > 0) subParts.push(k.product_count + ' ta mahsulot');
        rows += '<button class="catrow" data-cat="' + k.id + '"' + tone + '>' +
          '<span class="cim' + (k.color ? ' toned' : '') + '">' + art + '</span>' +
          '<span class="cinfo"><span class="cn">' + esc(k.name) + '</span>' +
          (subParts.length ? '<span class="cs">' + esc(subParts.join(' · ')) + '</span>' : '') +
          '</span><span class="cgo">' + ic('chevR') + '</span></button>';
      });
      box.innerHTML = quick + (rows ? '<div class="catlist-sec">Bo\'limlar</div><div class="catlist-card">' + rows + '</div>' : '');
      on(box, '.catrow', 'click', function (e, el) {
        var k = el.getAttribute('data-cat');
        c.q = ''; c.items = []; c.lastId = null; c.hasMore = true; c.err = null;
        if (k === 'sale') { c.mode = 'sale'; c.category = null; }
        else if (k) { c.mode = 'all'; c.category = +k; }
        else { c.mode = 'all'; c.category = null; }
        haptic('light');
        show('shop');
      });
    }
    if (c.categories.length) draw();
    else {
      api('/mobile/companies/' + tid() + '/catalog?limit=1' + (S.branchId ? '&branch_id=' + S.branchId : '')).then(function (d) {
        applyDisplay(d.display);
        if (d.categories && !c.categories.length) c.categories = d.categories;
        (d.favorites || []).forEach(function (x) { S.favs[x] = 1; });
        draw();
      }).catch(function () { draw(); });
    }
  }
  function viewShop(v) {
    var c = catState();
    var logo = S.company.logo_url;
    v.innerHTML = '<div class="topstack"><header class="appbar shopbar"><div class="brand">' +
      (logo ? '<img class="logo" alt="" src="' + esc(logo) + '">' : '<div class="logo txt">' + esc((S.company.company_name || '?').charAt(0).toUpperCase()) + '</div>') +
      '<div class="nm"><b>' + esc(S.company.company_name) + '</b>' +
      (S.branches.length ? '<button class="storebtn" id="pick-store">' + ic('pin') + '<span>' + esc(branchName(S.branchId) || 'Do\'konni tanlang') + '</span>' + ic('chevD') + '</button>' : '') +
      '</div></div>' + favButton() + '</header>' +
      '<div class="searchbar"><div class="search">' + ic('search', 'lens') + '<input id="q" type="search" placeholder="Mahsulot qidirish" value="' + esc(c.q) + '" autocomplete="off" enterkeyhint="search">' +
      '<button class="clr' + (c.q ? '' : ' hide') + '" id="q-clr" aria-label="Tozalash">' + ic('x') + '</button></div></div></div>' +
      '<div id="banners"></div><div class="chips" id="chips"></div><div class="grid" id="grid"></div><div class="more" id="more"></div>';
    var store = v.querySelector('#pick-store');
    if (store) store.onclick = pickStore;
    var qi = v.querySelector('#q'), clr = v.querySelector('#q-clr');
    var run = debounce(function () { c.q = qi.value.trim(); clr.classList.toggle('hide', !c.q); drawBanners(); loadCatalog(true); }, 380);
    qi.addEventListener('input', run);
    qi.addEventListener('keydown', function (e) { if (e.key === 'Enter') { qi.blur(); } });
    clr.onclick = function () { qi.value = ''; c.q = ''; clr.classList.add('hide'); drawBanners(); loadCatalog(true); };
    bindCards(v.querySelector('#grid'), function () { return c.items; });
    on(v.querySelector('#chips'), '.chip', 'click', function (e, el) {
      var k = el.getAttribute('data-k');
      if (k === 'all') { c.mode = 'all'; c.category = null; }
      else if (k === 'sale') { c.mode = c.mode === 'sale' ? 'all' : 'sale'; c.category = null; }
      else if (k === 'fav') { c.mode = c.mode === 'fav' ? 'all' : 'fav'; c.category = null; }
      else { c.mode = 'all'; c.category = c.category === +k ? null : +k; }
      haptic('light');
      drawChips(); drawBanners(); loadCatalog(true);
    });
    on(v.querySelector('#banners'), '.banner', 'click', function (e, el) { bannerTap(c.banners[+el.getAttribute('data-i')]); });
    on(v.querySelector('#more'), '[data-act]', 'click', function (e, el) {
      var a = el.getAttribute('data-act');
      if (a === 'retry') loadCatalog(false);
      else if (a === 'reset') { c.mode = 'all'; c.category = null; c.q = ''; render(); }
    });
    drawChips(); drawBanners(); drawGrid();
    if (!c.items.length && c.hasMore) loadCatalog(true);
    if (c.banners === null) {
      c.banners = [];
      api('/mobile/companies/' + tid() + '/banners' + (S.branchId ? '?branch_id=' + S.branchId : '')).then(function (d) {
        c.banners = d.banners || []; drawBanners();
      }).catch(function () { /* bannersiz ham ishlaydi */ });
    }
    watchScroll();
  }
  function drawBanners() {
    var c = S.cat, box = document.getElementById('banners');
    if (!box) return;
    if (!c.banners || !c.banners.length || c.q || c.category || c.mode !== 'all') { box.innerHTML = ''; return; }
    box.innerHTML = '<div class="rail">' + c.banners.map(function (b, i) {
      return '<button class="banner" data-i="' + i + '" aria-label="' + esc(b.title || 'Banner') + '"><img loading="lazy" alt="" src="' + esc(b.image_url) + '"></button>';
    }).join('') + '</div>';
  }
  function bannerTap(b) {
    if (!b || !b.link) return;
    var c = S.cat, t = b.link.type, val = b.link.value;
    if (t === 'url') { try { tg.openLink(val); } catch (e) { window.open(val, '_blank'); } return; }
    if (t === 'category') { c.mode = 'all'; c.category = +val; c.q = ''; render(); loadCatalog(true); return; }
    if (t === 'promotion') { c.mode = 'sale'; c.category = null; c.q = ''; render(); loadCatalog(true); return; }
    if (t === 'product') {
      api('/telegram/shop/products?tenant_id=' + tid() + '&codes=' + encodeURIComponent(val) + (S.branchId ? '&branch_id=' + S.branchId : ''))
        .then(function (d) { if (d.products && d.products[0]) openProduct(d.products[0]); else toast('Tovar hozir mavjud emas'); })
        .catch(function (e) { toast(e.message); });
    }
  }
  function drawChips() {
    var c = S.cat, box = document.getElementById('chips');
    if (!box) return;
    var html = '<button class="chip' + (c.mode === 'all' && !c.category ? ' on' : '') + '" data-k="all">Hammasi</button>' +
      '<button class="chip' + (c.mode === 'sale' ? ' on' : '') + '" data-k="sale">' + ic('flame') + 'Chegirmalar</button>' +
      '<button class="chip' + (c.mode === 'fav' ? ' on' : '') + '" data-k="fav">' + ic('heart') + 'Sevimlilar</button>';
    c.categories.forEach(function (k) {
      var lead = k.image_url
        ? '<img alt="" loading="lazy" src="' + esc(k.image_url) + '">'
        : (k.icon_svg ? '<svg class="ic chip-ic" viewBox="0 0 24 24" aria-hidden="true">' + k.icon_svg + '</svg>' : '');
      html += '<button class="chip' + (c.category === k.id ? ' on' : '') + '" data-k="' + k.id + '">' +
        lead + esc(k.name) + '</button>';
    });
    box.innerHTML = html;
    var act = box.querySelector('.chip.on');
    if (act && box.scrollWidth > box.clientWidth) {
      // Tanlangan chip markazga suriladi. `offsetLeft` emas — u konteynerning o'z siljishini
      // ham qo'shib yuboradi (markazlashgan oynada ro'yxat noto'g'ri surilardi).
      try {
        var ar = act.getBoundingClientRect(), br = box.getBoundingClientRect();
        box.scrollLeft = Math.max(0, (ar.left - br.left) + box.scrollLeft - (box.clientWidth - ar.width) / 2);
      } catch (e) { /* bezak */ }
    }
  }
  function drawGrid() {
    var c = S.cat, grid = document.getElementById('grid');
    if (!grid) return;
    if (!c.items.length && c.loading) { grid.innerHTML = skeleton(6); drawMore(); return; }
    if (!c.items.length && !c.hasMore && !c.err) {
      grid.innerHTML = '';
      var filtered = c.q || c.category || c.mode !== 'all';
      document.getElementById('more').innerHTML = c.mode === 'fav' && !c.q
        ? emptyBox('heart', 'Sevimlilar bo\'sh', 'Tovar rasmidagi yurakchani bosing — u shu yerda turadi.', 'Hamma tovarlar', 'reset')
        : emptyBox('search', 'Hech narsa topilmadi', c.q ? 'Boshqa so\'z bilan qidirib ko\'ring.' : 'Bu bo\'limda hozircha tovar yo\'q.', filtered ? 'Hamma tovarlar' : '', 'reset');
      return;
    }
    grid.innerHTML = c.items.map(cardHtml).join('');
    drawMore();
  }
  function drawMore() {
    var c = S.cat, m = document.getElementById('more');
    if (!m) return;
    if (c.err) m.innerHTML = '<p style="margin-bottom:10px">' + esc(c.err) + '</p><button class="btn sm plain" data-act="retry">Qayta urinish</button>';
    else if (c.loading && c.items.length) m.innerHTML = '<div class="spin"></div>';
    else m.innerHTML = '';
  }
  function loadCatalog(reset) {
    var c = catState();
    // `seq` — eng oxirgi so'rov: qidiruv/filtr almashsa eski javob tashlanadi
    if (reset) { c.items = []; c.lastId = null; c.hasMore = true; c.loading = false; }
    if (c.loading) return;
    if (!c.hasMore) { drawGrid(); return; }
    var seq = c.seq = (c.seq || 0) + 1;
    c.loading = true; c.err = null;
    if (c.items.length) drawMore(); else drawGrid();      // birinchi sahifa — skelet; keyingisi — pastda aylanma belgi
    var req;
    if (c.mode === 'fav') {
      req = api('/mobile/favorites?limit=300' + (S.branchId ? '&branch_id=' + S.branchId : '')).then(function (d) {
        var list = (d.favorites || []).filter(function (f) { return f.tenant_id === tid(); }).map(normFav);
        if (c.q) { var q = c.q.toLowerCase(); list = list.filter(function (p) { return (p.name || '').toLowerCase().indexOf(q) >= 0; }); }
        list.forEach(function (p) { S.favs[p.external_id] = 1; });
        return { products: list, has_more: false, last_id: null };
      });
    } else {
      req = api('/mobile/companies/' + tid() + '/catalog?limit=' + PAGE + (S.branchId ? '&branch_id=' + S.branchId : '') +
        (c.q ? '&search=' + encodeURIComponent(c.q) : '') + (c.category ? '&category_id=' + c.category : '') +
        (c.mode === 'sale' ? '&discounted=true' : '') + (c.lastId ? '&after_id=' + c.lastId : ''));
    }
    req.then(function (d) {
      if (seq !== c.seq || S.cat !== c) return;
      applyDisplay(d.display);
      if (d.categories && !c.categories.length) { c.categories = d.categories; drawChips(); }
      (d.favorites || []).forEach(function (x) { S.favs[x] = 1; });
      var from = c.items.length, fresh = d.products || [];
      c.items = c.items.concat(fresh);
      c.lastId = d.last_id; c.hasMore = !!d.has_more; c.loading = false;
      var grid = document.getElementById('grid');
      if (from && grid && grid.children.length === from) {
        // Keyingi sahifa: mavjud kartalar joyida qoladi (rasmlar qayta yuklanmaydi), yangilari pastga qo'shiladi
        grid.insertAdjacentHTML('beforeend', fresh.map(function (p, j) { return cardHtml(p, from + j); }).join(''));
        drawMore();
      } else drawGrid();
      maybeMore();
    }).catch(function (e) {
      if (seq !== c.seq) return;
      c.loading = false; c.err = e.message; drawGrid();
    });
  }
  var scrollBound = false;
  function watchScroll() {
    if (scrollBound) return;
    scrollBound = true;
    window.addEventListener('scroll', function () { maybeMore(); }, { passive: true });
  }
  function maybeMore() {
    var c = S.cat;
    if (!c || S.tab !== 'shop' || S.stack.length || c.loading || !c.hasMore || c.err || !document.getElementById('grid')) return;
    if (window.innerHeight + window.scrollY > document.body.scrollHeight - 900) loadCatalog(false);
  }
  function pickStore() {
    if (!S.branches.length) return;
    openSheet('<h3>Do\'konni tanlang</h3><p class="hint">Narx va buyurtma shu do\'kon bo\'yicha</p>' +
      S.branches.map(function (b) {
        return '<button class="sopt" data-id="' + b.id + '"><span class="tx">' + esc(b.name) + '</span>' + (b.id === S.branchId ? ic('check') : '') + '</button>';
      }).join(''), function (sh) {
      on(sh, '.sopt', 'click', function (e, el) { setBranch(+el.getAttribute('data-id')); closeSheet(); render(); });
    });
  }

  // ---------------------------------------------------------------- Savat
  function viewCart(v) {
    var keys = Object.keys(S.cart);
    if (!keys.length) {
      v.innerHTML = pageHead('Savat') + emptyBox('bag', 'Savat bo\'sh', 'Katalogdan tovar tanlang — ular shu yerda jamlanadi.', 'Katalogga o\'tish', 'go-shop');
      v.querySelector('[data-act="go-shop"]').onclick = function () { show('shop'); };
      return;
    }
    var co = S.checkout;
    v.innerHTML = pageHead('Savat', '<button class="linkbtn bad" id="cart-clear">Tozalash</button>') +
      '<div id="lines"></div>' +
      '<div id="reco-box"></div>' +
      '<h2 class="sect">Qabul qilish</h2>' +
      '<div class="seg"><button data-m="delivery">' + ic('truck') + 'Yetkazib berish</button><button data-m="pickup">' + ic('store') + 'Olib ketish</button></div>' +
      '<div id="where"></div>' +
      '<div class="fld"><label for="note">Izoh (ixtiyoriy)</label><textarea id="note" maxlength="500" placeholder="Masalan: yetib kelganda qo\'ng\'iroq qiling">' + esc(co.note) + '</textarea></div>' +
      '<div class="fine">' + ic('info') + '<span>Narx va mavjudlik do\'konda tekshiriladi: biror tovar bo\'lmasa yig\'uvchi uni o\'xshashi bilan almashtirishi yoki olib tashlashi mumkin. Yakuniy summa buyurtma tasdiqlanganda chiqadi.</span></div>' +
      '<div class="pad" id="pay-box"><button class="btn block" id="pay">Buyurtma berish</button></div>';
    drawLines();
    drawWhere();
    v.querySelector('#cart-clear').onclick = function () { confirmBox('Savat tozalansinmi?', function () { S.cart = {}; saveCart(); render(); }); };
    on(v.querySelector('.seg'), 'button', 'click', function (e, b) { co.mode = b.getAttribute('data-m'); haptic('light'); drawWhere(); });
    v.querySelector('#note').addEventListener('input', function (e) { co.note = e.target.value; });
    v.querySelector('#pay').onclick = submitOrder;
    loadReco();
    loadAddresses();
  }
  function drawLines() {
    var box = document.getElementById('lines');
    if (!box) return;
    var keys = Object.keys(S.cart);
    if (!keys.length) { render(); return; }
    box.innerHTML = keys.map(function (k) {
      var l = S.cart[k], p = { external_id: k, unit: l.unit, is_weighted: l.w };
      return '<div class="cl" data-ext="' + esc(k) + '"><div class="thumb' + (l.img ? '' : ' empty') + '">' + (l.img ? '<img alt="" src="' + esc(l.img) + '">' : ic('image')) + '</div>' +
        '<div><div class="nm">' + esc(l.name) + '</div><div class="up num">' + money(l.price) + ' so\'m/' + esc(unitOf(p)) +
        (l.old && l.old > l.price ? ' · <s>' + money(l.old) + '</s>' : '') + '</div>' +
        '<div class="r2"><div class="stp"><button data-act="dec" aria-label="Kamaytirish">' + ic('minus') + '</button><span class="num">' + qtyText(l.qty) + (isWeighted(p) ? ' kg' : '') +
        '</span><button data-act="inc" aria-label="Ko\'paytirish">' + ic('plus') + '</button></div><span class="sum num">' + money(l.price * l.qty) + ' so\'m</span></div></div></div>';
    }).join('') + '<div class="total big"><span>Jami (taxminan)</span><b class="num">' + money(cartTotal()) + ' so\'m</b></div>';
    if (!box.getAttribute('data-bound')) {
      box.setAttribute('data-bound', '1');
      on(box, '[data-act]', 'click', function (e, el) {
        var a = el.getAttribute('data-act');
        var row = el.closest('.cl'), ext = row.getAttribute('data-ext'), l = S.cart[ext];
        if (!l) return;
        var p = { external_id: ext, unit: l.unit, is_weighted: l.w };
        setQty(p, a === 'inc' ? l.qty + stepOf(p) : l.qty - stepOf(p));
        haptic('light');
        drawLines();
      });
    }
    var h = document.querySelector('#view .appbar h1');
    if (h && !S.stack.length) h.innerHTML = 'Savat <small>· ' + keys.length + ' xil</small>';
    payButton();
  }
  function payButton() {
    var label = 'Buyurtma berish · ' + money(cartTotal()) + ' so\'m';
    var pay = document.getElementById('pay');
    if (pay) pay.textContent = label;
    if (mainButton(label, submitOrder)) { var box = document.getElementById('pay-box'); if (box) box.classList.add('hide'); }
  }
  function loadAddresses() {
    if (S.addresses) { drawWhere(); return; }
    api('/mobile/addresses').then(function (d) {
      S.addresses = d.addresses || [];
      if (S.checkout.addressId == null && S.addresses.length && !S.checkout.text) S.checkout.addressId = S.addresses[0].id;
      drawWhere();
    }).catch(function () { S.addresses = []; });
  }
  function drawWhere() {
    var co = S.checkout, box = document.getElementById('where');
    if (!box) return;
    var seg = document.querySelectorAll('.seg button');
    for (var i = 0; i < seg.length; i++) seg[i].classList.toggle('on', seg[i].getAttribute('data-m') === co.mode);
    var addrs = S.addresses || [];
    if (co.mode === 'pickup') {
      box.innerHTML = '<div class="group"><div class="item">' + ic('store', 'ico') + '<span class="tx"><b>' + esc(branchName(S.branchId) || S.company.company_name) +
        '</b><small>Buyurtma tayyor bo\'lganda xabar keladi</small></span>' + (S.branches.length > 1 ? '<button class="linkbtn" id="chg-store">O\'zgartirish</button>' : '') + '</div></div>';
    } else box.innerHTML = addrs.map(function (a) {
      return '<label class="opt' + (co.addressId === a.id ? ' on' : '') + '"><input type="radio" name="addr" value="' + a.id + '"' + (co.addressId === a.id ? ' checked' : '') +
        '><span class="radio"></span><span class="tx"><b>' + esc(a.label) + '</b><small>' + esc(a.address) + '</small></span></label>';
    }).join('') + (addrs.length ? '<label class="opt' + (co.addressId == null ? ' on' : '') + '"><input type="radio" name="addr" value="new"' + (co.addressId == null ? ' checked' : '') +
      '><span class="radio"></span><span class="tx"><b>Yangi manzil</b></span></label>' : '') +
      '<div class="fld' + (co.addressId != null ? ' hide' : '') + '" id="new-addr"><label for="addr-text">Manzil</label><textarea id="addr-text" maxlength="500" placeholder="Ko\'cha, uy, kvartira, mo\'ljal">' + esc(co.text) + '</textarea>' +
      '<div class="geo"><button class="btn sm soft" id="geo" type="button">' + ic('pin') + 'Joylashuvim</button><span class="muted" style="font-size:12.5px" id="geo-st">' +
      (co.lat != null ? 'Joylashuv qo\'shildi' : '') + '</span></div></div>' +
      (co.addressId == null ? '<label class="check"><input type="checkbox" id="addr-save"' + (co.save ? ' checked' : '') + '> Manzilni saqlab qo\'yish</label>' : '');
    if (box.getAttribute('data-bound')) return;
    // Tinglovchilar bir marta (konteynerga) — qayta chizishda ko'paymaydi
    box.setAttribute('data-bound', '1');
    on(box, 'input[name="addr"]', 'change', function (e, el) { co.addressId = el.value === 'new' ? null : +el.value; drawWhere(); });
    on(box, '#addr-text', 'input', function (e, el) { co.text = el.value; });
    on(box, '#addr-save', 'change', function (e, el) { co.save = el.checked; });
    on(box, '#chg-store', 'click', function () { pickStore(); });
    on(box, '#geo', 'click', function () {
      var st = box.querySelector('#geo-st');
      if (!navigator.geolocation) { st.textContent = 'Joylashuv mavjud emas'; return; }
      st.textContent = 'Aniqlanmoqda…';
      navigator.geolocation.getCurrentPosition(function (pos) {
        co.lat = Math.round(pos.coords.latitude * 1e6) / 1e6; co.lng = Math.round(pos.coords.longitude * 1e6) / 1e6;
        var s = box.querySelector('#geo-st'); if (s) s.textContent = 'Joylashuv qo\'shildi';
        haptic('ok');
      }, function () { var s = box.querySelector('#geo-st'); if (s) s.textContent = 'Ruxsat berilmadi — manzilni yozing'; },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
    });
  }
  function loadReco() {
    var codes = Object.keys(S.cart).slice(0, 60).join(',');
    api('/mobile/companies/' + tid() + '/recommendations?limit=10' + (S.branchId ? '&branch_id=' + S.branchId : '') + '&cart=' + encodeURIComponent(codes))
      .then(function (d) {
        applyDisplay(d.display);
        var list = d.products || [], box = document.getElementById('reco-box');
        if (!box || !list.length) return;
        box.innerHTML = '<h2 class="sect">Yana nimadir qo\'shasizmi?</h2><div class="reco">' + list.map(cardHtml).join('') + '</div>';
        bindCards(box, function () { return list; });
        on(box, '[data-act]', 'click', function () { setTimeout(function () { drawLines(); }, 0); });
      }).catch(function () { /* tavsiyasiz ham ishlaydi */ });
  }
  var submitting = false;
  function submitOrder() {
    if (submitting) return;
    var co = S.checkout, keys = Object.keys(S.cart);
    if (!keys.length) return;
    var address = null;
    if (co.mode === 'delivery') {
      if (co.addressId != null) {
        var a = (S.addresses || []).filter(function (x) { return x.id === co.addressId; })[0];
        address = a ? a.address : null;
      } else address = (co.text || '').trim();
      if (!address) { haptic('error'); alertBox('Yetkazib berish manzilini yozing yoki «Olib ketish» ni tanlang.'); return; }
    }
    var body = {
      tenant_id: tid(), customer_id: S.company.customer_id, branch_id: S.branchId,
      items: keys.map(function (k) { return { product_external_id: k, quantity: S.cart[k].qty }; }),
      note: (co.note || '').trim() || null, address: address,
      lat: co.mode === 'delivery' && co.addressId == null ? co.lat : null, lng: co.mode === 'delivery' && co.addressId == null ? co.lng : null
    };
    submitting = true; mainBusy(true);
    var pay = document.getElementById('pay'); if (pay) pay.disabled = true;
    var saveAddr = co.mode === 'delivery' && co.addressId == null && co.save && address
      ? api('/mobile/addresses', { method: 'POST', body: { address: address } }).then(function () { S.addresses = null; }).catch(function () { /* ixtiyoriy */ })
      : Promise.resolve();
    saveAddr.then(function () { return api('/mobile/orders', { method: 'POST', body: body }); }).then(function (d) {
      submitting = false; mainBusy(false);
      S.cart = {}; saveCart(); co.note = ''; co.text = ''; co.lat = co.lng = null;
      haptic('ok');
      toast('Buyurtma #' + d.id + ' qabul qilindi');
      // Buyurtmalar endi Hisobim ichida: orqaga — ro'yxat, undan keyin — Hisobim
      S.tab = 'account'; S.stack = [];
      render();
      push('Buyurtmalar', viewOrders);
      push('order', function (v) { viewOrder(v, d.id); });
    }).catch(function (e) {
      submitting = false; mainBusy(false);
      if (pay) pay.disabled = false;
      haptic('error');
      var m = /Tovar topilmadi: (.+)$/.exec(e.message || '');
      if (m && S.cart[m[1]]) {
        var name = S.cart[m[1]].name;
        confirmBox('«' + name + '» hozir sotuvda yo\'q. Savatdan olib tashlab, qayta urinasizmi?', function () { delete S.cart[m[1]]; saveCart(); render(); });
      } else alertBox(e.message || 'Buyurtma yuborilmadi');
    });
  }

  // ---------------------------------------------------------------- Buyurtmalar
  var STATUS = { NEW: 'Yangi', PICKING: 'Yig\'ilmoqda', PICKED: 'Yig\'ildi', ACCEPTED: 'Tasdiqlandi', READY: 'Tayyor',
                 COURIER: 'Yo\'lda', DELIVERED: 'Yetkazildi', CANCELLED: 'Bekor qilindi' };
  var ST_COLOR = { NEW: 'c-blue', PICKING: 'c-blue', PICKED: 'c-blue', ACCEPTED: 'c-amber', READY: 'c-amber', COURIER: 'c-violet',
                   DELIVERED: 'c-green', CANCELLED: 'c-red', OVERDUE: 'c-red', TODAY: 'c-amber', SOON: 'c-amber', LATER: 'c-gray', NONE: 'c-gray' };
  var ST_ICON = { NEW: 'receipt', PICKING: 'bag', PICKED: 'bag', ACCEPTED: 'check', READY: 'box', COURIER: 'truck', DELIVERED: 'check', CANCELLED: 'x' };
  var FLOW = ['NEW', 'PICKING', 'ACCEPTED', 'READY', 'COURIER', 'DELIVERED'];
  function stHtml(s, text) { return '<span class="chipst ' + (ST_COLOR[s] || 'c-gray') + '">' + esc(text || STATUS[s] || s) + '</span>'; }
  function orderHint(o) {
    switch (o.status) {
      case 'NEW': return 'Buyurtmangiz qabul qilindi — tez orada yig\'ishni boshlaymiz.';
      case 'PICKING': return 'Buyurtmangiz yig\'ilmoqda.';
      case 'PICKED': return 'Yig\'ildi — do\'kon tasdiqlashi kutilmoqda.';
      case 'ACCEPTED': return 'Do\'kon tasdiqladi — tayyorlanmoqda.';
      case 'READY': return o.address ? 'Tayyor — kuryerga topshiriladi.' : 'Tayyor — do\'kondan olib ketishingiz mumkin.';
      case 'COURIER': return 'Kuryer yo\'lda' + (o.courier_name ? ': ' + o.courier_name : '') + '.';
      case 'DELIVERED': return o.customer_confirmed_at ? 'Qabul qildingiz. Xaridingiz uchun rahmat!' : 'Yetkazildi — qabul qilgan bo\'lsangiz tasdiqlang.';
      case 'CANCELLED': return 'Buyurtma bekor qilingan.';
    }
    return '';
  }
  function viewOrders(v) {
    v.innerHTML = pageHead('Buyurtmalar') + '<div id="olist">' + loading() + '</div><div class="more" id="omore"></div>';
    var list = [], before = null, done = false, busy = false;
    function load() {
      if (busy || done) return;
      busy = true;
      api('/mobile/orders?limit=50' + (before ? '&before_id=' + before : '')).then(function (d) {
        busy = false;
        list = list.concat((d.orders || []).filter(function (o) { return o.tenant_id === tid(); }));
        before = d.last_id; done = !d.has_more;
        draw();
        if (!done && list.length < 10) load();
      }).catch(function (e) { busy = false; var box = v.querySelector('#olist'); if (box) box.innerHTML = emptyBox('alert', 'Yuklanmadi', e.message); });
    }
    function draw() {
      var box = v.querySelector('#olist');
      if (!box) return;
      if (!list.length) {
        box.innerHTML = done ? emptyBox('receipt', 'Hali buyurtma yo\'q', 'Katalogdan tanlab birinchi buyurtmangizni bering.', 'Katalogga o\'tish', 'go-shop') : loading();
        var g = box.querySelector('[data-act="go-shop"]'); if (g) g.onclick = function () { show('shop'); };
        return;
      }
      box.innerHTML = list.map(function (o) {
        return '<button class="oc" data-id="' + o.id + '"><div class="h"><b>Buyurtma #' + o.id + '</b>' + stHtml(o.status) + '</div>' +
          '<div class="m"><span>' + esc(fmtDate(o.created_at, true)) + (o.branch_name ? ' · ' + esc(o.branch_name) : '') + '</span><b class="num">' +
          money(o.total_amount) + ' so\'m</b></div></button>';
      }).join('');
      v.querySelector('#omore').innerHTML = done ? '' : '<button class="btn sm plain" id="omore-b">Yana yuklash</button>';
      var mb = v.querySelector('#omore-b'); if (mb) mb.onclick = load;
    }
    on(v, '.oc', 'click', function (e, el) { var id = +el.getAttribute('data-id'); push('order', function (vv) { viewOrder(vv, id); }); });
    load();
    every(30000, function () { list = []; before = null; done = false; load(); });
  }
  function viewOrder(v, id) {
    v.innerHTML = pageHead('Buyurtma #' + id) + loading();
    function load(quiet) {
      api('/mobile/orders/' + id).then(function (o) { draw(o); }).catch(function (e) {
        if (!quiet) v.innerHTML = pageHead('Buyurtma #' + id) + emptyBox('alert', 'Yuklanmadi', e.message);
      });
    }
    function info(icon, k, val) { return '<div class="item">' + ic(icon, 'ico') + '<span class="tx"><small>' + esc(k) + '</small><b>' + val + '</b></span></div>'; }
    function draw(o) {
      var flow = o.address ? FLOW : FLOW.filter(function (s) { return s !== 'COURIER'; });
      var idx = flow.indexOf(o.status === 'PICKED' ? 'PICKING' : o.status);
      var bar = o.status === 'CANCELLED' ? '' : '<div class="bar">' + flow.map(function (s, i) { return '<i class="' + (i <= idx ? 'on' : '') + '"></i>'; }).join('') + '</div>';
      var lines = (o.items || []).map(function (it) {
        var st = it.pick_status || 'PENDING', q = it.picked_quantity != null && st !== 'PENDING' && st !== 'MISSING' ? it.picked_quantity : it.quantity;
        var sub = '';
        if (st === 'MISSING') sub = 'topilmadi';
        else if (st === 'SUBSTITUTED' && it.substitute) sub = 'o\'rniga: ' + esc(it.substitute.name);
        else if (st === 'PARTIAL') sub = 'qisman: ' + qtyText(it.picked_quantity) + ' / ' + qtyText(it.quantity);
        if (it.pick_note) sub += (sub ? ' · ' : '') + esc(it.pick_note);
        return '<div class="ln' + (st === 'MISSING' ? ' miss' : '') + '"><span class="q num">' + qtyText(q) + ' ×</span><div class="n"><span>' + esc(it.name) + '</span>' +
          (sub ? '<small>' + sub + '</small>' : '') + '</div><span class="a num">' + money(st === 'MISSING' ? 0 : (it.effective_amount || it.amount)) + '</span></div>';
      }).join('');
      var rows = [];
      if (o.branch_name) rows.push(info('store', 'Do\'kon', esc(o.branch_name)));
      rows.push(info(o.address ? 'pin' : 'bag', o.address ? 'Yetkazib berish manzili' : 'Qabul qilish', o.address ? esc(o.address) : 'Do\'kondan olib ketiladi'));
      if (o.picking && o.picking.picker_name) rows.push(info('user', 'Yig\'uvchi', esc(o.picking.picker_name)));
      if (o.courier_name) rows.push(info('truck', 'Kuryer', esc(o.courier_name)));
      if (o.note) rows.push(info('note', 'Izoh', esc(o.note)));
      var ordered = o.ordered_total != null ? o.ordered_total : o.total_amount;
      var changed = o.picked_total != null && Math.round(o.picked_total) !== Math.round(ordered || 0);
      var totals = changed
        ? '<div class="total"><span>Buyurtma qilingan</span><b class="num">' + money(ordered) + ' so\'m</b></div>' +
          '<div class="total big"><span>Yig\'ilgani</span><b class="num">' + money(o.picked_total) + ' so\'m</b></div>'
        : '<div class="total big"><span>Jami</span><b class="num">' + money(ordered) + ' so\'m</b></div>';
      var acts = '';
      if (o.status === 'DELIVERED' && !o.customer_confirmed_at) acts += '<button class="btn block" data-act="confirm">' + ic('check') + 'Qabul qildim</button>';
      acts += '<button class="btn soft block" data-act="again" style="margin-top:8px">Qayta buyurtma berish</button>';
      if (o.status === 'NEW' || o.status === 'PICKING') acts += '<button class="btn danger block" data-act="cancel" style="margin-top:4px">Buyurtmani bekor qilish</button>';
      cur = o;
      v.innerHTML = pageHead('Buyurtma #' + o.id, '<small>' + esc(fmtDate(o.created_at, true)) + '</small>') +
        '<div class="ostat"><div class="h"><span class="ring ' + (ST_COLOR[o.status] || 'c-gray') + '">' + ic(ST_ICON[o.status] || 'receipt') + '</span><div><b>' +
        esc(STATUS[o.status] || o.status) + '</b><p>' + esc(orderHint(o)) + '</p></div></div>' + bar + '</div>' +
        '<div class="group">' + rows.join('') + '</div>' +
        '<h2 class="sect">Tarkibi <small class="muted" style="font-size:13.5px;font-weight:500">· ' + (o.items || []).length + ' xil</small></h2>' + lines + totals +
        '<div class="pad">' + acts + '</div>';
    }
    // Tugmalar bir marta (har 20 soniyalik yangilanishda ko'paymaydi); `cur` — oxirgi yuklangan buyurtma
    var cur = null, busy = false;
    on(v, '[data-act]', 'click', function (e, el) {
      var o = cur, a = el.getAttribute('data-act');
      if (!o || busy) return;
      if (a === 'cancel') confirmBox('Buyurtma #' + o.id + ' bekor qilinsinmi?', function () {
        busy = true;
        api('/mobile/orders/' + o.id + '/cancel', { method: 'POST' }).then(function () { busy = false; haptic('ok'); toast('Buyurtma bekor qilindi'); load(); })
          .catch(function (er) { busy = false; alertBox(er.message); load(); });
      });
      if (a === 'confirm') {
        busy = true;
        api('/mobile/orders/' + o.id + '/confirm', { method: 'POST' }).then(function () { busy = false; haptic('ok'); toast('Rahmat! Qabul qilindi'); load(); })
          .catch(function (er) { busy = false; alertBox(er.message); });
      }
      if (a === 'again') reorder(o);
    });
    load();
    every(20000, function () { load(true); });
  }
  function reorder(o) {
    var items = (o.items || []).filter(function (it) { return it.product_external_id; });
    if (!items.length) { toast('Qayta qo\'shiladigan tovar yo\'q'); return; }
    var codes = items.map(function (it) { return it.product_external_id; }).join(',');
    api('/telegram/shop/products?tenant_id=' + o.tenant_id + '&codes=' + encodeURIComponent(codes) + (S.branchId ? '&branch_id=' + S.branchId : ''))
      .then(function (d) {
        var by = {};
        (d.products || []).forEach(function (p) { by[p.external_id] = p; });
        var added = 0;
        items.forEach(function (it) {
          var p = by[it.product_external_id];
          if (!p) return;
          setQty(p, qtyOf(p.external_id) + Number(it.quantity));
          added++;
        });
        haptic('ok');
        toast(added ? (added + ' ta tovar savatga qo\'shildi') : 'Tovarlar hozir sotuvda yo\'q');
        if (added) show('cart');
      }).catch(function (e) { alertBox(e.message); });
  }

  // ---------------------------------------------------------------- Hisobim
  // ---------------------------------------------------------------- profil surati (token bilan yuklanadi)
  function avatarInitial(name) { return esc(((name || 'M').charAt(0) || 'M').toUpperCase()); }
  function avatarMarkup(account, cls) {
    var a = account || {};
    var av = a.avatar_url;
    var loaded = av && S.avatarKey === av && S.avatarSrc;
    return '<span class="' + cls + (loaded ? ' has-photo' : '') + '" data-avatar>' +
      (loaded ? '<img src="' + esc(S.avatarSrc) + '" alt="">' : avatarInitial(a.name)) + '</span>';
  }
  function paintAvatars() {
    var a = S.account || {};
    var av = a.avatar_url;
    var loaded = av && S.avatarKey === av && S.avatarSrc;
    var nodes = document.querySelectorAll('[data-avatar]');
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].classList.toggle('has-photo', !!loaded);
      nodes[i].innerHTML = loaded ? '<img src="' + esc(S.avatarSrc) + '" alt="">' : avatarInitial(a.name);
    }
  }
  function loadAvatar() {
    var av = S.account && S.account.avatar_url;
    if (!av) {
      S.avatarKey = null; S.avatarSrc = null; S.avatarPromise = null; S.avatarPromiseUrl = null;
      if (S.avatarObjUrl) { try { URL.revokeObjectURL(S.avatarObjUrl); } catch (e) {} S.avatarObjUrl = null; }
      paintAvatars();
      return Promise.resolve();
    }
    if (S.avatarKey === av && S.avatarSrc) { paintAvatars(); return Promise.resolve(); }
    if (S.avatarPromise && S.avatarPromiseUrl === av) return S.avatarPromise;
    var headers = {};
    if (S.token) headers.Authorization = 'Bearer ' + S.token;
    var p = fetch(av, { headers: headers }).then(function (r) {
      if (!r.ok) throw new Error('avatar');
      return r.blob();
    }).then(function (blob) {
      if ((S.account && S.account.avatar_url) !== av) return;
      if (S.avatarObjUrl) { try { URL.revokeObjectURL(S.avatarObjUrl); } catch (e) {} }
      S.avatarObjUrl = URL.createObjectURL(blob);
      S.avatarSrc = S.avatarObjUrl;
      S.avatarKey = av;
      S.avatarPromise = null; S.avatarPromiseUrl = null;
      paintAvatars();
    }).catch(function () {
      S.avatarPromise = null; S.avatarPromiseUrl = null;
      paintAvatars();
    });
    S.avatarPromise = p; S.avatarPromiseUrl = av;
    return p;
  }
  function item(k, icon, title, sub, val) {
    return '<button class="item" data-k="' + k + '">' + ic(icon, 'ico') + '<span class="tx"><b>' + esc(title) + '</b>' + (sub ? '<small>' + esc(sub) + '</small>' : '') +
      '</span>' + (val ? '<span class="val">' + esc(val) + '</span>' : '') + ic('chevR', 'chev') + '</button>';
  }
  function viewAccount(v) {
    var acc = S.account || {};
    var name = acc.name || 'Mijoz';
    v.innerHTML = '<button class="me" data-k="profile">' + avatarMarkup(acc, 'av') + '<span class="tx"><b>' + esc(name) + '</b><small>' +
      esc(acc.phone || '') + ' · ' + esc(S.company.company_name) + '</small></span>' + ic('chevR', 'chev') + '</button>' +
      '<div class="stats"><button class="stat" data-k="debts" id="st-bal"><span class="k">Balans' + ic('chevR') + '</span><b class="num">…</b><small>&nbsp;</small></button>' +
      '<button class="stat" data-k="cashback" id="st-bonus"><span class="k">Keshbek' + ic('chevR') + '</span><b class="num">…</b><small>bonus</small></button></div>' +
      '<button class="qrbtn" data-k="qr">' + ic('qr') + '<span class="tx"><b>Kassa uchun QR-kod</b><small>Kassirga ko\'rsating — xarid hisobingizga yoziladi</small></span>' + ic('chevR', 'chev') + '</button>' +
      '<div class="group">' +
      item('orders', 'receipt', 'Buyurtmalar', 'Buyurtmalar tarixi va holati') +
      item('history', 'clock', 'Xaridlarim', 'Do\'kondagi xaridlar, qaytarishlar, to\'lovlar') +
      item('favorites', 'heart', 'Sevimlilar', 'Tez buyurtma uchun') +
      item('addresses', 'pin', 'Manzillarim', 'Yetkazib berish manzillari') +
      item('stores', 'store', 'Do\'konlar', '', branchName(S.branchId)) +
      '</div>' +
      (S.company.role === 'HEAD' || S.company.role === 'MANAGER' ? '<p class="lbl">Korporativ</p><div class="group" style="margin-top:0">' +
        item('employees', 'users', 'Xodimlar', 'Shu hisobdan buyurtma beradiganlar') +
        item('suppliers', 'truck', 'Yetkazib beruvchilarim', 'O\'z ro\'yxatingiz') + '</div>' : '') +
      '<div class="foot">' + (S.bot && S.bot.username ? '@' + esc(S.bot.username) : '') + '</div>';
    loadAvatar();
    on(v, '[data-k]', 'click', function (e, el) {
      var k = el.getAttribute('data-k');
      var fn = { qr: viewQr, debts: viewDebts, history: viewHistory, orders: viewOrders, cashback: viewCashback, favorites: viewFavorites, addresses: viewAddresses,
                 stores: viewStores, profile: viewProfile, employees: viewEmployees, suppliers: viewSuppliers }[k];
      if (fn) { haptic('light'); push(k, fn); }
    });
    api('/mobile/balance').then(function (d) {
      var r = (d.balances || []).filter(function (b) { return b.tenant_id === tid(); })[0];
      var bal = v.querySelector('#st-bal'), bon = v.querySelector('#st-bonus');
      if (!r || !bal) return;
      S.balance = r;
      var b = r.balance == null ? null : Number(r.balance);
      bal.classList.toggle('bad', b != null && b < 0);
      bal.classList.toggle('ok', b != null && b > 0);
      bal.querySelector('b').textContent = b == null ? '—' : money(Math.abs(b)) + ' so\'m';
      var sub = b == null ? 'ma\'lumot olinmadi' : (b < 0 ? 'qarzingiz' : (b > 0 ? 'haqingiz' : 'qarz yo\'q'));
      var extra = Object.keys(r.balances || {}).filter(function (k) { return k !== 'UZS' && Number(r.balances[k]); });
      if (extra.length) sub += ' · ' + extra.map(function (k) { return k + ' ' + money(r.balances[k]); }).join(', ');
      bal.querySelector('small').textContent = sub;
      bon.querySelector('b').textContent = money(r.bonus_balance) + ' so\'m';
    }).catch(function () { var bal = v.querySelector('#st-bal b'); if (bal) bal.textContent = '—'; });
  }
  function viewQr(v) {
    v.innerHTML = pageHead('Kassa uchun QR') + '<p class="sub">Kassirga ko\'rsating — xaridingiz va keshbek hisobingizga yoziladi.</p>' +
      '<div class="qrcard" id="qrbox"><div class="spin"></div></div><p class="sub center" id="qrt" style="margin-top:14px">&nbsp;</p>';
    var left = 0, fetching = false, retried = false;
    function load() {
      if (fetching) return;
      fetching = true;
      fetch(API + '/telegram/shop/qr.svg', { headers: { Authorization: 'Bearer ' + S.token } }).then(function (r) {
        if (r.status === 401 && !retried) { retried = true; fetching = false; return login().then(load); }
        if (!r.ok) throw new Error('QR olinmadi');
        left = parseInt(r.headers.get('X-QR-TTL') || '60', 10) - 5;
        return r.text().then(function (svg) {
          fetching = false; retried = false;
          var box = v.querySelector('#qrbox');
          if (box) box.innerHTML = svg.slice(svg.indexOf('<svg'));
        });
      }).catch(function (e) {
        fetching = false; left = 15;        // xato — 15 soniyadan keyin qayta urinadi
        var box = v.querySelector('#qrbox'); if (box) box.innerHTML = '<p class="muted">' + esc(e.message) + '</p>';
      });
    }
    load();
    every(1000, function () {
      var t = v.querySelector('#qrt');
      if (!t || fetching) return;
      left -= 1;
      if (left <= 0) { t.textContent = 'Yangilanmoqda…'; load(); return; }
      t.textContent = 'Xavfsizlik uchun ' + left + ' soniyadan keyin yangilanadi';
    });
  }
  function viewDebts(v) {
    v.innerHTML = pageHead('Qarzlarim') + loading();
    api('/telegram/shop/debts?tenant_id=' + tid()).then(function (d) {
      var rows = d.debts || [];
      if (!rows.length) { v.innerHTML = pageHead('Qarzlarim') + emptyBox('check', 'Qarzingiz yo\'q', 'Hammasi to\'langan.'); return; }
      var total = rows.reduce(function (s, r) { return s + r.outstanding; }, 0);
      v.innerHTML = pageHead('Qarzlarim') + '<div class="hero"><small>Jami qarz</small><b class="num" style="color:var(--bad)">' + money(total) + ' so\'m</b>' +
        '<p>Qisman to\'lov avval eng eski qarzni yopadi.</p></div>' +
        '<div class="group">' + rows.map(function (r) {
          return '<div class="item"><span class="tx"><b class="num">' + money(r.outstanding) + ' so\'m' +
            (r.issued > r.outstanding ? ' <span class="muted" style="font-weight:400;font-size:13px">/ ' + money(r.issued) + '</span>' : '') + '</b><small>' +
            esc(r.sold_at ? fmtDate(r.sold_at) + ' xarid' : 'Qo\'lda yozilgan qarz') + (r.comment ? ' · ' + esc(r.comment) : '') + '</small></span>' +
            '<span class="end">' + stHtml(r.state, r.due_date ? (r.days_text || r.label) : 'Muddatsiz') +
            (r.due_date ? '<small class="muted" style="font-size:12px">' + esc(fmtDate(r.due_date)) + ' gacha</small>' : '') + '</span></div>';
        }).join('') + '</div>';
    }).catch(function (e) { v.innerHTML = pageHead('Qarzlarim') + emptyBox('alert', 'Yuklanmadi', e.message); });
  }
  function viewHistory(v) {
    v.innerHTML = pageHead('Xaridlarim') + '<div id="hlist">' + loading() + '</div><div class="more" id="hmore"></div>';
    var list = [], skip = 0, more = true;
    var KIND = { SALE: ['bag', 'Xarid'], RETURN: ['undo', 'Qaytarish'], PAYMENT: ['cash', 'Qarz to\'lovi'] };
    function load() {
      api('/telegram/shop/history?tenant_id=' + tid() + '&limit=20&skip=' + skip).then(function (d) {
        list = list.concat(d.entries || []); skip = d.next_skip; more = d.has_more; draw();
      }).catch(function (e) { var box = v.querySelector('#hlist'); if (box) box.innerHTML = emptyBox('alert', 'Yuklanmadi', e.message); });
    }
    function draw() {
      var box = v.querySelector('#hlist');
      if (!box) return;
      if (!list.length) { box.innerHTML = emptyBox('clock', 'Hali xarid yo\'q', 'Kassada QR-kodingizni ko\'rsatsangiz xaridlar shu yerda ko\'rinadi.'); return; }
      box.className = 'group';
      box.innerHTML = list.map(function (e, i) {
        var k = KIND[e.kind] || ['receipt', e.kind];
        var sub = [fmtDate(e.at, true)];
        if (e.branch_name) sub.push(e.branch_name);
        if (e.kind === 'SALE' && e.debt_amount > 0) sub.push('qarzga ' + money(e.debt_amount));
        if (e.status === 'CANCELLED') sub.push('bekor qilingan');
        var has = e.items && e.items.length;
        return '<' + (has ? 'button' : 'div') + ' class="item" data-i="' + i + '"' + (has ? ' data-open="1"' : '') + '>' + ic(k[0], 'ico') + '<span class="tx"><b>' + esc(k[1]) +
          '</b><small>' + esc(sub.join(' · ')) + '</small></span><span class="val num" style="color:var(--text);font-weight:600">' + (e.kind === 'SALE' ? '' : '+') + money(e.total_amount) + '</span>' +
          (has ? ic('chevR', 'chev') : '') + '</' + (has ? 'button' : 'div') + '>';
      }).join('');
      v.querySelector('#hmore').innerHTML = more ? '<button class="btn sm plain" id="hmore-b" style="margin-top:12px">Yana yuklash</button>' : '';
      var mb = v.querySelector('#hmore-b'); if (mb) mb.onclick = load;
    }
    on(v, '#hlist [data-open]', 'click', function (e, el) {
      var en = list[+el.getAttribute('data-i')];
      openSheet('<h3>' + esc((KIND[en.kind] || ['', ''])[1]) + '</h3><p class="hint">' + esc(fmtDate(en.at, true)) + (en.branch_name ? ' · ' + esc(en.branch_name) : '') + '</p>' +
        (en.items || []).map(function (it) {
          return '<div class="ln"><span class="q num">' + qtyText(it.quantity) + ' ×</span><div class="n"><span>' + esc(it.name) + '</span>' +
            (it.returned_quantity ? '<small>qaytarilgan: ' + qtyText(it.returned_quantity) + '</small>' : '') + '</div><span class="a num">' + money(it.amount) + '</span></div>';
        }).join('') + '<div class="total big"><span>Jami</span><b class="num">' + money(en.total_amount) + ' so\'m</b></div>' +
        (en.debt_amount ? '<div class="total"><span>' + (en.kind === 'RETURN' ? 'Qarzdan ayirildi' : 'Qarzga') + '</span><b class="num">' + money(en.debt_amount) + ' so\'m</b></div>' : ''));
    });
    load();
  }
  function viewCashback(v) {
    v.innerHTML = pageHead('Keshbek') + loading();
    api('/mobile/cashback?tenant_id=' + tid() + '&limit=50').then(function (d) {
      var ex = d.expiry || {}, html = pageHead('Keshbek');
      html += '<div class="hero"><small>Bonusingiz</small><b class="num">' + money(d.bonus_balance) + ' so\'m</b><p>' +
        (d.pay && d.pay.enabled ? 'Kassada xaridning ' + (d.pay.max_percent || 100) + '% gacha qismini bonus bilan to\'lash mumkin.' : 'Kassada xarid qilganingizda to\'planadi.') +
        (ex.label ? ' ' + esc(ex.label) + '.' : '') + '</p></div>';
      if (ex.upcoming && ex.upcoming.length) {
        html += '<p class="lbl">Yaqinda kuyadi</p><div class="group" style="margin-top:0">' + ex.upcoming.slice(0, 5).map(function (u) {
          return '<div class="item">' + ic('flame', 'ico') + '<span class="tx"><b class="num">' + money(u.amount) + ' so\'m</b><small>' + esc(fmtDate(u.valid_until)) + ' gacha ishlating</small></span></div>';
        }).join('') + '</div>';
      }
      if ((d.rules || []).length) {
        html += '<p class="lbl">Aksiyalar</p><div class="group" style="margin-top:0">' + d.rules.map(function (r) {
          var val = r.percent != null ? r.percent + '%' : money(r.fixed_amount) + ' so\'m';
          var cond = [];
          if (r.min_amount) cond.push(money(r.min_amount) + ' so\'mdan');
          if (r.ends_at) cond.push(fmtDate(r.ends_at) + ' gacha');
          return '<div class="item">' + ic('gift', 'ico') + '<span class="tx"><b>' + esc(r.name) + '</b>' + (cond.length ? '<small>' + esc(cond.join(' · ')) + '</small>' : '') +
            '</span><span class="val" style="color:var(--ok);font-weight:700">' + esc(val) + '</span></div>';
        }).join('') + '</div>';
      }
      var labels = { ACCRUAL: 'Keshbek', SPEND: 'Xaridda ishlatildi', EXPIRE: 'Muddati tugadi', CORRECTION: 'Tuzatish' };
      html += '<p class="lbl">Harakatlar</p><div class="group" style="margin-top:0">' + ((d.transactions || []).length ? d.transactions.map(function (t) {
        var plus = t.amount > 0;
        return '<div class="item"><span class="tx"><b>' + esc(labels[t.kind] || t.kind) + '</b><small>' +
          esc(fmtDate(t.created_at, true)) + (t.valid_until && t.state === 'ACTIVE' ? ' · ' + esc(fmtDate(t.valid_until)) + ' gacha' : '') + '</small></span>' +
          '<span class="val num" style="color:' + (plus ? 'var(--ok)' : 'var(--text)') + ';font-weight:600">' + (plus ? '+' : '−') + money(Math.abs(t.amount)) + '</span></div>';
      }).join('') : '<div class="item muted">Hali harakat yo\'q</div>') + '</div>';
      v.innerHTML = html;
    }).catch(function (e) { v.innerHTML = pageHead('Keshbek') + emptyBox('alert', 'Yuklanmadi', e.message); });
  }
  function viewFavorites(v) {
    v.innerHTML = pageHead('Sevimlilar', '', {sub: 'Sizga yoqqan tovarlar', fav: false}) + '<div class="grid" id="fgrid">' + skeleton(4) + '</div><div id="fmore"></div>';
    var list = [];
    api('/mobile/favorites?limit=300' + (S.branchId ? '&branch_id=' + S.branchId : '')).then(function (d) {
      list = (d.favorites || []).filter(function (f) { return f.tenant_id === tid(); }).map(normFav);
      S.favs = {};
      list.forEach(function (p) { S.favs[p.external_id] = 1; });
      syncFavBadges();
      var g = v.querySelector('#fgrid'), m = v.querySelector('#fmore');
      if (!g) return;
      g.innerHTML = list.map(cardHtml).join('');
      m.innerHTML = list.length ? '' : emptyBox('heart', 'Sevimlilar bo\'sh', 'Tovar rasmidagi yurakchani bosing — u shu yerda turadi.');
    }).catch(function (e) { var g = v.querySelector('#fgrid'); if (g) { g.innerHTML = ''; v.querySelector('#fmore').innerHTML = emptyBox('alert', 'Yuklanmadi', e.message); } });
    bindCards(v.querySelector('#fgrid'), function () { return list; });
  }
  function viewAddresses(v) {
    v.innerHTML = pageHead('Manzillarim') + '<div class="group" id="alist">' + loading() + '</div>' +
      '<h2 class="sect">Yangi manzil</h2><div class="fld" style="margin-top:0"><label for="a-label">Nomi</label><input id="a-label" maxlength="100" placeholder="Uy, ish…"></div>' +
      '<div class="fld"><label for="a-text">Manzil</label><textarea id="a-text" maxlength="500" placeholder="Ko\'cha, uy, kvartira, mo\'ljal"></textarea></div>' +
      '<div class="pad"><button class="btn block" id="a-add">Manzilni qo\'shish</button></div>';
    function load() {
      api('/mobile/addresses').then(function (d) {
        S.addresses = d.addresses || [];
        var box = v.querySelector('#alist');
        if (!box) return;
        box.innerHTML = S.addresses.length ? S.addresses.map(function (a) {
          return '<div class="item">' + ic('pin', 'ico') + '<span class="tx"><b>' + esc(a.label) + '</b><small>' + esc(a.address) + '</small></span>' +
            '<button class="linkbtn bad" data-del="' + a.id + '">O\'chirish</button></div>';
        }).join('') : '<div class="item muted">Saqlangan manzil yo\'q</div>';
      }).catch(function (e) { var box = v.querySelector('#alist'); if (box) box.innerHTML = '<div class="item muted">' + esc(e.message) + '</div>'; });
    }
    on(v, '[data-del]', 'click', function (e, el) {
      confirmBox('Manzil o\'chirilsinmi?', function () {
        api('/mobile/addresses/' + el.getAttribute('data-del'), { method: 'DELETE' }).then(function () { toast('Manzil o\'chirildi'); if (S.checkout.addressId === +el.getAttribute('data-del')) S.checkout.addressId = null; load(); })
          .catch(function (er) { alertBox(er.message); });
      });
    });
    v.querySelector('#a-add').onclick = function () {
      var text = v.querySelector('#a-text').value.trim(), label = v.querySelector('#a-label').value.trim();
      if (!text) { alertBox('Manzilni yozing'); return; }
      api('/mobile/addresses', { method: 'POST', body: { label: label || null, address: text } }).then(function () {
        v.querySelector('#a-text').value = ''; v.querySelector('#a-label').value = ''; haptic('ok'); toast('Manzil saqlandi'); load();
      }).catch(function (er) { alertBox(er.message); });
    };
    load();
  }
  function viewStores(v) {
    v.innerHTML = pageHead('Do\'konlar') + '<p class="sub">Tanlangan do\'kon bo\'yicha narx ko\'rsatiladi va buyurtma beriladi.</p>' +
      '<div class="group">' + (S.branches.length ? S.branches.map(function (b) {
        var map = b.latitude != null && b.longitude != null ? 'https://maps.google.com/?q=' + b.latitude + ',' + b.longitude : '';
        var mine = b.id === S.branchId;
        return '<div class="item">' + ic('store', 'ico') + '<span class="tx"><b>' + esc(b.name) + '</b>' + (mine ? '<small>Tanlangan</small>' : '') + '</span>' +
          (map ? '<button class="linkbtn" data-map="' + esc(map) + '">Xarita</button>' : '') +
          (mine ? ic('check', 'ico') : '<button class="btn sm soft" data-pick="' + b.id + '">Tanlash</button>') + '</div>';
      }).join('') : '<div class="item muted">Do\'konlar ro\'yxati yo\'q</div>') + '</div>';
    on(v, '[data-pick]', 'click', function (e, el) { setBranch(+el.getAttribute('data-pick')); render(); });
    on(v, '[data-map]', 'click', function (e, el) { var u = el.getAttribute('data-map'); try { tg.openLink(u); } catch (x) { window.open(u, '_blank'); } });
  }
  function viewProfile(v) {
    var a = S.account || {};
    var hasPhoto = !!a.avatar_url;
    v.innerHTML = pageHead('Profil') +
      '<div class="ava-card">' + avatarMarkup(a, 'ava-big') +
      '<div class="tx"><b>Profil surati</b><small>Rasm 320×320 ga keltiriladi va hisobingizda ko‘rinadi</small>' +
      '<div class="ava-acts">' +
      '<input class="vis-file" id="p-photo" type="file" accept="image/png,image/jpeg,image/webp,image/gif">' +
      '<label class="btn sm soft" for="p-photo">' + ic('camera') + (hasPhoto ? 'Almashtirish' : 'Surat yuklash') + '</label>' +
      (hasPhoto ? '<button type="button" class="btn sm danger" id="p-photo-del">O\'chirish</button>' : '') +
      '</div></div></div>' +
      '<div class="fld"><label for="p-name">Ism</label><input id="p-name" maxlength="255" value="' + esc(a.name || '') + '"></div>' +
      '<div class="fld"><label for="p-gender">Jinsi</label><select id="p-gender"><option value="">Ko\'rsatilmagan</option><option value="MALE"' + (a.gender === 'MALE' ? ' selected' : '') +
      '>Erkak</option><option value="FEMALE"' + (a.gender === 'FEMALE' ? ' selected' : '') + '>Ayol</option></select></div>' +
      '<div class="fld"><label for="p-birth">Tug\'ilgan sana</label><input id="p-birth" type="date" value="' + esc(a.birth_date || '') + '"></div>' +
      '<div class="fld"><label>Telefon</label><input value="' + esc(a.phone || '') + '" disabled></div>' +
      '<div class="pad"><button class="btn block" id="p-save">Saqlash</button></div>' +
      '<div class="fine">' + ic('info') + '<span>Ism hamma do\'konlarda bir xil ko\'rinadi. Telefon raqam Telegram orqali tasdiqlangan.</span></div>';
    loadAvatar();
    var photo = v.querySelector('#p-photo');
    if (photo) photo.onchange = function () {
      var f = photo.files && photo.files[0];
      if (!f) return;
      var okType = /^image\/(png|jpeg|webp|gif)$/i.test(f.type || '') || /\.(png|jpe?g|webp|gif)$/i.test(f.name || '');
      if (!okType) { alertBox('PNG, JPEG, WEBP yoki GIF rasm tanlang'); photo.value = ''; return; }
      if (f.size > 5 * 1024 * 1024) { alertBox('Rasm 5 MB dan katta bo\'lmasin'); photo.value = ''; return; }
      var preview = '';
      try { preview = URL.createObjectURL(f); } catch (e) {}
      var box = v.querySelector('.ava-big');
      if (box && preview) { box.classList.add('has-photo'); box.innerHTML = '<img src="' + preview + '" alt="">'; }
      var fd = new FormData();
      fd.append('photo', f);
      haptic('light');
      api('/mobile/me/avatar', { method: 'POST', form: fd }).then(function (d) {
        if (preview) { try { URL.revokeObjectURL(preview); } catch (e) {} }
        S.account = d.account; haptic('ok'); toast('Profil surati yangilandi');
        loadAvatar().then(function () { if (v.parentNode) viewProfile(v); });
      }).catch(function (e) {
        if (preview) { try { URL.revokeObjectURL(preview); } catch (e) {} }
        haptic('error'); alertBox(e.message || 'Surat yuklanmadi');
        if (v.parentNode) viewProfile(v);
      });
    };
    var del = v.querySelector('#p-photo-del');
    if (del) del.onclick = function () {
      confirmBox('Profil surati o‘chirilsinmi?', function () {
        api('/mobile/me/avatar', { method: 'DELETE' }).then(function (d) {
          S.account = d.account; haptic('ok'); toast('Profil surati o‘chirildi');
          loadAvatar().then(function () { if (v.parentNode) viewProfile(v); });
        }).catch(function (e) { alertBox(e.message || 'O‘chirilmadi'); });
      });
    };
    v.querySelector('#p-save').onclick = function () {
      var body = { name: v.querySelector('#p-name').value.trim() || null, gender: v.querySelector('#p-gender').value || '', birth_date: v.querySelector('#p-birth').value || '' };
      api('/mobile/me', { method: 'PATCH', body: body }).then(function (d) { S.account = d.account; haptic('ok'); toast('Profil saqlandi'); goBack(); })
        .catch(function (e) { alertBox(e.message); });
    };
  }
  function viewEmployees(v) {
    v.innerHTML = pageHead('Xodimlar') + '<div class="group" id="elist">' + loading() + '</div>' +
      '<h2 class="sect">Xodim qo\'shish</h2><div class="fld" style="margin-top:0"><label for="e-name">Ism</label><input id="e-name" maxlength="255"></div>' +
      '<div class="fld"><label for="e-phone">Telefon</label><input id="e-phone" type="tel" placeholder="+998 90 123 45 67"></div>' +
      '<div class="fld"><label for="e-role">Roli</label><select id="e-role"><option value="STAFF">Xodim</option><option value="MANAGER">Menejer</option><option value="HEAD">Rahbar</option></select></div>' +
      '<div class="pad"><button class="btn block" id="e-add">Xodimni qo\'shish</button></div>';
    var ROLES = { HEAD: 'Rahbar', MANAGER: 'Menejer', STAFF: 'Xodim' };
    function load() {
      api('/mobile/companies/' + tid() + '/employees').then(function (d) {
        var rows = (d.employees || []).filter(function (x) { return x.status === 'ACTIVE'; });
        var box = v.querySelector('#elist');
        if (!box) return;
        box.innerHTML = rows.length ? rows.map(function (x) {
          return '<div class="item">' + ic('user', 'ico') + '<span class="tx"><b>' + esc(x.name || '—') + '</b><small>' + esc(ROLES[x.role] || x.role) + '</small></span>' +
            (x.account_id !== (S.account || {}).id ? '<button class="linkbtn bad" data-rm="' + x.account_id + '">Chiqarish</button>' : '') + '</div>';
        }).join('') : '<div class="item muted">Xodim yo\'q</div>';
      }).catch(function (e) { var box = v.querySelector('#elist'); if (box) box.innerHTML = '<div class="item muted">' + esc(e.message) + '</div>'; });
    }
    on(v, '[data-rm]', 'click', function (e, el) {
      confirmBox('Xodim chiqarilsinmi?', function () {
        api('/mobile/companies/' + tid() + '/employees/' + el.getAttribute('data-rm'), { method: 'DELETE' }).then(function () { toast('Xodim chiqarildi'); load(); }).catch(function (er) { alertBox(er.message); });
      });
    });
    v.querySelector('#e-add').onclick = function () {
      var body = { name: v.querySelector('#e-name').value.trim(), phone: v.querySelector('#e-phone').value.trim(), role: v.querySelector('#e-role').value };
      if (!body.name || !body.phone) { alertBox('Ism va telefonni kiriting'); return; }
      api('/mobile/companies/' + tid() + '/employees', { method: 'POST', body: body }).then(function () {
        v.querySelector('#e-name').value = ''; v.querySelector('#e-phone').value = ''; haptic('ok'); toast('Xodim qo\'shildi'); load();
      }).catch(function (er) { alertBox(er.message); });
    };
    load();
  }
  function viewSuppliers(v) {
    v.innerHTML = pageHead('Yetkazib beruvchilar') + '<div class="group" id="slist">' + loading() + '</div>' +
      '<h2 class="sect">Qo\'shish</h2><div class="fld" style="margin-top:0"><label for="s-name">Nomi</label><input id="s-name" maxlength="255"></div>' +
      '<div class="fld"><label for="s-phone">Telefon</label><input id="s-phone" type="tel"></div><div class="fld"><label for="s-inn">STIR (INN)</label><input id="s-inn" maxlength="50"></div>' +
      '<div class="fld"><label for="s-note">Izoh</label><input id="s-note" maxlength="500"></div><div class="pad"><button class="btn block" id="s-add">Qo\'shish</button></div>';
    function load() {
      api('/mobile/companies/' + tid() + '/suppliers').then(function (d) {
        var rows = d.suppliers || [], box = v.querySelector('#slist');
        if (!box) return;
        box.innerHTML = rows.length ? rows.map(function (x) {
          return '<div class="item">' + ic('truck', 'ico') + '<span class="tx"><b>' + esc(x.name) + '</b><small>' + esc([x.phone, x.inn, x.note].filter(Boolean).join(' · ')) + '</small></span>' +
            '<button class="linkbtn bad" data-rm="' + x.id + '">O\'chirish</button></div>';
        }).join('') : '<div class="item muted">Ro\'yxat bo\'sh</div>';
      }).catch(function (e) { var box = v.querySelector('#slist'); if (box) box.innerHTML = '<div class="item muted">' + esc(e.message) + '</div>'; });
    }
    on(v, '[data-rm]', 'click', function (e, el) {
      confirmBox('O\'chirilsinmi?', function () {
        api('/mobile/companies/' + tid() + '/suppliers/' + el.getAttribute('data-rm'), { method: 'DELETE' }).then(function () { load(); }).catch(function (er) { alertBox(er.message); });
      });
    });
    v.querySelector('#s-add').onclick = function () {
      var body = { name: v.querySelector('#s-name').value.trim(), phone: v.querySelector('#s-phone').value.trim() || null,
                   inn: v.querySelector('#s-inn').value.trim() || null, note: v.querySelector('#s-note').value.trim() || null };
      if (!body.name) { alertBox('Nomini kiriting'); return; }
      api('/mobile/companies/' + tid() + '/suppliers', { method: 'POST', body: body }).then(function () {
        ['#s-name', '#s-phone', '#s-inn', '#s-note'].forEach(function (s) { v.querySelector(s).value = ''; }); haptic('ok'); load();
      }).catch(function (er) { alertBox(er.message); });
    };
    load();
  }

  boot();
})();
