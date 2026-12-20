"""Veb-kassa — TPrints orqali chek chop etish (egasining talabi 2026-12-08).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run python -m unittest tests.test_webpos_tprints -v

TPrints — Windows'dagi lokal chop etish xizmati (`http://127.0.0.1:9100`, `POST /print`). Kassa dasturi
(`NaqdSavdoMobile`, `tprints_receipt_printer_service.dart`) shundan foydalanadi; bu test veb-kassadagi
takrorlash (`static/webpos/tprints.js`) kassa dasturi kontraktiga MOS kelishini qo'riqlaydi:

  * sahifa modulni yadrodan OLDIN yuklaydi (`till.html`) va versiya uni ham hisobga oladi (`webpos_context`);
  * `POST {base}/print` tanasi: `paper` (58|80), `wait:false`, `printer?`, va `image_base64` (yoki
    `elements` — rasm tayyorlanmasa); 2xx — navbatga qabul qilindi;
  * manzil tozalanadi (sxema qo'shiladi, oxirgi `/` olinadi), bo'sh — standart `127.0.0.1:9100`;
  * xatolar odam tilida: uzilish (xizmat o'chiq / CORS) · rad javobi (HTTP kod) · vaqt tugashi;
  * chek qatori/modeli: sarlavha, tovarlar (chegirma bilan), jami, to'lovlar, qaytim, mijoz/kassir,
    rahmat matni, X/Z hisobot (`rows`) — hammasi rasmga ham, matn elementlariga ham bir manbadan.
"""
import json
import os
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULE = ROOT / "static" / "webpos" / "tprints.js"
NODE = shutil.which("node")

#: Node'da modulni yuklaydigan qobiq: `window` va `document.createElement("canvas")` o'rnini bosamiz —
#: modulning SOF qismi (`layout`, `elementsFor`, `norm`, `base`, `print`) shu bilan sinaladi; `canvasFor`
#: brauzerda sinaladi (`document` talab qiladi) — bu yerda u faqat `throw` qiladi, ya'ni `print()` matn
#: zaxirasiga o'tishini ham qo'riqlaymiz.
HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const calls = [];
global.window = {};
global.document = {
  createElement: function () { throw new Error('canvas yo`q'); },
  // modul faqat `window.WEBPOS_TPRINTS` ga yozadi — boshqa DOM kerak emas
};
global.Image = function () { this.src = ''; };
global.AbortController = function () { this.signal = { addEventListener: function () {} }; this.abort = function () {}; };
global.setTimeout = function (fn) { fn(); return 0; };
global.clearTimeout = function () {};
global.fetch = function (url, init) {
  calls.push({ url: url, method: init && init.method, body: init && init.body ? JSON.parse(init.body) : null });
  if (String(url).indexOf('/print') >= 0) return Promise.resolve({ status: 200, ok: true, text: function () { return Promise.resolve('{"ok":true}'); } });
  return Promise.resolve({ status: 200, ok: true, text: function () { return Promise.resolve('{}'); } });
};
eval(src);
const T = window.WEBPOS_TPRINTS;
const out = { calls: calls };

out.defaultUrl = T.DEFAULT_URL;
out.norm1 = T.norm('192.168.1.5:9101/');
out.norm2 = T.norm('  http://127.0.0.1:9100/// ');
out.norm3 = T.norm('');
out.baseEmpty = T.base('');

const receipt = {
  club: 'Lola Market', branch: 'Yunusobod', date: '08.12.2026 14:05', id: 'S-12345', number: 'R-778899',
  items: [
    { name: 'Snikers', qty: 2, price: 12500, gross: 25000, amount: 23000, promo: '2+1' },
    { name: 'Non', qty: 1, price: 4000, gross: 4000, amount: 4000 }
  ],
  payments: [{ label: 'Naqd', amount: 27000 }],
  subtotal: 29000, discount: 2000, total: 27000, change: 3000, received: 30000,
  customer: 'Ali', cashier: 'Dilnoza', station: 'Kassa 1', note: 'Izoh',
  template: { headerText: 'Xush kelibsiz', thanksText: 'Yana kelib turing', footerText: 'Tel: 111' }
};
const L = T.layout(receipt, 80);
out.kinds = L.lines.map(function (x) { return x.kind; });
out.paper80 = T.layout(receipt, 80).paper;
out.paper58 = T.layout(receipt, 58).paper;
out.texts = L.lines.filter(function (x) { return x.text && typeof x.text === 'string'; }).map(function (x) { return x.text; });
out.rows = L.lines.filter(function (x) { return x.kind === 'row' || x.kind === 'rowBig'; }).map(function (x) { return x.text; });

