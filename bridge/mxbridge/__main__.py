"""Buyruq qatori — `python -m mxbridge` (yoki `MXBridge.exe`).

    (argumentsiz) / --desktop   boshqaruv oynasi. MXBridge ishlab turgan bo'lsa (xizmat) — unga ulanadi;
                                yo'q bo'lsa o'zi ishlaydi va oyna yopilganda to'xtaydi
    --ui                        xuddi shu, lekin brauzerda (oyna paketi bo'lmasa)
    --run                       oynasiz ishlash (systemd / NSSM)
    --tray                      tray ikonkasi bilan
    --install-service           Windows xizmatini o'rnatish (administrator) — kompyuter yonganda o'zi ishlaydi
    --remove-service            Windows xizmatini olib tashlash
    --check                     server va terminal aloqasini tekshirish (K35)
    --discover                  tarmoqdagi terminallarni ko'rish (SADP)
    --probe HOST                terminalni sinash: qaysi ISAPI so'rovlari ishlaydi
    --events HOST               terminal tarixidagi xom hodisalar (kod jadvalini tekshirish uchun)
    --version

Qoida: ko'prikni faqat BITTA jarayon yuritadi (`instance.py`) — oyna va xizmat bir vaqtda ishlasa ham
ikkinchi ko'prik tug'ilmaydi.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mxbridge", description="MXBridge — yuz terminali ko'prigi")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run", action="store_true", help="oynasiz ishlash (systemd / NSSM)")
    group.add_argument("--desktop", action="store_true", help="boshqaruv oynasi (standart)")
    group.add_argument("--ui", action="store_true", help="boshqaruv paneli brauzerda")
    group.add_argument("--tray", action="store_true", help="tray ikonkasi bilan ishlash")
    group.add_argument("--check", action="store_true", help="server va terminal aloqasini tekshirish")
    group.add_argument("--discover", action="store_true", help="tarmoqdagi terminallarni topish")
    group.add_argument("--probe", metavar="HOST", help="terminalni sinash (masalan 192.168.1.64)")
    group.add_argument("--events", metavar="HOST", help="terminal tarixidagi xom hodisalar")
    group.add_argument("--version", action="store_true", help="versiyani ko'rsatish")
    group.add_argument("--install-service", action="store_true",
                       help="Windows xizmatini o'rnatish (administrator sifatida)")
    group.add_argument("--remove-service", action="store_true", help="Windows xizmatini olib tashlash")
    group.add_argument("--service-host", action="store_true", help=argparse.SUPPRESS)   # xizmat menejeri uchun
    parser.add_argument("--login", default="admin", help="--probe / --events uchun login")
    parser.add_argument("--password", default="", help="--probe / --events uchun parol")
    parser.add_argument("--port", type=int, default=80, help="--probe / --events uchun port")
    parser.add_argument("--server", default="", help="server manzili (standart: sozlamadagi)")
    parser.add_argument("--no-browser", action="store_true", help="--ui: brauzerni avtomatik ochmaslik")
    args = parser.parse_args(argv)

    if args.version:
        print(f"MXBridge {__version__}")
        return 0

    if args.service_host:
        from .service import host_service

        host_service()
        return 0

    if args.install_service or args.remove_service:
        from .desktop import notify
        from .logging_setup import setup_logging
        from .service import install_service, remove_service

        setup_logging()
        ok, message = remove_service() if args.remove_service else install_service()
        notify("MXBridge", message)
        return 0 if ok else 2

    if args.discover:
        from .discover import discover

        found = discover(timeout=5.0)
        if not found:
            print("Tarmoqda terminal topilmadi.")
            print("Sabablari: terminal boshqa tarmoqda, UDP 37020 yopiq yoki qurilma SADP'ga javob bermaydi.")
            print("Muqobil: oynada «Terminal qo'shish» — IP, login va parol bilan.")
            return 1
        for terminal in found:
            print(f"{terminal.serial}  {terminal.host}  {terminal.model}  {terminal.firmware}")
        return 0

    if args.probe or args.events:
        from .hikvision import HikvisionTerminal, TerminalError

        terminal = HikvisionTerminal(args.probe or args.events, args.port, args.login, args.password)
        try:
            if args.probe:
                print(json.dumps(terminal.probe(), ensure_ascii=False, indent=2))
            else:
                _print_events(terminal)
        except TerminalError as e:
            print(f"Xato: {e.code} — {e.message}")
            return 2
        finally:
            terminal.close()
        return 0

    if args.check:
        return _check(args.server)

    if args.run:
        from .engine import run_service

        try:
            run_service()
        except KeyboardInterrupt:
            pass
        return 0

    from .logging_setup import setup_logging

    setup_logging()
    if args.tray:
        from .engine import launch_tray

        return launch_tray(server_url=args.server)
    # argumentsiz, --desktop yoki --ui — boshqaruv oynasi (dvigatel bo'lsa unga ulanadi)
    from .engine import launch_window

    return launch_window(browser=args.ui, server_url=args.server, open_browser=not args.no_browser)


def _print_events(terminal) -> None:
    """Xom hodisalar va ularning `codes.py` dagi ma'nosi — jadvalni haqiqiy qurilmada tekshirish uchun."""
    from . import codes

    events = terminal.events_since(None, limit=100)
    print(f"{'vaqt':25} {'kod':>4}  {'xodim':10} {'usul':14}  ma'nosi")
    for event in events:
        found = codes.meaning(event)
        meaning = f"{found.result:7} {found.title}" if found else "(kirish nazorati emas)"
        print(f"{str(event.get('time') or ''):25} {str(event.get('minor') or ''):>4}  "
              f"{codes.employee_of(event)[:10]:10} {str(event.get('currentVerifyMode') or '')[:14]:14}  {meaning}")
    print(f"\nJami: {len(events)}. «UNKNOWN» kodlarni `mxbridge/codes.py` ga qo'shing.")


def _check(server: str) -> int:
    from .desktop import describe as window_kind
    from .instance import InstanceLock, engine_alive, read_info
    from .logging_setup import setup_logging
    from .runtime import Bridge

    setup_logging()
    lock = InstanceLock()
    info = read_info(lock.path.parent)
    bridge = Bridge()
    if server:
        bridge.settings.server_url = server
    try:
        print(f"Server: {bridge.settings.server_url}")
        print(f"Oyna: {window_kind()}")
        running = (info or {}).get("mode") if engine_alive(info) else "yo‘q"
        print(f"Ishlab turgan nusxa: {running}")
        host = bridge.info()
        print(f"Kompyuter: {host.hostname} ({host.os_name})")
        if bridge.settings.work_key:
            print("Kalit: bor")
            bridge.client.heartbeat()            # holatni o'zgartirmaydi (ishlab turgan nusxaga xalaqit bermaydi)
            print("Server aloqasi: OK")
        else:
            print(f"Kalit: yo'q (uid={bridge.settings.bridge_uid or '—'}) — saytda bog'lash kutilmoqda")
        for cfg in bridge.settings.terminals:
            try:
                device = bridge.terminal(cfg).info()
                print(f"Terminal {cfg.serial or cfg.host}: {device.model} {device.firmware} — OK")
            except Exception as e:  # noqa: BLE001
                print(f"Terminal {cfg.serial or cfg.host}: XATO — {e}")
    except Exception as e:  # noqa: BLE001
        print(f"Xato: {e}")
        return 2
    finally:
        bridge.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
