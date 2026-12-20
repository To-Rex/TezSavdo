/* TezSavdo veb-kassa — TPrints ko'prigi (egasining talabi 2026-12-08: «veb-kassada TPrints yordamida chek
 * chiqarish» — kassa dasturi kabi).
 *
 * TPrints — Windows'dagi alohida lokal chop etish xizmati (`http://127.0.0.1:9100`, `POST /print`), kassa
 * dasturi (`NaqdSavdoMobile`, `tprints_receipt_printer_service.dart`) undan foydalanadi. Bu modul o'sha
 * kontraktni brauzerda takrorlaydi — hech narsa o'ylab topilmaydi:
 *
 *     POST {base}/print
 *     { printer?: "...", paper: 58|80, wait: false, image_base64: "..." }   // yoki { elements: [...] }
 *
 * TPrints javobi 2xx — navbatga qabul qilindi (qog'oz chiqdi degani emas — kassa dasturidagi kabi).
 *
 * YETKAZISH: chek AVVAL rasm (PNG, canvas) bo'lib yuboriladi — shablon (logo, sarlavha, ustunlar) qog'ozda
 * ekrandagidek chiqadi. Rasm tayyorlanmasa (masalan canvas cheklovi) — MATN elementlariga qaytadi
 * (`{type:'text'|'barcode'|'qr'|'feed'}`), TPrints o'zi chizadi: mazmun bir xil, ko'rinish taxminiy.
 * Kassa dasturidagi aynan shu ikki bosqichli naqsh.
 *
 * TARMOQ: manzil `127.0.0.1:9100` (shu kompyuter) yoki lokal tarmoqdagi boshqa kompyuter (`192.168.x.x:9101`).
 * Brauzerdan chaqirilganda TPrints CORS (`Access-Control-Allow-Origin`) yuborishi kerak — yubormasa brauzer
 * javobni o'qishga bermaydi; xato AYNAN shu sabab bilan aytiladi («TPrints javob bermadi — CORS…»), chunki
 * foydalanuvchi uchun «tarmoq» va «CORS» bir xil ko'rinadi.
 *
 * HECH QACHON sotuvni buzmaydi: bu modul faqat chop etadi, xatoni qaytaradi — chaqiruvchi toast ko'rsatadi.
 * Oflayn navbat YO'Q: sotuv allaqachon serverda; chop etilmasa foydalanuvchi «Qayta chiqarish» bilan urinadi
 * (TPrints o'z navbatini o'zi yuritadi — `wait:false`).
 */
