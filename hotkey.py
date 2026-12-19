"""Klávesová zkratka pro záznam bugu.

Hra čte klávesnici přes Raw Input a globální zkratky Windows (RegisterHotKey) dostávat nenechá, dokud je v popředí
(19. 12. 2026: Ctrl+Shift+F11 ve hře nic nezachytil). Proto se stav kláves čte dotazem (GetAsyncKeyState)
~30× za sekundu – funguje i ve hře, bez háčku do klávesnice. Hra ale klávesy dostane taky -> vybrat kombinaci,
se kterou hra nic nedělá. Volba se ukládá do data/zkratka.json.
"""
import ctypes
import json
import logging
import threading
import time

from paths import DATA

FILE = DATA / "zkratka.json"
MOD_ALT, MOD_CONTROL, MOD_SHIFT = 0x1, 0x2, 0x4
_MOD_VK = ((MOD_CONTROL, 0x11), (MOD_ALT, 0x12), (MOD_SHIFT, 0x10))
DEFAULT = (0, 0x13)  # Pause – hra ji nepoužívá (Ctrl+Shift+F11 = podřep + mobiGlas)
POLL_S = 0.03

_NAMES = {0x13: "Pause", 0x91: "ScrollLock", 0x2D: "Insert", 0x2E: "Delete", 0x24: "Home", 0x23: "End",
          0x21: "PageUp", 0x22: "PageDown", 0xC0: "`", 0xBD: "-", 0xBB: "=", 0xDB: "[", 0xDD: "]", 0xDC: "\\",
          0xBA: ";", 0xDE: "'", 0xBC: ",", 0xBE: ".", 0xBF: "/", 0x6A: "Num*", 0x6B: "Num+", 0x6D: "Num-",
          0x6E: "Num.", 0x6F: "Num/"}


def vk_name(vk: int) -> str:
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return f"Num{vk - 0x60}"
    return _NAMES.get(vk, f"0x{vk:02X}")


def label(mods: int, vk: int) -> str:
    parts = [n for bit, n in ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift")) if mods & bit]
    return "+".join(parts + [vk_name(vk)])


def valid(mods: int, vk: int) -> bool:
    """Písmena / čísla / interpunkce jen s Ctrl nebo Alt (jinak by se zkratka spouštěla při psaní).
    F-klávesy, Pause, ScrollLock, Insert…, numerická klávesnice i samotné."""
    if not (0 < vk < 0xFF) or mods & ~(MOD_ALT | MOD_CONTROL | MOD_SHIFT) or vk in (0x10, 0x11, 0x12):
        return False
    standalone = (0x70 <= vk <= 0x87 or 0x60 <= vk <= 0x6F
                  or vk in (0x13, 0x91, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22))
    return standalone or bool(mods & (MOD_CONTROL | MOD_ALT))


def load() -> tuple[int, int]:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        mods, vk = int(d["mods"]), int(d["vk"])
        return (mods, vk) if valid(mods, vk) else DEFAULT
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT


class Hotkey(threading.Thread):
    def __init__(self, on_press):
        super().__init__(daemon=True)
        self.on_press = on_press
        self.mods, self.vk = load()
        self.active = True
        self.error = None
        self._ready = threading.Event()
        self._ready.set()

    @property
    def label(self) -> str:
        return label(self.mods, self.vk)

    def run(self):
        gaks = ctypes.windll.user32.GetAsyncKeyState
        down = lambda vk: bool(gaks(vk) & 0x8000)  # noqa: E731
        was = False
        while True:
            time.sleep(POLL_S)
            try:
                mods, vk = self.mods, self.vk
                now = down(vk) and all(down(mvk) == bool(mods & bit) for bit, mvk in _MOD_VK)
                if now and not was:  # jen náběžná hrana – držení klávesy = jeden záznam
                    try:
                        self.on_press()
                    except Exception:  # noqa: BLE001
                        logging.exception("zkratka")
                was = now
            except Exception:  # noqa: BLE001
                logging.exception("zkratka – čtení kláves")
                time.sleep(1)

    def change(self, mods: int, vk: int) -> tuple[bool, int | None]:
        """Nová zkratka; platí hned a uloží se. Vrací (ok, chyba)."""
        if not valid(mods, vk):
            return False, None
        self.mods, self.vk = mods, vk
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps({"mods": mods, "vk": vk}), encoding="utf-8")
        logging.info("zkratka změněna na %s", label(mods, vk))
        return True, None
