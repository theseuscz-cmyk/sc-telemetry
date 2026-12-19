"""Data z dat hry (katalog blueprintů, recepty) – obnova po patchi z hráčova Data.p4k + ruční úpravy receptů.

S aplikací přichází assets/item_types.json a assets/recipes.json z doby vydání. Když CIG v patchi recept nebo
blueprint změní, aplikace si je po patchi přečte sama z Data.p4k v počítači (jen čtení, nic se nestahuje) do
data/hra_data/ – ty mají přednost. Obnova trvá ~15 s a na chvíli spotřebuje hodně paměti, proto jen když hra
neběží. Ruční úpravy receptů (data/recepty_upravy.json) mají přednost před vším; u každé je uložený i recept, ze
kterého hráč vycházel, takže jde poznat, že ho hra mezitím změnila.
"""
import gc
import json
import logging
import threading
import time
from pathlib import Path

from paths import DATA, RES

GAME_DIR = DATA / "hra_data"
META = GAME_DIR / "meta.json"
EDITS = DATA / "recepty_upravy.json"
CHECK_EVERY_S = 300
DEFAULT_LIVE = Path(r"C:\Program Files\Roberts Space Industries\StarCitizen\LIVE")

_lock = threading.Lock()
STATUS = {"state": "idle", "error": None}


def asset(name: str) -> Path:
    """Soubor z dat hry, když ho aplikace už obnovila; jinak ten dodaný s aplikací."""
    own = GAME_DIR / name
    return own if own.exists() else RES / "assets" / name


