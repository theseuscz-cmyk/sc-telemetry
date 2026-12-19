"""SC Telemetry v liště u hodin.

Běží na pozadí (spouštěj přes pythonw.exe, bez okna konzole):
  - sbírá telemetrii, jakmile běží hra (jinak jen čeká),
  - ikona: zelená = hra připojena, šedá = hra neběží,
  - tooltip: hodinová bilance a zůstatek,
  - klik na ikonu = otevře stránku s grafy.
"""
import logging
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from paths import DATA  # noqa: E402

LOG = DATA / "tray.log"
LOG.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(filename=LOG, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

import pystray  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import app  # noqa: E402
import i18n  # noqa: E402
from i18n import T  # noqa: E402


def already_running(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def make_icon(color: str) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=color)
    # jednoduché „¤“ – kruh se čtyřmi paprsky jako symbol měny
    d.ellipse((20, 20, 44, 44), outline="white", width=5)
    for seg in ((14, 14, 22, 22), (50, 14, 42, 22), (14, 50, 22, 42), (50, 50, 42, 42)):
        d.line(seg, fill="white", width=5)
    return img


ICON_ON = make_icon("#0aac23")
ICON_OFF = make_icon("#8a8a8a")


EDGE_PATHS = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


def work_areas():
    """Seznam monitorů: (left, top, right, bottom, je_hlavní) – pracovní plocha bez hlavního panelu."""
    import ctypes
    import ctypes.wintypes as w

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]

    mons = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)

    def cb(h, _dc, _r, _l):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        ctypes.windll.user32.GetMonitorInfoW(h, ctypes.byref(mi))
        a = mi.rcWork
        mons.append((a.left, a.top, a.right, a.bottom, bool(mi.dwFlags & 1)))
        return 1

    ctypes.windll.user32.SetProcessDPIAware()
    ctypes.windll.user32.EnumDisplayMonitors(None, None, proc(cb), 0)
    return mons


class Window:
    """Okno s grafy (Edge v režimu aplikace) na vedlejším monitoru."""

    def __init__(self, url: str):
        self.url, self.proc = url, None

    @staticmethod
    def find() -> int | None:
        """Už otevřené okno aplikace. Proces Edge se po předání okna hned ukončí, takže hledáme okno podle titulku
        („… – SC Telemetry“; v běžném prohlížeči má titulek navíc „– Microsoft Edge“, takže se nesplete)."""
        import ctypes
        import ctypes.wintypes as w

        u = ctypes.windll.user32
        found = []
        proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def cb(h, _l):
            if u.IsWindowVisible(h):
                n = u.GetWindowTextLengthW(h)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, buf, n + 1)
                    if buf.value.endswith("– SC Telemetry"):
                        found.append(h)
                        return 0
            return 1

        u.EnumWindows(proc(cb), 0)
        return found[0] if found else None

    @staticmethod
    def focus(h: int):
        import ctypes

        u = ctypes.windll.user32
        if u.IsIconic(h):
            u.ShowWindow(h, 9)  # SW_RESTORE
        if not u.SetForegroundWindow(h):
            # Windows někdy nedovolí převzít popředí z pozadí – stisk Alt to odemkne
            u.keybd_event(0x12, 0, 0, 0)
            u.SetForegroundWindow(h)
            u.keybd_event(0x12, 0, 2, 0)

    def open(self, auto: bool = False):
        """auto = otevírá se samo při startu hry: jen když je vedlejší monitor, jinak by okno vyskočilo přes hru."""
        h = self.find()
        if h:
            if not auto:  # při startu hry nepřeskakovat přes hru, jen neotevírat druhé
                self.focus(h)
            return
        mons = work_areas() or [(0, 0, 1280, 800, True)]
        second = next((m for m in mons if not m[4]), None)
        if auto and not second:
            logging.info("jen jeden monitor – graf se neotevírá sám (klik na ikonu v liště)")
            return
        edge = next((p for p in EDGE_PATHS if p.exists()), None)
        if not edge:
            webbrowser.open(self.url)
            return
        import subprocess

        if second:  # celý vedlejší monitor
            l, t, r, b, _ = second
        else:  # jediný monitor: běžné okno uprostřed, ne přes celou obrazovku
            L, T, R, B, _ = mons[0]
            ww, hh = min(1400, R - L), min(900, B - T)
            l, t = L + (R - L - ww) // 2, T + (B - T - hh) // 2
            r, b = l + ww, t + hh
        self.proc = subprocess.Popen([
            str(edge),
            f"--app={self.url}",
            f"--user-data-dir={DATA / 'edge-profile'}",  # vlastní profil = vlastní okno a pozice
            f"--window-position={l},{t}",
            f"--window-size={r - l},{b - t}",
            "--no-first-run",
            "--no-default-browser-check",
        ])
        logging.info("okno otevřeno: %s", (l, t, r, b))


def fmt(v: int) -> str:
    s = f"{abs(v):,}"
    return s if i18n.get_lang() == "en" else s.replace(",", " ")


def signed(v: int) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "") + fmt(v)