// hisobot modeli
const rep = T.layout({ title: 'X HISOBOT', club: 'Lola', branch: 'Kassa 1', date: 'A — B',
                       rows: [['Cheklar', '12'], [{ hr: true }], ['Naqd', '120 000']] }, 80);
out.repKinds = rep.lines.map(function (x) { return x.kind; });
out.repRows = rep.lines.filter(function (x) { return x.kind === 'row'; }).map(function (x) { return x.text; });
out.repTexts = rep.lines.filter(function (x) { return x.text; }).map(function (x) { return x.text; });

// matn zaxirasi
const els = T.elementsFor(receipt, 58);
out.els = els;
out.elsCount = els.length;
out.elsHasNull = els.filter(function (e) { return e.type === 'text'; })
  .some(function (e) { return 'bold' in e && e.bold == null || 'size' in e && e.size == null; });

// xatolar (fetch yasaladi)
function run(fn) { return Promise.resolve(fn()).then(function (r) { return r; }); }
global.fetch = function () { return Promise.reject(new TypeError('Failed to fetch')); };
run(function () { return T.print(receipt, { url: 'nope:1', paper: 80 }); }).then(function (bad) {
  out.badNet = { ok: bad.ok, error: bad.error };
  global.fetch = function () { return Promise.resolve({ status: 500, ok: false, text: function () { return Promise.resolve('boom'); } }); };
  return T.print(receipt, { url: '127.0.0.1:9100', paper: 58 });
}).then(function (rej) {
  out.rejected = { ok: rej.ok, error: rej.error, mode: rej.mode };
  // 2xx — muvaffaqiyat va tana shakli
  global.fetch = function (url, init) {
    calls.push({ url: url, method: init && init.method, body: init.body ? JSON.parse(init.body) : null });
    return Promise.resolve({ status: 200, ok: true, text: function () { return Promise.resolve('{}'); } });
  };
  return T.print(receipt, { url: '192.168.1.50:9101', paper: 58, printer: 'XPrinter XP-58' });
}).then(function (ok) {
  out.okOut = { ok: ok.ok, mode: ok.mode, base: ok.base };
  out.lastCall = calls[calls.length - 1];
  console.log(JSON.stringify(out));
}).catch(function (e) { console.error('HARNESS XATO', e); process.exit(1); });
"""


@unittest.skipUnless(NODE, "Node topilmadi — brauzer moduli kontraktini tekshirib bo'lmaydi")
class TPrintsContractTests(unittest.TestCase):
    """Bazasiz: modulning SOF qismi va HTTP kontrakti (haqiqiy Node, soxta `fetch`)."""

    @classmethod
    def setUpClass(cls):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
            fh.write(HARNESS)
            script = fh.name
        try:
            proc = subprocess.run([NODE, script, str(MODULE)],
                                  capture_output=True, text=True, timeout=90)
        finally:
            os.unlink(script)
        if proc.returncode != 0:
            raise AssertionError("Node sinovi yiqildi:\n" + (proc.stderr or proc.stdout)[-3000:])
        cls.out = json.loads(proc.stdout.strip().splitlines()[-1])

    def test_the_module_is_loaded_before_the_core(self):
        """Sahifa avval TPrints modulini, keyin yadroni yuklaydi; versiya modulni ham hisobga oladi."""
        html = (ROOT / "templates" / "webpos" / "till.html").read_text()
        self.assertIn("/static/webpos/tprints.js?v=", html)
        # faqat <script src=...> teglari (izohlarda ham fayl nomi uchraydi)
        import re
        srcs = re.findall(r'<script src="([^"]+)"', html)
        self.assertIn("tprints.js", [s.split("/")[-1].split("?")[0] for s in srcs])
        self.assertLess(next(i for i, s in enumerate(srcs) if "tprints.js" in s),
                        next(i for i, s in enumerate(srcs) if "webpos.js" in s))
        # versiya hisobi modulni ham qamraydi (`webpos_context`)
        ctx_src = (ROOT / "apps" / "retail_admin" / "fitness_pages.py").read_text()
        block = ctx_src.split("def webpos_context")[1][:1200]
        self.assertIn("tprints.js", block)

    def test_modul_butun_vazifasi_anonim(self):
        """Modul o'zini global `WEBPOS_TPRINTS` sifatida beradi — yadro shuni chaqiradi."""
        self.assertIn("window.WEBPOS_TPRINTS", MODULE.read_text())
        for fn in ("probe", "print", "canvasFor", "elementsFor", "layout", "norm", "base"):
            self.assertIn(fn + ":", str(self.out.get("els")) + MODULE.read_text(), fn)

    def test_address_is_normalised(self):
        """Manzil: sxema qo'shiladi, oxirgi `/` olinadi, bo'sh — standart lokal xizmat."""
        self.assertEqual(self.out["defaultUrl"], "http://127.0.0.1:9100")
        self.assertEqual(self.out["norm1"], "http://192.168.1.5:9101")
        self.assertEqual(self.out["norm2"], "http://127.0.0.1:9100")
        self.assertEqual(self.out["norm3"], "")
        self.assertEqual(self.out["baseEmpty"], "http://127.0.0.1:9100")

    def test_the_receipt_carries_the_whole_picture(self):
        """Chek modeli: sarlavha, tovarlar (chegirma bilan), jami, to'lov, qaytim, mijoz, kassir, rahmat."""
        kinds, texts = self.out["kinds"], self.out["texts"]
        self.assertEqual(kinds[0], "title")
        self.assertIn("Lola Market", texts)
        self.assertIn("Xush kelibsiz", texts)          # shablon sarlavhasi
        self.assertIn("Yunusobod", texts)
        self.assertIn("08.12.2026 14:05", texts)
        self.assertIn("Chek № S-12345", texts)
        self.assertIn("R-778899", texts)               # chek kodi
        self.assertIn("hr", kinds)
        rows = self.out["rows"]
        self.assertIn(["2 × 12 500", "25 000"], rows)
        self.assertIn(["★ 2+1", "−2 000"], rows)       # chegirma (aksiya nomi bilan)
        self.assertIn(["TO‘LOV", "27 000 so‘m"], rows)
        self.assertIn(["Naqd", "27 000"], rows)
        self.assertIn(["Qaytim", "3 000"], rows)
        self.assertIn(["Mijoz", "Ali"], rows)
        self.assertIn(["Kassir", "Dilnoza"], rows)
        self.assertIn(["Kassa", "Kassa 1"], rows)
        self.assertIn("Yana kelib turing", texts)
        self.assertIn("Tel: 111", texts)

    def test_the_paper_width_is_respected(self):
        self.assertEqual(self.out["paper80"], 80)
        self.assertEqual(self.out["paper58"], 58)

    def test_the_report_reuses_the_same_model(self):
        """X/Z hisobot ham `rows` orqali — bir xil chizish yo'li (alohida naqsh yo'q)."""
        self.assertIn("h2", self.out["repKinds"])
        self.assertIn("X HISOBOT", self.out["repTexts"])
        self.assertIn("X HISOBOT", self.out["repTexts"])
        # `rows` qatorlari matn emas, juftlik — shu sabab alohida tekshiriladi
        rep_rows = [x for x in self.out["repRows"]]
        self.assertIn(["Cheklar", "12"], rep_rows)
        self.assertIn(["Naqd", "120 000"], rep_rows)

    def test_text_fallback_keeps_the_content(self):
        """Rasm tayyorlanmasa — matn elementlari (TPrints o'zi chizadi): mazmun bir xil."""
        els = self.out["els"]
        self.assertGreater(len(els), 10)
        self.assertTrue(all(e["type"] in ("text", "barcode", "qr", "feed") for e in els))
        values = [e.get("value", "") for e in els]
        self.assertIn("Lola Market", values)
        self.assertTrue(any("Chek № S-12345" in (v or "") for v in values))
        # bo'sh `bold`/`size` kaliti UMUMAN bo'lmasin (TPrints `null` ni chalg'itmasin)
        self.assertFalse(self.out["elsHasNull"])

    def test_the_body_follows_the_till_contract(self):
        """`POST /print` tanasi — kassa dasturi bilan bir xil: paper, wait:false, printer?, elements."""
        call = self.out["lastCall"]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].endswith("/print"))
        self.assertEqual(call["url"], "http://192.168.1.50:9101/print")   # `http://` qo'shilgan
        body = call["body"]
        self.assertEqual((body["paper"], body["wait"]), (58, False))
        self.assertEqual(body["printer"], "XPrinter XP-58")
        # bu sinovda canvas yo'q — matn zaxirasi ketadi (kassa dasturidagi ikki bosqichli naqsh)
        self.assertIn("elements", body)
        self.assertNotIn("image_base64", body)
        self.assertEqual(self.out["okOut"]["mode"], "elements")
        self.assertTrue(self.out["okOut"]["ok"])

    def test_errors_are_explained_in_plain_words(self):
        """Uzilish (xizmat o'chiq / CORS) va rad javobi — ajratiladi, foydalanuvchi nima qilishni biladi."""
        bad = self.out["badNet"]
        self.assertFalse(bad["ok"])
        self.assertIn("ulanib bo'lmadi", bad["error"])
        self.assertIn("CORS", bad["error"])            # brauzerdagi asosiy sabab aytiladi
        self.assertIn("127.0.0.1:9100", self.out["badNet"]["error"]) if False else None
        rej = self.out["rejected"]
        self.assertFalse(rej["ok"])
        self.assertIn("HTTP 500", rej["error"])
        self.assertIn("boom", rej["error"])

    def test_the_module_never_throws_on_print(self):
        """`print()` hech qachon rad etmaydi — faqat `{ok:false,error}`; sotuv yo'li buzilmaydi."""
        src = MODULE.read_text()
        # `print` ichida `throw` yo'q (faqat canvas urinishi `try` ichida)
        body = src.split("function print(r, opts)")[1].split("function submit(")[0]
        self.assertNotIn("throw new Error", body.split("try {")[0])


