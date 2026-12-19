"""Jazyk aplikace (cs / en) – jedno nastavení pro stránku i ikonu v liště.

Popisky transakcí se v databázi ukládají česky (kanonicky) a do angličtiny se překládají až při zobrazení
(localize_label), takže přepnutí jazyka platí i pro starou historii.
"""
import re

from paths import DATA

LANGS = ("cs", "en")
_FILE = DATA / "jazyk.txt"
_lang = None


def _system_lang() -> str:
    """Čeština / slovenština ve Windows -> cs, jinak en."""
    try:
        import ctypes
        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return "cs" if primary in (0x05, 0x1B) else "en"
    except Exception:  # noqa: BLE001
        return "cs"


def get_lang() -> str:
    global _lang
    if _lang is None:
        try:
            v = _FILE.read_text(encoding="utf-8").strip()
        except OSError:
            v = None
        _lang = v if v in LANGS else _system_lang()
    return _lang


def set_lang(lang: str) -> bool:
    global _lang
    if lang not in LANGS:
        return False
    _lang = lang
    try:
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        _FILE.write_text(lang, encoding="utf-8")
    except OSError:
        pass
    return True


TEXTS = {
    "cs": {
        # sekce
        "cat.tdd": "TDD", "cat.vehicle": "Vozidla", "cat.shop": "Nákupy", "cat.sell": "Prodej",
        "cat.contract": "Kontrakty", "cat.service": "Provoz", "cat.mining": "Těžba / rafinérie", "cat.other": "Jiné",
        # funkce telemetrie (schema_check.FEATURES)
        "feat.balance": "Zůstatek aUEC",
        "feat.balance.effect": "zápis zůstatku je pozastavený, aby se do historie nedostala nesmyslná čísla",
        "feat.fuel": "Rozpoznání tankování", "feat.fuel.effect": "platby za palivo skončí v Nezařazených",
        "feat.cm": "Rozpoznání doplnění protiopatření", "feat.cm.effect": "platby za munici skončí v Nezařazených",
        "feat.deaths": "Počítání sražení na zem", "feat.deaths.effect": "sražení na zem se nepočítají",
        # zdroje Game.logu (logwatch.LOG_SOURCES)
        "src.shop_buy": "Nákupy v obchodech", "src.vehicle_buy": "Nákupy vozidel", "src.shop_sell": "Prodej v obchodech", "src.rental": "Pronájmy lodí", "src.refinery_sell": "Prodej rafinérii",
        "src.tdd_buy": "TDD nákupy", "src.tdd_sell": "TDD prodeje", "src.claim": "Pojistka", "src.asop": "Terminál ASOP",
        "src.death": "Vlastní smrt", "src.contract": "Kontrakty", "src.reward": "Odměny",
        # diagnostika
        "diag.feat_broken": "Telemetrie – {label}: {issues}. Proto {effect}.",
        "diag.feat_renamed": "Telemetrie – {label}: {issues} (funguje dál).",
        "diag.schema_unknown": "Schéma telemetrie nešlo ověřit ({error}).",
        "diag.no_log": "Game.log nenalezen – původ změn se nepozná, všechno skončí v Nezařazených.",
        "diag.src_broken": "Game.log – {label}: formát řádků se změnil ({seen}× nepřečteno). "
                           "Tyto změny teď skončí v Nezařazených, zůstatek se počítá dál.",
        "diag.src_partial": "Game.log – {label}: přečteno jen {parsed} z {seen} řádků.",
        "diag.no_events": "Game.log: v tomto sezení se nepodařilo rozpoznat žádnou událost, "
                          "i když se zůstatek mění – formát logu se mohl změnit.",
        # lišta
        "tray.open": "Otevřít grafy", "tray.style": "Styl hry", "tray.quit": "Ukončit",
        "tray.bug": "Zaznamenat bug ({hk})", "tray.reports": "Reporty chyb",
        "tray.upd": "Zkontrolovat aktualizace", "tray.upd_dl": "Stáhnout novou verzi {v}",
        "tray.upd_newer": "Je venku SC Telemetry {v} (máš {cur}) – stáhneš z menu ikony.",
        "tray.upd_latest": "Máš nejnovější verzi ({v}).", "tray.upd_err": "Kontrola aktualizace se nepovedla (bez internetu?).",
        "tray.upd_line": "⬆ je venku verze {v}", "tray.game_patched": "ℹ hra aktualizována – zkontroluj novou verzi",
        "tray.hotkey_fail": "Zkratku {hk} pro záznam bugu nejde použít (má ji jiný program).",
        "tray.lang": "English", "tray.not_running": " – hra neběží",
        "tray.no_telemetry": "⚠ {env} běží, ale telemetrie je nedostupná",
        "tray.wipe": "⚠ čeká na potvrzení wipe", "tray.diag": "⚠ po patchi něco nesedí ({n}×) – viz stránka",
        "tray.hour": "za hodinu", "tray.minutes": "za {n} min", "tray.balance": "Zůstatek: {v} aUEC",
    },
    "en": {
        "cat.tdd": "TDD", "cat.vehicle": "Vehicles", "cat.shop": "Purchases", "cat.sell": "Sales",
        "cat.contract": "Contracts", "cat.service": "Upkeep", "cat.mining": "Mining / refinery", "cat.other": "Other",
        "feat.balance": "aUEC balance",
        "feat.balance.effect": "balance recording is paused so that no nonsense values get into the history",
        "feat.fuel": "Refuel detection", "feat.fuel.effect": "fuel payments will end up in Unassigned",
        "feat.cm": "Countermeasure restock detection", "feat.cm.effect": "ammo payments will end up in Unassigned",
        "feat.deaths": "Downed counter", "feat.deaths.effect": "being downed is not counted",
        "src.shop_buy": "Shop purchases", "src.vehicle_buy": "Vehicle purchases", "src.shop_sell": "Shop sales", "src.rental": "Ship rentals", "src.refinery_sell": "Refinery sales",
        "src.tdd_buy": "TDD purchases", "src.tdd_sell": "TDD sales", "src.claim": "Insurance", "src.asop": "ASOP terminal",
        "src.death": "Own death", "src.contract": "Contracts", "src.reward": "Rewards",
        "diag.feat_broken": "Telemetry – {label}: {issues}. Therefore {effect}.",
        "diag.feat_renamed": "Telemetry – {label}: {issues} (still works).",
        "diag.schema_unknown": "The telemetry schema could not be verified ({error}).",
        "diag.no_log": "Game.log not found – transaction origins can't be detected, everything ends up in Unassigned.",
        "diag.src_broken": "Game.log – {label}: the line format has changed ({seen}× unreadable). "
                           "These transactions now end up in Unassigned; the balance is still tracked.",
        "diag.src_partial": "Game.log – {label}: only {parsed} of {seen} lines could be read.",
        "diag.no_events": "Game.log: no event was recognised in this session although the balance is changing – "
                          "the log format may have changed.",
        "tray.open": "Open charts", "tray.style": "Play style", "tray.quit": "Quit",
        "tray.bug": "Capture a bug ({hk})", "tray.reports": "Bug reports",
        "tray.upd": "Check for updates", "tray.upd_dl": "Download new version {v}",
        "tray.upd_newer": "SC Telemetry {v} is out (you have {cur}) – download it from the tray menu.",
        "tray.upd_latest": "You have the latest version ({v}).", "tray.upd_err": "Update check failed (no internet?).",
        "tray.upd_line": "⬆ version {v} is out", "tray.game_patched": "ℹ game updated – check for a new version",
        "tray.hotkey_fail": "The bug capture shortcut {hk} can't be used (another program has it).",
        "tray.lang": "Čeština", "tray.not_running": " – game not running",
        "tray.no_telemetry": "⚠ {env} is running, but telemetry is unavailable",
        "tray.wipe": "⚠ wipe waiting for confirmation", "tray.diag": "⚠ something is off after a patch ({n}×) – see page",
        "tray.hour": "in the last hour", "tray.minutes": "in the last {n} min", "tray.balance": "Balance: {v} aUEC",
    },
}


