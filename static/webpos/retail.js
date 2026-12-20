/* TezSavdo veb-kassa — MAGAZIN moslagichi (egasining talabi 2026-12-04: «magazin kassirlari uchun ham veb-kassa, kassa
 * dasturi singari to'liq funksionallik va sozlamalar bilan; kassir login-paroli bilan kirsa to'g'ri veb-kassaga»).
 *
 * Yadro (`webpos.js`) — ekran, savat, to'lov paneli, oynalar. Bu fayl uning ma'lumot manbai va do'kon qoidalarini
 * almashtiradi (`window.WEBPOS_ADAPTER`). Server bilan KASSA DASTURINING O'Z API si orqali gaplashadi
 * (`/api/v1/...`, Bearer token — sahifa server tomonda chiqaradi): katalog `GET /sync/catalog`, sotuv va qaytarish
 * `POST /sync/pos`, storno `POST /sales/{id}/cancel`, sotuv nuqtasi `/stations/*`, mijoz `/customers/*`. Shu sabab
 * qoidalar kassa dasturi bilan 100% bir xil: serverdagi tekshiruvlar (narxsiz tovar, jami summa, nasiya, keshbek,
 * to'plam, qaytarish huquqi …) o'zgarmagan, kassa dasturidagi mahalliy qoidalar shu yerda aynan ko'chirilgan:
 *   * aksiya hisobi — `lib/app/data/promotions/promotion_engine.dart` (PRODUCT, N+M, CART, BUNDLE; ustuvorlik,
 *     birga qo'llanish, jadval);
 *   * narx — o'z filiali → boshqa filial → umumiy (`catalog_sync_engine._priceFor`);
 *   * qoldiq nazorati — «minusga sotish» (standart yoqilgan) va «1C ruxsat bergan tovar» (filial qoidasi ham);
 *   * nasiya — «Qarzga sotish» sozlamasi (standart O'CHIQ), qarz muddati majburiyligi — katalog sozlamasidan;
 *   * tarozi yorlig'i — ШТРИХ-ПРИНТ / Rongta / TM-A (PLU: scale_plu → external_id → raqamli shtrix-kod → id);
 *   * markirovkali tovar — faqat qadoqdagi DataMatrix bilan, har dona bitta kod;
 *   * sotuv nuqtasi — egallash, har daqiqada «shu yerdaman», smena yopiq bo'lsa sotilmaydi;
 *   * oflayn navbat — sotuv `external_id` bilan saqlanadi, internet tiklanganda yuboriladi (takror chek yo'q).
 * Brauzer cheklovi: fiskal modul (E-POS), apparat printer va tarozi bilan to'g'ridan-to'g'ri ulanish yo'q.
 */
