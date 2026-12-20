/* TezSavdo veb-kassa — kassa dasturining («NaqdSavdoMobile», Klassik ko'rinish) brauzerdagi nusxasi.
 *
 * Bir sahifa, qayta yuklanmaydi. Hamma ma'lumot `window.WEBPOS.api` dagi JSON yo'llardan (fitnes zalda
 * `/retail-admin/fitness/pos/api`): `boot`, `catalog`, `lookup`, `categories`, `customers`, `checkout`, `sales`,
 * `sales/{id}`, `void/{id}`, `shift/open`. Qoidalar SERVERDA (smena, qoldiq, chegirma chegarasi, nasiya / keshbek)
 * — sahifa faqat oldindan ko'rsatadi va xatoni odam tilida chiqaradi. Keyinchalik magazin kassirlari uchun ham shu
 * fayl ishlatiladi: faqat `api` va `features` boshqa bo'ladi.
 *
 * Kassa dasturidan farqi (brauzer cheklovi): oflayn navbat, fiskal modul (E-POS), tarozi va markirovka yo'q.
 */
(function () {
  "use strict";

  var CFG = window.WEBPOS || {};
  var API = CFG.api || "";
  var KEY = CFG.storageKey || "webpos";
  var SO = "so‘m";

  // ------------------------------------------------------------------ yordamchilar
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(n) {
    var v = Math.round(Number(n) || 0), s = String(Math.abs(v)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    return (v < 0 ? "−" : "") + s;
  }
  function qtyText(q) {
    q = Number(q) || 0;
    return Math.abs(q - Math.round(q)) < 1e-9 ? String(Math.round(q)) : String(+q.toFixed(3)).replace(".", ",");
  }
  function num(text) {
    var v = parseFloat(String(text == null ? "" : text).replace(/\s| /g, "").replace(",", "."));
    return isFinite(v) ? v : 0;
  }
  function uid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "").slice(0, 24);
    return (Date.now().toString(36) + Math.random().toString(36).slice(2, 12));
  }
  function store(name, value) {
    try {
      if (value === undefined) return JSON.parse(localStorage.getItem(KEY + "." + name) || "null");
      localStorage.setItem(KEY + "." + name, JSON.stringify(value));
    } catch (e) { return null; }
  }
  var ICONS = {
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>',
    receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z"/><path d="M9 7h6M9 11h6M9 15h4"/>',
    people: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9"/><path d="M16 3.1a4 4 0 0 1 0 7.8"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
    pos: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    check: '<path d="m5 12 5 5 9-10"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    broom: '<path d="m15 3-5 9"/><path d="M6.5 13h7l2 8h-11Z"/><path d="M9 17v4M12 17v4"/>',
    back: '<path d="M10 6 4 12l6 6"/><path d="M4 12h16"/>',
    cash: '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 12h.01M18 12h.01"/>',
    card: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/>',
    qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 20h1M14 20h2M20 14v3"/>',
    wallet: '<path d="M20 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-2"/><path d="M16 12h5v4h-5a2 2 0 0 1 0-4Z"/>',
    down: '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12l4 4 4-4"/>',
    chev: '<path d="m9 6 6 6-6 6"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    box: '<path d="M21 8 12 3 3 8v8l9 5 9-5V8Z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
    gift: '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M12 8v13M19 12v9H5v-9M7.5 8a2.5 2.5 0 0 1 0-5C10 3 12 8 12 8s2-5 4.5-5a2.5 2.5 0 0 1 0 5"/>',
    ticket: '<path d="M3 8a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v2a2 2 0 0 0 0 4v2a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-2a2 2 0 0 0 0-4Z"/><path d="M13 6v2M13 11v2M13 16v2"/>',
    coins: '<circle cx="9" cy="9" r="6"/><path d="M15.1 9.6A6 6 0 1 1 9.6 15.1"/>',
    dial: '<circle cx="6" cy="6" r="1.2"/><circle cx="12" cy="6" r="1.2"/><circle cx="18" cy="6" r="1.2"/><circle cx="6" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18" cy="12" r="1.2"/><circle cx="12" cy="18" r="1.2"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7Z"/>',
    barcode: '<path d="M4 5v14M7 5v14M10 5v14M14 5v14M17 5v14M20 5v14"/>',
    hash: '<path d="M5 9h14M5 15h14M10 3 8 21M16 3l-2 18"/>',
    qty: '<path d="M4 7h16M4 12h10M4 17h6"/><path d="M18 14v6M15 17h6"/>',
    ok: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    err: '<circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    flip: '<path d="M7 7h11l-3-3M17 17H6l3 3"/>',
    door: '<path d="M3 21h18"/><path d="M5 21V4a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v17"/><path d="M14 12h.01"/>',
    printer: '<path d="M6 9V3h12v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M6 14v7h12v-7"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>'
  };
  function ic(name, cls) { return '<svg class="i ' + (cls || "") + '" viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[name] || "") + "</svg>"; }

  // ------------------------------------------------------------------ ovoz (fayl yo'q — WebAudio)
  var audio = null;
  function tone(freq, ms, type, gain) {
    if (settings.sound === false) return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      var o = audio.createOscillator(), g = audio.createGain();
      o.type = type || "sine"; o.frequency.value = freq;
      g.gain.value = gain || 0.06;
      o.connect(g); g.connect(audio.destination);
      o.start(); o.stop(audio.currentTime + ms / 1000);
    } catch (e) { /* ovozsiz ham ishlaydi */ }
  }
  function beep() { tone(1046, 60, "sine", 0.05); }
  function buzz() { tone(196, 170, "square", 0.04); }
  function chime() { tone(784, 90, "sine", 0.05); setTimeout(function () { tone(1175, 120, "sine", 0.05); }, 95); }

  // ------------------------------------------------------------------ holat
  var BOOT = null;
  var catalog = [], byId = {}, byCode = {};
  var categories = [];
  var settings = Object.assign({ sound: true, side: "right", panel: 380, coH: 330, grid: false, autoPrint: false },
    store("settings") || {});
  var tabs = store("tabs") || [];
  var active = store("active") || 0;
  if (!Array.isArray(tabs) || !tabs.length) tabs = [newTab(1)];
  if (active >= tabs.length) active = 0;
  var pay = null;          // ochiq to'lov paneli holati
  var buffer = "";         // klaviatura bufer
  var abc = false;         // QWERTY rejimi
  var busy = false;
  var online = navigator.onLine;
  var lastFocus = null;    // klaviatura yozadigan maydon
  var A = null;            // moslagich: ma'lumot manbai va do'kon qoidalari (`fitnessAdapter` / `window.WEBPOS_ADAPTER`)

  function newTab(n) { return { id: uid(), n: n, lines: [], customer: null, target: null, note: "", sel: null, ref: null }; }
  function tab() { return tabs[active]; }
  function save() { store("tabs", tabs); store("active", active); }
  function saveSettings() { store("settings", settings); }

  // ------------------------------------------------------------------ server
  function api(path, opts) {
    opts = opts || {};
    var init = { credentials: "same-origin", headers: { Accept: "application/json" } };
    if (opts.json !== undefined) {
      init.method = "POST"; init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json);
    } else if (opts.form) {
      init.method = "POST"; init.body = new URLSearchParams(opts.form);
    }
    return fetch(API + path, init).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "Server javobi buzuq (" + r.status + ")" }; })
        .then(function (j) {
          setOnline(true);
          if (r.status === 401 || r.status === 403 && !j.error) { j.error = j.error || "Ruxsat yo‘q — qayta kiring"; }
          if (!r.ok || j.ok === false) { var e = new Error(j.error || ("Xato: " + r.status)); e.code = j.code; throw e; }
          return j;
        });
    }, function (err) { setOnline(false); throw new Error("Server bilan aloqa yo‘q — internetni tekshiring"); });
  }
  function setOnline(v) { online = v; renderLink(); }

  /** Standart moslagich — fitnes zal kassasi (`/retail-admin/fitness/pos/api/*`). Magazin kassasi `static/webpos/retail.js`
   *  da `window.WEBPOS_ADAPTER(CORE)` bilan shu funksiyalarni almashtiradi (kassa dasturining API si bilan). */
  function fitnessAdapter() {
    return {
      boot: function () { return api("/boot"); },
      catalog: function () { return api("/catalog").then(function (j) { return j.items || []; }); },
      categories: function () { return api("/categories").then(function (j) { return j.items || []; }); },
      lookup: function (code) { return api("/lookup?barcode=" + encodeURIComponent(code)).then(function (j) { return j.item; }); },
      customers: function (q) { return api("/customers?q=" + encodeURIComponent(q)).then(function (j) { return j.items || []; }); },
      canAdd: function (p, next) {
        if (Number(p.stock) <= 0) return "out";          // fitnes: qoldiq atomar — minusga sotilmaydi
        if (next > Number(p.stock)) return "over";
        return "";
      },
      checkout: function (ctx) {
        var t = ctx.tab, a = ctx.amounts, tl = ctx.tills;
        var body = {
          client_ref: t.ref,
          lines: t.lines.map(function (l) { return { product_id: l.id, qty: l.qty }; }),
          pay: { cash: Math.max(0, (tl.cash || 0) - a.change), terminal: tl.terminal || 0, p2p: tl.p2p || 0,
                 bonus: ctx.bonus, debt: a.debt },
          customer_id: t.customer ? t.customer.id : "",
          discount: a.tt.discount, note: (t.note || "").trim(), debt_due_date: ctx.due
        };
        if (a.change > 0) body.cash_given = tl.cash;
        return api("/checkout", { json: body }).then(function (j) { return { receipt: j.receipt }; });
      },
      sales: function (days, q) {
        return api("/sales?days=" + days + "&q=" + encodeURIComponent(q)).then(function (j) {
          return { items: j.items || [], canVoid: !!j.can_void }; });
      },
      receipt: function (id) { return api("/sales/" + id).then(function (j) { return j.receipt; }); },
      voidSale: function (id, reason) { return api("/void/" + id, { form: { reason: reason } }).then(function (j) { return j.message; }); },
      openShift: function (cash) { return api("/shift/open", { json: { opening_cash: cash } }).then(function (j) { return j.shift; }); }
    };
  }

  // ------------------------------------------------------------------ katalog
  var TR = { "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "x" };
  function norm(s) {
    s = String(s || "").toLowerCase().replace(/[‘’ʻʼ'`´]/g, "");
    var out = "";
    for (var i = 0; i < s.length; i++) out += TR[s[i]] !== undefined ? TR[s[i]] : s[i];
    return out.replace(/h/g, "x").replace(/\s+/g, " ").trim();
  }
  function indexCatalog(items) {
    catalog = items; byId = {}; byCode = {};
    items.forEach(function (p) {
      p._n = norm(p.name);
      byId[p.id] = p;
      (p.barcodes || []).concat(p.barcode ? [p.barcode] : []).forEach(function (b) { if (b) byCode[String(b)] = p; });
      if (p.code) byCode["#" + String(p.code).toLowerCase()] = p;
    });
  }
  function loadCatalog(quiet) {
    return A.catalog().then(function (items) {
      indexCatalog(items || []);
      renderAll();
      if (!quiet) toast("Katalog yangilandi: " + catalog.length + " ta tovar", "ok");
    }).catch(function (e) { if (!quiet) toast(e.message, "err"); });
  }
  function search(q, limit) {
    var n = norm(q), raw = String(q || "").trim();
    if (!n) return [];
    var exact = byCode[raw] || byCode["#" + raw.toLowerCase()];
    var scored = [];
    catalog.forEach(function (p) {
      var r = -1;
      if (p === exact) r = 0;
      else if (p._n.indexOf(n) === 0) r = 1;
      else if ((" " + p._n).indexOf(" " + n) >= 0) r = 2;
      else if (p._n.indexOf(n) > 0) r = 3;
      else if ((p.barcodes || []).some(function (b) { return String(b).indexOf(raw) === 0; }) ||
               (p.code && String(p.code).toLowerCase().indexOf(raw.toLowerCase()) === 0)) r = 4;
      if (r >= 0) scored.push([r, p]);
    });
    scored.sort(function (a, b) { return a[0] - b[0] || a[1].name.localeCompare(b[1].name); });
    return scored.slice(0, limit || 8).map(function (x) { return x[1]; });
  }

  // ------------------------------------------------------------------ savat amallari
  function lineOf(pid) { return tab().lines.find(function (l) { return l.id === pid; }); }
  function inCart(pid) { var l = lineOf(pid); return l ? l.qty : 0; }
  var sweep = null;
  function addProduct(p, qty, opts) {
    opts = opts || {};
    qty = qty || 1;
    if (!p) return;
    var line = lineOf(p.id), next = Math.round(((line ? line.qty : 0) + qty) * 1000) / 1000;
    var verdict = A.canAdd(p, next, line, opts);
    if (verdict === "handled") return;                  // moslagich o'zi hal qildi (masalan og'irlik so'raydi)
    if (verdict === "out") {
      buzz();
      confirmDialog("Mahsulot tugagan", "«" + p.name + "» omborda tugagan — uni sotib bo‘lmaydi.", "OK", true);
      return;
    }
    if (verdict === "over") {
      buzz(); toast("Omborda faqat " + qtyText(p.stock) + " " + (p.unit || "dona") + " bor", "err"); return;
    }
    if (verdict && verdict !== "ok") { buzz(); toast(verdict, "err"); return; }
    if (line) { line.qty = next; line.at = Date.now(); if (opts.codes) line.codes = (line.codes || []).concat(opts.codes); }
    else { tab().lines.push({ id: p.id, qty: qty, at: Date.now(), codes: opts.codes || undefined }); }
    tab().sel = p.id; tab().ref = null;
    sweep = p.id;
    beep();
    if (opts.typed && line) toast("Miqdor oshirildi: " + p.name, "ok");
    save(); renderCart(); renderPanel(); if (pay) recalc();
  }
  function setQty(pid, q) {
    var p = byId[pid], line = lineOf(pid);
    if (!line) return;
    q = Math.max(0, Math.round(num(q) * 1000) / 1000);
    if (q <= 0) { removeLine(pid); return; }
    var v = p && q > line.qty ? A.canAdd(p, q, line, { set: true }) : "";
    if (v === "handled") return;
    if (v === "out" || v === "over") {
      buzz(); toast("Omborda faqat " + qtyText(p.stock) + " " + (p.unit || "dona") + " bor", "err");
      q = Math.max(0, Number(p.stock));
      if (q <= 0) return;
    } else if (v && v !== "ok") { buzz(); toast(v, "err"); return; }
    if (line.codes && line.codes.length > q) line.codes = line.codes.slice(0, Math.max(0, Math.floor(q)));   // markirovka: har dona — bitta kod
    line.qty = q; line.at = Date.now(); tab().ref = null;
    save(); renderCart(); renderPanel(); if (pay) recalc();
  }
  function removeLine(pid) {
    var t = tab(), idx = t.lines.findIndex(function (l) { return l.id === pid; });
    if (idx < 0) return;
    var removed = t.lines[idx], p = byId[pid];
    var row = $('.wp-row[data-id="' + pid + '"]');
    var finish = function () {
      t.lines.splice(t.lines.indexOf(removed), 1);
      if (A.onRemove) A.onRemove(removed, p, t);
      if (t.sel === pid) t.sel = null;
      t.ref = null;
      save(); renderCart(); renderPanel(); renderTabs(); if (pay) { if (!t.lines.length) closePay(); else recalc(); }
    };
    if (row) { row.classList.add("out"); setTimeout(finish, 240); } else finish();
    toast((p ? p.name : "Tovar") + " o‘chirildi", "info", { label: "QAYTARISH", fn: function () {
      if (!lineOf(pid)) { t.lines.push(removed); if (A.onRestore) A.onRestore(removed, p, t); save(); renderCart(); renderPanel(); }
    } });
  }
  function clearCart() {
    if (!tab().lines.length) return;
    if (A.onRemove) tab().lines.forEach(function (l) { A.onRemove(l, byId[l.id], tab()); });
    tab().lines = []; tab().sel = null; tab().target = null; tab().ref = null;
    save(); closePay(); renderAll(); toast("Savat tozalandi", "ok");
  }
  function handleCode(code, typed) {
    code = String(code || "").trim();
    if (!code) return;
    var p = byCode[code] || byCode["#" + code.toLowerCase()];
    if (p) { addProduct(p, 1, { typed: typed }); return; }
    if (A.parseCode && A.parseCode(code, typed)) return;      // tarozi yorlig'i, mijoz QR, chek kodi …
    A.lookup(code).then(function (item) {
      if (!item) throw new Error("Mahsulot katalogdan topilmadi");
      if (!byId[item.id]) { catalog.push(item); indexCatalog(catalog); }
      addProduct(byId[item.id], 1, { typed: typed });
    }).catch(function (e) { buzz(); toast(e.code === "NOT_FOUND" ? "Mahsulot katalogdan topilmadi" : e.message, "err"); });
  }

  // ------------------------------------------------------------------ hisob
  /** Qator hisobi: ro'yxat narxi × miqdor (yalpi), aksiya va qo'lda chegirma (moslagich beradi), sof summa. */
  function lineCalc() {
    var t = tab(), promo = A.discounts ? (A.discounts(t) || {}) : {}, out = {};
    t.lines.forEach(function (l) {
      var p = byId[l.id]; if (!p) return;
      var gross = Math.round(p.price * l.qty);
      var manual = l.price != null ? Math.round((p.price - l.price) * l.qty) : 0;   // manfiy — ustama
      var pr = promo[l.id] || null, pd = pr ? Math.min(Math.max(0, pr.amount), gross) : 0;
      out[l.id] = { gross: gross, promo: pd, promoName: pr ? pr.name : "", promotionId: pr ? pr.id : null,
                    manual: manual, net: Math.max(0, gross - pd - manual) };
    });
    return out;
  }
  function totals() {
    var t = tab(), gross = 0, units = 0, promo = 0, manual = 0, calc = lineCalc();
    t.lines.forEach(function (l) {
      var c = calc[l.id]; if (!c) return;
      gross += c.gross; promo += c.promo; manual += c.manual;
      units += byId[l.id] && byId[l.id].weighed ? 1 : l.qty;
    });
    var net = Math.max(0, gross - promo - manual);
    var target = t.target != null && t.target < net ? Math.max(0, Math.round(t.target)) : null;
    var total = target != null ? target : net;
    return { gross: gross, net: net, promo: promo, manual: manual, cart: net - total, total: total,
             discount: gross - total, units: units, lines: t.lines.length, calc: calc };
  }
  /** Kassir bergan chegirma foizi (aksiya hisobga olinmaydi — chegara faqat qo'lda chegirmaga). */
  function discountPercent(tt) {
    var own = tt.manual + tt.cart, base = tt.gross - tt.promo;
    return base > 0 ? Math.round((own / base) * 10000) / 100 : 0;
  }

  // ------------------------------------------------------------------ chizish: sarlavha
  function renderHeader() {
    var c = BOOT && BOOT.cashier ? BOOT.cashier.name : (CFG.user || "");
    $("#wp-hello").textContent = "Salom, " + (c || "kassir");
    $("#wp-avatar").textContent = (c || "K").trim().charAt(0).toUpperCase();
  }
  // ------------------------------------------------------------------ to'liq ekran (fullscreen) va PWA
  /* Egasi (2026-12-08): kassa to'liq ekranga chiqsin — ikki yo'l birga:
     (1) PWA — sahifa ilova sifatida o'rnatiladi (manifest: `display: standalone`, chromesiz oyna);
     (2) Fullscreen API — sozlama `fullscreen`: `auto` (o'rnatilgan ilovada kirishda o'zi),
         `manual` (faqat tugma bilan), `off` (hech qachon). Sozlama kassada saqlanadi (qurilmaga xos).
     `Esc` API'dan chiqaradi — buni bloklab bo'lmaydi (brauzer xavfsizligi); PWA'da ilova yopilmaydi,
     kassir tugmani qayta bosadi. */
  function isStandalone() {
    try {
      return !!(window.matchMedia && matchMedia("(display-mode: standalone)").matches) ||
        !!window.navigator.standalone || !!window.WEBPOS_PWA_STANDALONE;
    } catch (e) { return false; }
  }
  function isFullscreen() {
    return !!(document.fullscreenElement || document.webkitFullscreenElement || document.msFullscreenElement);
  }
  function enterFullscreen() {
    var el = document.documentElement;
    var fn = el.requestFullscreen || el.webkitRequestFullscreen || el.msRequestFullscreen;
    if (!fn) return Promise.reject(new Error("Brauzer to'liq ekranni qo'llab-quvvatlamaydi"));
    try { return Promise.resolve(fn.call(el)); } catch (e) { return Promise.reject(e); }
  }
  function exitFullscreen() {
    var fn = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
    if (fn) { try { fn.call(document); } catch (e) { /* */ } }
  }
  function toggleFullscreen() {
    if (isFullscreen()) { exitFullscreen(); return; }
    enterFullscreen().catch(function (e) { toast(e.message || "To'liq ekran ochilmadi", "err"); });
  }
  /** Sozlama bo'yicha: `auto` — o'rnatilgan ilovada kirishda o'zi to'liq ekranga; `manual`/`off` — yo'q.
   *  Brauzer foydalanuvchi imo-ishorasisiz fullscreen'ga ruxsat bermaydi — shuning uchun birinchi
   *  bosishda (keydown/pointerdown) urinamiz va darhol o'chirib qo'yamiz (bir marta). */
  function applyFullscreenSetting() {
    syncFullscreenIcon();
    var mode = settings.fullscreen || "manual";
    if (mode !== "auto" || !isStandalone() || isFullscreen()) return;
    if (!document.documentElement.requestFullscreen) return;
    var once = function () {
      document.removeEventListener("pointerdown", once, true);
      document.removeEventListener("keydown", once, true);
      if (settings.fullscreen === "auto" && isStandalone() && !isFullscreen()) {
        enterFullscreen().catch(function () { /* imo-ishora yetmadi — jimgina */ });
      }
    };
    document.addEventListener("pointerdown", once, true);
    document.addEventListener("keydown", once, true);
  }

  /** SERVICE WORKER — faqat kassa sahifasida (`scope` serverda tor: `/retail-admin/kassa`). Xato jimgina:
   *  ro'yxatga olish ishlamasa kassa avvalgidek ishlaydi. */
  function registerServiceWorker() {
    if (!CFG.pwa || !("serviceWorker" in navigator)) return;
    try {
      navigator.serviceWorker.register("/retail-admin/kassa-sw.js", { scope: "/retail-admin/kassa" })
        .catch(function () { /* tor scope ruxsat bermasa — o'rnatilmasdan qoladi, zarar yo'q */ });
    } catch (e) { /* */ }
  }
  function syncFullscreenIcon() {
    var b = $("#wp-full"); if (!b) return;
    b.classList.toggle("on", isFullscreen());
    b.setAttribute("aria-label", isFullscreen() ? "To‘liq ekrandan chiqish" : "To‘liq ekran");
    b.setAttribute("data-tip", isFullscreen() ? "To‘liq ekrandan chiqish" : "To‘liq ekran (F11)");
  }
  function renderLink() {
    var el = $("#wp-link"); if (!el) return;
    el.className = "wp-link" + (online ? "" : " off");
    el.innerHTML = "<i></i><span>" + (online ? "Onlayn" : "Oflayn") + "</span>" + (online ? ic("bolt") : "");
  }

  // ------------------------------------------------------------------ tablar
  function renderTabs() {
    var box = $("#wp-tabs");
    box.innerHTML = tabs.map(function (t, i) {
      var count = t.lines.length;
      return '<span class="wp-tab' + (i === active ? " on" : "") + '" data-tab="' + i + '" role="tab" aria-selected="' + (i === active) + '">' +
        "Mijoz " + t.n + (count ? " · " + count : "") +
        (tabs.length > 1 ? '<button type="button" class="x" data-close="' + i + '" aria-label="Tabni yopish">×</button>' : "") + "</span>";
    }).join("") + '<button type="button" class="wp-tab-add" id="wp-tab-add" aria-label="Yangi mijoz tabi">' + ic("plus") + "</button>";
  }
  function switchTab(i) { if (i === active) return; closePay(); active = i; save(); renderAll(); }
  function addTab() {
    var n = 1; while (tabs.some(function (t) { return t.n === n; })) n++;
    tabs.push(newTab(n)); switchTab(tabs.length - 1);
  }
  function closeTab(i) {
    var t = tabs[i];
    var go = function () { tabs.splice(i, 1); if (!tabs.length) tabs.push(newTab(1)); if (active >= tabs.length) active = tabs.length - 1; closePay(); save(); renderAll(); };
    if (t.lines.length) confirmDialog("Tabni yopish", "«Mijoz " + t.n + "» dagi mahsulotlar o‘chiriladi. Yopilsinmi?", "Yopish").then(function (yes) { if (yes) go(); });
    else go();
  }

  // ------------------------------------------------------------------ qidiruv
  var resIndex = 0, resItems = [], searchTimer = null;
  function renderResults() {
    var box = $("#wp-results"), q = $("#wp-q").value.trim();
    if (!q) { box.hidden = true; return; }
    box.hidden = false;
    if (!resItems.length) { box.innerHTML = '<div class="wp-res-none">Mahsulot katalogdan topilmadi</div>'; return; }
    box.innerHTML = resItems.map(function (p, i) {
      return '<button type="button" class="wp-res' + (i === resIndex ? " on" : "") + '" data-add="' + p.id + '">' +
        '<span class="nm"><b>' + esc(p.name) + "</b><small>Kod: " + esc(p.code || p.barcode || p.id) + " · " + qtyText(p.stock) + " " + esc(p.unit || "dona") + "</small></span>" +
        '<span class="pr">' + fmt(p.price) + " " + SO + "</span>" + ic("plus", "add") + "</button>";
    }).join("");
  }
  function onSearchInput() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { resItems = search($("#wp-q").value, 8); resIndex = 0; renderResults(); }, 180);
  }
  function pickResult(p) {
    if (!p) return;
    addProduct(p, 1, { typed: true });
    $("#wp-q").value = ""; resItems = []; renderResults(); $("#wp-q").focus();
  }

  // ------------------------------------------------------------------ savat chizish
  function renderCart() {
    var box = $("#wp-cart"), t = tab();
    box.classList.toggle("grid", !!settings.grid);
    if (settings.grid) box.style.setProperty("--cols", box.clientWidth >= 2000 ? 6 : box.clientWidth >= 1500 ? 4 : box.clientWidth >= 1000 ? 3 : 2);
    if (!t.lines.length) {
      box.innerHTML = '<div class="wp-empty"><div class="glyph" aria-hidden="true">' + new Array(18).join("<i></i>") + "</div>" +
        "<h2>Hali hech narsa sanalmadi</h2><p>Skaner bilan shtrix-kodni skanerlang yoki mahsulotni nomi, kodi bo‘yicha qidiring.</p>" +
        '<div class="acts"><button type="button" class="wp-btn tonal" data-act="catalog">' + ic("grid") + " Katalog</button>" +
        '<button type="button" class="wp-btn" data-act="focus-search">' + ic("search") + " Mahsulot qidirish</button></div>" +
        '<div class="wp-kbd" style="margin-top:6px"><span><kbd>F2</kbd>qidiruv</span><span><kbd>F4</kbd>mijoz</span><span><kbd>F8</kbd>sotuvlar</span><span><kbd>F9</kbd>sotish</span><span><kbd>Del</kbd>qatorni o‘chirish</span></div></div>';
      return;
    }
    var rows = t.lines.slice().sort(function (a, b) { return b.at - a.at; }), calc = lineCalc();
    box.innerHTML = rows.map(function (l) {
      var p = byId[l.id] || { name: "Tovar #" + l.id, price: 0, stock: 0, unit: "dona" };
      var c = calc[l.id] || { gross: 0, net: 0, promo: 0, manual: 0 };
      var out = Number(p.stock) <= 0, unit = esc(p.unit || (p.weighed ? "kg" : "dona"));
      var left = (out ? '<span class="pill bad">Tugagan</span>' : "") + (p.bundle ? '<span class="pill set">To‘plam</span>' : "") +
        (l.codes && l.codes.length ? '<span class="pill set">Markirovka · ' + l.codes.length + "</span>" : "") +
        '<span class="code">Kod: ' + esc(p.code || p.barcode || p.id) + "</span><span>· " + qtyText(Math.max(0, p.stock - l.qty)) + " " + unit + " qoladi</span>";
      var unitPrice = l.price != null ? l.price : p.price;
      var calcText = qtyText(l.qty) + (p.weighed ? " kg" : "") + " × " + fmt(unitPrice) +
        (l.price != null && l.price !== p.price ? ' <s class="muted">' + fmt(p.price) + "</s>" : "") +
        (c.promo ? ' <span class="promo">★ ' + esc(c.promoName || "Aksiya") + " −" + fmt(c.promo) + "</span>" : "");
      var control = p.weighed
        ? '<button type="button" class="wp-weigh" data-q title="Og‘irlikni o‘zgartirish">' + ic("qty") + qtyText(l.qty) + " kg</button>"
        : '<div class="wp-step" data-step="' + l.id + '"><button type="button" data-dec aria-label="Kamaytirish">' + ic(l.qty <= 1 ? "trash" : "minus") + "</button>" +
          '<span class="q" data-q tabindex="0" title="Miqdorni yozish">' + qtyText(l.qty) + "</span>" +
          '<button type="button" data-inc aria-label="Ko‘paytirish">' + ic("plus") + "</button></div>";
      return '<div class="wp-row' + (t.sel === l.id ? " sel" : "") + '" data-id="' + l.id + '">' +
        (sweep === l.id ? '<span class="laser"></span>' : "") +
        '<div class="body"><div class="l1"><span class="nm" title="' + esc(p.name) + '">' + esc(p.name) + '</span><span class="sum">' + fmt(c.net) + " " + SO + "</span></div>" +
        '<div class="l2"><span class="left">' + left + '</span><span class="calc">' + calcText + "</span></div></div>" +
        control + '<button type="button" class="del" data-del aria-label="O‘chirish">' + ic("trash") + "</button></div>";
    }).join("");
    sweep = null;
  }

  // ------------------------------------------------------------------ yon panel
  function renderPanel() {
    var tt = totals(), t = tab();
    $("#wp-units").textContent = qtyText(tt.units);
    $("#wp-total").innerHTML = fmt(tt.total) + "<small>" + SO + "</small>";
    $("#wp-gross").hidden = !tt.discount; $("#wp-gross").textContent = fmt(tt.gross) + " " + SO;
    $("#wp-disc").hidden = !tt.discount; $("#wp-disc").textContent = "−" + fmt(tt.discount) + " " + SO;
    var st = $("#wp-station"), shift = BOOT && BOOT.shift;
    if (A.stationRow && BOOT) A.stationRow(st);
    else if (!BOOT) st.innerHTML = ic("pos") + "<span>Yuklanmoqda…</span>";
    else if (shift) { st.className = "wp-station"; st.innerHTML = ic("pos") + "<span>" + esc(CFG.title || "Kassa") + " · smena " + esc(shift.opened_at) + " dan</span>"; }
    else { st.className = "wp-station bad"; st.innerHTML = ic("lock") + "<span>Smena ochilmagan</span>" + (BOOT.can_sell ? '<button type="button" data-act="open-shift">Smena ochish</button>' : ""); }
    var cust = $("#wp-cust");
    cust.classList.toggle("on", !!t.customer);
    cust.title = t.customer ? "Mijoz: " + t.customer.name : "Mijozlar";
    renderSell();
  }
  function sellBlock() {
    if (!BOOT) return "Yuklanmoqda";
    if (A.sellBlock) return A.sellBlock() || "";
    if (!BOOT.can_sell) return "Sotish huquqi yo‘q";
    if (!BOOT.shift) return "Smena ochilmagan";
    return "";
  }
  function renderSell() {
    var b = $("#wp-sell"), block = sellBlock(), t = tab();
    if (busy) { b.disabled = true; b.innerHTML = '<span class="wp-spin"></span> Yuborilmoqda…'; return; }
    if (block) { b.disabled = true; b.innerHTML = ic("lock") + ' <span>Sotish</span> <span class="lock">· ' + esc(block) + "</span>"; return; }
    if (pay) { var v = validate(); b.disabled = !!v; b.innerHTML = ic("check") + " Sotuvni yakunlash"; b.title = v || ""; return; }
    b.disabled = !t.lines.length; b.title = ""; b.innerHTML = ic("pos") + " Sotish";
  }

  // ------------------------------------------------------------------ klaviatura (TEZ KIRITISH)
  var KEYROWS = [["7", "8", "9", "C"], ["4", "5", "6", "BS"], ["1", "2", "3", "DEL"], ["0", ".", "00", "CLR"]];
  var QWERTY = ["qwertyuiop", "asdfghjkl'", "zxcvbnm,.-"];
  function editable() {
    var el = document.activeElement;
    if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA") && !el.readOnly && el.type !== "checkbox" && el.type !== "date") return el;
    if (lastFocus && document.body.contains(lastFocus) && lastFocus.dataset.keep === "1") return lastFocus;
    return null;
  }
  function renderPad() {
    var field = editable(), d = $("#wp-display");
    if (field) { d.className = "wp-display hint"; d.textContent = "Tanlangan maydonga yozilmoqda"; }
    else { d.className = "wp-display"; d.innerHTML = buffer ? esc(buffer) : '<span class="ph">Raqam kiriting</span>'; }
    $("#wp-abc").textContent = abc ? "123" : "ABC";
    var keys = $("#wp-keys");
    if (abc) {
      keys.style.gridTemplateColumns = "repeat(10,1fr)";
      keys.innerHTML = QWERTY.map(function (row) { return row.split("").map(function (ch) { return '<button type="button" class="wp-key" data-k="' + esc(ch) + '">' + esc(ch) + "</button>"; }).join(""); }).join("") +
        '<button type="button" class="wp-key soft" data-k="SP" style="grid-column:span 6">probel</button><button type="button" class="wp-key soft" data-k="BS" style="grid-column:span 2">' + ic("back") + '</button><button type="button" class="wp-key danger" data-k="C" style="grid-column:span 2">C</button>';
    } else {
      keys.style.gridTemplateColumns = "";
      keys.innerHTML = KEYROWS.map(function (row) {
        return row.map(function (k) {
          if (k === "C") return '<button type="button" class="wp-key danger" data-k="C">C</button>';
          if (k === "BS") return '<button type="button" class="wp-key soft" data-k="BS" aria-label="O‘chirish">' + ic("back") + "</button>";
          if (k === "DEL") return '<button type="button" class="wp-key danger" data-k="DEL" title="Tanlangan qatorni o‘chirish">' + ic("trash") + "</button>";
          if (k === "CLR") return '<button type="button" class="wp-key danger" data-k="CLR" title="Savatni tozalash">' + ic("broom") + "</button>";
          return '<button type="button" class="wp-key" data-k="' + k + '">' + k + "</button>";
        }).join("");
      }).join("");
    }
    var ap = $("#wp-apply");
    if (field) { ap.className = "wp-apply single"; ap.style.gridTemplateColumns = ""; ap.innerHTML = '<button type="button" class="wp-key accent" data-k="OK">OK</button>'; }
    else {
      ap.className = "wp-apply";
      var keys = [["Tez", "grid", "QUICK"], ["ShK", "barcode", "BAR"], ["Kod", "hash", "CODE"], ["Miqdor", "qty", "QTY"]];
      if (A.applyKeys) keys = keys.concat(A.applyKeys());
      ap.style.gridTemplateColumns = "repeat(" + keys.length + ",1fr)";
      ap.innerHTML = keys.map(function (a) {
        return '<button type="button" class="wp-key tint" data-k="' + a[2] + '">' + ic(a[1]) + esc(a[0]) + "</button>";
      }).join("");
    }
  }
  function typeInto(el, text, back) {
    var s = el.selectionStart, e = el.selectionEnd, v = el.value;
    if (s == null) { s = e = v.length; }
    if (back) { if (s === e && s > 0) s--; el.value = v.slice(0, s) + v.slice(e); el.setSelectionRange(s, s); }
    else { el.value = v.slice(0, s) + text + v.slice(e); el.setSelectionRange(s + text.length, s + text.length); }
    el.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function padKey(k) {
    var field = editable();
    if (field) {
      if (k === "OK") { field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); field.blur(); lastFocus = null; renderPad(); return; }
      if (k === "BS") return typeInto(field, "", true);
      if (k === "C") { field.value = ""; field.dispatchEvent(new Event("input", { bubbles: true })); return; }
      if (k === "SP") return typeInto(field, " ");
      if (/^(DEL|CLR)$/.test(k)) return;
      return typeInto(field, k);
    }
    if (k === "C") buffer = "";
    else if (k === "BS") buffer = buffer.slice(0, -1);
    else if (k === "DEL") { var t = tab(); var pid = t.sel || (t.lines.slice().sort(function (a, b) { return b.at - a.at; })[0] || {}).id; if (pid) removeLine(pid); }
    else if (k === "CLR") clearCart();
    else if (k === "SP") buffer += " ";
    else if (k === "QUICK") openCatalog(buffer);
    else if (/^(BAR|CODE|QTY|[A-Z]+_X)$/.test(k)) {
      if (!buffer) { buzz(); $("#wp-display").animate([{ transform: "translateX(-4px)" }, { transform: "translateX(4px)" }, { transform: "none" }], 160); return; }
      if (A.onApplyKey && A.onApplyKey(k, buffer)) { buffer = ""; renderPad(); return; }
      if (k === "BAR") handleCode(buffer, true);
      else if (k === "CODE") {
        var p = byCode["#" + buffer.toLowerCase()] || byId[parseInt(buffer, 10)];
        if (p) addProduct(p, 1, { typed: true }); else { buzz(); toast("Bu kodli mahsulot yo‘q: " + buffer, "err"); }
      } else {
        var tt = tab(), id = tt.sel || (tt.lines.slice().sort(function (a, b) { return b.at - a.at; })[0] || {}).id;
        if (!id) { buzz(); toast("Avval tovar qo‘shing", "err"); return; }
        setQty(id, num(buffer));
      }
      buffer = "";
    } else if (buffer.length < 13) {
      if (k === "." && buffer.indexOf(".") >= 0) return;
      buffer += k;
    }
    renderPad();
  }

  // ------------------------------------------------------------------ to'lov paneli
  function openPay() {
    var block = sellBlock();
    if (block) { buzz(); toast(block, "err"); return; }
    var t = tab();
    if (!t.lines.length) return;
    if (!t.ref) t.ref = uid();
    var tt = totals(), methods = BOOT.pay_methods || [], tills = {};
    methods.forEach(function (m, i) { tills[m.key] = i === 0 ? tt.total : 0; });
    var first = methods.length ? methods[0].key : "";
    pay = { tills: tills, rest: first, auto: true, bonus: 0, due: null, dueCustom: "", editTarget: false };
    save();
    renderPay();
    var el = $('.wp-amt input[data-till="' + first + '"]'); if (el) { el.focus(); el.select(); }
    renderSell();
  }
  function closePay() {
    pay = null;
    var co = $("#wp-co"); if (co) co.hidden = true;
    $("#wp-cart").style.paddingBottom = "";
    renderSell();
  }
  function maxBonus(total) {
    var b = BOOT && BOOT.bonus; if (!b || !b.enabled) return 0;
    var cap = b.max_percent && b.max_percent < 100 ? Math.floor(total * b.max_percent / 100) : total;
    return Math.max(0, cap);
  }
  /** Qaytim beriladigan usul (naqd kassa): birinchi `change: true` usul. */
  function changeKey() {
    var m = (BOOT.pay_methods || []).find(function (x) { return x.change; });
    return m ? m.key : null;
  }
  function debtAllowed() { return !!tab().customer && BOOT.debt_allowed !== false; }
  function amounts() {
    var tt = totals(), t = tab(), tl = pay.tills, paidTills = 0, cash = 0;
    (BOOT.pay_methods || []).forEach(function (m) { var v = tl[m.key] || 0; paidTills += v; if (m.change) cash += v; });
    var paid = paidTills + pay.bonus;
    var excess = paid - tt.total, change = 0, overpaid = false;
    if (excess > 0) { if (excess <= cash) change = excess; else overpaid = true; }
    var short = Math.max(0, tt.total - paid), debt = debtAllowed() ? short : 0;
    return { tt: tt, paid: paid, change: change, overpaid: overpaid, short: debt ? 0 : short, debt: debt, changeKey: changeKey() };
  }
  function recalc(edited) {
    if (!pay) return;
    var tt = totals(), tl = pay.tills, others = 0;
    if (pay.bonus > tt.total) pay.bonus = tt.total;
    if (pay.auto) {
      Object.keys(tl).forEach(function (k) { if (k !== pay.rest) others += tl[k]; });
      var rest = tt.total - pay.bonus - others;
      if (rest < 0) {
        var over = -rest; rest = 0;
        Object.keys(tl).forEach(function (k) { if (k !== pay.rest && k !== edited && over > 0) { var cut = Math.min(tl[k], over); tl[k] -= cut; over -= cut; } });
      }
      tl[pay.rest] = rest;
    }
    renderPay(true);
  }
  function validate() {
    if (!pay) return "";
    var a = amounts(), t = tab();
    if (!t.lines.length) return "Savat bo‘sh";
    if (a.tt.total <= 0 && a.tt.gross <= 0) return "Jami 0";
    if (a.overpaid) return "To‘lov summadan oshib ketdi";
    if (a.short > 0) return t.customer && BOOT.debt_allowed === false
      ? "Yetmayapti: " + fmt(a.short) + " " + SO + " — qarzga sotish o‘chirilgan"
      : "Yetmayapti: " + fmt(a.short) + " " + SO;
    if (BOOT.discount_limit != null && discountPercent(a.tt) > BOOT.discount_limit) return "Chegirma " + BOOT.discount_limit + "% dan oshmasin";
    if (pay.bonus > maxBonus(a.tt.total)) return "Keshbek chegaradan oshdi";
    if (t.customer && pay.bonus > (t.customer.bonus || 0)) return "Keshbek yetmaydi";
    if (a.debt > 0 && BOOT.debt_due_required && !dueValue()) return "Qarzni qaytarish sanasini tanlang";
    if (A.validate) { var extra = A.validate(a, t); if (extra) return extra; }
    return "";
  }
  function dueValue() {
    if (!pay || !pay.due) return "";
    if (pay.due === "custom") return pay.dueCustom || "";
    var d = new Date(); d.setDate(d.getDate() + pay.due);
    return d.toISOString().slice(0, 10);
  }
  var METHOD_ICON = { cash: "cash", terminal: "card", p2p: "qr", card: "card", qr: "qr", wallet: "wallet" };
  function renderPay(keepFocus) {
    if (!pay) return;
    var co = $("#wp-co"), card = $("#wp-co-card"), a = amounts(), tt = a.tt, t = tab();
    co.hidden = false;
    card.style.setProperty("--co-h", (settings.coH || 330) + "px");
    var focused = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.till : null;
    var caret = focused ? document.activeElement.selectionStart : null;
    var custPill = t.customer ? '<button type="button" class="wp-cpill" data-act="customer">' + ic("people") + esc(t.customer.name) + "</button>"
      : '<button type="button" class="wp-cpill' + (a.short > 0 ? " red" : "") + '" data-act="customer">' + ic("people") + "Naqd xaridor</button>";
    var pct = discountPercent(tt);
    var fig2 = a.overpaid ? '<div class="wp-fig bad"><span>To‘lov summadan oshib ketdi</span><b>' + fmt(a.paid - tt.total) + "</b></div>"
      : a.debt > 0 ? '<div class="wp-fig bad"><span>Qarz</span><b>' + fmt(a.debt) + "</b></div>"
      : a.short > 0 ? '<div class="wp-fig bad"><span>Yetmayapti</span><b>' + fmt(a.short) + "</b></div>"
      : '<div class="wp-fig ok"><span>Qaytim</span><b>' + fmt(a.change) + "</b></div>";
    var due = a.debt > 0 ? '<div class="wp-due"><div class="wp-due-h">Qarzni qaytarish sanasi <small class="' + (BOOT.debt_due_required ? "req" : "") + '">' + (BOOT.debt_due_required ? "majburiy" : "ixtiyoriy") + "</small></div>" +
      '<div class="wp-chips">' + [[3, "3 kun"], [7, "1 hafta"], [14, "2 hafta"], [30, "1 oy"], ["custom", "Boshqa sana"]].map(function (d) {
        return '<button type="button" class="wp-chip' + (pay.due === d[0] ? " on" : "") + '" data-due="' + d[0] + '">' + d[1] + "</button>"; }).join("") + "</div>" +
      (pay.due === "custom" ? '<input type="date" class="wp-field" style="height:38px" id="wp-due-date" value="' + esc(pay.dueCustom) + '" min="' + new Date().toISOString().slice(0, 10) + '">' : "") + "</div>" : "";
    var cardA = '<div class="wp-pc"><div class="wp-pc-h">' + ic("wallet") + "To‘lanishi kerak<span class=\"pill\">" + custPill + "</span></div>" +
      '<div class="wp-big" data-act="target" title="Yakuniy summa (chegirma)"><b>' + fmt(tt.total) + "</b><small>" + SO + "</small>" + ic(BOOT.discount_limit === 0 ? "lock" : "chev") + "</div>" +
      (tt.discount ? '<div class="wp-gross">' + fmt(tt.gross) + " " + SO + "</div>" : "") +
      (pay.editTarget ? '<div class="wp-final"><label for="wp-target">Yakuniy summa</label><div class="wp-amt"><input id="wp-target" data-keep="1" inputmode="numeric" value="' + fmt(tt.total) + '"><span>' + SO + "</span></div>" +
        '<span class="pct">Chegirma foizi: ' + pct + "%" + (BOOT.discount_limit != null ? " (chegara " + BOOT.discount_limit + "%)" : "") + "</span></div>" : "") +
      '<div class="wp-figs"><div class="wp-fig"><span>To‘landi</span><b>' + fmt(a.paid) + "</b></div>" + fig2 + "</div>" + due +
      '<div class="wp-switches"><span class="wp-switch">Chek: <button type="button" class="wp-sw" role="switch" aria-label="Chekni chop etish" aria-checked="' + (settings.autoPrint ? "true" : "false") + '" data-act="autoprint"></button></span></div></div>';
    var methods = (BOOT.pay_methods || []);
    var rows = methods.map(function (m) {
      var v = pay.tills[m.key] || 0;
      return '<div class="wp-till' + (v > 0 ? " on" : "") + '">' + ic(METHOD_ICON[m.icon] || METHOD_ICON[m.key] || "wallet") +
        '<span class="nm">' + esc(m.label) + (m.key === pay.rest && pay.auto ? "<small>qolgani shu yerga</small>" : "") + "</span>" +
        '<span class="wp-amt"><input inputmode="numeric" data-till="' + m.key + '" data-keep="1" value="' + (v ? fmt(v) : "") + '" placeholder="0"><span>' + SO + "</span></span>" +
        '<button type="button" class="wp-rest" data-rest="' + m.key + '" title="Qolgani">' + ic("down") + "</button></div>";
    }).join("");
    var bonusRow = "";
    if (t.customer && BOOT.bonus && BOOT.bonus.enabled && (t.customer.bonus || 0) > 0) {
      bonusRow = pay.bonus > 0
        ? '<div class="wp-till on">' + ic("gift") + '<span class="nm">Keshbek<small>' + fmt(t.customer.bonus) + " " + SO + ' bor</small></span><span class="wp-amt"><input inputmode="numeric" data-bonus="1" data-keep="1" value="' + fmt(pay.bonus) + '"><span>' + SO + '</span></span><button type="button" class="wp-rest" data-act="bonus-off" title="Keshbekni olib tashlash">' + ic("x") + "</button></div>"
        : '<div class="wp-till">' + ic("gift") + '<span class="nm">Keshbek<small>' + fmt(t.customer.bonus) + " " + SO + ' bor</small></span><span></span><button type="button" class="wp-btn tonal" style="height:36px;padding:0 10px;grid-column:span 1;width:auto" data-act="bonus-on">Ishlatish</button></div>';
    }
    var quick = quickAmounts(tt.total - pay.bonus);
    var hints = [];
    if (!t.customer && amounts().short > 0 && BOOT.debt_allowed !== false) hints.push("Nasiya (qarz): " + fmt(amounts().short) + " " + SO + " — mijozni tanlang");
    var v = validate(); if (v && hints.indexOf(v) < 0 && !/Yetmayapti/.test(v)) hints.push(v);
    var B = '<div class="wp-pc"><div class="wp-pc-h">' + ic("coins") + 'Ko‘p usulda to‘lov<span class="pill muted" style="font-weight:800">' + methods.length + " ta usul</span></div>" + bonusRow + rows +
      '<div class="wp-quick"><span class="lbl">Mijoz berdi:</span>' + quick.map(function (q, i) { return '<button type="button" data-given="' + q + '">' + (i === 0 ? "Aniq" : fmt(q)) + "</button>"; }).join("") + "</div>" +
      (hints.length ? '<div class="wp-hints">' + hints.map(esc).map(function (h) { return "<span>" + h + "</span>"; }).join("") + "</div>" : "") + "</div>";
    var C = '<div class="wp-pc wp-co-note"><div class="wp-pc-h">' + ic("receipt") + "Kassir izohi</div>" +
      '<textarea id="wp-note" data-keep="1" maxlength="500" placeholder="Chek yoki mijoz bo‘yicha izoh (ixtiyoriy)…">' + esc(t.note || "") + "</textarea>" +
      '<div class="wp-chips">' + (A.noteChips || ["Doimiy mijoz", "A’zo", "Sovg‘a"]).map(function (c) { return '<button type="button" class="wp-chip" data-note="' + esc(c) + '">' + esc(c) + "</button>"; }).join("") + "</div></div>";
    card.innerHTML = '<div class="wp-co-grid">' + cardA + B + C + "</div>";
    $("#wp-cart").style.paddingBottom = (co.offsetHeight + 24) + "px";
    if (keepFocus && focused) {
      var el = $('.wp-amt input[data-till="' + focused + '"]');
      if (el) { el.focus(); try { el.setSelectionRange(el.value.length, el.value.length); } catch (e) { /* */ } }
    }
    renderSell();
  }
  function quickAmounts(due) {
    due = Math.max(0, Math.round(due));
    var out = [due];
    [5000, 10000, 50000, 100000, 200000].forEach(function (step) {
      var v = Math.ceil(due / step) * step; if (v > due && out.indexOf(v) < 0 && out.length < 5) out.push(v);
    });
    return out;
  }
  function onTillInput(el) {
    var key = el.dataset.till, v = Math.max(0, Math.round(num(el.value)));
    pay.tills[key] = v;
    if (key === pay.rest) pay.auto = false;       // qolgan kassani o'zi yozdi — endi o'zi ergashmaydi
    recalc(key);
  }
  function setRest(key) {
    var a = amounts(), remaining = Math.max(0, a.tt.total - a.paid);
    pay.tills[key] = (pay.tills[key] || 0) + remaining; pay.rest = key; pay.auto = true;
    recalc(key);
    var el = $('.wp-amt input[data-till="' + key + '"]'); if (el) { el.focus(); el.select(); }
  }
  function submit() {
    if (busy) return;
    if (!pay) { openPay(); return; }
    var v = validate();
    if (v) { buzz(); toast(v, "err"); return; }
    var a = amounts();
    var go = function () { send(a); };
    if (a.change > 0) changeDialog(a).then(function (yes) { if (yes) go(); });
    else go();
  }
  function send(a) {
    var t = tab();
    if (!t.ref) t.ref = uid();
    save();
    busy = true; renderSell();
    // moslagichga to'liq holat: qatorlar hisobi, to'lovlar, qaytim, qarz, mijoz — server shaklini u yasaydi
    var ctx = { tab: t, amounts: a, tills: Object.assign({}, pay.tills), methods: BOOT.pay_methods || [], bonus: pay.bonus,
                due: a.debt > 0 ? dueValue() : "", calc: a.tt.calc, byId: byId };
    A.checkout(ctx).then(function (res) {
      busy = false;
      chime(); toast(res && res.queued ? "Sotuv navbatga yozildi — internet tiklanganda yuboriladi" : "Sotuv muvaffaqiyatli yakunlandi", "ok");
      // qoldiq — joyida kamayadi (katalog keyin fonda yangilanadi)
      t.lines.forEach(function (l) { var p = byId[l.id]; if (p) p.stock = Math.round((p.stock - l.qty) * 1000) / 1000; });
      if (t.customer && pay && pay.bonus) t.customer.bonus = Math.max(0, (t.customer.bonus || 0) - pay.bonus);
      t.lines = []; t.sel = null; t.target = null; t.note = ""; t.customer = null; t.ref = null;
      save(); closePay(); renderAll();
      if (res && res.receipt) showReceipt(res.receipt, settings.autoPrint);
      setTimeout(function () { loadCatalog(true); }, 1500);
    }).catch(function (e) {
      busy = false; renderSell(); buzz(); toast(e.message, "err");
      if (e.code === "out_of_stock") loadCatalog(true);
      if (e.code === "no_shift") loadBoot();
    });
  }

  // ------------------------------------------------------------------ oynalar
  function dialog(html, opts) {
    opts = opts || {};
    var d = document.createElement("dialog");
    d.className = "wp-dlg" + (opts.cls ? " " + opts.cls : "");
    if (opts.width) d.style.setProperty("--dw", opts.width + "px");
    d.innerHTML = html;
    document.body.appendChild(d);
    d.addEventListener("close", function () { d.remove(); if (opts.onClose) opts.onClose(); });
    d.addEventListener("click", function (ev) { if (ev.target.closest("[data-x]")) d.close(); });
    d.showModal();
    return d;
  }
  function head(title, icon) { return '<div class="wp-dlg-h">' + (icon ? ic(icon) : "") + "<h3>" + esc(title) + '</h3><button type="button" class="x" data-x aria-label="Yopish">×</button></div>'; }
  function confirmDialog(title, text, okLabel, onlyOk) {
    return new Promise(function (resolve) {
      var done = false;
      var d = dialog(head(title, "info") + '<div class="wp-dlg-b"><p style="margin:0;font-size:14px;line-height:1.5">' + esc(text) + "</p></div>" +
        '<div class="wp-dlg-f">' + (onlyOk ? "" : '<button type="button" class="wp-btn" data-x>Bekor qilish</button>') +
        '<button type="button" class="wp-btn primary" data-ok autofocus>' + esc(okLabel || "OK") + "</button></div>",
        { width: 440, onClose: function () { if (!done) resolve(false); } });
      $("[data-ok]", d).addEventListener("click", function () { done = true; resolve(true); d.close(); });
    });
  }
  function changeDialog(a) {
    return new Promise(function (resolve) {
      var done = false;
      var d = dialog(head("Qaytim bering", "coins") + '<div class="wp-dlg-b"><div class="wp-change"><span>Qaytim</span><b>' + fmt(a.change) + " " + SO + "</b></div>" +
        '<p style="margin:0;font-size:13px;color:var(--muted)">To‘landi: ' + fmt(a.paid) + " " + SO + ". Jami: " + fmt(a.tt.total) + " " + SO + ". Farqini mijozga qaytaring va tasdiqlang.</p></div>" +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-ok autofocus>' + ic("check") + " Qaytim berildi</button></div>",
        { width: 420, onClose: function () { if (!done) resolve(false); } });
      $("[data-ok]", d).addEventListener("click", function () { done = true; resolve(true); d.close(); });
    });
  }
  function receiptHtml(r) {
    var lines = r.items.map(function (i) {
      return '<div class="it"><div>' + esc(i.name) + '</div><div class="r"><span>' + qtyText(i.qty) + " × " + fmt(i.price) + "</span><span>" + fmt(i.amount) + "</span></div></div>";
    }).join("");
    var pays = r.payments.map(function (p) { return '<div class="r"><span>' + esc(p.label) + "</span><span>" + fmt(p.amount) + "</span></div>"; }).join("");
    return '<div class="wp-receipt"><h4>' + esc(r.club || CFG.company || "") + "</h4>" +
      '<div class="c">' + esc(r.date) + '</div><div class="c big">Chek № ' + esc(r.id) + '</div><div class="c" style="font-size:9.5px;opacity:.7">' + esc(r.number) + "</div>" +
      (r.status === "CANCELLED" ? '<div class="cancel">BEKOR QILINGAN</div>' : "") + "<hr>" + lines + "<hr>" +
      (r.discount ? '<div class="r"><span>Jami</span><span>' + fmt(r.subtotal) + '</span></div><div class="r"><span>Chegirma</span><span>−' + fmt(r.discount) + "</span></div>" : "") +
      '<div class="r big"><span>TO‘LOV</span><span>' + fmt(r.total) + " " + SO + "</span></div><hr>" + pays +
      (r.change ? '<div class="r"><span>Olindi (naqd)</span><span>' + fmt(r.received) + '</span></div><div class="r"><span>Qaytim</span><span>' + fmt(r.change) + "</span></div>" : "") +
      (r.debt && r.due ? '<div class="r"><span>Qaytarish sanasi</span><span>' + esc(r.due) + "</span></div>" : "") +
      (r.customer ? '<hr><div class="r"><span>Mijoz</span><span>' + esc(r.customer) + "</span></div>" : "") +
      (r.cashier ? '<div class="r"><span>Kassir</span><span>' + esc(r.cashier) + "</span></div>" : "") +
      (r.note ? "<div>" + esc(r.note) + "</div>" : "") +
      (r.disclaimer ? '<hr><div class="c">' + esc(r.disclaimer) + "</div>" : "") + '<hr><div class="c">Xaridingiz uchun rahmat!</div></div>';
  }
  function showReceipt(r, autoPrint) {
    var d = dialog(head("Chek", "receipt") + '<div class="wp-dlg-b" id="wp-print">' + (A.receiptHtml || receiptHtml)(r) + "</div>" +
      '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button><button type="button" class="wp-btn primary" data-print autofocus>' + ic("printer") + " Chek chiqarish</button></div>", { width: 420 });
    var btn = $("[data-print]", d);
    btn.addEventListener("click", function () { provokeReceiptPrint(r, btn); });
    if (autoPrint) setTimeout(function () { provokeReceiptPrint(r, btn); }, 250);
  }

  /* ------------------------------------------------------------------ chek chop etish
     Adapter `printReceipt` bersa (magazin kassasi — TPrints sozlamalari u yerda: manzil, printer, 58/80),
     chek o'sha yo'l bilan chiqadi: TPrints sozlangan bo'lsa — raster rasm (`static/webpos/tprints.js`,
     kassa dasturi bilan bir xil kontrakt), aks holda brauzerning chop etish oynasi. Adapter bermasa —
     avvalgidek brauzer oynasi. TPrints xatosi chekni YO'QOTMAYDI: sotuv serverda, foydalanuvchi qayta urinadi. */
  function provokeReceiptPrint(r, btn) {
    if (typeof A.printReceipt === "function") { A.printReceipt(r, btn); return; }
    window.print();
  }

  // mijoz tanlash
  function attachCustomer(c) {
    var t = tab();
    t.customer = c; t.ref = null; save(); renderPanel(); if (pay) { pay.bonus = 0; recalc(); }
    if (c) toast("Mijoz biriktirildi: " + c.name, "ok");
    if (c && A.onCustomerAttached) A.onCustomerAttached(c);
  }
  function openCustomers() {
    var t = tab();
    var d = dialog(head("Mijozni tanlash", "people") + '<div class="wp-dlg-b">' +
      '<input class="wp-field" id="wp-cq" placeholder="Ism, telefon yoki karta raqami" autocomplete="off" data-keep="1">' +
      '<div class="wp-list" id="wp-clist"><div class="wp-res-none">Kamida 2 ta belgi yozing</div></div></div>' +
      '<div class="wp-dlg-f">' + (A.customerFooter ? A.customerFooter() : "") +
      (t.customer ? '<button type="button" class="wp-btn danger" data-clear>Naqd xaridor (mijozsiz)</button>' : "") +
      '<button type="button" class="wp-btn" data-x>Yopish</button></div>', { width: 600 });
    var input = $("#wp-cq", d), list = $("#wp-clist", d), timer = null, items = [];
    function draw() {
      list.innerHTML = items.length ? items.map(function (c, i) {
        return '<button type="button" class="wp-li" data-i="' + i + '"><span class="wp-ava">' + esc((c.name || "?").charAt(0).toUpperCase()) + '</span><span class="grow"><b>' + esc(c.name) + "</b><small>" + esc(c.phone || c.card || "") + "</small></span>" +
          (c.debt ? '<span class="tag red">qarz ' + fmt(c.debt) + "</span>" : "") + (c.bonus ? '<span class="tag green">bonus ' + fmt(c.bonus) + "</span>" : "") +
          (A.customerRowActions ? A.customerRowActions(c, i) : "") + "</button>";
      }).join("") : '<div class="wp-res-none">' + (input.value.trim().length < 2 ? "Kamida 2 ta belgi yozing" : "Mijoz topilmadi") + "</div>";
    }
    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        if (input.value.trim().length < 2) { items = []; draw(); return; }
        A.customers(input.value.trim()).then(function (list) { items = list || []; draw(); }).catch(function (e) { toast(e.message, "err"); });
      }, 250);
    });
    list.addEventListener("click", function (ev) {
      var x = ev.target.closest("[data-cact]");
      if (x && A.onCustomerAction) { ev.stopPropagation(); A.onCustomerAction(x.dataset.cact, items[+x.closest("[data-i]").dataset.i], d); return; }
      var b = ev.target.closest("[data-i]"); if (!b) return;
      attachCustomer(items[+b.dataset.i]); d.close();
    });
    d.addEventListener("click", function (ev) {
      var f = ev.target.closest("[data-cfoot]"); if (f && A.onCustomerFooter) A.onCustomerFooter(f.dataset.cfoot, d, input.value.trim());
    });
    var clr = $("[data-clear]", d);
    if (clr) clr.addEventListener("click", function () { t.customer = null; t.ref = null; save(); d.close(); renderPanel(); if (pay) { pay.bonus = 0; recalc(); } });
    setTimeout(function () { input.focus(); }, 30);
  }

  // katalog oynasi («Tez» / «Katalog») — qayta dizayn 2026-12-08: chiplar sig'masa keyingi qatorga tushadi
  // (avval gorizontal skrollda ko'rinmay qolardi), sanoq/filtr sarlavhada, bo'sh holat va «tozalash».
  function openCatalog(q) {
    var cat = "", idx = 0, list = [];
    var d = dialog(head("Katalog", "grid") +
      '<div class="wp-dlg-b">' +
        '<div class="wp-cat-head">' +
          '<div class="wp-cat-search">' + ic("search") +
            '<input id="wp-kq" placeholder="Nomi, kodi yoki shtrix-kodi bo‘yicha qidiring" autocomplete="off" spellcheck="false" data-keep="1" value="' + esc(q || "") + '">' +
            '<button type="button" class="wp-cat-clear" id="wp-kq-x" aria-label="Qidiruvni tozalash" hidden>' + ic("x") + "</button>" +
          "</div>" +
          '<div class="wp-cat-chips" id="wp-kc"></div>' +
          '<div class="wp-cat-meta"><span id="wp-kn"></span>' +
            '<span class="wp-kbd"><span><kbd>↑</kbd><kbd>↓</kbd>tanlash</span><span><kbd>Enter</kbd>qo‘shish</span><span><kbd>Esc</kbd>yopish</span></span>' +
          "</div>" +
        "</div>" +
        '<div class="wp-cat-body"><div class="wp-tiles" id="wp-kt"></div></div>' +
      "</div>", { width: 1120, cls: "wp-catdlg" });
    var input = $("#wp-kq", d), tiles = $("#wp-kt", d), chips = $("#wp-kc", d), count = $("#wp-kn", d), clearX = $("#wp-kq-x", d);

    function chipHtml() {
      return '<button type="button" class="' + (cat === "" ? "on" : "") + '" data-c="">Barchasi<small>' + catalog.length + "</small></button>" +
        categories.map(function (c) {
          var n = catalog.filter(function (p) { return String(p.category_id) === String(c.id); }).length;
          return '<button type="button" class="' + (String(cat) === String(c.id) ? "on" : "") + '" data-c="' + c.id + '">' +
            esc(c.name) + (n ? "<small>" + n + "</small>" : "") + "</button>";
        }).join("");
    }
    function emptyHtml(text) {
      return '<div class="wp-cat-empty"><span class="ic">' + ic("search") + "</span>" +
        "<h4>" + (text ? "Mahsulot topilmadi" : "Katalog bo‘sh") + "</h4>" +
        "<p>" + (text ? "«" + esc(text) + "» bo‘yicha hech narsa yo‘q. Boshqa so‘z, kod yoki shtrix-kod bilan urinib ko‘ring." +
          (cat ? " Yoki kategoriyani «Barchasi» qiling." : "") : "Katalog hali yuklanmagan — «Yangilash» (F5) bilan qayta urinib ko‘ring.") + "</p>" +
        (text || cat ? '<button type="button" class="wp-btn tonal" data-reset>' + ic("refresh") + " Filtrni tozalash</button>" : "") + "</div>";
    }
    function draw() {
      var text = input.value.trim();
      clearX.hidden = !text;
      list = text ? search(text, 200) : catalog.slice().sort(function (a, b) { return a.name.localeCompare(b.name); });
      if (cat) list = list.filter(function (p) { return String(p.category_id) === String(cat); });
      if (idx >= list.length) idx = 0;
      count.innerHTML = (list.length ? "<b>" + list.length + "</b> mahsulot" : "<b>0</b> mahsulot") +
        (cat ? " · " + esc((categories.filter(function (c) { return String(c.id) === String(cat); })[0] || {}).name || "") : "") +
        (text ? " · qidiruv" : "");
      chips.innerHTML = chipHtml();
      var box = tiles.parentNode, was = box.querySelector(".wp-cat-empty");
      if (was) was.remove();
      if (!list.length) { tiles.innerHTML = ""; box.insertAdjacentHTML("beforeend", emptyHtml(text)); return; }
      tiles.innerHTML = list.map(function (p, i) {
        var n = inCart(p.id);
        return '<button type="button" class="wp-tile' + (i === idx ? " on" : "") + '" data-p="' + p.id + '"' + (p.stock <= 0 ? " disabled" : "") + ">" +
          (n ? '<span class="in">' + qtyText(n) + "</span>" : "") +
          '<span class="im"' + (p.image ? ' style="background-image:url(' + esc(p.image) + ')"' : "") + ">" + (p.image ? "" : ic("box")) + "</span>" +
          "<b>" + esc(p.name) + '</b><span class="pr"><strong>' + fmt(p.price) + "</strong><small>" + (p.stock > 0 ? qtyText(p.stock) + " " + esc(p.unit || "dona") : "tugagan") + "</small></span></button>";
      }).join("");
    }
    function reset() { input.value = ""; cat = ""; idx = 0; draw(); input.focus(); }
    input.addEventListener("input", function () { idx = 0; draw(); });
    clearX.addEventListener("click", reset);
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" || ev.key === "ArrowRight") { idx = Math.min(list.length - 1, idx + 1); draw(); scrollTile(); ev.preventDefault(); }
      else if (ev.key === "ArrowUp" || ev.key === "ArrowLeft") { idx = Math.max(0, idx - 1); draw(); scrollTile(); ev.preventDefault(); }
      else if (ev.key === "Enter") { var p = list[idx]; if (p) { addProduct(p, 1); draw(); } ev.preventDefault(); }
    });
    chips.addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-c]"); if (!b) return; cat = b.dataset.c; idx = 0; draw();
    });
    tiles.addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-p]");
      if (b) { addProduct(byId[+b.dataset.p], 1); draw(); return; }
      if (ev.target.closest("[data-reset]")) reset();
    });
    // klaviatura bilan tanlangan plitka ko'rinib tursin
    function scrollTile() {
      var el = tiles.querySelector(".wp-tile.on");
      if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest" });
    }
    draw();
    setTimeout(function () { input.focus(); input.select(); }, 30);
  }

  // sotuvlar jurnali
  function openSales() {
    var days = 1, items = [], canVoid = false;
    var d = dialog(head("Sotuvlar", "receipt") + '<div class="wp-dlg-b"><div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">' +
      '<div class="wp-seg" id="wp-sd"><button type="button" class="on" data-d="1">Bugun</button><button type="button" data-d="7">7 kun</button><button type="button" data-d="30">30 kun</button></div>' +
      '<input class="wp-field" id="wp-sq" style="flex:1;min-width:200px;height:40px" placeholder="Mijoz, chek raqami yoki mahsulot" data-keep="1"></div>' +
      '<div id="wp-sl"><div class="wp-res-none">Yuklanmoqda…</div></div></div>', { width: 820 });
    var sl = $("#wp-sl", d), sq = $("#wp-sq", d), timer = null;
    function load() {
      A.sales(days, sq.value.trim()).then(function (j) { items = j.items || []; canVoid = !!j.canVoid; draw(); })
        .catch(function (e) { sl.innerHTML = '<div class="wp-res-none">' + esc(e.message) + "</div>"; });
    }
    function draw() {
      if (!items.length) { sl.innerHTML = '<div class="wp-res-none">Bu davrda sotuv yo‘q</div>'; return; }
      var groups = {};
      items.forEach(function (s) { (groups[s.date] = groups[s.date] || []).push(s); });
      sl.innerHTML = Object.keys(groups).map(function (day) {
        var list = groups[day], sum = list.reduce(function (acc, s) { return acc + (s.status === "CANCELLED" ? 0 : s.total); }, 0);
        return '<div class="wp-day"><span>' + day.split("-").reverse().join(".") + "</span><span>Tushum: " + fmt(sum) + " " + SO + " · " + list.length + " ta</span></div><div class=\"wp-list\">" +
          list.map(function (s) {
            return '<div class="wp-sale' + (s.status === "CANCELLED" ? " cancel" : "") + '"><span class="t">' + esc(s.time) + '</span><span class="w"><b>' + esc(s.customer || "Naqd xaridor") + "</b><small>№ " + esc(s.number) + " · " + s.lines + " qator · " + esc(s.payments) + (s.status === "CANCELLED" ? " · bekor qilingan" : "") + "</small></span>" +
              '<span class="s">' + fmt(s.total) + '</span><span class="acts"><button type="button" data-r="' + s.id + '">Kvitansiya</button>' +
              (A.saleActions ? A.saleActions(s) : "") +
              (canVoid && s.status !== "CANCELLED" ? '<button type="button" class="red" data-v="' + s.id + '">Bekor qilish</button>' : "") + "</span></div>";
          }).join("") + "</div>";
      }).join("");
    }
    $("#wp-sd", d).addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-d]"); if (!b) return;
      $$("button", $("#wp-sd", d)).forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); days = +b.dataset.d; load();
    });
    sq.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 300); });
    sl.addEventListener("click", function (ev) {
      var r = ev.target.closest("[data-r]"), v = ev.target.closest("[data-v]"), x = ev.target.closest("[data-sact]");
      if (x && A.onSaleAction) { A.onSaleAction(x.dataset.sact, +x.dataset.id, load); return; }
      if (r) A.receipt(+r.dataset.r).then(function (rc) { showReceipt(rc, false); }).catch(function (e) { toast(e.message, "err"); });
      if (v) voidSale(+v.dataset.v, load);
    });
    load();
  }
  function voidSale(id, after) {
    var d = dialog(head("Sotuvni bekor qilish", "trash") + '<div class="wp-dlg-b"><p style="margin:0;font-size:13.5px">Ombor qaytariladi, to‘lov va qarz storno bo‘ladi. Sabab majburiy.</p>' +
      '<input class="wp-field" id="wp-vr" placeholder="Sabab" maxlength="300" data-keep="1"></div><div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button><button type="button" class="wp-btn danger" data-go>Bekor qilish</button></div>', { width: 460 });
    $("[data-go]", d).addEventListener("click", function () {
      A.voidSale(id, $("#wp-vr", d).value).then(function (msg) { toast(msg || "Bekor qilindi", "ok"); d.close(); loadCatalog(true); if (after) after(); })
        .catch(function (e) { toast(e.message, "err"); });
    });
    setTimeout(function () { $("#wp-vr", d).focus(); }, 30);
  }

  // pul sanash
  var DENOMS = [200000, 100000, 50000, 20000, 10000, 5000, 2000, 1000, 500, 200, 100];
  function openCounter() {
    var d = dialog(head("Pul sanash", "coins") + '<div class="wp-dlg-b"><div class="wp-denoms">' + DENOMS.map(function (v) {
      return '<label class="wp-denom"><b>' + fmt(v) + '</b><input inputmode="numeric" data-den="' + v + '" placeholder="0" data-keep="1"></label>'; }).join("") +
      '</div><div class="wp-sum-line"><span>Jami</span><b id="wp-cnt">0</b></div></div><div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button>' +
      (pay ? '<button type="button" class="wp-btn primary" data-use>Naqdga qo‘yish</button>' : "") + "</div>", { width: 520 });
    var total = 0;
    d.addEventListener("input", function () {
      total = 0; $$("[data-den]", d).forEach(function (i) { total += num(i.value) * +i.dataset.den; });
      $("#wp-cnt", d).textContent = fmt(total) + " " + SO;
    });
    var use = $("[data-use]", d);
    if (use) use.addEventListener("click", function () {
      if (!pay) return;
      var ck = changeKey(); if (!ck) { toast("Naqd kassa yo‘q", "err"); return; }
      pay.tills[ck] = total; pay.auto = false; pay.rest = ck; recalc(ck); d.close();
    });
    setTimeout(function () { var f = $("[data-den]", d); if (f) f.focus(); }, 30);
  }

  // smena ochish
  function openShift() {
    var d = dialog(head("Smena ochish", "pos") + '<div class="wp-dlg-b"><label style="font-size:12px;font-weight:800;color:var(--muted)">Kassadagi boshlang‘ich naqd</label>' +
      '<input class="wp-field" id="wp-oc" inputmode="numeric" placeholder="0" data-keep="1"><p style="margin:0;font-size:12.5px;color:var(--muted)">Smenani yopish — «Smena» sahifasida, naqdni sanab.</p></div>' +
      '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go>Smenani ochish</button></div>', { width: 420 });
    $("[data-go]", d).addEventListener("click", function () {
      A.openShift(num($("#wp-oc", d).value)).then(function (shift) {
        BOOT.shift = shift; d.close(); toast("Smena ochildi", "ok"); renderPanel();
      }).catch(function (e) { toast(e.message, "err"); });
    });
    setTimeout(function () { $("#wp-oc", d).focus(); }, 30);
  }

  // bir martalik mijoz (fitnes zal, `features.guests`)
  function openGuest() {
    var prices = (BOOT && BOOT.guest_prices) || [];
    if (!prices.length) { toast("Bir martalik tashrif narxi kiritilmagan — «Bir martalik mijozlar» sahifasida qo‘shing", "err"); return; }
    var pi = 0, pm = "cash";
    var d = dialog(head("Bir martalik mijoz", "ticket") + '<div class="wp-dlg-b">' +
      '<div class="wp-tiles" id="wp-gp" style="grid-template-columns:repeat(auto-fill,minmax(150px,1fr))">' + prices.map(function (p, i) {
        return '<button type="button" class="wp-tile' + (i === 0 ? " on" : "") + '" data-g="' + i + '" style="min-height:84px"><b>' + esc(p.name) + '</b><span class="pr"><strong>' + fmt(p.price) + "</strong><small>" + SO + "</small></span></button>"; }).join("") + "</div>" +
      '<div class="wp-seg" id="wp-gm"><button type="button" class="on" data-m="cash">Naqd</button><button type="button" data-m="card">Karta</button><button type="button" data-m="transfer">O‘tkazma</button></div>' +
      '<input class="wp-field" id="wp-gn" placeholder="Ism (ixtiyoriy)" maxlength="120" data-keep="1">' +
      (CFG.guestDoor ? '<label style="display:flex;gap:8px;align-items:center;font-weight:700;font-size:13px"><input type="checkbox" id="wp-gd" checked style="width:18px;height:18px;accent-color:var(--primary)"> Eshikni ochish (mehmon terminalda yo‘q)</label>' : "") +
      '<p style="margin:0;font-size:12px;color:var(--muted)">Ro‘yxatdan o‘tkazilmaydi. Pul smenaga tushadi, yuz terminali mehmonni notanish deb suratga oladi.</p></div>' +
      '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go>' + ic("check") + " Qabul qilish</button></div>", { width: 560 });
    $("#wp-gp", d).addEventListener("click", function (ev) { var b = ev.target.closest("[data-g]"); if (!b) return; $$("[data-g]", d).forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); pi = +b.dataset.g; });
    $("#wp-gm", d).addEventListener("click", function (ev) { var b = ev.target.closest("[data-m]"); if (!b) return; $$("[data-m]", d).forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); pm = b.dataset.m; });
    $("[data-go]", d).addEventListener("click", function (ev) {
      var btn = ev.currentTarget; btn.disabled = true;
      fetch(CFG.guestsApi + "/sell", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ price_index: pi, payment: pm, name: $("#wp-gn", d).value }) })
        .then(function (r) { return r.json(); }).then(function (j) {
          if (!j.ok) throw new Error(j.error || "Xato");
          chime(); toast(j.message, "ok");
          var door = $("#wp-gd", d);
          if (door && door.checked) {
            return fetch(CFG.guestsApi + "/" + j.guest.id + "/door", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: "{}" })
              .then(function (r) { return r.json(); }).then(function (k) { toast(k.ok ? "Eshik ochilmoqda…" : ("Eshik ochilmadi: " + (k.error || "")), k.ok ? "ok" : "err"); });
          }
        }).then(function () { d.close(); }).catch(function (e) { btn.disabled = false; buzz(); toast(e.message, "err"); });
    });
  }

  // sozlamalar menyusi
  function openMenu(anchor) {
    var old = $(".wp-menu"); if (old) { old.remove(); return; }
    var m = document.createElement("div");
    m.className = "wp-menu";
    var theme = document.documentElement.getAttribute("data-theme");
    m.innerHTML = '<div class="row">Tungi rejim <button type="button" class="wp-sw" role="switch" aria-checked="' + (theme === "dark") + '" data-m="theme"></button></div>' +
      '<div class="row">Ovoz <button type="button" class="wp-sw" role="switch" aria-checked="' + (settings.sound !== false) + '" data-m="sound"></button></div>' +
      '<div class="row">Chekni avtomatik chop etish <button type="button" class="wp-sw" role="switch" aria-checked="' + !!settings.autoPrint + '" data-m="print"></button></div>' +
      '<div class="row">Jadval ko‘rinishi <button type="button" class="wp-sw" role="switch" aria-checked="' + !!settings.grid + '" data-m="grid"></button></div>' +
      '<div class="row">Panel chapda <button type="button" class="wp-sw" role="switch" aria-checked="' + (settings.side === "left") + '" data-m="side"></button></div><hr>' +
      (A.menuRows ? A.menuRows() : "") +
      (CFG.shiftUrl ? '<a class="row" href="' + esc(CFG.shiftUrl) + '">Smena (yopish, X hisobot) ' + ic("chev") + "</a>" : "") +
      (CFG.backUrl ? '<a class="row" href="' + esc(CFG.backUrl) + '">Panelga qaytish ' + ic("back") + "</a>" : "");
    document.body.appendChild(m);
    var r = anchor.getBoundingClientRect();
    m.style.top = (r.bottom + 8) + "px"; m.style.right = Math.max(8, window.innerWidth - r.right) + "px";
    m.addEventListener("click", function (ev) {
      var mx = ev.target.closest("[data-mx]");
      if (mx && A.onMenu) { m.remove(); A.onMenu(mx.dataset.mx); return; }
      var b = ev.target.closest("[data-m]"); if (!b) return;
      var on = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", on);
      if (b.dataset.m === "theme") { document.documentElement.setAttribute("data-theme", on ? "dark" : "light"); try { localStorage.setItem("mx-theme", on ? "dark" : "light"); } catch (e) { /* */ } }
      if (b.dataset.m === "sound") settings.sound = on;
      if (b.dataset.m === "print") settings.autoPrint = on;
      if (b.dataset.m === "grid") { settings.grid = on; renderCart(); $("#wp-grid").classList.toggle("on", on); }
      if (b.dataset.m === "side") { settings.side = on ? "left" : "right"; $(".wp").dataset.side = settings.side; }
      saveSettings();
    });
    setTimeout(function () {
      document.addEventListener("click", function close(ev) { if (!m.contains(ev.target) && ev.target !== anchor) { m.remove(); document.removeEventListener("click", close); } });
    }, 0);
  }

  // bildirishnomalar
  function toast(text, kind, action) {
    var box = $("#wp-toasts"), el = document.createElement("div");
    el.className = "wp-toast " + (kind || "info");
    el.innerHTML = ic(kind === "ok" ? "ok" : kind === "err" ? "err" : "info") + "<span>" + esc(text) + "</span>" + (action ? "<button type=\"button\">" + esc(action.label) + "</button>" : "");
    if (action) $("button", el).addEventListener("click", function () { action.fn(); el.remove(); });
    box.prepend(el);
    while (box.children.length > 3) box.lastChild.remove();
    setTimeout(function () { el.remove(); }, action ? 3500 : (kind === "err" ? 4200 : 1800));
  }

  // ------------------------------------------------------------------ hammasini chizish
  function renderAll() { renderTabs(); renderCart(); renderPanel(); renderPad(); if (pay) renderPay(); }

  // ------------------------------------------------------------------ hodisalar
  function bind() {
    document.addEventListener("click", function (ev) {
      var t = ev.target;
      var act = t.closest("[data-act]");
      if (act) {
        var a = act.dataset.act;
        if (a === "catalog") openCatalog("");
        else if (a === "focus-search") $("#wp-q").focus();
        else if (a === "open-shift") openShift();
        else if (a === "customer") openCustomers();
        else if (a === "target") { if (BOOT.discount_limit === 0) { buzz(); toast("Chegirma huquqi yo‘q — administrator beradi", "err"); return; } pay.editTarget = !pay.editTarget; renderPay(); var f = $("#wp-target"); if (f) { f.focus(); f.select(); } }
        else if (a === "autoprint") { settings.autoPrint = !settings.autoPrint; saveSettings(); renderPay(); }
        else if (a === "bonus-on") { var tt = totals(); var cap = Math.min(tab().customer.bonus || 0, maxBonus(tt.total), tt.total); pay.bonus = Math.max(0, Math.floor(cap)); pay.auto = true; recalc(); }
        else if (a === "bonus-off") { pay.bonus = 0; pay.auto = true; recalc(); }
        return;
      }
      var tb = t.closest("[data-tab]"); if (tb && !t.closest("[data-close]")) { switchTab(+tb.dataset.tab); return; }
      var cl = t.closest("[data-close]"); if (cl) { closeTab(+cl.dataset.close); return; }
      if (t.closest("#wp-tab-add")) { addTab(); return; }
      var res = t.closest("[data-add]"); if (res) { pickResult(byId[+res.dataset.add]); return; }
      var row = t.closest(".wp-row");
      if (row) {
        var pid = +row.dataset.id, line = lineOf(pid);
        if (t.closest("[data-del]")) { removeLine(pid); return; }
        if (t.closest("[data-inc]")) { var p = byId[pid]; if (p) addProduct(p, 1); return; }
        if (t.closest("[data-dec]")) { setQty(pid, line.qty - 1); return; }
        if (t.closest("[data-q]")) { editQty(row, pid); return; }
        tab().sel = tab().sel === pid ? null : pid; save(); renderCart(); return;
      }
      var due = t.closest("[data-due]"); if (due) { pay.due = due.dataset.due === "custom" ? "custom" : +due.dataset.due; renderPay(); return; }
      var rest = t.closest("[data-rest]"); if (rest) { setRest(rest.dataset.rest); return; }
      var given = t.closest("[data-given]");
      if (given) {
        var ck = changeKey() || ((BOOT.pay_methods || [])[0] || {}).key;
        Object.keys(pay.tills).forEach(function (k) { pay.tills[k] = 0; });
        pay.tills[ck] = +given.dataset.given; pay.rest = ck; pay.auto = false; renderPay(); return;
      }
      var note = t.closest("[data-note]");
      if (note) { var ta = $("#wp-note"); ta.value = (ta.value ? ta.value.trim() + ", " : "") + note.dataset.note; tab().note = ta.value; save(); return; }
    });
    // klaviatura tugmalari fokusni olmasin (maydonga yozish davom etsin)
    $("#wp-padwrap").addEventListener("mousedown", function (ev) { if (ev.target.closest(".wp-key,.tg")) ev.preventDefault(); });
    $("#wp-padwrap").addEventListener("click", function (ev) {
      var k = ev.target.closest("[data-k]"); if (k) { padKey(k.dataset.k); return; }
      if (ev.target.closest("#wp-abc")) { abc = !abc; renderPad(); return; }
      if (ev.target.closest(".wp-pad-head") && window.innerWidth < 900) {
        var w = $(".wp"); w.dataset.pad = w.dataset.pad === "off" ? "on" : "off";
      }
    });
    document.addEventListener("focusin", function (ev) {
      var el = ev.target;
      if (el.matches && el.matches("input,textarea") && el.dataset.keep === "1") lastFocus = el;
      renderPad();
    });
    document.addEventListener("focusout", function () { setTimeout(renderPad, 0); });
    document.addEventListener("input", function (ev) {
      var el = ev.target;
      if (el.dataset.till && pay) onTillInput(el);
      else if (el.dataset.bonus && pay) { pay.bonus = Math.max(0, Math.round(num(el.value))); pay.auto = true; recalc(); }
      else if (el.id === "wp-note") { tab().note = el.value; save(); }
      else if (el.id === "wp-target") {
        var v = Math.round(num(el.value)), tt = totals();
        tab().target = v > 0 && v < tt.gross ? v : null; tab().ref = null; save(); renderPanel();
        var pct = $(".wp-final .pct"); if (pct) pct.textContent = "Chegirma foizi: " + discountPercent(totals()) + "%" + (BOOT.discount_limit != null ? " (chegara " + BOOT.discount_limit + "%)" : "");
        clearTimeout(el._t); el._t = setTimeout(function () { recalc(); var f = $("#wp-target"); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }, 450);
      }
      else if (el.id === "wp-due-date") { pay.dueCustom = el.value; renderSell(); }
    });
    var q = $("#wp-q");
    q.addEventListener("input", onSearchInput);
    q.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown") { resIndex = Math.min(resItems.length - 1, resIndex + 1); renderResults(); ev.preventDefault(); }
      else if (ev.key === "ArrowUp") { resIndex = Math.max(0, resIndex - 1); renderResults(); ev.preventDefault(); }
      else if (ev.key === "Escape") { q.value = ""; resItems = []; renderResults(); }
      else if (ev.key === "Enter") {
        ev.preventDefault();
        var raw = q.value.trim(); if (!raw) return;
        var exact = byCode[raw] || byCode["#" + raw.toLowerCase()];
        if (exact) { pickResult(exact); return; }
        var list = search(raw, 8);
        if (list.length === 1 || (resItems.length && resIndex > 0)) { pickResult(resItems[resIndex] || list[0]); return; }
        if (/^\d{6,}$/.test(raw)) { handleCode(raw, true); q.value = ""; resItems = []; renderResults(); return; }
        resItems = list; renderResults();
      }
    });
    // skaner (klaviatura emulyatsiyasi): fokus maydonda bo'lmasa ham ishlaydi
    var scan = { buf: "", times: [] };
    document.addEventListener("keydown", function (ev) {
      var tag = (ev.target.tagName || "").toLowerCase(), inField = tag === "input" || tag === "textarea" || tag === "select";
      var dlgOpen = !!$("dialog[open]");
      if (ev.key === "F2") { ev.preventDefault(); if (!dlgOpen) q.focus(); return; }
      if (ev.key === "F4") { ev.preventDefault(); if (!dlgOpen) openCustomers(); return; }
      if (ev.key === "F8") { ev.preventDefault(); if (!dlgOpen) openSales(); return; }
      if (ev.key === "F9" || (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey))) { ev.preventDefault(); if (!dlgOpen) submit(); return; }
      if (ev.key === "Escape" && !dlgOpen && pay) { closePay(); return; }
      if (ev.key === "Enter" && pay && inField && ev.target.dataset && (ev.target.dataset.till || ev.target.dataset.bonus) && !dlgOpen) { ev.preventDefault(); submit(); return; }
      if (inField || dlgOpen || ev.ctrlKey || ev.metaKey || ev.altKey) { scan.buf = ""; scan.times = []; return; }
      var t = tab();
      if (ev.key === "Delete" && t.sel) { removeLine(t.sel); return; }
      if ((ev.key === "+" || ev.key === "=") && t.sel && !scan.buf) { var p = byId[t.sel]; if (p) addProduct(p, 1); ev.preventDefault(); return; }
      if (ev.key === "-" && t.sel && !scan.buf) { var l = lineOf(t.sel); if (l) setQty(t.sel, l.qty - 1); ev.preventDefault(); return; }
      var now = performance.now();
      if (ev.key === "Enter") {
        var gaps = scan.times.slice(1).map(function (x, i) { return x - scan.times[i]; });
        var avg = gaps.length ? gaps.reduce(function (a, b) { return a + b; }, 0) / gaps.length : 999;
        var maxGap = gaps.length ? Math.max.apply(null, gaps) : 999;
        if (scan.buf.length >= (A.scanMin ? A.scanMin() : 4) && avg < 65 && maxGap <= (scan.buf.length >= 8 ? 400 : 120)) { ev.preventDefault(); handleCode(scan.buf, false); }
        scan.buf = ""; scan.times = []; return;
      }
      if (ev.key.length === 1) {
        if (scan.times.length && now - scan.times[scan.times.length - 1] > 600) { scan.buf = ""; scan.times = []; }
        scan.buf += ev.key; scan.times.push(now);
        // qo'lda yozilgan raqamlar klaviatura buferiga tushadi (kassa «TEZ KIRITISH» kabi)
        if (/^[0-9.]$/.test(ev.key) && scan.buf.length === 1) { setTimeout(function () { if (scan.buf.length <= 1 && buffer.length < 13) { buffer += ev.key; renderPad(); } }, 140); }
      }
      if (ev.key === "Backspace" && buffer) { buffer = buffer.slice(0, -1); renderPad(); }
    });
    // panelni sudrash, o'tkazish
    var drag = $("#wp-drag");
    drag.addEventListener("pointerdown", function (ev) {
      drag.setPointerCapture(ev.pointerId);
      var startX = ev.clientX, startW = settings.panel || 380, left = settings.side === "left";
      function move(e) { var dx = e.clientX - startX; settings.panel = Math.max(300, Math.min(640, startW + (left ? dx : -dx))); document.documentElement.style.setProperty("--panel-w", settings.panel + "px"); }
      function up() { drag.removeEventListener("pointermove", move); drag.removeEventListener("pointerup", up); saveSettings(); if (pay) renderPay(); }
      drag.addEventListener("pointermove", move); drag.addEventListener("pointerup", up);
    });
    $("#wp-flip").addEventListener("click", function () { settings.side = settings.side === "left" ? "right" : "left"; $(".wp").dataset.side = settings.side; saveSettings(); });
    var handle = $("#wp-co-handle");
    handle.addEventListener("pointerdown", function (ev) {
      if (ev.target.closest(".x")) return;
      handle.setPointerCapture(ev.pointerId);
      var startY = ev.clientY, startH = settings.coH || 330;
      function move(e) { settings.coH = Math.max(150, Math.min(460, startH - (e.clientY - startY))); $("#wp-co-card").style.setProperty("--co-h", settings.coH + "px"); $("#wp-cart").style.paddingBottom = ($("#wp-co").offsetHeight + 24) + "px"; }
      function up() { handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", up); saveSettings(); }
      handle.addEventListener("pointermove", move); handle.addEventListener("pointerup", up);
    });
    $("#wp-co-close").addEventListener("click", closePay);
    $("#wp-sell").addEventListener("click", submit);
    $("#wp-cust").addEventListener("click", openCustomers);
    $("#wp-total-box").addEventListener("click", openCounter);
    $("#wp-grid").addEventListener("click", function () { settings.grid = !settings.grid; saveSettings(); this.classList.toggle("on", settings.grid); renderCart(); });
    $("#wp-refresh").addEventListener("click", function () { loadCatalog(false); loadBoot(); });
    $("#wp-sales").addEventListener("click", openSales);
    $("#wp-people").addEventListener("click", openCustomers);
    $("#wp-counter").addEventListener("click", openCounter);
    var guest = $("#wp-guest"); if (guest) guest.addEventListener("click", openGuest);
    $("#wp-settings").addEventListener("click", function () { openMenu(this); });
    var full = $("#wp-full");
    if (full) full.addEventListener("click", function () { toggleFullscreen(); });
    ["fullscreenchange", "webkitfullscreenchange", "msfullscreenchange"].forEach(function (name) {
      document.addEventListener(name, syncFullscreenIcon);
    });
    $("#wp-avatar").addEventListener("click", function () { openMenu(this); });
    window.addEventListener("online", function () { setOnline(true); loadBoot(); });
    window.addEventListener("offline", function () { setOnline(false); });
    window.addEventListener("resize", function () { if (settings.grid) renderCart(); });
    window.addEventListener("storage", function (ev) { if (ev.key === "mx-theme" && ev.newValue) document.documentElement.setAttribute("data-theme", ev.newValue); });
  }
  function editQty(row, pid) {
    var span = $("[data-q]", row), line = lineOf(pid); if (!span || !line) return;
    var input = document.createElement("input");
    input.className = "q"; input.value = qtyText(line.qty); input.inputMode = "decimal"; input.maxLength = 8; input.dataset.keep = "1";
    span.replaceWith(input); input.focus(); input.select();
    var done = false;
    function commit() { if (done) return; done = true; lastFocus = null; setQty(pid, num(input.value)); }
    input.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); commit(); } if (ev.key === "Escape") { done = true; renderCart(); } });
    input.addEventListener("blur", commit);
  }

  // ------------------------------------------------------------------ yuklash
  function loadBoot() {
    return A.boot().then(function (j) { BOOT = j; renderHeader(); renderPanel(); renderPad(); if (pay) renderPay(); })
      .catch(function (e) { toast(e.message, "err"); });
  }
  function start() {
    A = fitnessAdapter();
    var CORE = {
      CFG: CFG, SO: SO, api: api, fmt: fmt, esc: esc, ic: ic, qtyText: qtyText, num: num, uid: uid, store: store, norm: norm,
      dialog: dialog, head: head, toast: toast, confirmDialog: confirmDialog, beep: beep, buzz: buzz, chime: chime,
      tab: tab, tabs: function () { return tabs; }, byId: function () { return byId; }, byCode: function () { return byCode; },
      catalog: function () { return catalog; }, settings: settings, saveSettings: saveSettings, save: save,
      renderAll: renderAll, renderPanel: renderPanel, renderCart: renderCart, renderPad: renderPad, addProduct: addProduct,
      setQty: setQty, removeLine: removeLine, attachCustomer: attachCustomer, showReceipt: showReceipt, receiptHtml: receiptHtml,
      closePay: closePay, boot: function () { return BOOT; }, loadBoot: loadBoot, loadCatalog: loadCatalog, openSales: openSales,
      openCustomers: openCustomers, openCatalog: openCatalog, handleCode: handleCode, totals: totals, lineCalc: lineCalc,
      setOnline: setOnline, busy: function () { return busy; }, paying: function () { return !!pay; }
    };
    if (typeof window.WEBPOS_ADAPTER === "function") Object.assign(A, window.WEBPOS_ADAPTER(CORE) || {});
    document.documentElement.style.setProperty("--panel-w", (settings.panel || 380) + "px");
    $(".wp").dataset.side = settings.side || "right";
    $(".wp").dataset.pad = window.innerWidth < 900 ? "off" : "on";      // tor ekranda klaviatura yig'iq
    $("#wp-grid").classList.toggle("on", !!settings.grid);
    renderLink();
    bind();
    renderAll();
    applyFullscreenSetting();
    registerServiceWorker();
    // Serverdan `?err=` bilan qaytarilgan sabab (masalan kassir yopiq sahifaga urindi) — bir marta ko'rsatiladi
    (function () {
      var err = "";
      try { err = new URLSearchParams(location.search).get("err") || ""; } catch (e) { /* */ }
      if (err) {
        toast(err, "info");
        try {
          var u = new URL(location.href); u.searchParams.delete("err");
          history.replaceState(null, "", u.pathname + (u.search || "") + u.hash);
        } catch (e) { /* */ }
      }
    })();
    Promise.all([loadBoot(), loadCatalog(true), A.categories().then(function (list) { categories = list || []; }).catch(function () { /* */ })])
      .then(function () { renderAll(); if (A.start) A.start(); });
    setInterval(loadBoot, 60000);
    setInterval(function () { if (!pay && !busy) loadCatalog(true); }, 300000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