def T(key: str, lang: str | None = None, **kw) -> str:
    lang = lang or get_lang()
    s = TEXTS.get(lang, {}).get(key) or TEXTS["cs"].get(key) or key
    return s.format(**kw) if kw else s


def categories(lang: str | None = None) -> dict:
    from ledger import CATEGORIES
    return {k: T(f"cat.{k}", lang) for k in CATEGORIES}


# ------------------------------------------------------------ popisky transakcí uložené česky
_EXACT_EN = {
    "Odměna": "Reward",
    "Servis lodi (palivo / munice)": "Ship services (fuel / ammo)",
    "Servis lodi (palivo / munice / oprava)": "Ship services (fuel / ammo / repair)",
    "Pojistka (claim)": "Insurance (claim)",
    "Terminál ASOP (claim / rafinace / pojistka)": "ASOP terminal (claim / refining / insurance)",
    "Pojistka / claim (terminál ASOP)": "ASOP terminal (claim / refining / insurance)",
    "Rafinérie: prodej": "Refinery: sale",
    "Rafinérie: zakázka": "Refinery: work order",
    "Palivo": "Fuel",
    "Munice / protiopatření": "Ammo / countermeasures",
}
_ITEMS = re.compile(r"^(\d+) položk[ay]: (.*)$")
_TDD = re.compile(r"^(Nákup|Prodej) (.*)$")


def _one(part: str) -> str:
    if part in _EXACT_EN:
        return _EXACT_EN[part]
    if part.startswith("Jídlo: "):
        return "Food: " + part[7:]
    if part.startswith("Pití: "):
        return "Drink: " + part[6:]
    if part.startswith("Tankování: "):
        return "Refuelling: " + part[11:]
    if part.startswith("Pronájem: "):
        return "Rental: " + part[10:]
    m = _TDD.match(part)
    if m:
        rest = re.sub(r"^komodita ", "commodity ", m.group(2))
        return ("Buy " if m.group(1) == "Nákup" else "Sell ") + rest
    return part


def localize_label(label: str | None, lang: str | None = None) -> str | None:
    """Česky uložený popisek -> jazyk zobrazení. Ruční a herní texty (názvy kontraktů, předmětů) zůstávají."""
    if not label or (lang or get_lang()) == "cs":
        return label
    m = _ITEMS.match(label)
    if m:
        return f"{m.group(1)} items: " + ", ".join(_one(p) for p in m.group(2).split(", "))
    return _one(label)