(function () {
  "use strict";

  window.WEBPOS_ADAPTER = function (C) {
    var CFG = C.CFG, R = CFG.retail || {}, SO = C.SO;
    var fmt = C.fmt, esc = C.esc, ic = C.ic, qtyText = C.qtyText, num = C.num, toast = C.toast;
    var PAGE = 5000;
    var MANAGE = { SUPERADMIN: 1, ADMIN: 1, MANAGER: 1, CEO: 1 };
    var DISCOUNT_ROLES = { SUPERADMIN: 1, ADMIN: 1, MANAGER: 1, CEO: 1, SUPERVISOR: 1 };
    var SELL_GATED = { CASHIER: 1, SALESMAN: 1, EXTERNAL_SELLER: 1 };
    var NO_STATION_GATE = { MANAGER: 1, WAREHOUSE: 1, AGENT: 1 };

    // ---------------------------------------------------------------- qurilma va sozlamalar
    var DEV = (function () {
      var v = null;
      try { v = localStorage.getItem("mxpos.device"); } catch (e) { /* */ }
      if (!v) {
        v = "web-" + (Date.now().toString(36) + Math.random().toString(36).slice(2, 10));
        try { localStorage.setItem("mxpos.device", v); } catch (e) { /* */ }
      }
      return v;
    })();
    var DEFAULTS = {
      debtSales: false, negativeStock: true, allowNegativeProducts: true, stationId: null, warehouseId: null,
      scaleKind: "shtrix", scalePrefix: "20", rongtaWeight: "20", rongtaPiece: "21", tmaWeight: "20", tmaPiece: "21",
      paper: 80, showLogo: true, copies: 1, hidMinLength: 6, branchRuleVersion: 0, tplVersion: 0,
      // TPrints — lokal chop etish xizmati (kassa dasturi bilan bir xil). STANDART O'CHIQ: sozlanmaguncha
      // brauzer oynasi ishlaydi (avvalgi xatti-harakat). Manzil bo'sh — `tprints.js` standartini oladi.
      tprints: false, tprintsUrl: "", printerName: "",
      // To'liq ekran: `manual` — faqat tugma bilan (standart), `auto` — o'rnatilgan ilovada kirishda o'zi,
      // `off` — hech qachon. Yadro `webpos.js` (applyFullscreenSetting) o'qiydi — sozlama qurilmaga xos.
      fullscreen: "manual"
    };
    var S = Object.assign({}, DEFAULTS, C.store("kassa") || {});
    function saveS() { C.store("kassa", S); }

    // ---------------------------------------------------------------- server (kassa API)
    var reloading = false;
    function errText(j, status) {
      if (j) {
        if (typeof j.detail === "string" && j.detail) return j.detail;
        if (j.message) return j.message;
        if (j.error && j.error.message) return j.error.message;
      }
      if (status === 403) return "Ruxsat yo‘q";
      if (status === 404) return "Topilmadi";
      return "Xato: " + status;
    }
    function rapi(path, opts) {
      opts = opts || {};
      var h = { Accept: "application/json", Authorization: "Bearer " + R.token };
      if (R.tenant) h["X-Tenant-Id"] = String(R.tenant);
      if (opts.grant) h["X-Supervisor-Grant"] = opts.grant;
      if (opts.idem) h["Idempotency-Key"] = opts.idem;
      var init = { method: opts.method || (opts.json !== undefined ? "POST" : "GET"), headers: h, credentials: "same-origin" };
      if (opts.keepalive) init.keepalive = true;
      if (opts.json !== undefined) { h["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json); }
      return fetch((R.api || "/api/v1") + path, init).then(function (r) {
        return r.text().then(function (txt) {
          var j = {};
          try { j = txt ? JSON.parse(txt) : {}; } catch (e) { j = {}; }
          C.setOnline(true);
          if (r.status === 401 && !reloading) {
            // token (1 kun) eskirdi — sahifa server tomonda yangisini chiqaradi; savat va navbat saqlangan
            reloading = true; toast("Sessiya yangilanmoqda…", "info"); setTimeout(function () { location.reload(); }, 900);
          }
          if (!r.ok) {
            var e = new Error(errText(j, r.status)); e.status = r.status; e.code = j && j.error && j.error.code; e.body = j;
            throw e;
          }
          return opts.raw ? { data: j, headers: r.headers } : j;
        });
      }, function () {
        C.setOnline(false);
        var e = new Error("Server bilan aloqa yo‘q — internetni tekshiring"); e.offline = true; throw e;
      });
    }

    // ---------------------------------------------------------------- mahalliy katalog nusxasi (IndexedDB)
    var IDB = {
      p: null,
      open: function () {
        if (this.p) return this.p;
        this.p = new Promise(function (res) {
          try {
            var rq = indexedDB.open("tezsavdo-webpos", 1);
            rq.onupgradeneeded = function () { rq.result.createObjectStore("kv"); };
            rq.onsuccess = function () { res(rq.result); };
            rq.onerror = function () { res(null); };
          } catch (e) { res(null); }
        });
        return this.p;
      },
      get: function (k) {
        return this.open().then(function (db) {
          if (!db) return null;
          return new Promise(function (res) {
            try {
              var rq = db.transaction("kv").objectStore("kv").get(k);
              rq.onsuccess = function () { res(rq.result || null); };
              rq.onerror = function () { res(null); };
            } catch (e) { res(null); }
          });
        });
      },
      put: function (k, v) {
        return this.open().then(function (db) {
          if (!db) return;
          return new Promise(function (res) {
            try {
              var tx = db.transaction("kv", "readwrite");
              tx.objectStore("kv").put(v, k);
              tx.oncomplete = tx.onerror = tx.onabort = function () { res(); };
            } catch (e) { res(); }
          });
        });
      }
    };
    var SNAP_KEY = "snap:" + (R.tenant || 0) + ":" + (R.user_id || 0);
    function emptySnap() {
      return { v: 1, epoch: null, server_time: null, products: {}, stocks: {}, customers: {}, promotions: {},
               warehouses: {}, settings: null, default_wh: null, synced_at: 0 };
    }
    var snap = emptySnap(), snapLoaded = null, saveTimer = null;
    function loadSnap() {
      if (!snapLoaded) snapLoaded = IDB.get(SNAP_KEY).then(function (v) { if (v && v.v === 1 && v.products) snap = v; });
      return snapLoaded;
    }
    function saveSnap() {
      clearTimeout(saveTimer);
      saveTimer = setTimeout(function () { IDB.put(SNAP_KEY, snap); }, 1500);
    }

    // ---------------------------------------------------------------- katalog sinxroni (to'liq + delta)
    function nOr0(v) { var x = Number(v); return isFinite(x) ? x : 0; }
    function slimProduct(r) {
      return {
        id: r.id, name: r.name || ("Tovar #" + r.id), external_id: r.external_id || "", sku: r.sku || "",
        category_id: r.category_id, unit: r.unit || "", gtin: r.gtin || "", is_marked: !!r.is_marked,
        is_weighted: !!r.is_weighted, allow_negative: !!r.allow_negative, is_bundle: !!r.is_bundle,
        barcodes: (r.barcodes || []).map(function (b) { return typeof b === "string" ? b : (b && b.barcode) || ""; }).filter(Boolean),
        prices: (r.prices || []).filter(function (p) { return !p.deleted_at; })
          .map(function (p) { return { b: p.branch_id == null ? null : p.branch_id, v: nOr0(p.price), plu: p.scale_plu || null }; }),
        thumb: r.thumb_url || ""
      };
    }
    function slimPromo(r) {
      return {
        id: r.id, name: r.name || "", kind: r.kind || "PRODUCT", scope: r.scope || "PRODUCTS",
        type: r.discount_type || "PERCENT", value: nOr0(r.value), start: r.start_date || null, end: r.end_date || null,
        buy: nOr0(r.buy_qty), get: nOr0(r.get_qty), getPct: r.get_discount_percent == null ? 100 : nOr0(r.get_discount_percent),
        minQty: nOr0(r.min_qty), minAmount: Math.round(nOr0(r.min_amount)), maxDiscount: Math.round(nOr0(r.max_discount)),
        maxUses: Math.round(nOr0(r.max_uses)), gift: r.gift_product_id || null, giftQty: nOr0(r.gift_qty),
        priority: Math.round(nOr0(r.priority)), stackable: r.stackable === true, mix: r.mix_and_match === true,
        customerOnly: r.customer_only === true, days: r.days_of_week || "", from: r.time_from || "", to: r.time_to || "",
        text: r.receipt_text || "",
        products: (r.products || []).map(function (p) { return p && p.product_id; }).filter(Boolean),
        categories: (r.categories || []).map(function (c) { return c && c.category_id; }).filter(Boolean),
        /* TIERED pog'onalari: [{q: min_qty, p: price}] — kichikdan katta. Server `rules.tier_price` nusxasi. */
        tiers: (r.tiers || []).map(function (t) { return { q: nOr0(t.min_qty), p: Math.round(nOr0(t.price)) }; })
          .filter(function (t) { return t.q > 0 && t.p > 0; })
          .sort(function (a, b) { return a.q - b.q; })
      };
    }
    function applyPage(base, pg) {
      var n = 0;
      (pg.products || []).forEach(function (r) {
        n++;
        if (r.deleted_at || r.is_active === false) delete base.products[r.id]; else base.products[r.id] = slimProduct(r);
      });
      (pg.stocks || []).forEach(function (r) {
        n++;
        var k = r.product_id + ":" + r.warehouse_id;
        if (r.deleted_at) { delete base.stocks[k]; return; }
        base.stocks[k] = { p: r.product_id, w: r.warehouse_id, q: nOr0(r.quantity) };
        // 1C tannarxidan past sotishni taqiqlagan kirim — eng past narx (bir dona, so'm); taqiq yo'q — kalit yo'q
        if (nOr0(r.min_price) > 0) base.stocks[k].m = nOr0(r.min_price);
      });
      (pg.warehouses || []).forEach(function (r) {
        n++;
        if (r.deleted_at) delete base.warehouses[r.id];
        else base.warehouses[r.id] = { id: r.id, name: r.name || ("Ombor #" + r.id), branch_id: r.branch_id, main: !!r.is_main };
      });
      (pg.customers || []).forEach(function (r) {
        n++;
        if (r.deleted_at) delete base.customers[r.id];
        else base.customers[r.id] = { id: r.id, name: r.name || ("Mijoz #" + r.id), phone: r.phone_number || "", card: r.card_number || "",
                                      balance: nOr0(r.balance), bonus: nOr0(r.bonus_balance) };
      });
      (pg.promotions || []).forEach(function (r) {
        n++;
        if (r.deleted_at || r.is_active === false) delete base.promotions[r.id]; else base.promotions[r.id] = slimPromo(r);
      });
      return n;
    }
    var syncing = null, dirty = true, catalogReady = false;
    function sync(full) {
      if (syncing) return syncing;
      var base = full || !snap.server_time ? emptySnap() : snap;
      var since = base === snap ? snap.server_time : null;
      var offset = 0, firstTime = null, changed = 0, restart = false;
      if (!since) toast("Katalog yuklanmoqda…", "info");
      function step() {
        var q = "/sync/catalog?limit=" + PAGE + "&offset=" + offset + "&bundles=1" +
          (since ? "&updated_after=" + encodeURIComponent(since) : "");
        return rapi(q).then(function (pg) {
          if (firstTime === null) firstTime = pg.server_time;
          if (since && snap.epoch != null && pg.catalog_epoch != null && String(pg.catalog_epoch) !== String(snap.epoch)) {
            restart = true; return null;        // katalog tozalangan (reset) — to'liq qayta olinadi
          }
          changed += applyPage(base, pg);
          if (pg.settings) base.settings = pg.settings;
          if (pg.default_warehouse_id !== undefined) base.default_wh = pg.default_warehouse_id;
          if (pg.catalog_epoch != null) base.epoch = String(pg.catalog_epoch);
          var hm = pg.has_more || {};
          if (Object.keys(hm).some(function (k) { return hm[k]; })) { offset += PAGE; return step(); }
          return null;
        });
      }
      syncing = step().then(function () {
        syncing = null;
        if (restart) return sync(true);
        base.server_time = firstTime; base.synced_at = Date.now();
        var fresh = base !== snap;
        snap = base;
        if (changed || fresh) { dirty = true; saveSnap(); }
        if (!since) toast("Katalog yuklandi: " + Object.keys(snap.products).length + " ta tovar", "ok");
        return changed || fresh;
      }, function (e) { syncing = null; throw e; });
      return syncing;
    }

    // ---------------------------------------------------------------- tovarlar (yadro shakli)
    var items = [], byIdx = {}, pluMap = {}, gtinMap = {}, lastWh = null;
    function whId() { return S.warehouseId || snap.default_wh || null; }
    function priceFor(prices) {
      var own = null, anyB = null, none = null, bid = R.branch_id || null;
      (prices || []).forEach(function (p) {
        if (bid != null && p.b === bid) { if (!own) own = p; }
        else if (p.b != null) { if (!anyB) anyB = p; }
        else if (!none) none = p;
      });
      return own || anyB || none;
    }
    function strip0(code) { return String(code || "").replace(/^0+/, ""); }
    function heldByProduct() {
      // navbatdagi (hali yuborilmagan) sotuvlar — tovar javondan ketgan, server qoldig'i esa hali eski
      var out = {};
      outbox().forEach(function (q) {
        (q.payload.items || []).forEach(function (it) { out[it.product_id] = (out[it.product_id] || 0) + nOr0(it.quantity); });
      });
      return out;
    }
    function buildItems() {
      var wh = whId(), stock = {}, tracked = {}, floor = {}, held = heldByProduct();
      Object.keys(snap.stocks).forEach(function (k) {
        var s = snap.stocks[k];
        if (wh && s.w !== wh) return;
        stock[s.p] = (stock[s.p] || 0) + s.q; tracked[s.p] = true;
        if (s.m > (floor[s.p] || 0)) floor[s.p] = s.m;
      });
      byIdx = {}; pluMap = {}; gtinMap = {};
      items = Object.keys(snap.products).map(function (id) {
        var p = snap.products[id], pr = priceFor(p.prices);
        var it = {
          id: p.id, name: p.name, price: pr ? Math.round(pr.v) : 0, plu: pr ? pr.plu : null,
          stock: Math.round(((stock[p.id] || 0) - (held[p.id] || 0)) * 1000) / 1000, tracked: !!tracked[p.id],
          unit: p.is_weighted ? "kg" : (p.unit || "dona"), weighed: p.is_weighted, barcodes: p.barcodes,
          barcode: p.barcodes[0] || "", code: p.external_id || "", category_id: p.category_id, image: p.thumb,
          bundle: p.is_bundle, marked: p.is_marked, allow_negative: p.allow_negative, gtin: p.gtin,
          floor: floor[p.id] || 0
        };
        byIdx[it.id] = it;
        return it;
      });
      // tarozi PLU — kassa dasturi tartibida: id → raqamli shtrix-kod → external_id → scale_plu (oxirgisi ustun)
      items.forEach(function (it) { if (it.id > 0 && it.id <= 999999 && !pluMap[it.id]) pluMap[it.id] = it; });
      items.forEach(function (it) { var n = parseInt(it.barcode, 10); if (/^\d+$/.test(it.barcode) && n > 0 && n <= 999999) pluMap[n] = it; });
      items.forEach(function (it) { var x = String(it.code || "").trim(); var n = parseInt(x, 10); if (/^\d+$/.test(x) && n > 0 && n <= 999999) pluMap[n] = it; });
      items.forEach(function (it) { if (it.plu > 0 && it.plu <= 999999) pluMap[it.plu] = it; });
      items.forEach(function (it) {
        if (it.gtin) gtinMap[strip0(it.gtin)] = it;
        it.barcodes.forEach(function (b) { if (/^\d{8,14}$/.test(b) && !gtinMap[strip0(b)]) gtinMap[strip0(b)] = it; });
      });
      dirty = false; lastWh = wh;
      return items;
    }

    // ---------------------------------------------------------------- aksiyalar (promotion_engine.dart nusxasi)
    function parseWhen(v) {
      if (!v) return null;
      var s = String(v);
      if (/^\d{4}-\d{2}-\d{2}$/.test(s)) s += "T00:00:00";
      var d = new Date(s.replace(/Z$/, ""));
      return isNaN(d.getTime()) ? null : d;
    }
    function minutes(hhmm) {
      var m = /^(\d{1,2}):(\d{2})/.exec(String(hhmm || "").trim());
      return m ? (+m[1]) * 60 + (+m[2]) : null;
    }
    function runsAt(p, now) {
      var a = parseWhen(p.start), b = parseWhen(p.end);
      if (a && now < a) return false;
      if (b && now > b) return false;
      if (p.days) {
        var days = p.days.split(",").map(function (d) { return parseInt(d, 10); }).filter(function (d) { return d > 0; });
        if (days.length && days.indexOf(now.getDay() || 7) < 0) return false;
      }
      var lo = minutes(p.from), hi = minutes(p.to);
      if (lo != null || hi != null) {
        var at = now.getHours() * 60 + now.getMinutes();
        lo = lo == null ? 0 : lo; hi = hi == null ? 1440 : hi;
        if (lo <= hi) { if (at < lo || at > hi) return false; }
        else if (at > hi && at < lo) return false;      // yarim tundan o'tadigan oyna (22:00–06:00)
      }
      return true;
    }
    function covers(p, pid, cid) {
      if (p.scope === "ALL") return true;
      if (p.scope === "CATEGORIES") return cid != null && p.categories.indexOf(cid) >= 0;
      return pid != null && p.products.indexOf(pid) >= 0;
    }
    function promoText(p) { return (p.text || "").trim() || p.name; }
    function spread(total, weights, out) {
      var keys = Object.keys(weights), sum = 0;
      keys.forEach(function (k) { sum += weights[k]; });
      if (total <= 0 || sum <= 0) return;
      var shares = {}, rem = {}, placed = 0;
      keys.forEach(function (k) { var ex = total * weights[k] / sum, sh = Math.floor(ex); shares[k] = sh; rem[k] = ex - sh; placed += sh; });
      var left = total - placed;
      keys.slice().sort(function (a, b) { return (rem[b] - rem[a]) || (keys.indexOf(a) - keys.indexOf(b)); })
        .forEach(function (k) { if (left > 0) { shares[k]++; left--; } });
      keys.forEach(function (k) {
        var amt = Math.max(0, Math.min(shares[k], weights[k]));
        if (amt > 0) out[k] = (out[k] || 0) + amt;
      });
    }
    function candProduct(p, lines) {
      var out = {};
      lines.forEach(function (l) {
        if (p.minQty > 0 && l.units < p.minQty) return;
        var amt = 0;
        if (p.type === "AMOUNT") amt = Math.round(p.value * l.units);
        else if (p.type === "FIXED_PRICE") { if (p.value < l.unitPrice) amt = l.gross - Math.round(p.value * l.units); }
        else amt = Math.round(l.gross * p.value / 100);
        if (p.maxDiscount > 0 && amt > p.maxDiscount) amt = p.maxDiscount;
        amt = Math.max(0, Math.min(amt, l.gross));
        if (amt > 0) out[l.key] = amt;
      });
      return out;
    }
    /* Pog'onali narx (TIERED): miqdorga mos ENG KATTA `min_qty` pog'onasi → bir dona narxi almashadi.
       Miqdor qatorning o'z birligida (kg tovar uchun kg). Serverdagi `rules.tier_price` nusxasi —
       vektorlar `tests/data/tier_vectors.json` (kassa ham shu faylni tekshiradi). */
    function tierPriceOf(p, qty) {
      if (!(qty > 0) || !p.tiers || !p.tiers.length) return null;
      var best = null, bestQ = -1;
      p.tiers.forEach(function (t) { if (t.q <= qty && t.q > bestQ) { best = t.p; bestQ = t.q; } });
      return best;
    }
    function candTiered(p, lines) {
      var out = {};
      lines.forEach(function (l) {
        if (!(l.units > 0)) return;
        var price = tierPriceOf(p, l.units);
        if (price == null) return;
        var amt = l.gross - Math.round(price * l.units);
        if (p.maxDiscount > 0 && amt > p.maxDiscount) amt = p.maxDiscount;
        amt = Math.max(0, Math.min(amt, l.gross));
        if (amt > 0) out[l.key] = amt;
      });
      return out;
    }
    function candBuyXGetY(p, lines) {
      var buy = Math.floor(p.buy), get = Math.floor(p.get), out = {};
      if (buy <= 0 || get <= 0) return out;
      var group = buy + get, pct = Math.max(0, Math.min(100, p.getPct));
      if (!p.mix) {
        lines.forEach(function (l) {
          var sets = Math.floor(l.pieces / group);
          if (p.maxUses > 0 && sets > p.maxUses) sets = p.maxUses;
          if (sets <= 0) return;
          var amt = Math.max(0, Math.min(Math.round(sets * get * l.unitPrice * pct / 100), l.gross));
          if (amt > 0) out[l.key] = amt;
        });
        return out;
      }
      var units = [];
      lines.forEach(function (l) { for (var i = 0; i < l.pieces; i++) units.push({ key: l.key, price: l.unitPrice }); });
      var sets = Math.floor(units.length / group);
      if (p.maxUses > 0 && sets > p.maxUses) sets = p.maxUses;
      if (sets <= 0) return out;
      units.sort(function (a, b) { return a.price - b.price; });
      var free = sets * get, per = {}, gross = {};
      for (var i = 0; i < free && i < units.length; i++) per[units[i].key] = (per[units[i].key] || 0) + units[i].price * pct / 100;
      lines.forEach(function (l) { gross[l.key] = l.gross; });
      Object.keys(per).forEach(function (k) { var amt = Math.max(0, Math.min(Math.round(per[k]), gross[k] || 0)); if (amt > 0) out[k] = amt; });
      return out;
    }
    function candCart(p, matching, all) {
      var out = {}, base = 0;
      matching.forEach(function (l) { base += l.gross; });
      if (p.minAmount <= 0 || base < p.minAmount) return out;
      var total = 0;
      if (p.value > 0) {
        total = p.type === "PERCENT" ? Math.round(base * p.value / 100) : Math.round(p.value);
        if (p.maxDiscount > 0 && total > p.maxDiscount) total = p.maxDiscount;
        if (total > base) total = base;
      }
      if (total > 0) { var w = {}; matching.forEach(function (l) { w[l.key] = l.gross; }); spread(total, w, out); }
      if (p.gift && p.giftQty > 0) {
        var left = Math.floor(p.giftQty);
        all.forEach(function (l) {
          if (left <= 0 || l.productId !== p.gift || l.pieces <= 0) return;
          var u = Math.min(l.pieces, left); left -= u;
          var amt = Math.max(0, Math.min((out[l.key] || 0) + u * l.unitPrice, l.gross));
          if (amt > 0) out[l.key] = amt;
        });
      }
      return out;
    }
    function candBundle(p, lines) {
      var out = {};
      if (!p.products.length || p.value <= 0) return out;
      var byP = {};
      lines.forEach(function (l) {
        if (l.productId == null || l.weighed || p.products.indexOf(l.productId) < 0) return;
        if (!byP[l.productId]) byP[l.productId] = l;
      });
      var got = Object.keys(byP);
      if (got.length < p.products.length) return out;
      var sets = Math.min.apply(null, got.map(function (k) { return byP[k].pieces; }));
      if (p.maxUses > 0 && sets > p.maxUses) sets = p.maxUses;
      if (sets <= 0) return out;
      var regular = 0; got.forEach(function (k) { regular += byP[k].unitPrice; });
      var perSet = regular - Math.round(p.value);
      if (perSet <= 0) return out;
      var w = {}; got.forEach(function (k) { w[byP[k].key] = byP[k].unitPrice; });
      spread(perSet * sets, w, out);
      return out;
    }
    function promoEngine(lines, hasCustomer) {
      var now = new Date(), cands = [];
      Object.keys(snap.promotions).forEach(function (id) {
        var p = snap.promotions[id];
        if (!runsAt(p, now) || (p.customerOnly && !hasCustomer)) return;
        var matching = lines.filter(function (l) { return l.gross > 0 && covers(p, l.productId, l.categoryId); });
        var d = p.kind === "BUY_X_GET_Y" ? candBuyXGetY(p, matching) : p.kind === "CART" ? candCart(p, matching, lines)
          : p.kind === "BUNDLE" ? candBundle(p, lines) : p.kind === "TIERED" ? candTiered(p, matching)
          : candProduct(p, matching);
        var total = 0; Object.keys(d).forEach(function (k) { total += d[k]; });
        if (total > 0) cands.push({ p: p, d: d, total: total });
      });
      if (!cands.length) return {};
      cands.sort(function (a, b) { return (b.p.priority - a.p.priority) || (b.total - a.total) || (a.p.id - b.p.id); });
      var remaining = {}, holders = {}, applied = {};
      lines.forEach(function (l) { remaining[l.key] = l.gross; });
      cands.forEach(function (c) {
        Object.keys(c.d).forEach(function (key) {
          var held = holders[key] || [];
          var free = !held.length || (c.p.stackable && held.every(function (h) { return h.stackable; }));
          if (!free) return;
          var room = remaining[key] || 0, amt = Math.min(c.d[key], room);
          if (amt <= 0) return;
          remaining[key] = room - amt;
          (holders[key] = holders[key] || []).push(c.p);
          (applied[key] = applied[key] || []).push({ p: c.p, amount: amt });
        });
      });
      return applied;
    }
    function discounts(t) {
      if (!t.lines.length || !Object.keys(snap.promotions).length) return {};
      var lines = t.lines.map(function (l) {
        var p = byIdx[l.id]; if (!p) return null;
        return { key: String(l.id), productId: p.id, categoryId: p.category_id, unitPrice: p.price, units: l.qty,
                 gross: Math.round(p.price * l.qty), weighed: !!p.weighed, pieces: p.weighed ? 0 : Math.floor(l.qty) };
      }).filter(Boolean);
      var applied = promoEngine(lines, !!t.customer), out = {};
      Object.keys(applied).forEach(function (k) {
        var list = applied[k], sum = 0, best = null;
        list.forEach(function (a) { sum += a.amount; if (!best || a.amount > best.amount) best = a; });
        out[k] = { amount: sum, name: promoText(best.p), id: best.p.id };
      });
      return out;
    }

    // ---------------------------------------------------------------- kodlar: tarozi, markirovka, mijoz QR
    function ean13ok(t) {
      var sum = 0;
      for (var i = 0; i < 12; i++) { var d = t.charCodeAt(i) - 48; sum += i % 2 ? d * 3 : d; }
      return (10 - sum % 10) % 10 === t.charCodeAt(12) - 48;
    }
    function parseScale(code) {
      if (!/^\d{13}$/.test(code) || !ean13ok(code) || S.scaleKind === "off") return null;
      var pre = code.slice(0, 2), c5 = parseInt(code.slice(2, 7), 10), v = parseInt(code.slice(7, 12), 10);
      if (c5 <= 0 || v <= 0) return null;
      if (S.scaleKind === "rongta" || S.scaleKind === "tma") {
        var w = S.scaleKind === "rongta" ? S.rongtaWeight : S.tmaWeight, pc = S.scaleKind === "rongta" ? S.rongtaPiece : S.tmaPiece;
        var weighed = pre === w, piece = pre === pc;
        if (!weighed && !piece) return null;
        var cands = [c5];
        if (S.scaleKind === "rongta") { var slot = c5 % 1000; cands = []; if (slot > 0) cands.push(slot); if (c5 !== slot) cands.push(c5); }
        var p = null; cands.some(function (c) { p = pluMap[c] || null; return !!p; });
        return { p: p, kg: weighed ? v / 1000 : 0, pcs: piece ? v : 0 };
      }
      if (pre !== S.scalePrefix) return null;
      return { p: pluMap[c5] || null, kg: v / 1000, pcs: 0 };
    }
    function parseMarking(raw) {
      var s = String(raw || "").replace(/[\u200B-\u200F\u2028-\u202E\u2060-\u2064\uFEFF\u00AD]/g, "")
        .replace(/<GS>|\[GS\]|\{GS\}|\u241D/gi, "\u001d").trim().replace(/^\](d2|Q3|C1|e0)/, "");
      var m = /^01(\d{14})21(.+)$/.exec(s);
      if (m) return { gtin: m[1], code: s };
      if (/^\d{14}[^\s]{15}$/.test(s)) return { gtin: s.slice(0, 14), code: s };     // tamaki qisqa kodi
      return null;
    }
    function codeInCarts(code) {
      return C.tabs().some(function (t) { return t.lines.some(function (l) { return (l.codes || []).indexOf(code) >= 0; }); });
    }
    function looksLikeCustomerQr(code) {
      return /^eyJ[\w-]+\.[\w-]+\.[\w-]+$/.test(code) || /^mxc[:_-]/i.test(code);
    }
    function parseCode(code) {
      if (looksLikeCustomerQr(code)) { attachByQr(code); return true; }
      var mk = parseMarking(code);
      if (mk) {
        var p = gtinMap[strip0(mk.gtin)];
        if (!p) { C.buzz(); toast("Markirovka kodi tanildi, lekin bu GTIN li tovar katalogda yo‘q: " + mk.gtin, "err"); return true; }
        if (codeInCarts(mk.code)) { C.buzz(); toast("Bu markirovka kodi allaqachon savatda", "err"); return true; }
        C.addProduct(p, 1, { codes: [mk.code], typed: false });
        return true;
      }
      var sc = parseScale(code);
      if (sc) {
        if (!sc.p) { C.buzz(); toast("Tarozi yorlig‘i: bu PLU li tovar katalogda yo‘q", "err"); return true; }
        if (sc.kg > 0) C.addProduct(sc.p, Math.round(sc.kg * 1000) / 1000, { weight: true });
        else C.addProduct(sc.p, sc.pcs, { scale: true });
        return true;
      }
      return false;
    }

    // ---------------------------------------------------------------- og'irlik so'rash (tarozi yorlig'isiz tortma tovar)
    function askWeight(p) {
      var d = C.dialog(C.head("Og‘irlik — " + p.name, "qty") + '<div class="wp-dlg-b">' +
        '<p class="rs-note">Tarozi yorlig‘i bo‘lmasa og‘irlikni kilogrammda yozing (masalan 0,350).</p>' +
        '<div class="wp-amt rs-big"><input id="rs-kg" inputmode="decimal" data-keep="1" placeholder="0,000"><span>kg</span></div>' +
        '<div class="wp-chips">' + ["0,25", "0,5", "1", "1,5", "2"].map(function (v) { return '<button type="button" class="wp-chip" data-kg="' + v + '">' + v + " kg</button>"; }).join("") + "</div>" +
        '<div class="rs-sum" id="rs-kgsum"></div></div>' +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go>' + ic("check") + " Qo‘shish</button></div>", { width: 420 });
      var input = d.querySelector("#rs-kg"), sum = d.querySelector("#rs-kgsum");
      function upd() { var kg = num(input.value); sum.textContent = kg > 0 ? fmt(Math.round(p.price * kg)) + " " + SO : ""; }
      function go() {
        var kg = Math.round(num(input.value) * 1000) / 1000;
        if (!(kg > 0)) { C.buzz(); input.focus(); return; }
        d.close(); C.addProduct(p, kg, { weight: true });
      }
      input.addEventListener("input", upd);
      input.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
      d.addEventListener("click", function (ev) { var b = ev.target.closest("[data-kg]"); if (b) { input.value = b.dataset.kg; upd(); input.focus(); } });
      d.querySelector("[data-go]").addEventListener("click", go);
      setTimeout(function () { input.focus(); }, 30);
    }

    // ---------------------------------------------------------------- qoldiq va qo'shish qoidalari
    function canAdd(p, next, line, opts) {
      opts = opts || {};
      if (!(p.price > 0)) return "«" + p.name + "» ga narx kiritilmagan — sotib bo‘lmaydi";
      if (p.weighed && !opts.weight && !opts.set && !opts.scale) { askWeight(p); return "handled"; }
      if (p.marked) {
        var have = (line && line.codes ? line.codes.length : 0) + (opts.codes ? opts.codes.length : 0);
        if (!opts.codes && !opts.set) return "Markirovkali tovar — qadoqdagi DataMatrix (markirovka) kodini skanerlang";
        if (next > have) return "Markirovkali tovar: har donasi uchun alohida kod skanerlanadi";
      }
      if (S.negativeStock) return "";
      if (p.allow_negative && S.allowNegativeProducts) return "";
      if (!p.tracked) return "";
      if (Number(p.stock) <= 0) return "out";
      if (next > Number(p.stock)) return "over";
      return "";
    }

    // ---------------------------------------------------------------- yuklash: profil, kassalar, nuqtalar, chek shabloni
    var prof = null, boxes = [], stations = [], tpl = C.store("tpl") || null, st = null, conflict = null, booted = false;
    function none(v) { return function () { return v; }; }
    function role() { return prof ? String(prof.user_type || "") : ""; }
    function canShift() { return !!MANAGE[role()] || !!(prof && prof.is_main_cashier); }
    function mayReturn() { return canShift() || role() === "SUPERVISOR"; }
    function fullName(u) { return ((u.first_name || "") + " " + (u.last_name || "")).trim() || u.username || "Kassir"; }
    function tillType(name) {
      var n = String(name || "").toLowerCase();
      if (["bonus", "бонус", "keshbek", "keshbak", "kashbek", "cashback", "кешбэк", "кешбек", "кэшбэк", "кэшбек"].some(function (w) { return n.indexOf(w) >= 0; })) return "BONUS";
      if (["click", "payme", "uzum", "humo", "uzcard", "karta", "card", "terminal", "visa", "master"].some(function (w) { return n.indexOf(w) >= 0; })) return "CARD";
      if (["перечис", "o'tkaz", "o‘tkaz", "otkaz", "transfer", "bank"].some(function (w) { return n.indexOf(w) >= 0; })) return "TRANSFER";
      return "CASH";
    }
    function payMethods() {
      var list = (boxes || []).filter(function (b) { return !b.deleted_at && b.is_active !== false && (!b.currency || b.currency === "UZS"); })
        .map(function (b) {
          var type = tillType(b.name);
          if (type === "BONUS") return null;
          return { key: "cb" + b.id, label: b.name, icon: type === "CASH" ? "cash" : type === "CARD" ? "card" : "qr",
                   change: type === "CASH", id: b.id, type: type };
        }).filter(Boolean);
      if (!list.length) list = [{ key: "cash", label: "Naqd pul", icon: "cash", change: true, id: null, type: "CASH" }];
      var cash = list.filter(function (m) { return m.change; }), rest = list.filter(function (m) { return !m.change; });
      return cash.concat(rest);
    }
    function loadTemplate() {
      return rapi("/receipt-templates/branch?after_version=" + (tpl ? (tpl.version || 0) : 0)).then(function (j) {
        if (j && j.changed !== false && j.template) { tpl = { version: j.version, template: j.template, logo: j.logo || "", align: j.logo_align || "center" }; C.store("tpl", tpl); }
      }).catch(none(null));
    }
    function loadBranchRule() {
      // filial «1C ruxsat bergan tovar» qoidasini hamma kassalarga yuklagan bo'lishi mumkin (kassa dasturidagi kabi)
      return rapi("/branch-settings/allow_negative_products?after_version=" + (S.branchRuleVersion || 0)).then(function (j) {
        if (j && j.value && typeof j.value.enabled === "boolean") { S.allowNegativeProducts = j.value.enabled; S.branchRuleVersion = j.version || 0; saveS(); }
      }).catch(none(null));
    }
    function heartbeat() {
      if (!S.stationId) { st = null; conflict = null; return Promise.resolve(); }
      return rapi("/stations/" + S.stationId + "/heartbeat", { json: { device_id: DEV } }).then(function (j) { st = j; conflict = null; })
        .catch(function (e) {
          if (e.status === 409) { conflict = e.message; }
          else if (e.status === 404) { S.stationId = null; saveS(); st = null; toast("Tanlangan sotuv nuqtasi topilmadi — qayta tanlang", "err"); }
        });
    }
    function composeBoot() {
      var r = role(), sett = snap.settings || {};
      var canDisc = !!DISCOUNT_ROLES[r] || !!prof.can_discount;
      return {
        cashier: { name: fullName(prof) }, role: r, is_main: !!prof.is_main_cashier,
        can_sell: !(SELL_GATED[r] && prof.can_sell === false), can_discount: canDisc,
        discount_limit: canDisc ? null : 0,
        pay_methods: payMethods(),
        bonus: { enabled: !!sett.bonus_pay_enabled, max_percent: sett.bonus_pay_max_percent == null ? 100 : Number(sett.bonus_pay_max_percent) },
        debt_due_required: sett.debt_due_required !== false,       // kassa: kalit kelmasa ham majburiy
        debt_allowed: !!S.debtSales,
        branch: prof.branch_rel ? prof.branch_rel.name : "", company: prof.company_rel ? prof.company_rel.name : (CFG.company || "")
      };
    }
    function boot() {
      var jobs = [rapi("/authentication/profile")];
      if (!booted) {
        jobs.push(rapi("/cashboxes/?limit=1000").catch(none([])), rapi("/stations/?is_active=true&limit=200").catch(none([])),
                  loadTemplate(), loadBranchRule());
      }
      return Promise.all(jobs).then(function (r) {
        prof = r[0];
        if (!booted) { boxes = Array.isArray(r[1]) ? r[1] : (r[1] && r[1].items) || []; stations = Array.isArray(r[2]) ? r[2] : []; }
        booted = true;
        return heartbeat();
      }).then(function () { flushOutbox(); return composeBoot(); });
    }
    function station() { return stations.find(function (s) { return s.id === S.stationId; }) || null; }
    function gated() { return !NO_STATION_GATE[role()]; }

    // ---------------------------------------------------------------- yon paneldagi holat qatori
    function stationRow(el) {
      var q = outbox().length, bad = outbox().filter(function (x) { return x.error; }).length;
      var tail = q ? '<span class="rs-q' + (bad ? " bad" : "") + '" data-ra="outbox" title="Yuborilmagan sotuvlar">' + q + " ta navbatda</span>" : "";
      if (conflict) { el.className = "wp-station bad"; el.innerHTML = ic("lock") + "<span>" + esc(conflict) + '</span><button type="button" data-ra="station">Boshqa nuqta</button>'; return; }
      if (S.stationId && st) {
        if (!st.is_open && gated()) {
          el.className = "wp-station bad";
          el.innerHTML = ic("lock") + "<span>«" + esc(st.name) + "» · smena yopiq</span>" + tail + '<button type="button" data-ra="open">Smenani ochish</button>';
          return;
        }
        el.className = "wp-station";
        el.innerHTML = ic("pos") + "<span>«" + esc(st.name) + "»" + (st.opened_at ? " · smena " + esc(String(st.opened_at).slice(11, 16)) + " dan" : "") + "</span>" + tail +
          '<button type="button" data-ra="station">Nuqta</button>';
        return;
      }
      el.className = "wp-station";
      var txt = (prof && prof.branch_rel ? prof.branch_rel.name : (CFG.title || "Kassa")) + (stations.length ? " · nuqta tanlanmagan" : "");
      el.innerHTML = ic("pos") + "<span>" + esc(txt) + "</span>" + tail + (stations.length ? '<button type="button" data-ra="station">Nuqtani tanlash</button>' : "");
    }
    function sellBlock() {
      var b = C.boot();
      if (!b.can_sell) return "Sotish huquqi yo‘q";
      if (conflict) return "Nuqta boshqa qurilmada band";
      if (S.stationId && st && !st.is_open && gated()) return "Smena yopiq";
      if (!catalogReady) return "Katalog yuklanmoqda";
      return "";
    }

    // ---------------------------------------------------------------- rahbar tasdig'i (verify-supervisor)
    function supervisor(action, why) {
      return new Promise(function (resolve, reject) {
        var done = false;
        var d = C.dialog(C.head("Rahbar tasdig‘i", "lock") + '<div class="wp-dlg-b"><p class="rs-note">' + esc(why) +
          " — asosiy kassir, menejer yoki administrator o‘z login-parolini kiritadi. Parol saqlanmaydi.</p>" +
          '<input class="wp-field" id="rs-sl" placeholder="Login" autocomplete="off" data-keep="1">' +
          '<input class="wp-field" id="rs-sp" type="password" placeholder="Parol" autocomplete="new-password" data-keep="1">' +
          '<div class="rs-err" id="rs-se" hidden></div></div>' +
          '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go>' + ic("check") + " Tasdiqlash</button></div>",
          { width: 420, onClose: function () { if (!done) reject(new Error("Bekor qilindi")); } });
        var err = d.querySelector("#rs-se"), btn = d.querySelector("[data-go]");
        function go() {
          var login = d.querySelector("#rs-sl").value.trim(), pass = d.querySelector("#rs-sp").value;
          if (!login || !pass) { err.hidden = false; err.textContent = "Login va parolni kiriting"; return; }
          btn.disabled = true;
          rapi("/authentication/verify-supervisor", { json: { login: login, password: pass, action: action } }).then(function (j) {
            done = true; d.close(); resolve(j.grant_token);
          }).catch(function (e) { btn.disabled = false; err.hidden = false; err.textContent = e.status === 401 ? "Login yoki parol noto‘g‘ri" : e.message; });
        }
        btn.addEventListener("click", go);
        d.querySelector("#rs-sp").addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
        setTimeout(function () { d.querySelector("#rs-sl").focus(); }, 30);
      });
    }
    function withGrant(allowed, action, why) { return allowed ? Promise.resolve(null) : supervisor(action, why); }

    // ---------------------------------------------------------------- sotuv nuqtasi va smena
    function chooseStation() {
      rapi("/stations/?is_active=true&limit=200").then(function (list) { stations = list || []; draw(); }).catch(function () { draw(); });
      var d = C.dialog(C.head("Sotuv nuqtasi", "pos") + '<div class="wp-dlg-b"><p class="rs-note">Kassa qaysi nuqtada ishlaydi. Bir nuqtada bir vaqtda bitta qurilma; smena yopiq nuqtada sotilmaydi.</p>' +
        '<div class="wp-list" id="rs-stl"><div class="wp-res-none">Yuklanmoqda…</div></div></div>' +
        '<div class="wp-dlg-f">' + (S.stationId ? '<button type="button" class="wp-btn danger" data-free>Nuqtadan chiqish</button>' : "") + '<button type="button" class="wp-btn" data-x>Yopish</button></div>', { width: 560 });
      var box = d.querySelector("#rs-stl");
      function draw() {
        if (!stations.length) { box.innerHTML = '<div class="wp-res-none">Bu filialda sotuv nuqtasi yo‘q — kassa nuqtasiz ishlaydi</div>'; return; }
        box.innerHTML = stations.map(function (s) {
          var mine = s.id === S.stationId;
          return '<button type="button" class="wp-li' + (mine ? " on" : "") + '" data-st="' + s.id + '"><span class="wp-ava">' + ic("pos") + '</span><span class="grow"><b>' + esc(s.name) + "</b><small>" +
            esc((s.branch_name || "") + (s.occupant_name ? " · band: " + s.occupant_name : "")) + "</small></span>" +
            '<span class="tag ' + (s.is_open ? "green" : "red") + '">' + (s.is_open ? "smena ochiq" : "smena yopiq") + "</span>" + (mine ? '<span class="tag">' + ic("check") + "</span>" : "") + "</button>";
        }).join("");
      }
      box.addEventListener("click", function (ev) {
        var b = ev.target.closest("[data-st]"); if (!b) return;
        var id = +b.dataset.st;
        rapi("/stations/" + id + "/occupy", { json: { device_id: DEV } }).then(function (j) {
          var old = S.stationId;
          if (old && old !== id) rapi("/stations/" + old + "/release", { json: { device_id: DEV } }).catch(none(null));
          S.stationId = id; saveS(); st = j; conflict = null; d.close();
          toast("Sotuv nuqtasi: «" + j.name + "»", "ok"); C.loadBoot();
        }).catch(function (e) { C.buzz(); toast(e.message, "err"); });
      });
      var free = d.querySelector("[data-free]");
      if (free) free.addEventListener("click", function () {
        var id = S.stationId;
        rapi("/stations/" + id + "/release", { json: { device_id: DEV } }).catch(none(null));
        S.stationId = null; saveS(); st = null; conflict = null; d.close(); toast("Nuqtadan chiqildi", "ok"); C.loadBoot();
      });
    }
    function shiftAction(open) {
      if (!S.stationId) { toast("Avval sotuv nuqtasini tanlang", "err"); chooseStation(); return; }
      var path = "/stations/" + S.stationId + (open ? "/open" : "/close");
      withGrant(canShift(), open ? "shift_open" : "shift_close", open ? "Smenani ochish" : "Smenani yopish").then(function (grant) {
        return rapi(path, { json: {}, grant: grant });
      }).then(function (j) { st = j; toast(open ? "Smena ochildi" : "Smena yopildi", "ok"); C.loadBoot(); })
        .catch(function (e) { if (e.message !== "Bekor qilindi") toast(e.message, "err"); });
    }
    function report(kind) {
      if (!S.stationId) { toast("Hisobot sotuv nuqtasi bo‘yicha — avval nuqtani tanlang", "err"); chooseStation(); return; }
      var go = function () {
        withGrant(canShift(), kind === "x" ? "x_report" : "z_report", kind === "x" ? "X hisobot" : "Z hisobot (smena yopiladi)").then(function (grant) {
          return kind === "x" ? rapi("/stations/" + S.stationId + "/reports/x", { grant: grant })
            : rapi("/stations/" + S.stationId + "/reports/z", { json: {}, grant: grant });
        }).then(function (rep) { showReport(rep); if (kind === "z") C.loadBoot(); })
          .catch(function (e) { if (e.message !== "Bekor qilindi") toast(e.message, "err"); });
      };
      if (kind === "z") C.confirmDialog("Z hisobot", "Z hisobot kunlik yakuniy hisobot — olingach smena YOPILADI va sotish to‘xtaydi. Davom etilsinmi?", "Z hisobot olish").then(function (y) { if (y) go(); });
      else go();
    }
    function showReport(r) {
      var rows = [];
      var add = function (a, b) { rows.push([a, b]); };
      add("Cheklar", String(r.sales));
      add("Sotildi (miqdor)", qtyText(r.items));
      add("Cheklar jami", fmt(r.gross));
      add("Chegirmalar", fmt(r.discount));
      add("Olingan pul", fmt(r.received));
      add("Qarzga", fmt(r.debt));
      add("Naqd olindi", fmt(r.cash_received));
      add("Qaytim", fmt(r.change_amount));
      add("Qaytarishlar", r.returns + " · " + fmt(r.returned));
      if (r.cancelled != null) add("Bekor qilingan", String(r.cancelled));
      var by = (r.by_cashbox || []).length ? r.by_cashbox
        : ((r.by_payment || []).length ? r.by_payment.map(function (p) { return { name: p.type, amount: p.amount }; }) : []);
      var byRows = by.map(function (c) { return [c.name || "—", fmt(c.amount != null ? c.amount : c.net)]; });
      if (r.generated_by) { rows.push({ hr: true }); add("Kassir", r.generated_by); }
      if (r.supervisor) add("Tasdiqladi", r.supervisor);

      var row = function (a, b) { return '<div class="r"><span>' + esc(a) + "</span><span>" + b + "</span></div>"; };
      var html = '<div class="wp-receipt ' + paperClass() + '"><h4>' + (r.kind === "Z" ? "Z HISOBOT" + (r.number ? " № " + r.number : "") : "X HISOBOT") + "</h4>" +
        '<div class="c">' + esc(r.station_name) + "</div>" +
        '<div class="c">' + esc(dt(r.period_from)) + " — " + esc(dt(r.period_to)) + "</div><hr>" +
        rows.filter(function (x) { return Array.isArray(x); }).map(function (x) { return row(x[0], x[1]); }).join("") +
        (byRows.length ? "<hr>" + byRows.map(function (x) { return row(x[0], x[1]); }).join("") : "") + "</div>";
      var d = C.dialog(C.head(r.kind === "Z" ? "Z hisobot" : "X hisobot", "receipt") + '<div class="wp-dlg-b" id="wp-print">' + html + "</div>" +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button><button type="button" class="wp-btn primary" data-print>' + ic("printer") + " Chop etish</button></div>", { width: 440 });
      // Hisobot ham chek: TPrints sozlangan bo'lsa — o'sha yo'l (`[chap, o'ng]` qatorlari bilan)
      var model = {
        title: r.kind === "Z" ? "Z HISOBOT" + (r.number ? " № " + r.number : "") : "X HISOBOT",
        club: C.boot() && C.boot().company, branch: r.station_name,
        date: dt(r.period_from) + " — " + dt(r.period_to),
        rows: rows.concat(byRows.length ? [{ hr: true }].concat(byRows) : []),
      };
      d.querySelector("[data-print]").addEventListener("click", function (ev) {
        if (tprintsOn()) { printReceipt(model, ev.currentTarget); return; }
        window.print();
      });
    }
    function dt(v) {
      if (!v) return "";
      var s = String(v);
      return s.slice(8, 10) + "." + s.slice(5, 7) + "." + s.slice(0, 4) + " " + s.slice(11, 16);
    }

    // ---------------------------------------------------------------- sotuv: kassa dasturi bilan bir xil yuk (payload)
    var counter = 0;
    function nowIso() {
      var d = new Date(), p2 = function (n) { return (n < 10 ? "0" : "") + n; };
      return d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate()) + "T" + p2(d.getHours()) + ":" + p2(d.getMinutes()) + ":" + p2(d.getSeconds());
    }
    function refId(ref) {
      // bitta savat — bitta chek raqami: internet uzilib qayta bosilsa ham server ikkinchi chek ochmaydi
      var refs = C.store("refs") || {};
      if (!refs[ref]) { refs[ref] = "S-" + DEV + "-" + Date.now() + "-" + (counter++); C.store("refs", refs); }
      return refs[ref];
    }
    function forgetRef(ref) { var refs = C.store("refs") || {}; if (refs[ref]) { delete refs[ref]; C.store("refs", refs); } }
    function buildSale(ctx) {
      var t = ctx.tab, a = ctx.amounts, tt = a.tt, calc = ctx.calc, byId = ctx.byId;
      var lines = t.lines.filter(function (l) { return byId[l.id] && calc[l.id]; });
      var gross = lines.map(function (l) { return calc[l.id].gross; });
      var promos = lines.map(function (l) { return calc[l.id].promo; });
      var disc = lines.map(function (l, i) {
        var adj = calc[l.id].manual, room = Math.max(0, gross[i] - promos[i]);
        return promos[i] + (adj < 0 ? adj : Math.min(adj, room));
      });
      // savat chegirmasi (yakuniy summa) — qatorlarga ulush bo'yicha, qoldig'i xonasi bor qatorlarga (`_buildLines`)
      var sumGross = gross.reduce(function (x, y) { return x + y; }, 0);
      var want = sumGross - tt.total, have = disc.reduce(function (x, y) { return x + y; }, 0), cart = want - have;
      if (cart !== 0) {
        var base = sumGross - have, alloc = 0;
        if (base > 0) {
          lines.forEach(function (l, i) {
            var share = Math.floor((gross[i] - disc[i]) * cart / base);
            if (cart > 0) share = Math.min(share, Math.max(0, gross[i] - disc[i]));
            disc[i] += share; alloc += share;
          });
        }
        var left = cart - alloc;
        for (var i = 0; left > 0 && i < lines.length; i++) { var room = gross[i] - disc[i]; if (room > 0) { var take = Math.min(room, left); disc[i] += take; left -= take; } }
        if (left < 0 && lines.length) disc[0] += left;
      }
      var discountTotal = disc.reduce(function (x, y) { return x + y; }, 0), promoTotal = promos.reduce(function (x, y) { return x + y; }, 0);
      var total = sumGross - discountTotal;
      var methods = ctx.methods, tl = ctx.tills, changeLeft = a.change, payments = [], firstBox = null, received = 0;
      methods.forEach(function (m) {
        var v = Math.round(tl[m.key] || 0);
        if (m.change) received += v;
        if (m.change && changeLeft > 0) { var cut = Math.min(v, changeLeft); v -= cut; changeLeft -= cut; }
        if (v <= 0) return;
        var row = { payment_type: m.type || "CASH", amount: v };
        if (m.id) { row.cashbox_id = m.id; if (firstBox == null) firstBox = m.id; }
        payments.push(row);
      });
      if (ctx.bonus > 0) payments.push({ payment_type: "BONUS", amount: Math.round(ctx.bonus) });
      if (a.debt > 0 && t.customer) payments.push({ payment_type: "DEBT", amount: Math.round(a.debt) });
      var codes = [];
      lines.forEach(function (l) { (l.codes || []).forEach(function (c) { codes.push(c); }); });
      var payload = {
        external_id: refId(t.ref), total_amount: total, discount_amount: discountTotal, sold_at: nowIso(),
        items: lines.map(function (l, i) {
          var p = byId[l.id], c = calc[l.id];
          var row = { product_id: p.id, quantity: p.weighed ? Math.round(l.qty * 1000) / 1000 : l.qty, price: p.price,
                      discount: disc[i], amount: gross[i] };
          if (promos[i] > 0) { row.promo_discount = promos[i]; if (c.promotionId) row.promotion_id = c.promotionId; if (c.promoName) row.promotion_name = c.promoName; }
          return row;
        }),
        payments: payments
      };
      if (t.customer) payload.customer_id = t.customer.id;
      if (S.stationId) payload.station_id = S.stationId;
      if (firstBox != null) payload.cashbox_id = firstBox;
      if (whId()) payload.warehouse_id = whId();
      if (promoTotal > 0) payload.promo_discount = promoTotal;
      if (a.change > 0) { payload.cash_received = received; payload.change_amount = a.change; }
      if (a.debt > 0 && ctx.due) payload.debt_due_date = ctx.due;
      if ((t.note || "").trim()) payload.comment = t.note.trim().slice(0, 500);
      if (codes.length) payload.marking_codes = codes;
      return payload;
    }
    function payLabel(p) {
      if (p.payment_type === "DEBT") return "Qarzga (nasiya)";
      if (p.payment_type === "BONUS") return "Keshbek";
      var b = (boxes || []).find(function (x) { return x.id === p.cashbox_id; });
      return b ? b.name : ({ CASH: "Naqd", CARD: "Karta", TRANSFER: "O‘tkazma" }[p.payment_type] || p.payment_type);
    }
    function receiptFromPayload(pl, names, extra) {
      var debt = 0;
      pl.payments.forEach(function (p) { if (p.payment_type === "DEBT") debt += p.amount; });
      return Object.assign({
        number: pl.external_id, date: dt(pl.sold_at), status: "COMPLETED",
        items: pl.items.map(function (it) {
          return { name: names[it.product_id] || ("Tovar #" + it.product_id), qty: it.quantity, price: it.price, gross: it.amount,
                   amount: it.amount - (it.discount || 0), promo: it.promotion_name || "", promoSum: it.promo_discount || 0 };
        }),
        payments: pl.payments.map(function (p) { return { label: payLabel(p), amount: p.amount }; }),
        subtotal: pl.items.reduce(function (s, it) { return s + it.amount; }, 0), discount: pl.discount_amount, total: pl.total_amount,
        change: pl.change_amount || 0, received: pl.cash_received || 0, debt: debt, due: pl.debt_due_date || "",
        cashier: C.boot() ? C.boot().cashier.name : "", note: pl.comment || "",
        station: st ? st.name : ""
      }, extra || {});
    }
    function pushPos(sales, returns) {
      return rapi("/sync/pos", { json: { device_uuid: DEV, sales: sales || [], returns: returns || [] } });
    }
    // [mx-price-floor] tannarxidan past sotish taqiqlangan kirim: qatorning sof summasi (chegirma va aksiyadan keyin)
    // «eng past narx × miqdor» dan kam bo'lsa sotuv to'xtaydi. 1 so'm — tortma qatorning yaxlitlashi uchun.
    function floorProblem(items, byId) {
      for (var i = 0; i < items.length; i++) {
        var it = items[i], p = byId[it.product_id], floor = p ? Number(p.floor) || 0 : 0;
        if (floor > 0 && it.amount - (it.discount || 0) + 1 < floor * it.quantity)
          return "«" + p.name + "» tannarxidan past sotilmaydi: bir dona eng past narx " + fmt(Math.ceil(floor)) + " " + SO + ". Chegirmani kamaytiring.";
      }
      return "";
    }
    // [/mx-price-floor]
    function checkout(ctx) {
      var pl = buildSale(ctx), names = {};
      var low = floorProblem(pl.items, ctx.byId);
      if (low) { var stop = new Error(low); stop.code = "below_cost"; return Promise.reject(stop); }
      pl.items.forEach(function (it) { names[it.product_id] = ctx.byId[it.product_id].name; });
      var receipt = receiptFromPayload(pl, names, { customer: ctx.tab.customer ? ctx.tab.customer.name : "" });
      var ref = ctx.tab.ref, cart = ctx.tab.id;
      return pushPos([pl]).then(function (j) {
        var r = (j.sales || [])[0] || {};
        if (r.status === "created" || r.status === "duplicate") {
          forgetRef(ref); receipt.id = r.id; linkRemovals(cart, pl.external_id);
          bumpCustomer(pl);
          return { receipt: receipt };
        }
        var e = new Error(r.error || "Sotuv rad etildi"); e.code = r.code; throw e;
      }, function (e) {
        if (e.offline || e.status >= 500) {
          enqueue(pl, names, receipt); forgetRef(ref); linkRemovals(cart, pl.external_id); bumpCustomer(pl);
          receipt.id = null; receipt.queued = true; dirty = true;
          return { receipt: receipt, queued: true };
        }
        throw e;
      });
    }
    function bumpCustomer(pl) {
      // mahalliy nusxada mijoz qarzi / bonusi darhol (katalog deltasi ham keltiradi)
      var c = pl.customer_id && snap.customers[pl.customer_id]; if (!c) return;
      pl.payments.forEach(function (p) {
        if (p.payment_type === "DEBT") c.balance -= p.amount;
        if (p.payment_type === "BONUS") c.bonus = Math.max(0, c.bonus - p.amount);
      });
      saveSnap();
    }

    // ---------------------------------------------------------------- oflayn navbat
    function outbox() { return C.store("outbox") || []; }
    function saveOutbox(list) { C.store("outbox", list); C.renderPanel(); }
    function enqueue(pl, names, receipt) {
      var list = outbox();
      if (!list.some(function (x) { return x.payload.external_id === pl.external_id; })) list.push({ payload: pl, names: names, receipt: receipt, at: Date.now(), error: "" });
      saveOutbox(list);
    }
    var flushing = false;
    function flushOutbox() {
      var list = outbox();
      if (flushing || !list.length) return Promise.resolve();
      flushing = true;
      var batch = list.slice(0, 50);
      return pushPos(batch.map(function (x) { return x.payload; })).then(function (j) {
        var res = {}; (j.sales || []).forEach(function (r) { res[r.external_id] = r; });
        var keep = outbox().filter(function (x) {
          var r = res[x.payload.external_id];
          if (!r) return true;
          if (r.status === "created" || r.status === "duplicate") return false;
          x.error = r.error || "Server rad etdi"; return true;
        });
        var sent = outbox().length - keep.length;
        flushing = false; saveOutbox(keep);
        if (sent) { toast(sent + " ta navbatdagi sotuv serverga yuborildi", "ok"); dirty = true; C.loadCatalog(true); }
      }, function () { flushing = false; });
    }
    function openOutbox() {
      var d = C.dialog(C.head("Yuborilmagan sotuvlar", "refresh") + '<div class="wp-dlg-b"><p class="rs-note">Internet yo‘qligida yoki server vaqtincha ishlamaganda saqlangan sotuvlar. Har biri o‘z raqami bilan — qayta yuborilganda ikkinchi chek ochilmaydi.</p>' +
        '<div id="rs-ob"></div></div><div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button><button type="button" class="wp-btn primary" data-send>' + ic("refresh") + " Hozir yuborish</button></div>", { width: 640 });
      var box = d.querySelector("#rs-ob");
      function draw() {
        var list = outbox();
        box.innerHTML = list.length ? '<div class="wp-list">' + list.map(function (x, i) {
          return '<div class="wp-li"><span class="grow"><b>' + fmt(x.payload.total_amount) + " " + SO + " · " + x.payload.items.length + ' qator</b><small>' + esc(dt(x.payload.sold_at)) + " · " + esc(x.payload.external_id) + "</small>" +
            (x.error ? '<small class="rs-bad">' + esc(x.error) + "</small>" : "") + "</span>" +
            '<button type="button" class="wp-btn tonal rs-sm" data-rc="' + i + '">Chek</button>' +
            (x.error ? '<button type="button" class="wp-btn danger rs-sm" data-rm="' + i + '">O‘chirish</button>' : "") + "</div>";
        }).join("") + "</div>" : '<div class="wp-res-none">Hammasi yuborilgan</div>';
      }
      box.addEventListener("click", function (ev) {
        var rc = ev.target.closest("[data-rc]"), rm = ev.target.closest("[data-rm]");
        if (rc) { var x = outbox()[+rc.dataset.rc]; if (x) C.showReceipt(Object.assign({}, x.receipt, { queued: true }), false); }
        if (rm) C.confirmDialog("Sotuvni o‘chirish", "Server bu sotuvni rad etgan. Navbatdan o‘chirilsinmi? (Tovar javondan ketgan bo‘lsa, administratorga ayting.)", "O‘chirish").then(function (y) {
          if (!y) return; var list = outbox(); list.splice(+rm.dataset.rm, 1); saveOutbox(list); dirty = true; C.loadCatalog(true); draw();
        });
      });
      d.querySelector("[data-send]").addEventListener("click", function () { flushOutbox().then(draw); });
      draw();
    }

    // ---------------------------------------------------------------- chek (filial shabloni, 58/80 mm)
    function paperClass() { return Number(S.paper) === 58 ? "w58" : "w80"; }
    function logoSrc(v) { if (!v) return ""; return /^(data:|https?:|\/)/.test(v) ? v : "data:image/png;base64," + v; }
    function receiptHtml(r) {
      var T = (tpl && tpl.template) || {}, show = function (k, dflt) { return T[k] === undefined ? dflt : !!T[k]; };
      var lines = (r.items || []).map(function (i) {
        return '<div class="it"><div>' + esc(i.name) + '</div><div class="r"><span>' + qtyText(i.qty) + " × " + fmt(i.price) + "</span><span>" + fmt(i.gross != null ? i.gross : i.amount) + "</span></div>" +
          (i.gross != null && i.gross !== i.amount ? '<div class="r rs-dim"><span>' + esc(i.promo ? "★ " + i.promo : "Chegirma") + "</span><span>−" + fmt(i.gross - i.amount) + "</span></div>" : "") + "</div>";
      }).join("");
      var text = function (v) { return esc(v || "").replace(/\n/g, "<br>"); };
      var b = C.boot() || {};
      return '<div class="wp-receipt ' + paperClass() + '">' +
        (S.showLogo && tpl && tpl.logo ? '<div class="rs-logo" style="text-align:' + esc(tpl.align || "center") + '"><img alt="" src="' + esc(logoSrc(tpl.logo)) + '"></div>' : "") +
        (T.headerText ? '<div class="c">' + text(T.headerText) + "</div>" : "<h4>" + esc(b.company || CFG.company || "") + "</h4>") +
        (b.branch ? '<div class="c">' + esc(b.branch) + "</div>" : "") +
        '<div class="c">' + esc(r.date || "") + "</div>" +
        '<div class="c big">' + (r.id ? "Chek № " + esc(r.id) : r.queued ? "Chek navbatda" : "Chek") + "</div>" +
        '<div class="c" style="font-size:9.5px;opacity:.7">' + esc(r.number || "") + "</div>" +
        (r.status === "CANCELLED" ? '<div class="cancel">BEKOR QILINGAN</div>' : "") + "<hr>" + lines + "<hr>" +
        (r.discount ? '<div class="r"><span>Jami</span><span>' + fmt(r.subtotal) + '</span></div><div class="r"><span>Chegirma</span><span>−' + fmt(r.discount) + "</span></div>" : "") +
        '<div class="r big"><span>TO‘LOV</span><span>' + fmt(r.total) + " " + SO + "</span></div><hr>" +
        (r.payments || []).map(function (p) { return '<div class="r"><span>' + esc(p.label) + "</span><span>" + fmt(p.amount) + "</span></div>"; }).join("") +
        (r.change ? '<div class="r"><span>Olindi (naqd)</span><span>' + fmt(r.received) + '</span></div><div class="r"><span>Qaytim</span><span>' + fmt(r.change) + "</span></div>" : "") +
        (r.debt && r.due ? '<div class="r"><span>Qaytarish sanasi</span><span>' + esc(r.due) + "</span></div>" : "") +
        (r.customer && show("showClient", true) ? '<hr><div class="r"><span>Mijoz</span><span>' + esc(r.customer) + "</span></div>" : "") +
        (r.cashier && show("showSeller", true) ? '<div class="r"><span>Kassir</span><span>' + esc(r.cashier) + "</span></div>" : "") +
        (r.station ? '<div class="r"><span>Kassa</span><span>' + esc(r.station) + "</span></div>" : "") +
        (r.note && show("showComment", true) ? "<div>" + esc(r.note) + "</div>" : "") +
        '<hr><div class="c">' + (T.thanksText ? text(T.thanksText) : "Xaridingiz uchun rahmat!") + "</div>" +
        (T.footerText ? '<div class="c" style="font-size:10px">' + text(T.footerText) + "</div>" : "") + "</div>";
    }

    // ---------------------------------------------------------------- chop etish (TPrints / brauzer)
    /* Egasining talabi 2026-12-08: veb-kassada chek TPrints orqali — kassa dasturi kabi. TPrints — Windows'dagi
       lokal xizmat (`127.0.0.1:9100`, `POST /print`); chek RASTER RASM bo'lib boradi (shablon, logo, ustunlar
       qog'ozda ekrandagidek). Sozlanmagan yoki javob bermasa — brauzerning o'z oynasi (avvalgi xatti-harakat),
       xato toast bilan. Sotuv allaqachon serverda — chop etilmasa u yo'qolmaydi. */
    function tprintsOn() { return !!S.tprints && !!window.WEBPOS_TPRINTS; }
    function printReceipt(r, btn) {
      var T = window.WEBPOS_TPRINTS;
      if (!tprintsOn() || !T) { window.print(); return; }
      var text = btn ? btn.innerHTML : "";
      if (btn) { btn.disabled = true; btn.innerHTML = ic("printer") + " Yuborilmoqda…"; }
      function restore() { if (btn) { btn.disabled = false; btn.innerHTML = text; } }
      // Shablon: sarlavha/rahmat/pastki matn + logotip — qog'ozda ekrandagidek chiqsin (retail.js `receiptHtml`)
      var T_ = (tpl && tpl.template) || {};
      var model = Object.assign({}, r, {
        template: Object.assign({}, T_, { showLogo: false }),
        logo: (S.showLogo && tpl && tpl.logo) ? logoSrc(tpl.logo) : "",
        club: r.club || (C.boot() && C.boot().company) || CFG.company,
        branch: r.branch || (C.boot() && C.boot().branch) || "",
      });
      T.print(model, { url: S.tprintsUrl, printer: S.printerName, paper: Number(S.paper) === 58 ? 58 : 80 }).then(function (out) {
        restore();
        if (out.ok) { toast("Chek printerga yuborildi" + (out.mode === "elements" ? " (matn)" : ""), "ok"); return; }
        toast(out.error || "Chek chiqmadi", "err", { label: "Brauzer oynasi", fn: function () { window.print(); } });
      }, function () { restore(); window.print(); });
    }

    // ---------------------------------------------------------------- sotuvlar jurnali, storno, qaytarish
    var saleCache = {};
    function custName(id) { var c = id && snap.customers[id]; return c ? c.name : ""; }
    function receiptFromSale(s) {
      var names = {}, debt = 0;
      (s.items || []).forEach(function (it) { names[it.product_id] = it.product_name || (byIdx[it.product_id] || {}).name; });
      var pays = (s.payments || []).filter(function (p) { return !p.is_change; });
      pays.forEach(function (p) { if (p.payment_type === "DEBT") debt += nOr0(p.amount); });
      return {
        id: s.id, number: s.external_id, date: dt(s.sold_at || s.created_at), status: s.status,
        items: (s.items || []).map(function (it) {
          return { name: names[it.product_id] || ("Tovar #" + it.product_id), qty: nOr0(it.quantity), price: nOr0(it.price), gross: nOr0(it.amount),
                   amount: nOr0(it.amount) - nOr0(it.discount), promo: it.promotion_name || "" };
        }),
        payments: pays.map(function (p) { return { label: payLabel({ payment_type: p.payment_type, cashbox_id: p.cashbox_id }), amount: nOr0(p.amount) }; }),
        subtotal: (s.items || []).reduce(function (x, it) { return x + nOr0(it.amount); }, 0), discount: nOr0(s.discount_amount), total: nOr0(s.total_amount),
        change: nOr0(s.change_amount), received: nOr0(s.cash_received), debt: debt, due: s.debt_due_date || "",
        customer: custName(s.customer_id), cashier: s.cashier_name || "", note: s.comment || ""
      };
    }
    function sales(days, q) {
      var from = new Date(); from.setHours(0, 0, 0, 0); from.setDate(from.getDate() - (days - 1));
      var mine = !(canShift() || role() === "SUPERVISOR");
      var path = "/sales/?limit=200&date_from=" + encodeURIComponent(nowIsoOf(from)) + (mine ? "&mine=true" : "");
      return rapi(path).then(function (list) {
        list = Array.isArray(list) ? list : (list && list.items) || [];
        var needle = String(q || "").toLowerCase().trim();
        var out = list.map(function (s) {
          saleCache[s.id] = s;
          var when = String(s.sold_at || s.created_at || "");
          var pays = (s.payments || []).filter(function (p) { return !p.is_change; })
            .map(function (p) { return payLabel({ payment_type: p.payment_type, cashbox_id: p.cashbox_id }); });
          var row = { id: s.id, date: when.slice(0, 10), time: when.slice(11, 16), customer: custName(s.customer_id), number: s.id,
                      lines: (s.items || []).length, payments: pays.filter(function (v, i, a) { return a.indexOf(v) === i; }).join(", "),
                      total: nOr0(s.total_amount), status: s.status };
          row._hay = (String(s.id) + " " + s.external_id + " " + row.customer + " " + (s.items || []).map(function (it) { return it.product_name || ""; }).join(" ")).toLowerCase();
          return row;
        });
        if (needle) out = out.filter(function (r) { return r._hay.indexOf(needle) >= 0; });
        return { items: out, canVoid: true };
      });
    }
    function nowIsoOf(d) {
      var p2 = function (n) { return (n < 10 ? "0" : "") + n; };
      return d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate()) + "T00:00:00";
    }
    function getSale(id) { return saleCache[id] && saleCache[id].items ? Promise.resolve(saleCache[id]) : rapi("/sales/" + id).then(function (s) { saleCache[id] = s; return s; }); }
    function receipt(id) { return getSale(id).then(receiptFromSale); }
    function voidSale(id, reason) {
      return rapi("/sales/" + id + "/cancel", { json: { reason: String(reason || "").trim() } }).then(function (j) {
        delete saleCache[id];
        return j && j.already_cancelled ? "Bu chek avval bekor qilingan" : "Chek bekor qilindi (storno): tovar omborga qaytdi";
      });
    }
    var returnCounter = 0;
    function openReturn(id, after) {
      getSale(id).then(function (s) {
        if (s.status === "CANCELLED") { toast("Bekor qilingan chekni qaytarib bo‘lmaydi", "err"); return; }
        var rows = (s.items || []).map(function (it) {
          var q = nOr0(it.quantity), left = Math.max(0, Math.round((q - nOr0(it.returned_quantity)) * 1000) / 1000);
          var net = nOr0(it.amount) - nOr0(it.discount);
          return { it: it, sold: q, left: left, net: net, unit: q > 0 ? net / q : 0, take: 0,
                   name: it.product_name || (byIdx[it.product_id] || {}).name || ("Tovar #" + it.product_id), weighed: !!(byIdx[it.product_id] || {}).weighed };
        });
        if (!rows.some(function (r) { return r.left > 0; })) { toast("Bu chekdagi hamma tovar allaqachon qaytarilgan", "err"); return; }
        var methods = C.boot().pay_methods || [], mk = (methods[0] || {}).key;
        var debtSale = nOr0(s.debt_amount) > 0 && s.customer_id;
        var d = C.dialog(C.head("Qaytarish — chek № " + s.id, "back") + '<div class="wp-dlg-b">' +
          '<p class="rs-note">' + esc(dt(s.sold_at || s.created_at)) + " · " + fmt(s.total_amount) + " " + SO + (s.customer_id ? " · " + esc(custName(s.customer_id) || ("mijoz #" + s.customer_id)) : "") + "</p>" +
          '<div class="wp-list" id="rs-rl">' + rows.map(function (r, i) {
            return '<div class="wp-li rs-ret"><span class="grow"><b>' + esc(r.name) + "</b><small>Sotilgan " + qtyText(r.sold) + " · qaytarish mumkin " + qtyText(r.left) + " · " + fmt(Math.round(r.unit)) + " " + SO + "</small></span>" +
              (r.left > 0 ? '<span class="wp-amt rs-qty"><input data-ri="' + i + '" inputmode="decimal" data-keep="1" placeholder="0"><span>' + (r.weighed ? "kg" : "dona") + "</span></span>" +
                '<button type="button" class="wp-btn tonal rs-sm" data-all="' + i + '">Hammasi</button>' : '<span class="tag">qaytarilgan</span>') + "</div>";
          }).join("") + "</div>" +
          '<input class="wp-field" id="rs-rr" maxlength="300" placeholder="Sabab (masalan: sifati yomon)" data-keep="1">' +
          (debtSale ? '<p class="rs-note">Chekda qarz bor — server avval shu chekdan qolgan qarzni yopadi, qolganini naqd qaytarasiz.</p>'
            : '<div class="rs-row"><span>Pul qaytariladigan kassa</span><select class="wp-field rs-sel" id="rs-rm">' + methods.map(function (m) { return '<option value="' + esc(m.key) + '">' + esc(m.label) + "</option>"; }).join("") + "</select></div>") +
          '<div class="rs-sum" id="rs-rt">Qaytariladi: 0 ' + SO + "</div></div>" +
          '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go disabled>' + ic("check") + " Qaytarish</button></div>", { width: 680 });
        var go = d.querySelector("[data-go]");
        function total() {
          var sum = 0;
          rows.forEach(function (r) { if (r.take > 0) sum += r.take >= r.left ? Math.round(r.net * r.left / r.sold) : Math.round(r.unit * r.take); });
          return sum;
        }
        function upd() { var t = total(); d.querySelector("#rs-rt").textContent = "Qaytariladi: " + fmt(t) + " " + SO; go.disabled = !(t > 0); }
        d.addEventListener("input", function (ev) {
          var i = ev.target.dataset.ri; if (i == null) return;
          var r = rows[+i], v = Math.max(0, num(ev.target.value));
          if (v > r.left) { v = r.left; ev.target.value = qtyText(v); }
          r.take = v; upd();
        });
        d.addEventListener("click", function (ev) {
          var a = ev.target.closest("[data-all]"); if (!a) return;
          var r = rows[+a.dataset.all]; r.take = r.left; d.querySelector('[data-ri="' + a.dataset.all + '"]').value = qtyText(r.left); upd();
        });
        var sel = d.querySelector("#rs-rm"); if (sel) sel.addEventListener("change", function () { mk = sel.value; });
        go.addEventListener("click", function () {
          var picked = rows.filter(function (r) { return r.take > 0; });
          if (!picked.length) return;
          var itemsOut = picked.map(function (r) {
            var amt = r.take >= r.left ? Math.round(r.net * r.left / r.sold) : Math.round(r.unit * r.take);
            return { product_id: r.it.product_id, quantity: r.take, price: Math.round(r.unit * 100) / 100, amount: amt };
          });
          var sum = itemsOut.reduce(function (x, it) { return x + it.amount; }, 0);
          var payload = { external_id: "R-" + DEV + "-" + Date.now() + "-" + (returnCounter++), sale_id: s.id, total_amount: sum,
                          returned_at: nowIso(), items: itemsOut };
          var reason = d.querySelector("#rs-rr").value.trim(); if (reason) payload.reason = reason;
          if (!debtSale) {
            var m = methods.find(function (x) { return x.key === mk; }) || methods[0];
            if (m) { var pr = { payment_type: m.type || "CASH", amount: sum }; if (m.id) pr.cashbox_id = m.id; payload.payments = [pr]; }
          }
          go.disabled = true;
          withGrant(mayReturn(), "return", "Qaytarish").then(function (grant) {
            if (grant) payload.supervisor_grant = grant;
            return pushPos([], [payload]);
          }).then(function (j) {
            var r = (j.returns || [])[0] || {};
            if (r.status !== "created" && r.status !== "duplicate") throw new Error(r.error || "Qaytarish rad etildi");
            C.chime(); toast("Qaytarish yozildi: " + fmt(sum) + " " + SO + " — pulni mijozga bering", "ok");
            delete saleCache[id]; d.close(); dirty = true; C.loadCatalog(true); if (after) after();
          }).catch(function (e) { go.disabled = false; if (e.message !== "Bekor qilindi") { C.buzz(); toast(e.message, "err"); } });
        });
      }).catch(function (e) { toast(e.message, "err"); });
    }
    function returnByNumber() {
      var d = C.dialog(C.head("Chek bo‘yicha qaytarish", "back") + '<div class="wp-dlg-b"><p class="rs-note">Chek raqamini yozing yoki chekdagi kodni skanerlang.</p>' +
        '<input class="wp-field" id="rs-rn" placeholder="Chek raqami" data-keep="1" autocomplete="off"></div>' +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button><button type="button" class="wp-btn primary" data-go>Topish</button></div>', { width: 420 });
      var input = d.querySelector("#rs-rn");
      function go() {
        var n = input.value.trim(); if (!n) return;
        rapi("/sales/lookup/" + encodeURIComponent(n)).then(function (s) { saleCache[s.id] = s; d.close(); openReturn(s.id); })
          .catch(function (e) { C.buzz(); toast(e.status === 404 ? "Bu raqamli chek topilmadi" : e.message, "err"); });
      }
      input.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
      d.querySelector("[data-go]").addEventListener("click", go);
      setTimeout(function () { input.focus(); }, 30);
    }

    // ---------------------------------------------------------------- mijozlar
    function mapCustomer(c) {
      var bal = nOr0(c.balance);
      return { id: c.id, name: c.name, phone: c.phone || c.phone_number || "", card: c.card || c.card_number || "",
               debt: Math.max(0, -bal), bonus: nOr0(c.bonus != null ? c.bonus : c.bonus_balance) };
    }
    function customers(q) {
      var n = C.norm(q), digits = String(q).replace(/\D/g, "");
      var local = Object.keys(snap.customers).map(function (k) { return snap.customers[k]; }).filter(function (c) {
        return (n && C.norm(c.name).indexOf(n) >= 0) || (digits.length >= 3 && (String(c.phone).replace(/\D/g, "").indexOf(digits) >= 0 || String(c.card).indexOf(digits) >= 0));
      }).slice(0, 30).map(mapCustomer);
      if (local.length >= 5 || String(q).trim().length < 3) return Promise.resolve(local);
      return rapi("/customers/?limit=20&search=" + encodeURIComponent(q)).then(function (list) {
        var seen = {}; local.forEach(function (c) { seen[c.id] = 1; });
        (list || []).forEach(function (c) {
          if (!seen[c.id]) { local.push(mapCustomer({ id: c.id, name: c.name, phone: c.phone_number, card: c.card_number, balance: c.balance, bonus: c.bonus_balance })); seen[c.id] = 1; }
          snap.customers[c.id] = { id: c.id, name: c.name, phone: c.phone_number || "", card: c.card_number || "", balance: nOr0(c.balance), bonus: nOr0(c.bonus_balance) };
        });
        return local;
      }).catch(function () { return local; });
    }
    function attachByQr(code) {
      rapi("/customers/attach-by-qr", { json: { qr_payload: code }, raw: true }).then(function (res) {
        var c = res.data;
        snap.customers[c.id] = { id: c.id, name: c.name, phone: c.phone_number || "", card: c.card_number || "", balance: nOr0(c.balance), bonus: nOr0(c.bonus_balance) };
        saveSnap();
        var how = res.headers.get("X-Attach-Result");
        C.attachCustomer(mapCustomer(snap.customers[c.id]));
        if (how && /creat|new/i.test(how)) toast("Yangi mijoz qo‘shildi: " + c.name, "ok");
      }).catch(function (e) { C.buzz(); toast(e.message, "err"); });
    }
    function createCustomer(q, parent) {
      var digits = /^[\d+\s()-]{5,}$/.test(q || "");
      var d = C.dialog(C.head("Yangi mijoz", "people") + '<div class="wp-dlg-b">' +
        '<input class="wp-field" id="rs-cn" placeholder="Ism familiya" maxlength="200" data-keep="1" value="' + esc(digits ? "" : q || "") + '">' +
        '<input class="wp-field" id="rs-cp" placeholder="Telefon (+998 …)" inputmode="tel" maxlength="20" data-keep="1" value="' + esc(digits ? q : "") + '">' +
        '<p class="rs-note">Kompaniyada 1C ulangan bo‘lsa mijoz avval 1C da ochiladi.</p></div>' +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go>' + ic("check") + " Qo‘shish</button></div>", { width: 460 });
      var btn = d.querySelector("[data-go]");
      btn.addEventListener("click", function () {
        var name = d.querySelector("#rs-cn").value.trim(), phone = d.querySelector("#rs-cp").value.trim();
        if (!name) { C.buzz(); d.querySelector("#rs-cn").focus(); return; }
        btn.disabled = true;
        var body = { name: name }; if (phone) body.phone_number = phone;
        rapi("/customers/", { json: body }).then(function (c) {
          snap.customers[c.id] = { id: c.id, name: c.name, phone: c.phone_number || "", card: c.card_number || "", balance: nOr0(c.balance), bonus: nOr0(c.bonus_balance) };
          saveSnap(); d.close(); if (parent) parent.close();
          C.attachCustomer(mapCustomer(snap.customers[c.id]));
        }).catch(function (e) { btn.disabled = false; C.buzz(); toast(e.message, "err"); });
      });
      setTimeout(function () { d.querySelector(digits ? "#rs-cn" : (q ? "#rs-cp" : "#rs-cn")).focus(); }, 30);
    }
    function qrDialog(parent) {
      var d = C.dialog(C.head("Mijoz QR kodi", "qr") + '<div class="wp-dlg-b"><p class="rs-note">Mijoz ilovasidagi (yoki Telegram botidagi) QR kodni skanerlang. Kod 60 soniya amal qiladi.</p>' +
        '<input class="wp-field" id="rs-qr" placeholder="QR kod shu yerga tushadi" data-keep="1" autocomplete="off"></div>' +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Yopish</button></div>', { width: 440 });
      var input = d.querySelector("#rs-qr");
      input.addEventListener("keydown", function (ev) {
        if (ev.key !== "Enter") return;
        ev.preventDefault();
        var v = input.value.trim(); if (v.length < 10) return;
        d.close(); if (parent) parent.close(); attachByQr(v);
      });
      setTimeout(function () { input.focus(); }, 30);
    }
    function payDebt(c, parent) {
      var methods = (C.boot().pay_methods || []).filter(function (m) { return m.id; });
      if (!methods.length) { toast("Qarz to‘lovi uchun kassa (naqd/karta) sozlanmagan", "err"); return; }
      var key = "dp-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
      var d = C.dialog(C.head("Qarzni to‘lash — " + c.name, "wallet") + '<div class="wp-dlg-b">' +
        '<div class="wp-change"><span>Qarz</span><b>' + fmt(c.debt) + " " + SO + "</b></div>" +
        '<div class="wp-amt rs-big"><input id="rs-da" inputmode="numeric" data-keep="1" value="' + fmt(c.debt) + '"><span>' + SO + "</span></div>" +
        '<div class="wp-seg" id="rs-dm">' + methods.map(function (m, i) { return '<button type="button" class="' + (i ? "" : "on") + '" data-m="' + i + '">' + esc(m.label) + "</button>"; }).join("") + "</div>" +
        '<p class="rs-note">Summa qarzdan oshmaydi. To‘lov kassaga tushadi va 1C ga yuboriladi.</p></div>' +
        '<div class="wp-dlg-f"><button type="button" class="wp-btn" data-x>Bekor qilish</button><button type="button" class="wp-btn primary" data-go>' + ic("check") + " Qabul qilish</button></div>", { width: 460 });
      var mi = 0, btn = d.querySelector("[data-go]");
      d.querySelector("#rs-dm").addEventListener("click", function (ev) {
        var b = ev.target.closest("[data-m]"); if (!b) return;
        d.querySelectorAll("#rs-dm button").forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); mi = +b.dataset.m;
      });
      btn.addEventListener("click", function () {
        var amount = Math.round(num(d.querySelector("#rs-da").value));
        if (!(amount > 0)) { C.buzz(); return; }
        if (amount > c.debt) { C.buzz(); toast("Summa qarzdan oshmasin: " + fmt(c.debt) + " " + SO, "err"); return; }
        var m = methods[mi]; btn.disabled = true;
        rapi("/customers/transactions", { json: { customer_id: c.id, transaction_type: "PAYMENT", amount: amount, cashbox_id: m.id, payment_type: m.type, idempotency_key: key }, idem: key })
          .then(function () {
            var row = snap.customers[c.id]; if (row) { row.balance += amount; saveSnap(); }
            C.chime(); toast("Qarz to‘lovi qabul qilindi: " + fmt(amount) + " " + SO, "ok"); d.close(); if (parent) parent.close();
            var t = C.tab(); if (t.customer && t.customer.id === c.id) { t.customer.debt = Math.max(0, t.customer.debt - amount); C.save(); C.renderPanel(); }
          }).catch(function (e) { btn.disabled = false; C.buzz(); toast(e.message, "err"); });
      });
      setTimeout(function () { var f = d.querySelector("#rs-da"); f.focus(); f.select(); }, 30);
    }

    // ---------------------------------------------------------------- qurilma va «savatdan o'chirilgan» jurnali
    function checkin(start) {
      rapi("/devices/checkin", { json: { device_uuid: DEV, name: "Veb-kassa " + DEV.slice(-4).toUpperCase(), platform: "web",
        os_version: String(navigator.userAgent || "").slice(0, 120), app_version: "web", app: "mxsale", start: !!start } }).catch(none(null));
    }
    var crCounter = 0;
    function removals() { return C.store("removals") || []; }
    function onRemove(line, p, t) {
      if (!p) return;
      var list = removals();
      list.push({ external_id: "CR-" + DEV + "-" + Date.now() + "-" + (crCounter++), kind: "REMOVE", product_id: p.id, product_name: p.name,
                  barcode: p.barcode || null, quantity: line.qty, price: p.price, amount: Math.round(p.price * line.qty),
                  cashier_id: prof ? prof.id : null, cashier_name: prof ? fullName(prof) : null, station_id: S.stationId || null,
                  cart_id: t.id, happened_at: nowIso(), undone: false, _line: line.at, sent: false });
      C.store("removals", list.slice(-500));
    }
    function onRestore(line, p, t) {
      var list = removals(), hit = null;
      for (var i = list.length - 1; i >= 0; i--) { if (list[i].cart_id === t.id && list[i].product_id === (p && p.id) && list[i]._line === line.at) { hit = list[i]; break; } }
      if (hit) { hit.undone = true; hit.sent = false; C.store("removals", list); }
    }
    function linkRemovals(cart, ext) {
      var list = removals(), changed = false;
      list.forEach(function (r) { if (r.cart_id === cart && !r.sale_external_id) { r.sale_external_id = ext; r.sent = false; changed = true; } });
      if (changed) C.store("removals", list);
    }
    function flushRemovals() {
      var list = removals(), todo = list.filter(function (r) { return !r.sent; }).slice(0, 200);
      if (!todo.length) return;
      var clean = todo.map(function (r) {
        var o = {}; Object.keys(r).forEach(function (k) { if (k.charAt(0) !== "_" && k !== "sent" && r[k] != null) o[k] = r[k]; });
        return o;
      });
      rapi("/cart-removals/", { json: { device_uuid: DEV, items: clean } }).then(function () {
        var ids = {}; todo.forEach(function (r) { ids[r.external_id] = 1; });
        var now = removals();
        now.forEach(function (r) { if (ids[r.external_id]) r.sent = true; });
        // yuborilgan va sotuvga bog'langan yozuvlar endi kerak emas
        C.store("removals", now.filter(function (r) { return !r.sent || !r.sale_external_id; }).slice(-500));
      }).catch(none(null));
    }

    // ---------------------------------------------------------------- KASSA SOZLAMALARI
    var unlocked = false;
    function maySettings() { return !!MANAGE[role()] || !!(prof && prof.is_main_cashier) || unlocked; }
    function sw(key, on, locked) { return '<button type="button" class="wp-sw" role="switch" aria-checked="' + (!!on) + '" data-sk="' + key + '"' + (locked ? " disabled" : "") + "></button>"; }
    function openSettings(tabName) {
      var tabsDef = [["look", "Ko‘rinish", "grid"], ["scan", "Skaner", "barcode"], ["receipt", "Chek", "receipt"], ["tprints", "TPrints", "printer"],
                     ["scale", "Tarozi", "qty"], ["sale", "Sotuv qoidalari", "lock"], ["place", "Nuqta va ombor", "pos"],
                     ["data", "Ma’lumotlar", "box"], ["about", "Haqida", "info"]];
      var cur = tabName || "look";
      var d = C.dialog(C.head("Kassa sozlamalari", "settings") + '<div class="wp-dlg-b rs-set"><nav class="rs-tabs" id="rs-tabs">' +
        tabsDef.map(function (t) { return '<button type="button" data-rst="' + t[0] + '">' + ic(t[2]) + "<span>" + t[1] + "</span></button>"; }).join("") +
        '</nav><div class="rs-pane" id="rs-pane"></div></div><div class="wp-dlg-f"><button type="button" class="wp-btn primary" data-x>Tayyor</button></div>', { width: 860 });
      var pane = d.querySelector("#rs-pane");
      function row(label, hint, control) { return '<div class="rs-row"><span><b>' + label + "</b>" + (hint ? "<small>" + hint + "</small>" : "") + "</span>" + control + "</div>"; }
      function seg(key, opts, val, locked) {
        return '<div class="wp-seg rs-seg" data-seg="' + key + '">' + opts.map(function (o) {
          return '<button type="button" data-v="' + esc(o[0]) + '" class="' + (String(o[0]) === String(val) ? "on" : "") + '"' + (locked ? " disabled" : "") + ">" + esc(o[1]) + "</button>"; }).join("") + "</div>";
      }
      function draw() {
        d.querySelectorAll("#rs-tabs [data-rst]").forEach(function (b) { b.classList.toggle("on", b.dataset.rst === cur); });
        var cs = C.settings, theme = document.documentElement.getAttribute("data-theme"), html = "";
        var lock = !maySettings();
        if (cur === "look") {
          var fsStandalone = false;
          try { fsStandalone = !!(window.matchMedia && matchMedia("(display-mode: standalone)").matches) || !!window.navigator.standalone; } catch (e) { /* */ }
          html = row("Tungi rejim", "Ko‘zni charchatmaydigan qorong‘i mavzu", sw("theme", theme === "dark")) +
            row("Ovoz", "Skaner va xato tovushlari", sw("sound", cs.sound !== false)) +
            row("Jadval ko‘rinishi", "Savat qatorlari plitka bo‘lib", sw("grid", !!cs.grid)) +
            row("Panel chapda", "Yon panel ekranning chap tomonida", sw("side", cs.side === "left")) +
            row("Chekni avtomatik chop etish", "Sotuvdan keyin chop etish oynasi o‘zi ochiladi", sw("print", !!cs.autoPrint)) +
            row("To‘liq ekran", "Tepada «To‘liq ekran» tugmasi bor. «Avtomatik» — ilova sifatida o‘rnatilgan bo‘lsa, kirishda o‘zi to‘liq ekranga chiqadi." +
              (fsStandalone ? " (hozir o‘rnatilgan ilovada)" : " (brauzer oynasida — o‘rnatib «ilova» qilib olsa ishlaydi)"),
              seg("fullscreen", [["manual", "Qo‘lda"], ["auto", "Avtomatik"], ["off", "O‘chiq"]], S.fullscreen || "manual")) +
            row("Ilova sifatida o‘rnatish", "Chrome: manzil satridagi «O‘rnatish» belgisi yoki menyu → «Ilovani o‘rnatish». O‘rnatilgach kassa chromesiz, tablarsiz oynada ochiladi.",
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="pwa-help">' + ic("info") + ' Qanday?</button>');
        } else if (cur === "scan") {
          html = row("Skaner kodi minimal uzunligi", "Bundan qisqa tez yozuv skaner deb olinmaydi (kassa dasturida — 6)",
              seg("hidMinLength", [[4, "4"], [6, "6"], [8, "8"], [10, "10"]], S.hidMinLength)) +
            '<p class="rs-note">USB yoki Bluetooth skaner klaviatura kabi ulanadi — kursor qayerda bo‘lmasin ishlaydi. Mijoz QR kodi, tarozi yorlig‘i va markirovka kodi ham shu skaner bilan o‘qiladi.</p>';
        } else if (cur === "receipt") {
          var T = (tpl && tpl.template) || {};
          html = row("Qog‘oz kengligi", "Chek printeri lentasi", seg("paper", [[58, "58 mm"], [80, "80 mm"]], S.paper)) +
            row("Logotip", "Filial chek shablonidagi logotipni chekka chiqarish", sw("showLogo", S.showLogo)) +
            '<div class="rs-tpl"><div class="rs-tpl-h"><b>Filial chek shabloni</b><small>' + (tpl ? "versiya " + esc(tpl.version) : "yuklanmagan") + "</small>" +
            '<button type="button" class="wp-btn tonal rs-sm" data-sa="tpl">' + ic("refresh") + " Yangilash</button></div>" +
            (tpl ? '<div class="rs-tpl-b">' + (T.headerText ? "<div><small>Sarlavha</small>" + esc(T.headerText) + "</div>" : "") + (T.thanksText ? "<div><small>Rahmat matni</small>" + esc(T.thanksText) + "</div>" : "") +
              (T.footerText ? "<div><small>Pastki matn</small>" + esc(T.footerText) + "</div>" : "") + "</div>" : '<p class="rs-note">Shablonni kassa dasturidan filialga yuklash mumkin — veb-kassa uni o‘zi oladi.</p>') +
            '</div><button type="button" class="wp-btn" data-sa="testprint">' + ic("printer") + " Sinov cheki</button>";
        } else if (cur === "tprints") {
          var Tp = window.WEBPOS_TPRINTS;
          html = row("TPrints orqali chop etish", "Chek lokal TPrints xizmatiga yuboriladi (kassa dasturi kabi). O‘chiq bo‘lsa — brauzer oynasi.",
              sw("tprints", !!S.tprints)) +
            row("Manzil", "Bu kompyuter: 127.0.0.1:9100 · lokal tarmoq: 192.168.x.x:9101",
                '<input class="wp-field" style="width:230px;height:40px" data-tu="tprintsUrl" placeholder="' + esc((Tp && Tp.DEFAULT_URL) || "http://127.0.0.1:9100") + '" value="' + esc(S.tprintsUrl || "") + '">') +
            row("Printer nomi", "TPrints sozlamasidagi printer; bo‘sh — TPrints standarti",
                '<input class="wp-field" style="width:230px;height:40px" data-tu="printerName" placeholder="XPrinter XP-58" value="' + esc(S.printerName || "") + '">') +
            '<div class="rs-btns" style="justify-content:flex-start;margin-top:10px">' +
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="tprobe">' + ic("refresh") + " Ulanishni tekshirish</button>" +
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="ttest">' + ic("printer") + " Sinov cheki</button>" +
            '</div>' +
            '<p class="rs-note" style="margin-top:10px"><b>Eslatma:</b> brauzer boshqa manzilga (TPrints xizmatiga) murojaat qiladi — ' +
            'TPrints javobida <b>CORS</b> ruxsati (<code>Access-Control-Allow-Origin</code>) bo‘lishi kerak, aks holda brauzer uni bloklaydi ' +
            'va «ulanib bo‘lmadi» xatosi chiqadi. Xizmat ishlayotgan bo‘lsa ham shu xato chiqsa — sabab shu. ' +
            'Chek rasm bo‘lib yuboriladi: shablon (logo, sarlavha, ustunlar) qog‘ozda ekrandagidek chiqadi. ' +
            'Yuborilmasa sotuv saqlangan qoladi — «Sinov cheki» bilan qayta urinib ko‘ring.</p>';
        } else if (cur === "scale") {
          html = row("Tarozi turi", "Tarozi yorlig‘idagi shtrix-kodni qanday o‘qish", seg("scaleKind", [["off", "Yo‘q"], ["shtrix", "ШТРИХ-ПРИНТ"], ["rongta", "Rongta"], ["tma", "TM-A"]], S.scaleKind)) +
            (S.scaleKind === "shtrix" ? row("Prefiks", "Yorliq kodi boshidagi 2 raqam (standart 20)", '<input class="wp-field rs-in" data-si="scalePrefix" maxlength="2" inputmode="numeric" value="' + esc(S.scalePrefix) + '">') : "") +
            (S.scaleKind === "rongta" ? row("Tortma prefiksi", "", '<input class="wp-field rs-in" data-si="rongtaWeight" maxlength="2" inputmode="numeric" value="' + esc(S.rongtaWeight) + '">') +
              row("Dona prefiksi", "", '<input class="wp-field rs-in" data-si="rongtaPiece" maxlength="2" inputmode="numeric" value="' + esc(S.rongtaPiece) + '">') : "") +
            (S.scaleKind === "tma" ? row("Tortma prefiksi", "", '<input class="wp-field rs-in" data-si="tmaWeight" maxlength="2" inputmode="numeric" value="' + esc(S.tmaWeight) + '">') +
              row("Dona prefiksi", "", '<input class="wp-field rs-in" data-si="tmaPiece" maxlength="2" inputmode="numeric" value="' + esc(S.tmaPiece) + '">') : "") +
            '<p class="rs-note">Tovar PLU raqami bo‘yicha topiladi (kassa dasturi kabi: tarozi PLU → 1C kodi → shtrix-kod → id). Narx yorliqdan emas, katalogdagi joriy narxdan olinadi. Tarozini to‘g‘ridan-to‘g‘ri boshqarish (PLU yuklash) — kassa dasturida.</p>';
        } else if (cur === "sale") {
          html = (lock ? '<div class="rs-lock">' + ic("lock") + "<span>Sotuv qoidalarini asosiy kassir, menejer yoki administrator o‘zgartiradi.</span>" +
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="unlock">Rahbar tasdig‘i</button></div>' : "") +
            row("Qarzga (nasiya) sotish", "Mijoz tanlangan bo‘lsa to‘lanmagan qism qarz bo‘lib yoziladi", sw("debtSales", S.debtSales, lock)) +
            row("Minusga sotish", "Qoldiq yetmasa ham sotish (kassa dasturida standart yoqilgan)", sw("negativeStock", S.negativeStock, lock)) +
            row("1C ruxsat bergan tovar", "«Minusga sotish» o‘chiq bo‘lsa ham ruxsat berilgan tovar qoldiqsiz sotiladi" + (S.branchRuleVersion ? " · filial qoidasi (v" + S.branchRuleVersion + ")" : ""), sw("allowNegativeProducts", S.allowNegativeProducts, lock)) +
            '<p class="rs-note">Chegirma huquqi, sotish huquqi va qarz muddati majburiyligi — administrator panelida (xodim kartasi, kompaniya sozlamalari).</p>';
        } else if (cur === "place") {
          var whs = Object.keys(snap.warehouses).map(function (k) { return snap.warehouses[k]; });
          var stName = st ? st.name : (station() || {}).name;
          html = row("Sotuv nuqtasi", stName ? "«" + esc(stName) + "»" + (st ? (st.is_open ? " · smena ochiq" : " · smena yopiq") : "") : "Tanlanmagan — kassa nuqtasiz ishlaydi",
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="station">Tanlash</button>') +
            row("Ombor", "Qoldiq va sotuv shu ombordan", '<select class="wp-field rs-sel" data-ss="warehouseId"' + (lock ? " disabled" : "") + '><option value="">Standart' +
              (snap.default_wh && snap.warehouses[snap.default_wh] ? " (" + esc(snap.warehouses[snap.default_wh].name) + ")" : "") + "</option>" +
              whs.map(function (w) { return '<option value="' + w.id + '"' + (S.warehouseId === w.id ? " selected" : "") + ">" + esc(w.name) + "</option>"; }).join("") + "</select>") +
            row("Smena", "Ochish / yopish, X va Z hisobot", '<span class="rs-btns"><button type="button" class="wp-btn tonal rs-sm" data-sa="open">Ochish</button><button type="button" class="wp-btn tonal rs-sm" data-sa="close">Yopish</button>' +
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="x">X</button><button type="button" class="wp-btn tonal rs-sm" data-sa="z">Z</button></span>');
        } else if (cur === "data") {
          var ago = snap.synced_at ? Math.round((Date.now() - snap.synced_at) / 1000) : null;
          html = '<div class="rs-stats">' +
            '<div><b>' + Object.keys(snap.products).length + "</b><small>tovar</small></div>" +
            '<div><b>' + Object.keys(snap.customers).length + "</b><small>mijoz</small></div>" +
            '<div><b>' + Object.keys(snap.promotions).length + "</b><small>aksiya</small></div>" +
            '<div><b>' + outbox().length + "</b><small>navbatda</small></div></div>" +
            row("Oxirgi yangilanish", ago == null ? "hali yo‘q" : (ago < 90 ? ago + " soniya oldin" : Math.round(ago / 60) + " daqiqa oldin") + " · katalog har 45 soniyada o‘zgarishlarni oladi",
              '<button type="button" class="wp-btn tonal rs-sm" data-sa="sync">Yangilash</button>') +
            row("To‘liq qayta yuklash", "Katalogni serverdan boshidan olish (ombor/narx shubhali bo‘lsa)", '<button type="button" class="wp-btn tonal rs-sm" data-sa="full">Qayta yuklash</button>') +
            row("Yuborilmagan sotuvlar", outbox().length ? outbox().length + " ta" : "yo‘q", '<button type="button" class="wp-btn tonal rs-sm" data-sa="outbox">Ochish</button>');
        } else {
          html = '<div class="rs-about"><b>TezSavdo veb-kassa</b><p>Kassa dasturining brauzerdagi nusxasi: o‘sha API, o‘sha qoidalar. Sotuvlar, qaytarishlar, qarz va bonus serverda kassa dasturidagi kabi yoziladi.</p>' +
            '<p class="rs-note">Qurilma: ' + esc(DEV) + "<br>Kassir: " + esc(prof ? fullName(prof) + " (" + prof.username + ")" : "") + "<br>Fiskal modul (E-POS), apparat printer va tarozini to‘g‘ridan-to‘g‘ri boshqarish — faqat kassa dasturida.</p></div>";
        }
        pane.innerHTML = html;
      }
      d.addEventListener("click", function (ev) {
        var tb = ev.target.closest("#rs-tabs [data-rst]"); if (tb) { cur = tb.dataset.rst; draw(); return; }
        var s = ev.target.closest("[data-sk]");
        if (s && !s.disabled) {
          var on = s.getAttribute("aria-checked") !== "true", k = s.dataset.sk, cs = C.settings;
          if (k === "theme") { document.documentElement.setAttribute("data-theme", on ? "dark" : "light"); try { localStorage.setItem("mx-theme", on ? "dark" : "light"); } catch (e) { /* */ } }
          else if (k === "sound") { cs.sound = on; C.saveSettings(); }
          else if (k === "grid") { cs.grid = on; C.saveSettings(); C.renderCart(); var g = document.getElementById("wp-grid"); if (g) g.classList.toggle("on", on); }
          else if (k === "side") { cs.side = on ? "left" : "right"; C.saveSettings(); document.querySelector(".wp").dataset.side = cs.side; }
          else if (k === "print") { cs.autoPrint = on; C.saveSettings(); }
          else { S[k] = on; saveS(); if (k === "negativeStock" || k === "allowNegativeProducts") C.renderAll(); if (k === "debtSales") C.loadBoot(); }
          draw(); return;
        }
        var sg = ev.target.closest("[data-seg] [data-v]");
        if (sg && !sg.disabled) {
          var key = sg.closest("[data-seg]").dataset.seg, v = sg.dataset.v;
          S[key] = /^\d+$/.test(v) ? +v : v; saveS(); draw(); return;
        }
        var a = ev.target.closest("[data-sa]"); if (!a) return;
        var act = a.dataset.sa;
        if (act === "tpl") { tpl = tpl ? Object.assign({}, tpl, { version: 0 }) : null; loadTemplate().then(function () { toast(tpl ? "Chek shabloni yangilandi" : "Filialga chek shabloni yuklanmagan", tpl ? "ok" : "info"); draw(); }); }
        else if (act === "testprint") {
          C.showReceipt({ number: "SINOV", date: dt(nowIso()), items: [{ name: "Sinov tovari", qty: 1, price: 1000, gross: 1000, amount: 1000 }],
                          payments: [{ label: "Naqd", amount: 1000 }], subtotal: 1000, discount: 0, total: 1000, cashier: C.boot().cashier.name }, false);
        }
        else if (act === "pwa-help") {
          C.dialog(C.head("Kassani ilova qilib o‘rnatish", "info") + '<div class="wp-dlg-b" style="font-size:13px;line-height:1.6">' +
            '<p style="margin:0 0 8px"><b>Chrome / Edge:</b> manzil satrining o‘ng tomonidagi «O‘rnatish» belgisini bosing yoki menyu → «Ilovani o‘rnatish». Keyin kassa o‘z oynasida (chromesiz, tablarsiz) ochiladi.</p>' +
            '<p style="margin:0 0 8px"><b>Windows:</b> o‘rnatilgan ilova «Ishga tushirish» menyusida paydo bo‘ladi — kassa dasturi kabi ochiladi.</p>' +
            '<p style="margin:0 0 8px"><b>To‘liq ekran:</b> tepadagi tugma yoki F11. Sozlamada «Avtomatik» qilinsa, o‘rnatilgan ilovada kirishda o‘zi to‘liq ekranga chiqadi.</p>' +
            '<p style="margin:0;color:var(--muted)">Ilova internetsiz ochila oladi (sahifa qobiqi keshlanadi); sotuv avvalgidek ishlaydi — oflayn navbat kassaning o‘zida.</p></div>' +
            '<div class="wp-dlg-f"><button type="button" class="wp-btn primary" data-x>Tushunarli</button></div>', { width: 520 });
        }
        else if (act === "tprobe") {
          var TT = window.WEBPOS_TPRINTS;
          if (!TT) { toast("TPrints moduli yuklanmadi — sahifani yangilang", "err"); return; }
          a.disabled = true;
          TT.probe(S.tprintsUrl).then(function (out) {
            a.disabled = false;
            if (out.ok) toast("TPrints ulandi: " + out.base, "ok");
            else toast(out.error || "Ulanib bo‘lmadi", "err");
          });
        }
        else if (act === "ttest") {
          if (!window.WEBPOS_TPRINTS) { toast("TPrints moduli yuklanmadi — sahifani yangilang", "err"); return; }
          S.tprints = true; saveS();     // sinov — yoqilgan holda yuboriladi
          printReceipt({ number: "SINOV", date: dt(nowIso()), title: "SINOV CHEKI",
                         items: [{ name: "Sinov tovari", qty: 1, price: 1000, gross: 1000, amount: 1000 }],
                         payments: [{ label: "Naqd", amount: 1000 }], subtotal: 1000, discount: 0, total: 1000,
                         cashier: (C.boot().cashier || {}).name, branch: C.boot().branch, club: C.boot().company }, a);
        }
        else if (act === "unlock") supervisor("settings", "Sotuv qoidalarini o‘zgartirish").then(function () { unlocked = true; draw(); }).catch(none(null));
        else if (act === "station") { d.close(); chooseStation(); }
        else if (act === "open" || act === "close") { d.close(); shiftAction(act === "open"); }
        else if (act === "x" || act === "z") { d.close(); report(act); }
        else if (act === "sync") { C.loadCatalog(false); }
        else if (act === "full") {
          C.confirmDialog("To‘liq qayta yuklash", "Katalog serverdan boshidan yuklanadi (bir necha soniya). Davom etilsinmi?", "Yuklash").then(function (y) {
            if (!y) return; sync(true).then(function () { dirty = true; C.loadCatalog(true); draw(); }).catch(function (e) { toast(e.message, "err"); });
          });
        }
        else if (act === "outbox") { d.close(); openOutbox(); }
      });
      d.addEventListener("change", function (ev) {
        var el = ev.target;
        if (el.dataset.ss === "warehouseId") { S.warehouseId = el.value ? +el.value : null; saveS(); dirty = true; C.loadCatalog(true); toast("Ombor almashtirildi", "ok"); }
      });
      d.addEventListener("input", function (ev) {
        var el = ev.target;
        if (el.dataset.si) { var v = el.value.replace(/\D/g, "").slice(0, 2); el.value = v; if (v.length === 2) { S[el.dataset.si] = v; saveS(); } }
        if (el.dataset.tu) { S[el.dataset.tu] = String(el.value).trim(); saveS(); }
      });
      draw();
    }

    // ---------------------------------------------------------------- moslagich
    return {
      boot: boot,
      catalog: function () {
        return loadSnap().then(function () {
          var hadSnap = !!snap.server_time;
          return sync(false).then(function (changed) { if (changed) dirty = true; }, function (e) { if (!hadSnap) throw e; });
        }).then(function () {
          catalogReady = true;
          var b = C.boot(), sett = snap.settings || {};
          if (b) {     // katalog sozlamalari (keshbek, qarz muddati) — profil yuklanishini kutmasdan
            b.bonus = { enabled: !!sett.bonus_pay_enabled, max_percent: sett.bonus_pay_max_percent == null ? 100 : Number(sett.bonus_pay_max_percent) };
            b.debt_due_required = sett.debt_due_required !== false;
          }
          if (dirty || lastWh !== whId() || !items.length) buildItems();
          return items;
        });
      },
      categories: function () {
        return rapi("/products/categories?limit=1000").then(function (list) {
          return (Array.isArray(list) ? list : []).filter(function (c) { return !c.deleted_at; }).map(function (c) { return { id: c.id, name: c.name }; });
        });
      },
      lookup: function (code) {
        // katalogda yo'q kod — yangi tovar qo'shilgan bo'lishi mumkin: o'zgarishlarni olib, qayta qidiramiz
        return sync(false).then(function () {
          buildItems();
          var hit = items.find(function (p) { return p.barcodes.indexOf(code) >= 0; });
          if (hit) C.loadCatalog(true);
          return hit || null;
        });
      },
      customers: customers,
      canAdd: canAdd,
      parseCode: parseCode,
      discounts: discounts,
      checkout: checkout,
      sales: sales,
      receipt: receipt,
      voidSale: voidSale,
      receiptHtml: receiptHtml,
      printReceipt: printReceipt,
      stationRow: stationRow,
      sellBlock: sellBlock,
      onRemove: onRemove,
      onRestore: onRestore,
      scanMin: function () { return Math.max(4, Number(S.hidMinLength) || 6); },
      noteChips: ["Doimiy mijoz", "Yetkazib berish", "Sovg‘a", "Qayta tortildi"],
      applyKeys: function () { var b = C.boot(); return b && b.can_discount ? [["Narx", "coins", "PRICE_X"]] : []; },
      onApplyKey: function (k, buffer) {
        if (k !== "PRICE_X") return false;
        var t = C.tab(), id = t.sel || (t.lines.slice().sort(function (a, b) { return b.at - a.at; })[0] || {}).id;
        var line = t.lines.find(function (l) { return l.id === id; }), p = byIdx[id];
        if (!line || !p) { C.buzz(); toast("Avval tovar tanlang", "err"); return true; }
        var price = Math.round(num(buffer));
        if (!(price > 0)) { C.buzz(); return true; }
        if (price === p.price) delete line.price; else line.price = price;
        t.ref = null; C.save(); C.renderAll();
        toast("«" + p.name + "» narxi: " + fmt(price) + " " + SO + (price < p.price ? " (chegirma " + fmt(p.price - price) + ")" : ""), "ok");
        return true;
      },
      validate: function (a) {
        if (a.debt > 0 && !S.debtSales) return "Qarzga sotish o‘chirilgan (Sozlamalar → Sotuv qoidalari)";
        return "";
      },
      customerFooter: function () {
        return '<button type="button" class="wp-btn tonal" data-cfoot="qr">' + ic("qr") + ' QR</button><button type="button" class="wp-btn tonal" data-cfoot="new">' + ic("plus") + " Yangi mijoz</button>";
      },
      customerRowActions: function (c) { return c.debt > 0 ? '<span class="tag rs-pay" data-cact="pay" role="button" tabindex="0">To‘lash</span>' : ""; },
      onCustomerAction: function (a, c, d) { if (a === "pay" && c) payDebt(c, d); },
      onCustomerFooter: function (a, d, q) { if (a === "new") createCustomer(q, d); else if (a === "qr") qrDialog(d); },
      saleActions: function (s) { return s.status !== "CANCELLED" ? '<button type="button" data-sact="return" data-id="' + s.id + '">Qaytarish</button>' : ""; },
      onSaleAction: function (a, id, reload) { if (a === "return") openReturn(id, reload); },
      menuRows: function () {
        var stn = st ? st.name : (station() || {}).name, q = outbox().length;
        var b = function (k, label, icon) { return '<button type="button" class="row rs-mrow" data-mx="' + k + '">' + ic(icon) + "<span>" + label + "</span></button>"; };
        return b("settings", "Kassa sozlamalari", "settings") +
          b("station", "Sotuv nuqtasi" + (stn ? ": «" + esc(stn) + "»" : ""), "pos") +
          (S.stationId ? b(st && st.is_open ? "close" : "open", st && st.is_open ? "Smenani yopish" : "Smenani ochish", "lock") + b("x", "X hisobot", "receipt") + b("z", "Z hisobot (smenani yopish)", "receipt") : "") +
          b("return", "Chek bo‘yicha qaytarish", "back") +
          (q ? b("outbox", "Yuborilmagan sotuvlar (" + q + ")", "refresh") : "") + "<hr>" +
          '<a class="row" href="/retail-admin/logout">' + "Chiqish " + ic("door") + "</a>";
      },
      onMenu: function (k) {
        if (k === "settings") openSettings();
        else if (k === "station") chooseStation();
        else if (k === "open" || k === "close") shiftAction(k === "open");
        else if (k === "x" || k === "z") report(k);
        else if (k === "return") returnByNumber();
        else if (k === "outbox") openOutbox();
      },
      start: function () {
        var stEl = document.getElementById("wp-station");
        if (stEl) stEl.addEventListener("click", function (ev) {
          var b = ev.target.closest("[data-ra]"); if (!b) return;
          var a = b.dataset.ra;
          if (a === "station") chooseStation(); else if (a === "open") shiftAction(true); else if (a === "outbox") openOutbox();
        });
        checkin(true);
        setInterval(function () { checkin(false); }, 300000);
        setInterval(function () { if (!C.paying() && !C.busy()) sync(false).then(function (ch) { if (ch) { dirty = true; C.loadCatalog(true); } }).catch(none(null)); }, 45000);
        setInterval(flushOutbox, 20000);
        setInterval(flushRemovals, 30000);
        window.addEventListener("online", function () { flushOutbox(); flushRemovals(); });
        window.addEventListener("pagehide", function () {
          if (S.stationId) rapi("/stations/" + S.stationId + "/release", { json: { device_id: DEV }, keepalive: true }).catch(none(null));
        });
        flushRemovals();
      }
    };
  };
})();