(function () {
  "use strict";

  /** TPrints standart manzili (kassa dasturidagi `defaultBaseUrl` bilan bir xil). */
  var DEFAULT_URL = "http://127.0.0.1:9100";

  /** Chek lentasi: 58 mm — 384 nuqta, 80 mm — 576 nuqta (ESC/POS standarti, 8 nuqta/mm). */
  var WIDTH = { 58: 384, 80: 576 };

  // ------------------------------------------------------------------ sozlama

  /** Manzilni tozalash: sxema yo'q bo'lsa `http://`, oxirgi `/` olib tashlanadi. */
  function norm(url) {
    var u = String(url == null ? "" : url).trim();
    if (!u) return "";
    if (!/^https?:\/\//i.test(u)) u = "http://" + u;
    return u.replace(/\/+$/, "");
  }

  function base(url) { return norm(url) || DEFAULT_URL; }

  /** `fetch` + timeout (AbortController) — osilib qolgan xizmat chekni abadiy kutmasin. */
  function request(url, opts, timeoutMs) {
    var ctrl = null, timer = null;
    try { ctrl = new AbortController(); } catch (e) { /* eski brauzer */ }
    var init = {
      method: (opts && opts.method) || "GET",
      mode: "cors",
      cache: "no-store",
      credentials: "omit",           // TPrints'ga cookie ketmaydi
      headers: (opts && opts.headers) || {},
      signal: ctrl ? ctrl.signal : undefined,
    };
    if (opts && opts.body != null) init.body = opts.body;
    return new Promise(function (resolve, reject) {
      if (ctrl) timer = setTimeout(function () { ctrl.abort(); }, timeoutMs || 8000);
      fetch(url, init).then(function (res) {
        if (timer) clearTimeout(timer);
        resolve(res);
      }, function (err) {
        if (timer) clearTimeout(timer);
        reject(err);
      });
    });
  }

  /** Xatoni ODAM tiliga o'giradi: uzilish (TPrints o'chiq / CORS) va rad javobi — ajratiladi. */
  function explain(err, baseUrl) {
    if (err && err.name === "AbortError") return "TPrints javob bermadi (vaqt tugadi) — xizmat ishlayaptimi?";
    // Brauzer CORS/ulanish xatosini bir xil `TypeError` bilan beradi — foydalanuvchiga ikkalasini aytamiz
    return "TPrints'ga ulanib bo'lmadi (" + baseUrl + "). Xizmat ishlayaptimi va manzil to'g'rimi? " +
      "Brauzerdan chaqirilganda TPrints CORS ruxsatini berishi kerak.";
  }

  /** TPrints tirikmi: `GET {base}/` 2xx bersa — ha. Xato tafsiloti bilan qaytadi. */
  function probe(url) {
    var b = base(url);
    return request(b + "/", { method: "GET", headers: { Accept: "application/json" } }, 5000)
      .then(function (res) {
        if (res.status >= 200 && res.status < 300) return { ok: true, base: b, status: res.status };
        return { ok: false, base: b, status: res.status, error: "TPrints javob berdi: HTTP " + res.status };
      })
      .catch(function (err) { return { ok: false, base: b, error: explain(err, b) }; });
  }

  // ------------------------------------------------------------------ chek rasmi

  var FONT = '13px "Space Mono", "SF Mono", Menlo, Consolas, monospace';
  var FONT_B = 'bold 13px "Space Mono", "SF Mono", Menlo, Consolas, monospace';
  var FONT_H = 'bold 17px "Manrope", -apple-system, "Segoe UI", sans-serif';
  var PAD = 8;                     // chap/o'ng bo'sh joy (nuqta)
  var LH = 19;                     // qator balandligi

  function money(v) {
    var n = Math.round(Number(v) || 0);
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  }
  function qtyText(v) {
    var s = (Number(v) || 0).toFixed(3).replace(/\.?0+$/, "");
    var p = s.split(".");
    p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    return p.join(".");
  }

  /** Chek qatorlarini tayyorlaydi (rasm va matn ikkalasi shundan foydalanadi) — yagona manba. */
  function layout(r, paper) {
    var p = Number(paper) === 58 ? 58 : 80;
    var T = (r && r.template) || {};
    var show = function (k, dflt) { return T[k] === undefined ? dflt : !!T[k]; };
    var out = [];
    var put = function (kind, text, opt) { out.push(Object.assign({ kind: kind, text: text || "" }, opt || {})); };
    if (r.club || r.company) { put("title", r.club || r.company); }
    if (T.headerText) String(T.headerText).split("\n").forEach(function (l) { put("center", l); });
    if (r.branch) put("center", r.branch);
    if (r.date) put("center", r.date);
    if (r.title) { put("h2", r.title); }
    else put("h2", r.id ? "Chek № " + r.id : (r.queued ? "Chek navbatda" : "Chek"));
    if (r.number) put("tiny", r.number);
    if (r.status === "CANCELLED") put("cancel", "BEKOR QILINGAN");
    put("hr");
    // X/Z hisobot: tayyor qatorlar (`[chap, o'ng]` yoki `{label, value, dim}` yoki matn)
    (r.rows || []).forEach(function (x) {
      if (x == null) return;
      if (typeof x === "string") { put("center", x); return; }
      if (Array.isArray(x)) { if (x[0] === null) put("hr"); else put("row", x); return; }
      if (x.hr) { put("hr"); return; }
      if (x.value == null) put("center", x.label);
      else put("row", [x.label, String(x.value)], { dim: !!x.dim });
    });
    (r.items || []).forEach(function (i) {
      put("item", i.name);
      put("row", [qtyText(i.qty) + " × " + money(i.price), money(i.gross != null ? i.gross : i.amount)]);
      if (i.gross != null && Number(i.gross) !== Number(i.amount)) {
        put("row", [i.promo ? "★ " + i.promo : "Chegirma", "−" + money(Number(i.gross) - Number(i.amount))], { dim: true });
      }
    });
    put("hr");
    if (r.rows && r.rows.length) {
      put("hr");
      put("center", T.thanksText || "");
    } else {
      if (Number(r.discount)) {
      put("row", ["Jami", money(r.subtotal)]);
      put("row", ["Chegirma", "−" + money(r.discount)]);
    }
    put("rowBig", ["TO‘LOV", money(r.total) + " so‘m"]);
    put("hr");
    (r.payments || []).forEach(function (x) { put("row", [x.label, money(x.amount)]); });
    if (Number(r.change)) {
      put("row", ["Olindi (naqd)", money(r.received)]);
      put("row", ["Qaytim", money(r.change)]);
    }
    if (r.debt && r.due) put("row", ["Qaytarish sanasi", r.due]);
    if (r.customer && show("showClient", true)) { put("hr"); put("row", ["Mijoz", r.customer]); }
    if (r.cashier && show("showSeller", true)) put("row", ["Kassir", r.cashier]);
    if (r.station) put("row", ["Kassa", r.station]);
    if (r.note && show("showComment", true)) { put("hr"); put("note", r.note); }
    put("hr");
    put("center", T.thanksText || "Xaridingiz uchun rahmat!");
    }
    if (T.footerText) String(T.footerText).split("\n").forEach(function (l) { put("tiny", l); });
    return { paper: p, lines: out };
  }

  /** Qator uchun gorizontal bo'linish nuqtalari — matn sig'masa ikkiga bo'linadi (qog'ozdan chiqmasin). */
  function wrap(ctx, text, maxW, font) {
    ctx.font = font || FONT;
    var words = String(text || "").split(/\s+/).filter(Boolean);
    if (!words.length) return [""];
    var lines = [], cur = "";
    words.forEach(function (w) {
      var probe = cur ? cur + " " + w : w;
      if (ctx.measureText(probe).width <= maxW || !cur) { cur = probe; return; }
      lines.push(cur); cur = w;
    });
    if (cur) lines.push(cur);
    return lines;
  }

  /**
   * Chekni canvas'ga chizadi va PNG data URL qaytaradi (`data:image/png;base64,…`).
   * `r._logo` — yuklangan `Image` bo'lsa sarlavha ustiga chiziladi (rasmni `print()` → `loadImage()` yuklaydi;
   * `r.logo` — manzil/`data:` URL). Logotip yuklanmasa chek logotipsiz chiziladi — chop etish to'xtamaydi.
   */
  function canvasFor(r, paper) {
    var L = layout(r, paper);
    var W = WIDTH[L.paper] || WIDTH[80];
    var probeC = document.createElement("canvas").getContext("2d");
    var inner = W - PAD * 2;
    var logoImg = r && r._logo ? r._logo : null;

    // 1-o'tish: balandlikni hisoblash (chizmasdan)
    var height = PAD;
    if (logoImg) height += Math.min(90, logoImg.height) + 6;
    var plan = [];
    L.lines.forEach(function (ln) {
      if (ln.kind === "hr") { plan.push({ ln: ln, h: 9 }); height += 9; return; }
      if (ln.kind === "title") {
        var tl = wrap(probeC, ln.text, inner, FONT_H);
        plan.push({ ln: ln, rows: tl, h: tl.length * 23 + 4 }); height += tl.length * 23 + 4; return;
      }
      if (ln.kind === "item") {
        var il = wrap(probeC, ln.text, inner, FONT);
        plan.push({ ln: ln, rows: il, h: il.length * LH + 1 }); height += il.length * LH + 1; return;
      }
      if (ln.kind === "note") {
        var nl = wrap(probeC, ln.text, inner, FONT);
        plan.push({ ln: ln, rows: nl, h: nl.length * LH }); height += nl.length * LH; return;
      }
      if (ln.kind === "row" || ln.kind === "rowBig") {
        var big = ln.kind === "rowBig";
        var f = big ? 'bold 15px "Space Mono", monospace' : FONT;
        var left = String(ln.text[0] || ""), right = String(ln.text[1] || "");
        probeC.font = f;
        var budget = inner - probeC.measureText(right).width - 8;
        var ll = wrap(probeC, left, Math.max(40, budget), f);
        var h = ll.length * (big ? 21 : LH) + (big ? 4 : 0);
        plan.push({ ln: ln, rows: ll, right: right, h: h }); height += h; return;
      }
      plan.push({ ln: ln, h: LH }); height += LH;
    });
    height += PAD;

    var c = document.createElement("canvas");
    c.width = W; c.height = Math.max(60, Math.ceil(height));
    var ctx = c.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.fillStyle = "#000000";
    ctx.textBaseline = "top";

    var y = PAD;
    if (logoImg) {
      var maxH = 90, maxW = Math.min(W - PAD * 2, 260);
      var scale = Math.min(maxH / logoImg.height, maxW / logoImg.width, 1);
      var lw = logoImg.width * scale, lh = logoImg.height * scale;
      try { ctx.drawImage(logoImg, (W - lw) / 2, y, lw, lh); } catch (e) { /* buzuq rasm — o'tkazib yuboriladi */ }
      y += lh + 6;
    }
    plan.forEach(function (p) {
      var ln = p.ln;
      if (ln.kind === "hr") {
        ctx.save();
        ctx.strokeStyle = "#000"; ctx.lineWidth = 1;
        ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(PAD, y + 4.5); ctx.lineTo(W - PAD, y + 4.5); ctx.stroke();
        ctx.restore();
        y += p.h; return;
      }
      ctx.font = FONT;
      if (ln.kind === "title") {
        ctx.font = FONT_H;
        p.rows.forEach(function (row) { ctx.textAlign = "center"; ctx.fillText(row, W / 2, y); y += 23; });
        y += 4; return;
      }
      if (ln.kind === "h2") {
        ctx.font = 'bold 15px "Space Mono", monospace';
        ctx.textAlign = "center"; ctx.fillText(ln.text, W / 2, y); y += LH; return;
      }
      if (ln.kind === "tiny") {
        ctx.save(); ctx.globalAlpha = 0.72; ctx.font = '10.5px "Space Mono", monospace';
        ctx.textAlign = "center"; ctx.fillText(ln.text, W / 2, y + 2); ctx.restore();
        y += LH - 3; return;
      }
      if (ln.kind === "center") {
        ctx.textAlign = "center"; ctx.fillText(ln.text, W / 2, y); y += LH; return;
      }
      if (ln.kind === "cancel") {
        ctx.save();
        ctx.strokeStyle = "#000"; ctx.lineWidth = 2;
        ctx.strokeRect(PAD, y + 1, inner, LH - 4);
        ctx.font = 'bold 13px "Space Mono", monospace'; ctx.textAlign = "center";
        ctx.fillText(ln.text, W / 2, y + 4);
        ctx.restore();
        y += LH + 2; return;
      }
      if (ln.kind === "item") {
        p.rows.forEach(function (row) { ctx.textAlign = "left"; ctx.fillText(row, PAD, y); y += LH; });
        y += 1; return;
      }
      if (ln.kind === "note") {
        p.rows.forEach(function (row) { ctx.textAlign = "left"; ctx.fillText(row, PAD, y); y += LH; });
        return;
      }
      if (ln.kind === "row" || ln.kind === "rowBig") {
        var big = ln.kind === "rowBig";
        ctx.font = big ? 'bold 15px "Space Mono", monospace' : FONT;
        if (ln.dim) ctx.save(), ctx.globalAlpha = 0.8;
        p.rows.forEach(function (row, idx) {
          ctx.textAlign = "left"; ctx.fillText(row, PAD, y);
          if (idx === p.rows.length - 1) { ctx.textAlign = "right"; ctx.fillText(p.right, W - PAD, y); }
          y += big ? 21 : LH;
        });
        if (ln.dim) ctx.restore();
        if (big) y += 4;
        return;
      }
      y += p.h;
    });
    return c.toDataURL("image/png");
  }

  // ------------------------------------------------------------------ matn zaxirasi

  /** Rasm tayyorlanmasa — TPrints o'zi chizadigan elementlar (kassa dasturi shakli bilan bir xil). */
  function elementsFor(r, paper) {
    var L = layout(r, paper);
    var els = [];
    L.lines.forEach(function (ln) {
      if (ln.kind === "hr") { els.push({ type: "feed", lines: 1 }); return; }
      if (ln.kind === "text" || ln.kind === "title" || ln.kind === "h2" || ln.kind === "center" || ln.kind === "cancel" || ln.kind === "note") {
        els.push({ type: "text", value: ln.text, mono: true, bold: ln.kind !== "text" && ln.kind !== "note" && ln.kind !== "center" ? true : null,
                   align: ln.kind === "title" || ln.kind === "h2" || ln.kind === "center" || ln.kind === "cancel" ? "center" : "left",
                   size: ln.kind === "title" || ln.kind === "h2" ? 2 : 1 });
        return;
      }
      if (ln.kind === "tiny") { els.push({ type: "text", value: ln.text, mono: true, align: "center", size: 1 }); return; }
      if (ln.kind === "item") { els.push({ type: "text", value: ln.text, mono: true, bold: false, align: "left", size: 1 }); return; }
      if (ln.kind === "row" || ln.kind === "rowBig") {
        els.push({ type: "text", value: String(ln.text[0] || "") + "   " + String(ln.text[1] || ""), mono: true,
                   bold: ln.kind === "rowBig" ? true : null, align: "left", size: ln.kind === "rowBig" ? 2 : 1 });
      }
    });
    // bo'sh `bold`/`size` TPrints'ni chalg'itmasin — kalit UMUMAN yuborilmaydi
    return els.map(function (e) {
      if (e.bold == null) delete e.bold;
      if (e.size == null || e.size === 1) delete e.size;
      return e;
    });
  }

  // ------------------------------------------------------------------ yuborish

  /** Rasmni yuklab oladi (logotip); xato bo'lsa `null` — chek logotipsiz chiziladi, chop etish to'xtamaydi. */
  function loadImage(src) {
    return new Promise(function (resolve) {
      if (!src) { resolve(null); return; }
      var img = new Image();
      // Filial logotipi boshqa origindan (MinIO) bo'lishi mumkin — canvas'ni «iflos» qilmasligi uchun
      // `crossOrigin` qo'yiladi; javobda CORS bo'lmasa rasm chizilmaydi (chek baribir chiqadi, logotipsiz).
      if (/^https?:/i.test(String(src))) img.crossOrigin = "anonymous";
      var done = false;
      var finish = function (v) { if (done) return; done = true; resolve(v); };
      img.onload = function () { finish(img); };
      img.onerror = function () { finish(null); };
      setTimeout(function () { finish(null); }, 4000);      // osilib qolmasin
      img.src = src;
    });
  }

  /**
   * Chekni TPrints navbatiga qo'yadi. `r` — chek modeli (retail.js `receiptFromSale` / `receiptHtml` bilan
   * bir xil), `opts`: `{url, printer, paper}`. Rasm bo'lmasa matnga qaytadi.
   * Qaytadi: `{ok, mode: "image"|"elements", base}` yoki `{ok:false, error}`.
   */
  function print(r, opts) {
    opts = opts || {};
    var b = base(opts.url);
    var paper = Number(opts.paper) === 58 ? 58 : 80;
    var job = { paper: paper, wait: false };
    if (opts.printer) job.printer = String(opts.printer);
    var model = Object.assign({}, r || {});
    return loadImage(model.logo).then(function (img) {
      if (img) model._logo = img;
      var mode = "image";
      try {
        var png = canvasFor(model, paper);
        if (!png || png.indexOf("data:image/png") !== 0) throw new Error("canvas yo'q");
        job.image_base64 = png.slice(png.indexOf(",") + 1);
      } catch (e) {
        mode = "elements";
        delete job.image_base64;
        job.elements = elementsFor(model, paper);
      }
      return submit(b, job).then(function (out) {
        out.mode = mode;
        return out;
      });
    });
  }

  /** Yasalgan ishni yuboradi va javobni odam tiliga o'giradi. */
  function submit(b, job) {
    return request(b + "/print", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(job),
    }, 15000).then(function (res) {
      return res.text().catch(function () { return ""; }).then(function (body) {
        if (res.status >= 200 && res.status < 300) return { ok: true, base: b, status: res.status };
        return { ok: false, base: b, status: res.status,
                 error: "TPrints rad etdi (HTTP " + res.status + ")" + (body ? ": " + body.slice(0, 200) : "") };
      });
    }, function (err) {
      return { ok: false, base: b, error: explain(err, b) };
    });
  }

  window.WEBPOS_TPRINTS = {
    DEFAULT_URL: DEFAULT_URL,
    norm: norm,
    base: base,
    probe: probe,
    print: print,
    canvasFor: canvasFor,
    elementsFor: elementsFor,
    layout: layout,
  };
})();
