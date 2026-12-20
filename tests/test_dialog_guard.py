"""Dialog himoyasi: fayl tanlagich (rasm yuklash) dialogni yopib/bo'shatib qo'ymasin.

    PYTHON_DOTENV_DISABLED=1 uv run python -m unittest tests.test_dialog_guard -v

Chromium xatosi (crbug 40267118, 40915034): `<dialog>` ichidagi `<input type=file>` da fayl tanlash
bekor qilinsa `cancel` hodisasi dialogga ko'tarilib, modal yopiladi — yoki qayta chizilmay, bo'sh
qobiq bo'lib qoladi (2026-12-12, egasining shikoyati). Yechim `base.html` da: fayl tanlagich
**dialogdan tashqaridagi** vaqtinchalik input orqali ochiladi, fayllar asl inputga ko'chiriladi va
`change` hodisasi yuboriladi. Bu fayl shu mantiqni Node bilan (DOM o'rnini bosuvchi bilan) tekshiradi.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "templates/retail_admin/base.html"
PRODUCTS = ROOT / "templates/retail_admin/products.html"


def proxy_js() -> str:
    text = BASE.read_text("utf-8")
    start = text.index("var mxFileProxy = null")
    end = text.index("}, true);", start) + len("}, true);")
    return text[start:end]


class DialogFilePickerGuardTests(unittest.TestCase):
    def setUp(self):
        self.base = BASE.read_text("utf-8")

    def test_file_picker_uses_a_proxy_outside_the_dialog(self):
        self.assertIn("function mxProxyInput", self.base)
        self.assertIn("function mxPickFile", self.base)
        self.assertIn("window.mxPickFile = mxPickFile", self.base)
        self.assertIn("document.body.appendChild(mxFileProxy)", self.base)
        self.assertIn("new DataTransfer()", self.base)
        self.assertIn("target.files = dt.files", self.base)
        self.assertIn("new Event('change'", self.base)

    def test_clicks_inside_dialogs_are_intercepted(self):
        self.assertIn("input.closest('dialog')", self.base)
        self.assertIn("e.preventDefault()", self.base)
        self.assertIn("e.stopImmediatePropagation()", self.base)
        self.assertIn("label[for]", self.base)

    def test_repaint_after_picker(self):
        self.assertIn("function mxDlgRepaint", self.base)
        self.assertIn("target.dispatchEvent", self.base)
        self.assertIn("dialog.dlg-repaint{will-change:transform}", self.base)

    def test_backdrop_close_ignores_synthetic_zero_click(self):
        self.assertIn("e.clientX === 0 && e.clientY === 0", self.base)

    def test_escape_after_file_picker_does_not_close(self):
        self.assertIn("addEventListener('cancel'", self.base)
        self.assertIn("< 900", self.base)

    def test_mobile_viewport_shrink_only_for_text_fields(self):
        self.assertIn("visualViewport", self.base)
        self.assertIn("file|checkbox|radio|button|submit|range|color", self.base)
        self.assertIn("window.innerHeight * 0.6", self.base)
        self.assertIn("vv.scale > 1.05", self.base)

    def test_native_pickers_and_change_events_guard_dialog(self):
        self.assertIn("function isNativePickerEl", self.base)
        self.assertIn("function dlgOfNativePicker", self.base)
        self.assertIn("function dlgPickerActive", self.base)
        self.assertIn("addEventListener('change'", self.base)
        self.assertIn("d.__picking = true", self.base)

    def test_dialog_avoids_chromium_blank_compositing_traps(self):
        self.assertNotIn("backdrop-filter:blur", self.base.split("dialog::backdrop{")[1].split("}")[0])
        self.assertNotIn("body.style.visibility = 'hidden'", self.base)
        self.assertNotIn("body.style.transform = 'translateZ(0)'", self.base)


HARNESS = r"""
const vm = require('vm');
const appended = [];
function makeEl(tag){
  return {
    tagName: (tag || 'input').toUpperCase(), type: '', style: {}, attrs: {}, listeners: {},
    files: [], clicked: 0, dispatched: null, value: '',
    setAttribute(k, v){ this.attrs[k] = String(v); },
    removeAttribute(k){ delete this.attrs[k]; },
    hasAttribute(k){ return k in this.attrs; },
    addEventListener(k, fn){ this.listeners[k] = fn; },
    appendChild(){}, click(){ this.clicked += 1; },
    dispatchEvent(ev){ this.dispatched = ev.type; return true; },
    closest(){ return null; }
  };
}
const doc = {
  body: { appendChild(el){ appended.push(el); } },
  createElement(tag){ return makeEl(tag); },
  getElementById(){ return null; },
  addEventListener(){}
};
function DataTransfer(){
  const files = [];
  this.items = { add(f){ files.push(f); } };
  this.files = files;
}
const ctx = { document: doc, window: {}, DataTransfer,
              Event: function(type){ this.type = type; },
              requestAnimationFrame(fn){ fn(); }, setTimeout(){}, console };
