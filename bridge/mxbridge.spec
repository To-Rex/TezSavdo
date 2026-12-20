# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — bitta `MXBridge.exe` (K5, K8; egasining talabi 2026-12-03).

    uv run pyinstaller mxbridge.spec

Natija: `dist/MXBridge.exe` — **desktop dastur**: bosilganda o'z oynasi ochiladi (brauzer emas).
Oyna `pywebview` orqali OS'ning o'z veb-hovuzasida chiziladi: Windows'da **WebView2** (Edge,
Windows 10/11 da tayyor), macOS'da WKWebView. Qo'shimcha brauzer o'rnatilmaydi.

`console=False` — oyna yagona ko'rinish; xato bo'lsa jurnal fayliga yoziladi
(`%PROGRAMDATA%\\MXBridge\\mxbridge.log`), terminal oynasi chiqmaydi.

Xizmat rejimi ham shu `.exe` da: `MXBridge.exe --run` (NSSM / `--install-service` shu yo'lni
chaqiradi) — u holda oyna ochilmaydi va `pywebview` yuklanmaydi (K1: jim CPU < 1 %, xotira < 60 MB).
"""
import sys

block_cipher = None

a = Analysis(
    ["pyinstaller_entry.py"],
    pathex=[],
    binaries=[],
    datas=[("mxbridge/ui_page.html", "mxbridge")],   # panel ko'rinishi (oyna shu faylni o'qiydi),
    hiddenimports=[
        "mxbridge.runtime",
        "mxbridge.hikvision",
        "mxbridge.discover",
        # desktop oyna — `--desktop` / argumentsiz ishga tushirish (2026-12-03)
        "mxbridge.desktop",
        "mxbridge.ui",
        "mxbridge.engine",
        "mxbridge.instance",
        "mxbridge.codes",
        "mxbridge.control",
        # Windows xizmati (`--service-host`): pywin32 modullari PyInstaller'ga o'zi ko'rinmaydi
        "servicemanager",
        "win32service",
        "win32serviceutil",
        "win32timezone",
        "mxbridge.tray",
        "mxbridge.service",
        "webview",
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
        "webview.platforms.cocoa",
        "webview.platforms.gtk",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Oyna uchun kerak bo'lmagan og'ir paketlar tashlanadi — xotira chegarasi (K1).
    # `tkinter` ham tashlanadi: ui `pywebview` bilan chiziladi, tkinter ishlatilmaydi.
    excludes=[
        "tkinter", "unittest", "pydoc", "doctest", "test", "pytest",
        "numpy", "pandas", "matplotlib", "lxml",
        "fastapi", "starlette", "sqlalchemy", "alembic", "asyncpg", "uvicorn",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="MXBridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # desktop dastur — oyna yagona ko'rinish
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,              # ikonka `assets/` ga qo'shilsa — shu yerga yoziladi
)