def main():
    args = app.parse_args(sys.argv[1:])
    url = f"http://localhost:{args.port}"

    if already_running(args.port):
        # druhé spuštění = jen ukázat okno (už otevřené přenést dopředu, jinak otevřít)
        Window(url).open()
        return

    store, collector, srv = app.start_services(args)
    logging.info("start: game=%s db=%s web=%s", args.game, args.db, url)

    window = Window(url)

    def open_page(icon=None, item=None):
        window.open()

    def quit_app(icon, item):
        logging.info("konec")
        icon.stop()
        srv.shutdown()

    def style_at(i):
        styles = [{"id": "default", "name": "Default"}] + app.load_styles()
        return styles[i] if i < len(styles) else None

    def pick_style(i):
        def handler(icon, item):
            st = style_at(i)
            if st:
                store.set_mode(st["id"])
                logging.info("styl hry: %s", st["id"])
        return handler

    def capture_bug(icon=None, item=None):
        import winsound
        rid = app.capture_report(collector, None, "hotkey" if icon is None else "menu")
        winsound.MessageBeep(winsound.MB_OK)  # krátké potvrzení, ať hráč ví, že se to chytlo (i ve hře)
        logging.info("bug zachycen: %s", rid)

    def check_upd(icon, item):
        def run():
            r = app.check_update()
            msg = (T("tray.upd_err") if r["error"] else T("tray.upd_newer", v=r["latest"], cur=app.app_version())
                   if r["newer"] else T("tray.upd_latest", v=r["latest"]))
            try:
                icon.notify(msg, "SC Telemetry")
            except Exception:  # noqa: BLE001
                pass
        threading.Thread(target=run, daemon=True).start()

    def download_upd(icon, item):
        webbrowser.open(app.RELEASES)

    def open_reports(icon, item):
        webbrowser.open(url + "/reporty")

    def hotkey_check():
        hk = app.HOTKEY
        hk._ready.wait(5)
        if not hk.active:
            try:
                icon.notify(T("tray.hotkey_fail", hk=hk.label), "SC Telemetry")
            except Exception:  # noqa: BLE001
                pass

    def toggle_lang(icon, item):
        i18n.set_lang("en" if i18n.get_lang() == "cs" else "cs")
        logging.info("jazyk: %s", i18n.get_lang())

    icon = pystray.Icon(
        "sc-telemetry",
        ICON_OFF,
        "SC Telemetry",
        menu=pystray.Menu(
            pystray.MenuItem(lambda item: T("tray.open"), open_page, default=True),
            pystray.MenuItem(lambda item: T("tray.bug", hk=app.HOTKEY.label if app.HOTKEY else "-"), capture_bug),
            pystray.MenuItem(lambda item: T("tray.reports"), open_reports),
            pystray.Menu.SEPARATOR,
            # Default + až STYLES_MAX vlastních stylů – sloty se plní z data/styly.json při každém otevření menu
            *[pystray.MenuItem(lambda item, i=i: f"{T('tray.style')}: {style_at(i)['name']}", pick_style(i),
                               checked=lambda item, i=i: store.mode() == style_at(i)["id"], radio=True,
                               visible=lambda item, i=i: style_at(i) is not None)
              for i in range(app.STYLES_MAX + 1)],
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: T("tray.upd_dl", v=app.UPDATE["latest"] or ""), download_upd,
                             visible=lambda item: bool(app.UPDATE["newer"])),
            pystray.MenuItem(lambda item: T("tray.upd"), check_upd),
            pystray.MenuItem(lambda item: T("tray.lang"), toggle_lang),
            pystray.MenuItem(lambda item: T("tray.quit"), quit_app),
        ),
    )

    def updater():
        last_status = None
        while True:
            try:
                live = collector.live
                snap = app.build_state(store, collector, None, 3600)
                mode_label = {"default": "Default", "profit": "Profit", "fun": "For Fun"}[snap["mode"]]
                gnt = snap.get("game_no_telemetry")
                lines = [f"SC Telemetry · {snap['env']} · {mode_label}" + ("" if live or gnt else T("tray.not_running"))]
                if gnt:
                    lines.append(T("tray.no_telemetry", env=gnt))
                if snap["pending_wipes"]:
                    lines.append(T("tray.wipe"))
                if snap["diag"]["warnings"]:
                    lines.append(T("tray.diag", n=len(snap["diag"]["warnings"])))
                if snap["update"]["newer"]:
                    lines.append(T("tray.upd_line", v=snap["update"]["latest"]))
                elif snap["update"]["game_updated"]:
                    lines.append(T("tray.game_patched"))
                if snap["delta_1h"] is not None:
                    w = snap["delta_1h_window_s"] or 3600
                    label = T("tray.hour") if w >= 3600 else T("tray.minutes", n=max(1, round(w / 60)))
                    lines.append(f"{signed(snap['delta_1h'])} aUEC {label}")
                if snap["current"] is not None:
                    lines.append(T("tray.balance", v=fmt(snap["current"])))
                icon.title = "\n".join(lines)[:127]
                icon.icon = ICON_ON if live else ICON_OFF
                if live != last_status:
                    logging.info("hra %s", "připojena" if live else f"nepřipojena ({collector.status} {collector.error})")
                    if live:
                        window.open(auto=True)  # hra právě naběhla -> graf na druhý monitor (je-li)
                    last_status = live
            except Exception:  # noqa: BLE001
                logging.exception("updater")
            time.sleep(3)

    threading.Thread(target=updater, daemon=True).start()
    import hotkey
    app.HOTKEY = hotkey.Hotkey(capture_bug)
    app.HOTKEY.start()
    threading.Thread(target=hotkey_check, daemon=True).start()
    icon.run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("pád")
        raise