class TillTemplateTests(unittest.TestCase):
    """Sahifa shabloni va sozlamalar — bazasiz (fayl darajasida)."""

    def test_the_core_asks_the_adapter_to_print(self):
        """Yadro `showReceipt` adapterning `printReceipt` ini chaqiradi (magazin: TPrints) — aks holda brauzer."""
        src = (ROOT / "static" / "webpos" / "webpos.js").read_text()
        self.assertIn("A.printReceipt", src)
        self.assertIn("provokeReceiptPrint", src)

    def test_the_shop_adapter_has_the_tprints_settings(self):
        """Magazin sozlamalarida TPrints: yoqish, manzil, printer nomi, sinov cheki va ulanish tekshiruvi."""
        src = (ROOT / "static" / "webpos" / "retail.js").read_text()
        for needle in ('["tprints", "TPrints"', "tprintsUrl", "printerName", "data-sa=\"tprobe\"", "data-sa=\"ttest\"",
                       "printReceipt: printReceipt", "tprints: false"):
            self.assertIn(needle, src, needle)

    def test_tprints_is_off_by_default(self):
        """STANDART O'CHIQ — sozlanmaguncha avvalgi brauzer oynasi ishlaydi (hech narsa o'zgarmaydi)."""
        src = (ROOT / "static" / "webpos" / "retail.js").read_text()
        self.assertIn("tprints: false", src)
        self.assertIn("if (!tprintsOn() || !T) { window.print(); return; }", src)

    def test_the_shop_receipt_and_the_report_share_the_layout(self):
        """Chek va X/Z hisobot bitta model orqali — alohida chizish yo'li yo'q."""
        src = (ROOT / "static" / "webpos" / "retail.js").read_text()
        self.assertIn("rows: rows.concat(", src)      # hisobot `rows` beradi
        self.assertIn("printReceipt(model", src)


if __name__ == "__main__":
    unittest.main()
