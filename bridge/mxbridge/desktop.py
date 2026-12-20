"""MXBridge — desktop oyna (egasining talabi, 2026-12-03).

**Nega brauzer emas.** Dastur oddiy foydalanuvchining kompyuterida ishlaydi; brauzerda ochilish
«veb-sayt» bo'lib ko'rinadi va manzilni yopib qo'yish, boshqa tab bilan aralashtirish oson.
Shuning uchun **o'z oynasi** — boshqa desktop dasturlar kabi: o'z sarlavhasi, ikonkasi,
o'lchami eslab qolinadi, Dock/taskbar'da bitta dastur bo'lib turadi.

**Nega `pywebview`.** Panelning ko'rinishi (HTML/CSS) allaqachon yozilgan va sinalgan. Uni
qaytadan tkinter bilan chizish dizaynni yo'qotardi. `pywebview` esa OS'ning **o'z** veb-hovuzasini
ishlatadi: Windows'da WebView2 (Edge, tizimda bor), macOS'da WKWebView (Safari dvigateli) —
qo'shimcha brauzer o'rnatilmaydi, xotira tkinter'dan ko'p oshmaydi (~15–25 MB).

**Bu hali ham veb-server.** Oyna ichida `127.0.0.1` dagi panel ochiladi — shu sabab `--ui`
(brauzerda) ham avvalgidek ishlaydi, ikkisi **bitta kod**. Server faqat shu kompyuterdan
ko'rinadi va har ishga tushishda yangi token oladi.

`pywebview` o'rnatilmagan bo'lsa — funksiya jimgina yo'q: `available()` `False`, `--desktop`
tushunarli xabar berib brauzer rejimini taklif qiladi. Xizmat rejimi (`--run`) bu qatlamni
umuman yuklamaydi (K1).
"""
from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger(__name__)

WINDOW_TITLE = "MXBridge — yuz terminali"
#: oyna o'lchami (mavjud panel shu kenglikda yaxshi ko'rinadi)
WINDOW_WIDTH = 1180
WINDOW_HEIGHT = 780
MIN_WIDTH = 760
MIN_HEIGHT = 580
#: oyna ochilguncha (sahifa yuklanguncha) ko'rinadigan fon — panel fonining o'zi, oq miltillash yo'q
WINDOW_BACKGROUND = "#0B0F0D"


def available() -> bool:
    """`pywebview` va OS veb-hovuzasi bormi.

    `webview.guilib` import paytida bo'sh bo'ladi (u `start()` da tanlanadi), shuning uchun
    faqat odatiy backend'lar mavjudligini tekshiramiz — aniq tanlov oyna ochilganda bo'ladi.
    """
    try:
        import webview  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    if sys.platform in ("win32", "darwin"):
        # Windows: WebView2 (Edge, tizimda bor) · macOS: WKWebView (Safari dvigateli)
        return True
    # Linux: GTK yoki Qt backend kerak
    try:
        import gi  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        pass
    try:
        import qtpy  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def open_window(url: str) -> None:
    """Oynani ochadi (bloklaydi, ASOSIY ipda). Panel serveri boshqa joyda — o'z dvigatelida yoki xizmatda.

    Oynani yopish faqat oynani yopadi: xizmat ishlayotgan bo'lsa u davom etadi (`engine.launch_window`).
    """
    if not available():
        raise RuntimeError("pywebview o'rnatilmagan — `uv pip install pywebview` yoki `--ui` (brauzer)")
    import webview

    webview.create_window(
        WINDOW_TITLE, url,
        width=WINDOW_WIDTH, height=WINDOW_HEIGHT,
        min_size=(MIN_WIDTH, MIN_HEIGHT),
        resizable=True, confirm_close=False, background_color=WINDOW_BACKGROUND,
        text_select=True,
    )
    webview.start(debug=False, private_mode=True)


def run_desktop(bridge, *, port: int = 0) -> None:
    """Panel serveri + oyna bitta jarayonda (eski chaqiruvlar uchun). Yangi yo'l — `engine.launch_window`."""
    if not available():
        raise RuntimeError("pywebview o'rnatilmagan — `uv pip install pywebview` yoki `--ui` (brauzer)")

    import webview

    from .ui import HOST, _free_port, make_server

    port = _free_port(port or 8099)
    server = make_server(bridge, port=port)
    token = server.RequestHandlerClass.token
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.5},
                     daemon=True, name="mxbridge-ui").start()
    url = f"http://{HOST}:{port}/?t={token}"
    log.info("MXBridge oynasi: 127.0.0.1:%s", port)
    window = webview.create_window(
        WINDOW_TITLE, url,
        width=WINDOW_WIDTH, height=WINDOW_HEIGHT,
        min_size=(MIN_WIDTH, MIN_HEIGHT),
        resizable=True, confirm_close=False,
    )
    try:
        webview.start(debug=False)
    finally:
        try:
            server.shutdown()
            server.server_close()
        except Exception:  # noqa: BLE001
            pass
        bridge.close()
        _ = window


def open_browser(url: str) -> None:
    """Brauzerda ochish (`--ui` yoki `pywebview` yo'q bo'lsa)."""
    import webbrowser

    try:
        webbrowser.open(url, new=1)
    except Exception as e:  # noqa: BLE001 — manzil konsolda turibdi
        log.debug("brauzer ochilmadi: %s", e)


def block_until_interrupt() -> None:
    """Brauzer rejimida jarayon Ctrl+C gacha ishlab turadi (panel serveri fonda)."""
    import time

    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def notify(title: str, text: str) -> None:
    """Foydalanuvchiga xabar. `.exe` konsolsiz (`console=False`) — Windows'da oddiy xabar oynasi,
    boshqa joyda konsol (aks holda `--install-service` natijasini hech kim ko'rmasdi)."""
    print(f"{title}: {text}")
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)   # MB_ICONINFORMATION
        except Exception:  # noqa: BLE001
            pass


def open_in_browser_fallback(bridge, *, port: int = 0) -> None:
    """`pywebview` yo'q bo'lsa — brauzer paneli (eski chaqiruvlar uchun)."""
    from .ui import serve

    serve(bridge, port=port or 8099)


def describe() -> str:
    """Qaysi oyna ishlatilishini aytadi (log / `--check` uchun)."""
    if not available():
        return "brauzer (pywebview yo'q)"
    return "desktop oyna (pywebview)"