vm.createContext(ctx);
vm.runInContext(PROXY, ctx);

const input = makeEl('input');
input.type = 'file'; input.accept = 'image/*'; input.multiple = true;
const ok = ctx.mxPickFile(input);
const proxy = appended[0];
const first = { ok, proxyCount: appended.length, clicked: proxy.clicked, type: proxy.type,
                accept: proxy.accept, multiple: proxy.multiple, value: proxy.value };

proxy.files = [{name: 'a.png'}, {name: 'b.png'}];
proxy.listeners.change();
const afterChange = { files: input.files.length, dispatched: input.dispatched,
                      targetCleared: ctx.mxFileTarget === null };

// ikkinchi marta — o'sha proxy qayta ishlatiladi, accept/multiple yangilanadi
const input2 = makeEl('input');
input2.type = 'file'; input2.accept = 'application/pdf'; input2.multiple = false;
const ok2 = ctx.mxPickFile(input2);
const second = { ok2, proxyCount: appended.length, accept: proxy.accept, multiple: proxy.multiple };

// fayl bo'lmagan element — rad etiladi
const bad = ctx.mxPickFile(makeEl('input'));

console.log(JSON.stringify({ first, afterChange, second, bad }));
"""


@unittest.skipUnless(shutil.which("node"), "Node topilmadi — JS mantiq sinovi o'tkazib yuborildi")
class ProxyLogicTests(unittest.TestCase):
    def test_proxy_copies_files_and_fires_change(self):
        script = "const PROXY = " + json.dumps(proxy_js()) + ";\n" + HARNESS
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout.strip().splitlines()[-1])

        self.assertEqual(data["first"], {
            "ok": True, "proxyCount": 1, "clicked": 1, "type": "file",
            "accept": "image/*", "multiple": True, "value": "",
        })
        # tanlangan fayllar asl inputga ko'chadi va `change` yuboriladi (o'z handlerlari ishlaydi)
        self.assertEqual(data["afterChange"], {"files": 2, "dispatched": "change", "targetCleared": True})
        # proxy qayta ishlatiladi, har chaqiruvda accept/multiple yangilanadi
        self.assertEqual(data["second"], {"ok2": True, "proxyCount": 1, "accept": "application/pdf",
                                          "multiple": False})
        self.assertIs(data["bad"], False)

    def test_proxy_js_is_valid_javascript(self):
        tmp = ROOT / ".proxy_syntax_check.js"
        try:
            tmp.write_text(proxy_js(), encoding="utf-8")
            out = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr)
        finally:
            tmp.unlink(missing_ok=True)


class ProductDialogMarkupTests(unittest.TestCase):
    def setUp(self):
        self.page = PRODUCTS.read_text("utf-8")

    def test_model_image_cards_override_base_label_style(self):
        self.assertIn(".mx-models .mx-imgs .mx-img{display:block", self.page)
        self.assertIn(".mx-models .mx-colors input.mx-cinput{width:auto!important", self.page)

    def test_model_images_are_not_draggable(self):
        self.assertIn('draggable="false"', self.page)

    def test_hidden_inputs_are_anchored_inside_relative_containers(self):
        self.assertIn(".spec-switch-box{position:relative;", self.page)
        self.assertIn(".pf-flag{position:relative;", self.page)
        self.assertIn(".pf-src{position:relative;", self.page)

    def test_all_product_image_buttons_use_mx_pick_file(self):
        self.assertGreaterEqual(self.page.count("window.mxPickFile("), 3)


if __name__ == "__main__":
    unittest.main()