def meta() -> dict:
    try:
        return json.loads(META.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _signature(p4k: Path) -> str | None:
    try:
        st = p4k.stat()
        return f"{st.st_size}-{int(st.st_mtime)}"
    except OSError:
        return None


def _version(env_dir: Path) -> str | None:
    try:
        return json.loads((env_dir / "build_manifest.id").read_text(encoding="utf-8"))["Data"]["Version"]
    except (OSError, ValueError, KeyError):
        return None


def refresh(env_dir: Path, force: bool = False) -> bool:
    """Přečte katalog a recepty z Data.p4k v `env_dir`. Vrací True, když se něco obnovilo."""
    import item_types
    p4k = Path(env_dir) / "Data.p4k"
    sig = _signature(p4k)
    if not sig:
        return False
    if not force and meta().get("sig") == sig:
        return False
    if not _lock.acquire(blocking=False):
        return False
    try:
        STATUS.update(state="running", error=None)
        t0 = time.time()
        ini = item_types.from_p4k(str(p4k), item_types.INI)
        kv = item_types.parse_ini(ini.decode("utf-8-sig", "replace"))
        del ini
        out = item_types.build(kv)
        dcb = item_types.from_p4k(str(p4k), item_types.DCB_FILE)
        out["craftable"] = item_types.craftable(dcb, kv, out["types"])
        out["types"] = dict(sorted(out["types"].items()))
        recipes = item_types.craftable.recipes
        del dcb, kv
        if not out["craftable"] or not recipes:
            raise ValueError("v datech hry se nenašly žádné blueprinty (změnil se formát?)")
        GAME_DIR.mkdir(parents=True, exist_ok=True)
        for name, obj in (("item_types.json", out), ("recipes.json", recipes)):
            tmp = GAME_DIR / (name + ".tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            tmp.replace(GAME_DIR / name)
        info = {"sig": sig, "ts": time.time(), "version": _version(Path(env_dir)), "env_dir": str(env_dir),
                "blueprints": len(out["craftable"]), "recipes": len(recipes), "seconds": round(time.time() - t0, 1)}
        META.write_text(json.dumps(info), encoding="utf-8")
        from ledger import Ledger
        Ledger._item_types = None  # načíst znovu
        STATUS.update(state="ok")
        logging.info("data hry obnovena: %s", info)
        return True
    except Exception as e:  # noqa: BLE001  (selhání = zůstanou předchozí data)
        STATUS.update(state="error", error=repr(e)[:300])
        logging.exception("obnova dat hry")
        return False
    finally:
        item_types.craftable.recipes = {}
        gc.collect()
        _lock.release()


def _game_dir() -> Path | None:
    try:
        d = Path(json.loads((DATA / "posledni_hra.json").read_text(encoding="utf-8"))["dir"])
        if (d / "Data.p4k").exists():
            return d
    except (OSError, ValueError, KeyError):
        pass
    return DEFAULT_LIVE if (DEFAULT_LIVE / "Data.p4k").exists() else None


def watch(game_running):
    """Vlákno: po patchi (změna Data.p4k) obnoví data, až hra neběží. `game_running()` -> bool."""
    def loop():
        time.sleep(60)
        while True:
            try:
                d = _game_dir()
                if d and not game_running() and _signature(d / "Data.p4k") != meta().get("sig"):
                    # launcher může Data.p4k zrovna zapisovat -> počkat, až se 2 min nemění
                    s1 = _signature(d / "Data.p4k")
                    time.sleep(120)
                    if s1 == _signature(d / "Data.p4k") and not game_running():
                        refresh(d)
            except Exception:  # noqa: BLE001
                logging.exception("hlídání dat hry")
            time.sleep(CHECK_EVERY_S)
    threading.Thread(target=loop, daemon=True, name="gamedata").start()


# ---------------------------------------------------------------- recepty + ruční úpravy
_edit_lock = threading.Lock()


def _load_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def recipes() -> dict:
    """Recepty pro stránku: ze hry + ruční úpravy (příznak edited; game_changed = hra recept od úpravy změnila)."""
    base = _load_json(asset("recipes.json"))
    for name, e in _load_json(EDITS).items():
        r = dict(e["recipe"])
        r["edited"] = True
        if name in base and e.get("base") is not None and e["base"] != base[name]:
            r["game_changed"] = True
        r["game"] = base.get(name)
        base[name] = r
    return base


def _clean_recipe(r: dict) -> dict:
    """Jen známá pole, rozumné hodnoty (ručně zadané z webu)."""
    slots = []
    for s in (r.get("slots") or [])[:20]:
        if s.get("choose"):
            slots.append({"n": "", "choose": int(s["choose"]), "of": int(s.get("of", 0))})
            continue
        opts = []
        for o in (s.get("opts") or [])[:6]:
            q = max(0, min(1000, int(o.get("q") or 0)))
            if str(o.get("r") or "").strip():
                opts.append({"r": str(o["r"]).strip()[:60], "scu": max(0.0, min(1000.0, float(o.get("scu") or 0))), "q": q})
            elif str(o.get("i") or "").strip():
                opts.append({"i": str(o["i"]).strip()[:60], "qty": max(0, min(1000, int(o.get("qty") or 0))), "q": q})
        if opts:
            slots.append({"n": str(s.get("n") or "").strip()[:40], "opts": opts, "need": int(s.get("need") or 1),
                          "mods": s.get("mods") if isinstance(s.get("mods"), list) else []})
    return {"t": max(0, min(864000, int(r.get("t") or 0))), "slots": slots}


def save_edit(name: str, recipe: dict | None) -> bool:
    """Uloží ruční úpravu receptu (None = vrátit podle hry)."""
    name = str(name or "").strip()[:120]
    if not name:
        return False
    with _edit_lock:
        edits = _load_json(EDITS)
        if recipe is None:
            edits.pop(name, None)
        else:
            clean = _clean_recipe(recipe)
            if not clean["slots"]:
                return False
            edits[name] = {"recipe": clean, "base": _load_json(asset("recipes.json")).get(name), "ts": time.time()}
        EDITS.parent.mkdir(parents=True, exist_ok=True)
        tmp = EDITS.with_suffix(".tmp")
        tmp.write_text(json.dumps(edits, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(EDITS)
    return True


def status() -> dict:
    m = meta()
    return {"state": STATUS["state"], "error": STATUS["error"], "version": m.get("version"), "ts": m.get("ts"),
            "source": "game" if (GAME_DIR / "recipes.json").exists() else "app",
            "edits": len(_load_json(EDITS))}
