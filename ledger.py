"""Účetní kniha: události z Game.log a telemetrie, párování se změnami zůstatku, kategorie.

Kategorie (balance.category):
    tdd       obchod s komoditami (TDD)
    vehicle   nákup vozidla
    shop      nákup v obchodě (vybavení, jídlo…)
    sell      prodej v obchodě
    contract  kontrakty a odměny
    service   provoz: palivo, munice/protiopatření, oprava, pojistka
    mining    těžba / rafinérie (poplatky za rafinaci, vybavení z obchodů rafinérií)
    other     jiné (jen ručně)
    NULL      nezařazené

Zdroj (balance.source): log = fakticky spárováno s Game.log, derived = odvozeno z telemetrie, manual = ručně.
"""
import re
import time
from itertools import combinations

CATEGORIES = {
    "tdd": "TDD", "vehicle": "Vozidla", "shop": "Nákupy", "sell": "Prodej",
    "contract": "Kontrakty", "service": "Provoz", "mining": "Těžba / rafinérie", "other": "Jiné",
}
MINING_SHOPS = ("refinery",)  # nákupy v obchodech rafinérií -> Těžba / rafinérie
EVENT_CATEGORY = {
    "tdd_buy": "tdd", "tdd_sell": "tdd", "vehicle_buy": "vehicle", "rental": "vehicle", "shop_buy": "shop",
    "shop_sell": "sell", "reward": "contract", "contract_done": "contract",
    "claim": "service", "fuel_up": "service", "cm_up": "service", "repair_up": "service", "asop": "service", "food": "shop",
    "refinery_sell": "mining", "refinery_open": "mining", "refuel_done": "contract",
}
FOOD_WINDOW_S, FOOD_MAX = 10, 2000  # stánek: platba do 10 s od jídla/pití v ruce, max. 2000 aUEC
SALE_GAP_S = 300  # TDD prodeje jedné suroviny na jednom terminálu s mezerami do 5 min = jeden prodej (po bednách)
BUY_TYPES = {"shop_buy", "vehicle_buy", "tdd_buy", "rental"}
CTA_CZ, CTA_REWARD = "VOLÁNÍ DO ZBRANĚ", 500  # kontrakt Call to Arms: 500 aUEC za zabitého kriminálníka
# servis na plošině: palivo, munice a od 5.0 i oprava (dřív zdarma) – platí se po částech, po ~6 s
SERVICE_LABEL = "Servis lodi (palivo / munice / oprava)"
HINT_LABELS = {"claim": "Pojistka (claim)", "fuel_up": SERVICE_LABEL, "cm_up": SERVICE_LABEL, "repair_up": SERVICE_LABEL,
               "asop": "Terminál ASOP (claim / rafinace / pojistka)",  # terminál ASOP i rafinérie načítají seznam lodí
               "refinery_sell": "Rafinérie: prodej", "refinery_open": "Rafinérie: zakázka"}
REFINERY_JOB_S = 300  # platba za zakázku rafinace přichází do 5 min po otevření terminálu (49 s / 3 min 23 s)

MATCH_BEFORE_S = 90     # událost z logu může předcházet změně zůstatku
MATCH_AFTER_S = 20
# Nákup komodity s auto-loadem do lodi stojí víc, než hra zapíše do logu (issue #1: log 1 243 091,
# strženo 1 247 231 = +0,33 %; u nákupu do skladu stanice přirážka není). Jen směrem nahoru.
TDD_BUY_SURCHARGE = 0.01
CONTRACT_PAYOUT_S = 300  # výplata do 5 min po „KONTRAKT DOKONČEN“
FINAL_AFTER_S = 45      # po této době se zkouší odvození / transakce je „nezařazená“


def pretty(item: str | None) -> str:
    return (item or "").replace("_", " ").strip()


def ship_name(item: str | None) -> str:
    """RSI_Constellation_Andromeda_GS -> Constellation Andromeda GS (bez zkratky výrobce)."""
    parts = (item or "").split("_")
    return " ".join(parts[1:] if len(parts) > 1 and parts[0].isupper() and 3 <= len(parts[0]) <= 4 else parts)


def locked(fn):
    """Čtení z databáze pod zámkem: spojení sdílí tray, web i čtení Game.logu (souběh = náhodné chyby sqlite)."""
    import functools

    @functools.wraps(fn)
    def wrap(self, *a, **k):
        with self.lock:
            return fn(self, *a, **k)
    return wrap


class Ledger:
    def __init__(self, store):
        self.store, self.db, self.lock = store, store.db, store.lock
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(balance)")]
        for col in ("category", "label", "note", "source"):
            if col not in cols:
                self.db.execute(f"ALTER TABLE balance ADD COLUMN {col} TEXT")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, ts REAL NOT NULL, env TEXT NOT NULL, type TEXT NOT NULL,
                item TEXT, shop TEXT, kiosk TEXT, qty REAL, amount INTEGER, balance_id INTEGER);
            CREATE UNIQUE INDEX IF NOT EXISTS events_uniq ON events(env, ts, type, item);
            CREATE INDEX IF NOT EXISTS events_env_ts ON events(env, ts);
            CREATE INDEX IF NOT EXISTS events_balance ON events(balance_id);
            CREATE TABLE IF NOT EXISTS names (key TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS writeoffs (
                id INTEGER PRIMARY KEY, ts REAL NOT NULL, env TEXT NOT NULL, guid TEXT NOT NULL, note TEXT, qty REAL);
            CREATE TABLE IF NOT EXISTS refinery_jobs (
                id INTEGER PRIMARY KEY, env TEXT NOT NULL, ts REAL NOT NULL, end_ts REAL NOT NULL,
                balance_id INTEGER, note TEXT, hidden INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS balance_env_cat ON balance(env, category);
            CREATE TABLE IF NOT EXISTS expeditions (
                id INTEGER PRIMARY KEY, name TEXT, start REAL NOT NULL, end REAL, scu REAL,
                hidden INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS expedition_phases (
                id INTEGER PRIMARY KEY, exp_id INTEGER NOT NULL, ts REAL NOT NULL, label TEXT);
            CREATE TABLE IF NOT EXISTS blueprints (
                env TEXT NOT NULL, name TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY (env, name));
            CREATE TABLE IF NOT EXISTS scanned_logs (env TEXT NOT NULL, file TEXT NOT NULL, PRIMARY KEY (env, file));
            CREATE TABLE IF NOT EXISTS bp_notes (key TEXT PRIMARY KEY, text TEXT NOT NULL);
            -- co potvrzený wipe (balance.kind='wipe') smazal; wipe bez řádku tady nemá vliv na blueprinty ani náklad
            CREATE TABLE IF NOT EXISTS wipe_scope (
                balance_id INTEGER PRIMARY KEY, blueprints INTEGER NOT NULL, cargo INTEGER NOT NULL);
        """)
        if "trigger" not in [r[1] for r in self.db.execute("PRAGMA table_info(expeditions)")]:
            self.db.execute("ALTER TABLE expeditions ADD COLUMN trigger TEXT")  # čeká na událost z logu (start = čas nastavení)
        if "qty" not in [r[1] for r in self.db.execute("PRAGMA table_info(writeoffs)")]:
            self.db.execute("ALTER TABLE writeoffs ADD COLUMN qty REAL")  # NULL = celý náklad
        if "manual" not in [r[1] for r in self.db.execute("PRAGMA table_info(blueprints)")]:
            # 1 = přidaný ručně (výchozí blueprinty hra do logu nezapíše); jde smazat, z logu ne
            self.db.execute("ALTER TABLE blueprints ADD COLUMN manual INTEGER NOT NULL DEFAULT 0")
        if "ts_last" not in [r[1] for r in self.db.execute("PRAGMA table_info(blueprints)")]:
            # poslední zisk – po wipu se blueprint získaný znovu počítá do nové epochy (ts = první zisk vůbec)
            self.db.execute("ALTER TABLE blueprints ADD COLUMN ts_last REAL")
            self.db.execute("UPDATE blueprints SET ts_last = ts")
        self.db.commit()

    # ------------------------------------------------------------ blueprinty (HUD „Received Blueprint: …“)
    def add_blueprints(self, env: str, items):
        """items = [(název, ts)]; u opakovaného zisku zůstane nejstarší čas."""
        with self.lock:
            for name, ts in items:
                self.db.execute("INSERT INTO blueprints(env, name, ts) VALUES (?,?,?) "
                                "ON CONFLICT(env, name) DO UPDATE SET ts=MIN(ts, excluded.ts), "
                                "ts_last=MAX(COALESCE(ts_last, ts), excluded.ts), manual=0", (env, name, ts))
            self.db.commit()

    def bp_add_manual(self, env: str, name: str) -> bool:
        """Ručně přidaný blueprint (False = prázdný název nebo už je v seznamu)."""
        name = " ".join(str(name).replace("\xa0", " ").split())[:100]
        if not name:
            return False
        now, w = time.time(), self.wipe_ts(env, "blueprints")
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO blueprints(env, name, ts, ts_last, manual) VALUES (?,?,?,?,1)",
                                  (env, name, now, now))
            if cur.rowcount == 0 and w:  # znám jen z doby před wipem -> do nové epochy
                cur = self.db.execute("UPDATE blueprints SET ts_last=?, manual=1 WHERE env=? AND name=? "
                                      "AND COALESCE(ts_last, ts) < ?", (now, env, name, w))
            self.db.commit()
            return cur.rowcount == 1

    def bp_delete_manual(self, env: str, name: str) -> bool:
        """Smaže jen ručně přidaný blueprint – ty z logu zůstanou. Měl-li historii před wipem, vrátí se tam."""
        w = self.wipe_ts(env, "blueprints")
        with self.lock:
            cur = self.db.execute("UPDATE blueprints SET ts_last=ts, manual=0 WHERE env=? AND name=? AND manual=1 AND ts < ?",
                                  (env, name, w))
            if cur.rowcount == 0:
                cur = self.db.execute("DELETE FROM blueprints WHERE env=? AND name=? AND manual=1", (env, name))
            self.db.commit()
            return cur.rowcount == 1

    # ------------------------------------------------------------ wipe = epocha (nic se nemaže)
    def wipes(self, env: str) -> list:
        """Potvrzené wipy: [{id, ts, blueprints, cargo}] (rozsah = co hráč u wipu zaškrtl)."""
        with self.lock:
            return [{"id": r[0], "ts": r[1], "blueprints": bool(r[2]), "cargo": bool(r[3])} for r in self.db.execute(
                "SELECT b.id, b.ts, COALESCE(s.blueprints, 0), COALESCE(s.cargo, 0) FROM balance b "
                "LEFT JOIN wipe_scope s ON s.balance_id = b.id WHERE b.env=? AND b.kind='wipe' ORDER BY b.ts", (env,))]

    def wipe_ts(self, env: str, scope: str | None = None) -> float:
        """Čas posledního wipu (scope = 'blueprints' / 'cargo': jen wipe, který tohle smazal), jinak 0."""
        return max((w["ts"] for w in self.wipes(env) if scope is None or w[scope]), default=0.0)

    @locked
    def blueprints(self, env: str, before_wipe: bool = False) -> list:
        """[{name, ts, type, manual}] – type = typ předmětu ze hry (assets/item_types.json), jinak None.
        Po wipu jen blueprinty získané (i znovu) od wipu; before_wipe=True = stav před posledním wipem (jen čtení).
        Název „@item_Name…“ (hra neměla text) se přeloží; předpona třídy komponenty z komunitních
        překladů („Civ/1/A Gelid“) zůstane v názvu, typ se hledá bez ní."""
        t = self.item_types()
        types, keys = t.get("types", {}), t.get("keys", {})
        w = self.wipe_ts(env, "blueprints")
        out = []
        rows = self.db.execute("SELECT name, ts, COALESCE(ts_last, ts), manual FROM blueprints WHERE env=?", (env,)).fetchall()
        for name, first, last, manual in rows:
            if before_wipe:
                if first >= w:
                    continue
                ts, manual = first, 0
            elif last < w:
                continue
            else:
                ts = first if first >= w else last  # získaný znovu po wipu: datum z nové epochy
            name = keys.get(name.lower(), name) if name.startswith("@") else name
            bare = re.sub(r"^[A-Za-z]{3,4}/\d/[A-Z]\s+", "", name).lower()
            out.append({"name": name, "ts": ts, "type": types.get(bare), "manual": bool(manual)})
        return sorted(out, key=lambda i: -i["ts"])

    @classmethod
    def bp_catalog(cls) -> list:
        """Všechny vyrobitelné blueprinty ze hry: [{name, cat, type}] (cat = kategorie fabrikátoru)."""
        t = cls.item_types()
        types = t.get("types", {})
        return [{"name": n, "cat": c, "type": types.get(n.lower())} for n, c in t.get("craftable", {}).items()]

    def bp_add_many(self, env: str, names) -> int:
        """Hromadné ruční přidání (z katalogu) – vrátí počet skutečně přidaných."""
        return sum(self.bp_add_manual(env, n) for n in list(names)[:2000])

    @classmethod
    def item_names(cls) -> list:
        """Názvy předmětů ze hry pro našeptávání při ručním přidání blueprintu."""
        return sorted(set(cls.item_types().get("keys", {}).values()), key=str.lower)

    @locked
    def bp_notes(self) -> dict:
        """Poznámky k blueprintům: klíč = název blueprintu, u zbroje „sada varianta“ (řádek mřížky)."""
        return dict(self.db.execute("SELECT key, text FROM bp_notes"))

    def set_bp_note(self, key: str, text: str):
        key, text = key.strip(), text.strip()[:500]
        if not key:
            raise ValueError("key")
        with self.lock:
            if text:
                self.db.execute("INSERT OR REPLACE INTO bp_notes(key, text) VALUES (?,?)", (key, text))
            else:
                self.db.execute("DELETE FROM bp_notes WHERE key=?", (key,))
            self.db.commit()

    @locked
    def scanned_logs(self, env: str) -> set:
        return {r[0] for r in self.db.execute("SELECT file FROM scanned_logs WHERE env=?", (env,))}

    def mark_scanned(self, env: str, files):
        with self.lock:
            self.db.executemany("INSERT OR IGNORE INTO scanned_logs(env, file) VALUES (?,?)", [(env, f) for f in files])
            self.db.commit()

    # ------------------------------------------------------------ zápis
    def add_events(self, env: str, events):
        with self.lock:
            self.db.executemany(
                "INSERT OR IGNORE INTO events(ts, env, type, item, shop, kiosk, qty, amount) VALUES (?,?,?,?,?,?,?,?)",
                [(e["ts"], env, e["type"], e.get("item") or "", e.get("shop"), e.get("kiosk"),
                  e.get("qty"), e.get("amount")) for e in events],
            )
            self.db.commit()

    _commodities = None

    @classmethod
    def commodity_names(cls):
        """Názvy komodit podle GUID (assets/commodities.json ze Star Citizen Wiki API)."""
        if cls._commodities is None:
            import json
            from paths import DATA, RES
            cls._commodities = {}
            for p in (RES / "assets" / "commodities.json", DATA / "commodities.json"):  # vlastní soubor v datech má přednost
                try:
                    cls._commodities.update(json.loads(p.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    pass
        return cls._commodities

    _item_types = None

    @classmethod
    def item_types(cls):
        """Zobrazovaný název předmětu (malými) -> typ ze hry („Shield Generator“…), z global.ini přes item_types.py."""
        if cls._item_types is None:
            import json
            import gamedata
            try:  # obnovený z dat hry po patchi má přednost před dodaným s aplikací
                cls._item_types = json.loads(gamedata.asset("item_types.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cls._item_types = {}
        return cls._item_types

    @locked
    def names(self):
        """Ruční názvy mají přednost před staženými názvy komodit."""
        out = dict(self.commodity_names())
        out.update(self.db.execute("SELECT key, name FROM names"))
        return out

    def set_name(self, key: str, name: str):
        with self.lock:
            if name.strip():
                self.db.execute("INSERT OR REPLACE INTO names VALUES (?, ?)", (key, name.strip()))
            else:
                self.db.execute("DELETE FROM names WHERE key=?", (key,))
            self.db.commit()

    def writeoff(self, env: str, guid: str, note: str | None = None, qty: float | None = None) -> int:
        """Odepíše nevyprodaný náklad dané suroviny jako ztracený – qty SCU (nejstarší první), None = všechno."""
        if qty is not None and qty <= 0:
            raise ValueError("qty")
        with self.lock:
            rid = self.db.execute("INSERT INTO writeoffs(ts, env, guid, note, qty) VALUES (?,?,?,?,?)",
                                  (time.time(), env, guid, note, qty)).lastrowid
            self.db.commit()
            return rid

    def undo_writeoff(self, wid: int):
        with self.lock:
            self.db.execute("DELETE FROM writeoffs WHERE id=?", (wid,))
            self.db.commit()

    # ------------------------------------------------------------ zakázky rafinace (doba se zadává ručně)
    REFINERY_PENDING_S = 6 * 3600  # zaplacená zakázka bez zadané doby se nabízí 6 h
    REFINERY_KEEP_S = 86400        # dokončená zakázka zůstává v kartě 24 h (nebo do skrytí)

    def refinery(self, env: str, now: float | None = None) -> dict:
        """Odpočty zakázek rafinace. Hra dobu zakázky nikam nezapisuje -> platbu najde ledger (Rafinérie: zakázka)
        a hráč k ní opíše dobu z terminálu. pending = zaplacené zakázky, ke kterým ještě doba není."""
        now = now or time.time()
        w = self.wipe_ts(env)  # zakázky z doby před wipem už ve hře nejsou
        with self.lock:
            jobs = self.db.execute(
                "SELECT j.id, j.ts, j.end_ts, j.note, b.diff FROM refinery_jobs j LEFT JOIN balance b ON b.id = j.balance_id "
                "WHERE j.env=? AND j.hidden=0 AND j.end_ts > ? AND j.ts > ? ORDER BY j.end_ts",
                (env, now - self.REFINERY_KEEP_S, w)).fetchall()
            pend = self.db.execute(
                "SELECT b.id, b.ts, b.diff FROM balance b WHERE b.env=? AND b.category='mining' AND b.label=? AND b.ts > ? "
                "AND NOT EXISTS (SELECT 1 FROM refinery_jobs j WHERE j.balance_id = b.id) ORDER BY b.ts",
                (env, HINT_LABELS["refinery_open"], max(now - self.REFINERY_PENDING_S, w))).fetchall()
        return {"jobs": [{"id": r[0], "start": r[1], "end": r[2], "note": r[3] or "", "amount": r[4]} for r in jobs],
                "pending": [{"balance_id": r[0], "ts": r[1], "amount": r[2]} for r in pend]}

    def refinery_add(self, env: str, seconds: float, note: str = "", balance_id: int | None = None) -> int:
        """Nový odpočet. Konec se počítá od teď (doba se opisuje z terminálu jako zbývající čas)."""
        if not 0 < seconds < 30 * 86400:
            raise ValueError("seconds")
        now = time.time()
        with self.lock:
            rid = self.db.execute(
                "INSERT INTO refinery_jobs(env, ts, end_ts, balance_id, note) VALUES (?,?,?,?,?)",
                (env, now, now + seconds, balance_id, (note or "").strip()[:80])).lastrowid
            self.db.commit()
            return rid

    def refinery_skip(self, env: str, balance_id: int):
        """Platbu za zakázku už nenabízet (hráč odpočet nechce)."""
        with self.lock:
            self.db.execute("INSERT INTO refinery_jobs(env, ts, end_ts, balance_id, hidden) VALUES (?,?,?,?,1)",
                            (env, time.time(), time.time(), balance_id))
            self.db.commit()

    def refinery_hide(self, job_id: int):
        with self.lock:
            self.db.execute("UPDATE refinery_jobs SET hidden=1 WHERE id=?", (job_id,))
            self.db.commit()

    # ------------------------------------------------------------ expedice (stopky s fázemi, ručně)
    def expeditions(self, recent: int = 6) -> dict:
        """Běžící expedice + posledních pár dokončených. Fáze končí začátkem další (poslední koncem expedice)."""
        with self.lock:
            rows = self.db.execute(
                "SELECT id, name, start, end, scu, trigger FROM expeditions WHERE hidden=0 AND (end IS NULL OR id IN "
                "(SELECT id FROM expeditions WHERE hidden=0 AND end IS NOT NULL ORDER BY start DESC LIMIT ?)) "
                "ORDER BY start DESC", (recent,)).fetchall()
            out = []
            for r in rows:
                ph = self.db.execute("SELECT ts, label FROM expedition_phases WHERE exp_id=? ORDER BY ts, id",
                                     (r[0],)).fetchall()
                # značky z logu: zaplacené zakázky rafinace během expedice (ledger „Rafinérie: zakázka“)
                mk = self.db.execute("SELECT ts, diff FROM balance WHERE category='mining' AND label=? AND ts BETWEEN ? AND ? "
                                     "ORDER BY ts", (HINT_LABELS["refinery_open"], r[2], r[3] or time.time())).fetchall()
                out.append({"id": r[0], "name": r[1] or "", "start": r[2], "end": r[3], "scu": r[4], "trigger": r[5],
                            "phases": [{"ts": p[0], "label": p[1] or ""} for p in ph],
                            "marks": [{"ts": m[0], "amount": m[1]} for m in mk]})
        return {"active": next((e for e in out if e["end"] is None), None),
                "recent": [e for e in out if e["end"] is not None]}

    @locked
    def _active_expedition(self):
        r = self.db.execute("SELECT id FROM expeditions WHERE end IS NULL AND hidden=0 ORDER BY start DESC LIMIT 1").fetchone()
        return r[0] if r else None

    EXP_TRIGGERS = ("hangar",)  # „Hangar Request Completed“ = povolení ATC (přistání i odlet) -> nastavit až před odletem

    def expedition_start(self, name: str, phase: str = "", trigger: str | None = None) -> int:
        """trigger = None -> běží hned; jinak čeká na první takovou událost z logu (expedition_trigger)."""
        if trigger is not None and trigger not in self.EXP_TRIGGERS:
            raise ValueError(trigger)
        now = time.time()
        with self.lock:
            if self._active_expedition():
                raise ValueError("already running")
            eid = self.db.execute("INSERT INTO expeditions(name, start, trigger) VALUES (?,?,?)",
                                  ((name or "").strip()[:60], now, trigger)).lastrowid
            self.db.execute("INSERT INTO expedition_phases(exp_id, ts, label) VALUES (?,?,?)",
                            (eid, now, (phase or "").strip()[:60]))
            self.db.commit()
            return eid

    def expedition_trigger(self, kind: str | None, ts: float) -> bool:
        """Událost z logu (nebo ruční „začít hned“ s kind=None) odstartuje čekající expedici.
        Jen událost novější než nastavení – při čtení logu od začátku se staré řádky nechytí."""
        with self.lock:
            r = self.db.execute("SELECT id, start FROM expeditions WHERE end IS NULL AND hidden=0 AND trigger IS NOT NULL "
                                "AND (? IS NULL OR trigger=?) ORDER BY start DESC LIMIT 1", (kind, kind)).fetchone()
            if not r or ts < r[1]:
                return False
            self.db.execute("UPDATE expeditions SET start=?, trigger=NULL WHERE id=?", (ts, r[0]))
            self.db.execute("UPDATE expedition_phases SET ts=? WHERE exp_id=?", (ts, r[0]))  # zatím jen první fáze
            self.db.commit()
            return True

    def expedition_phase(self, label: str):
        with self.lock:
            eid = self._active_expedition()
            if not eid or self.db.execute("SELECT trigger FROM expeditions WHERE id=?", (eid,)).fetchone()[0]:
                raise ValueError("no running expedition")
            self.db.execute("INSERT INTO expedition_phases(exp_id, ts, label) VALUES (?,?,?)",
                            (eid, time.time(), (label or "").strip()[:60]))
            self.db.commit()

    def expedition_stop(self, scu: float | None = None):
        with self.lock:
            eid = self._active_expedition()
            if not eid:
                raise ValueError("no expedition")
            self.db.execute("UPDATE expeditions SET end=?, scu=? WHERE id=?", (time.time(), scu, eid))
            self.db.commit()

    def expedition_hide(self, exp_id: int):
        with self.lock:
            self.db.execute("UPDATE expeditions SET hidden=1 WHERE id=?", (exp_id,))
            self.db.commit()

    def set_category(self, row_id: int, category: str | None, label: str | None, note: str | None) -> bool:
        with self.lock:
            if category == "auto":  # vrátit automatice
                self.db.execute("UPDATE events SET balance_id=NULL WHERE balance_id=?", (row_id,))
                self.db.execute("UPDATE balance SET category=NULL, label=NULL, source=NULL, note=? WHERE id=?",
                                (note, row_id))
            else:
                if category is not None and category not in CATEGORIES:
                    return False
                self.db.execute(
                    "UPDATE balance SET category=?, label=COALESCE(?, label), note=?, source='manual' WHERE id=? AND kind='tx'",
                    (category, label, note, row_id))
            self.db.commit()
            return True

    # ------------------------------------------------------------ popisky
    def describe(self, e, names) -> str:
        typ, item, qty = e["type"], e["item"], e["qty"]
        if typ in ("tdd_buy", "tdd_sell"):
            name = names.get(item) or f"komodita {item[:8]}"
            q = f" · {qty:g} SCU" if qty else ""
            return f"{'Nákup' if typ == 'tdd_buy' else 'Prodej'} {name}{q}"
        if typ in ("shop_buy", "shop_sell", "vehicle_buy"):
            name = names.get(item) or pretty(item)
            return name + (f" ×{qty:g}" if qty and qty > 1 else "")
        if typ == "refuel_done":
            return f"Tankování: {item}"
        if typ == "rental":
            return f"Pronájem: {ship_name(item)}" + (f" ({qty:g} d)" if qty else "")
        if typ == "reward":
            return "Odměna"
        if typ == "food":  # Food_burrito_torp_01_ham_a -> Jídlo: burrito torp ham
            kind, _, rest = item.partition("_")
            words = [w for w in rest.split("_") if not w.isdigit() and len(w) > 1]
            return ("Pití: " if kind == "Drink" else "Jídlo: ") + " ".join(words)
        if typ == "contract_done":
            return item
        return HINT_LABELS.get(typ, typ)

    def _label(self, evs, names) -> str:
        if len(evs) == 1:
            return self.describe(evs[0], names)
        parts = []
        for e in evs:
            d = self.describe(e, names)
            if d not in parts:
                parts.append(d)
        return f"{len(evs)} položky: " + ", ".join(parts)

    # ------------------------------------------------------------ párování
    def _events(self, sql, args):
        cols = ("id", "ts", "type", "item", "shop", "kiosk", "qty", "amount")
        return [dict(zip(cols, r)) for r in self.db.execute(sql, args)]

    def _assign(self, tx_id, evs, category, label, source):
        self.db.execute("UPDATE balance SET category=?, label=?, source=? WHERE id=? AND category IS NULL",
                        (category, label, source, tx_id))
        self.db.executemany("UPDATE events SET balance_id=? WHERE id=?", [(tx_id, e["id"]) for e in evs])

    def match(self, now: float | None = None, since: float | None = None):
        """Spáruje nezařazené změny zůstatku s událostmi. Bezpečné volat opakovaně."""
        now = now or time.time()
        since = since if since is not None else now - 6 * 3600
        names = self.names()
        with self.lock:
            txs = self.db.execute(
                "SELECT id, ts, env, diff FROM balance WHERE kind='tx' AND category IS NULL AND ts >= ? ORDER BY ts",
                (since,)).fetchall()
            for tx_id, ts, env, diff in txs:
                tol = max(2, abs(diff) * 0.002)
                evs = self._events(
                    "SELECT id, ts, type, item, shop, kiosk, qty, amount FROM events "
                    "WHERE env=? AND balance_id IS NULL AND amount IS NOT NULL AND ts BETWEEN ? AND ? ORDER BY ts",
                    (env, ts - MATCH_BEFORE_S, ts + MATCH_AFTER_S))
                cands = [(e, -e["amount"] if e["type"] in BUY_TYPES else e["amount"]) for e in evs]
                cands = [c for c in cands if (c[1] < 0) == (diff < 0)]

                def fits(combo):
                    base = sum(c[1] for c in combo)
                    extra = sum(c[1] for c in combo if c[0]["type"] == "tdd_buy") * TDD_BUY_SURCHARGE  # záporné
                    return base + extra - tol <= diff <= base + tol

                pick = None
                singles = [c for c in cands if fits((c,))]
                if singles:
                    pick = [min(singles, key=lambda c: abs(c[0]["ts"] - ts))[0]]
                else:  # několik nákupů/prodejů sloučených do jedné změny zůstatku
                    cs = cands[-10:]
                    for r in range(2, len(cs) + 1):
                        for combo in combinations(cs, r):
                            if fits(combo):
                                pick = [c[0] for c in combo]
                                break
                        if pick:
                            break
                if pick:
                    main = max(pick, key=lambda e: e["amount"])
                    cat = EVENT_CATEGORY[main["type"]]
                    if cat == "shop" and any(k in (main["shop"] or "").lower() for k in MINING_SHOPS):
                        cat = "mining"
                    self._assign(tx_id, pick, cat, self._label(pick, names), "log")
                    continue

                if diff > 0:  # výplata kontraktu – podle času po „KONTRAKT DOKONČEN“
                    c = self._events(
                        "SELECT id, ts, type, item, shop, kiosk, qty, amount FROM events WHERE env=? "
                        "AND type='contract_done' AND balance_id IS NULL AND ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 1",
                        (env, ts - CONTRACT_PAYOUT_S, ts + 10))
                    if c:
                        self._assign(tx_id, c, "contract", c[0]["item"], "log")
                        continue

                if diff < 0 and -diff <= FOOD_MAX and now - ts >= FINAL_AFTER_S:  # stánek s jídlem / pitím
                    f = self._events(
                        "SELECT id, ts, type, item, shop, kiosk, qty, amount FROM events WHERE env=? "
                        "AND type='food' AND balance_id IS NULL AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
                        (env, ts - FOOD_WINDOW_S, ts + FOOD_WINDOW_S, ts))
                    if f:
                        self._assign(tx_id, f, "shop", self.describe(f[0], names), "derived")
                        continue

                if diff > 0 and now - ts >= FINAL_AFTER_S:  # tankovací kontrakt: platba za dotankovanou loď
                    r = self._events(
                        "SELECT id, ts, type, item, shop, kiosk, qty, amount FROM events WHERE env=? "
                        "AND type='refuel_done' AND balance_id IS NULL AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
                        (env, ts - 15, ts + 15, ts))
                    if r:
                        self._assign(tx_id, r, "contract", self.describe(r[0], names), "derived")
                        continue

                if diff > 0 and now - ts >= FINAL_AFTER_S:  # prodej rafinérii (částka v logu není, jen požadavek)
                    r = self._events(
                        "SELECT id, ts, type, item, shop, kiosk, qty, amount FROM events WHERE env=? "
                        "AND type='refinery_sell' AND balance_id IS NULL AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1",
                        (env, ts - 60, ts + 10, ts))
                    if r:
                        self._assign(tx_id, r, "mining", HINT_LABELS["refinery_sell"], "derived")
                        continue

                if diff < 0 and now - ts >= FINAL_AFTER_S:  # odvození z telemetrie / claimu / rafinérie
                    q = ("SELECT id, ts, type, item, shop, kiosk, qty, amount FROM events WHERE env=? "
                         "AND type IN ({}) AND balance_id IS NULL AND ts BETWEEN ? AND ? ORDER BY ABS(ts - ?) LIMIT 1")
                    # pořadí: servis na plošině / claim -> zakázka rafinace (do 5 min po otevření terminálu
                    # rafinérie; terminál zapíše i stejný řádek jako ASOP) -> obecný terminál ASOP
                    h = self._events(q.format("'claim','fuel_up','cm_up','repair_up'"), (env, ts - 180, ts + 30, ts))
                    if h:
                        self._assign(tx_id, h, "service", HINT_LABELS[h[0]["type"]], "derived")
                        continue
                    # servis na plošině se platí po částech (oprava, munice, palivo… po ~6 s), signál z telemetrie je
                    # jeden -> další platby kolem už použitého signálu patří taky k servisu (dřív padaly do ASOP / nic;
                    # servisní panel načítá seznam lodí stejně jako terminál ASOP)
                    sv = self.db.execute(
                        "SELECT type FROM events WHERE env=? AND type IN ('fuel_up','cm_up','repair_up') AND ts BETWEEN ? AND ? "
                        "ORDER BY ABS(ts - ?) LIMIT 1", (env, ts - 60, ts + 60, ts)).fetchone()
                    if sv:
                        self._assign(tx_id, [], "service", HINT_LABELS[sv[0]], "derived")
                        continue
                    r = self._events(q.format("'refinery_open'"), (env, ts - REFINERY_JOB_S, ts + 10, ts))
                    if r:
                        self._assign(tx_id, r, "mining", HINT_LABELS["refinery_open"], "derived")
                        continue
                    h = self._events(q.format("'asop'"), (env, ts - 180, ts + 30, ts))
                    if h:
                        self._assign(tx_id, h, "service", HINT_LABELS["asop"], "derived")
            self.db.commit()

    # ------------------------------------------------------------ čtení
    def kills(self, env: str, since: float = 0, until: float | None = None) -> dict:
        """Orientační počet zabitých NPC: kontrakt „Volání do zbraně“ platí 500 aUEC za každého zabitého
        kriminálníka. Počítá se odměna 500 aUEC, když poslední záznam o tomto kontraktu (max. 12 h zpět) je přijetí.
        Ve všech logách od 11/2026 nepadla taková odměna mimo aktivní kontrakt ani jednou."""
        cta = f"(c.item LIKE '%{CTA_CZ}%' OR c.item LIKE '%CALL TO ARMS%')"
        last_cta = (f"SELECT c.type FROM events c WHERE c.env = r.env AND {cta} AND c.type LIKE 'contract_%' "
                    "AND c.ts <= r.ts AND c.ts > r.ts - 43200 ORDER BY c.ts DESC LIMIT 1")
        with self.lock:
            n = self.db.execute(
                f"SELECT COUNT(*) FROM events r WHERE r.env=? AND r.type='reward' AND r.amount=? "
                f"AND r.ts >= ? AND r.ts <= ? AND ({last_cta}) = 'contract_accept'",
                (env, CTA_REWARD, since, until or 9e12)).fetchone()[0]
            act = self.db.execute(
                f"SELECT c.type FROM events c WHERE c.env=? AND {cta} AND c.type LIKE 'contract_%' "
                "AND c.ts > ? ORDER BY c.ts DESC LIMIT 1", (env, time.time() - 43200)).fetchone()
        return {"count": n, "active": bool(act and act[0] == "contract_accept")}

    def count_events(self, env: str, typ: str, since: float = 0, until: float | None = None) -> int:
        """Počet událostí daného typu (např. death / downed z telemetrie)."""
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM events WHERE env=? AND type=? AND ts >= ? AND ts <= ?",
                                   (env, typ, since, until or 9e12)).fetchone()[0]

    @locked
    def sections(self, env: str, since: float = 0):
        """Součty po sekcích od času `since`."""
        out = {}
        for cat, n, inc, exp in self.db.execute(
            "SELECT COALESCE(category, 'none'), COUNT(*), "
            "COALESCE(SUM(CASE WHEN diff > 0 THEN diff END), 0), COALESCE(SUM(CASE WHEN diff < 0 THEN diff END), 0) "
            "FROM balance WHERE env=? AND kind='tx' AND ts >= ? GROUP BY 1", (env, since)):
            out[cat] = {"count": n, "income": inc, "expense": exp, "net": inc + exp}
        return out

    @staticmethod
    def _group_sales(trades):
        """Seskupí prodeje jedné suroviny na jednom terminálu (mezery do SALE_GAP_S) do jednoho prodeje.

        Při prodeji z beden zapíše hra jen počet a velikost beden, ne kolik v nich bylo – neplná bedna
        vypadá jako plná, jen za méně peněz. Cena za SCU = cena nejdražší (plné) bedny v prodeji; když
        prodej plnou bednu zjevně nemá (jediná nejdražší položka je levnější než dřív na tom terminálu),
        vezme se cena plné bedny z předchozího prodeje. Množství = tržba / cena, nejvýš nominální.
        Doplní do obchodů: qty (odhad), nominal, unit, group, ref_from (čas ceny z historie, jinak None)."""
        open_g, last_ref, groups = {}, {}, []
        for t in trades:
            if t["type"] != "tdd_sell":
                continue
            key = (t["guid"], t["kiosk"])
            g = open_g.get(key)
            if not g or t["ts"] - g[-1]["ts"] > SALE_GAP_S:
                g = open_g[key] = []
                groups.append((key, g))
            g.append(t)
        for key, g in groups:
            units = [t["unit"] for t in g if t["unit"]]
            if not units:
                continue
            ref, ref_from = max(units), None
            full_seen = sum(1 for u in units if u >= ref * 0.995) >= 2 or len(units) == 1 and len(g) == 1 and g[0]["qty"] >= 2
            prev = last_ref.get(key)
            if prev and not full_seen and prev[0] > ref * 1.02 and g[0]["ts"] - prev[1] < 30 * 86400:
                ref, ref_from = prev[0], prev[1]
            else:
                last_ref[key] = (ref, g[-1]["ts"])
            gid = g[0]["id"]
            for t in g:
                t["nominal"] = t["qty"]
                t["qty"] = min(t["qty"], t["amount"] / ref) if t["qty"] else t["amount"] / ref
                t["unit"] = ref
                t["group"] = gid
                t["ref_from"] = ref_from

    def tdd(self, env: str, since: float = 0):
        """Přehled TDD: obchody, suroviny, obchodní cesty (FIFO), trasy, nevyprodaný náklad, ceny."""
        names = self.names()
        spans = self.store.mode_spans(0, time.time() + 1)

        def mode_at(ts):
            for a, b, m in spans:
                if a <= ts < b:
                    return m
            return "default"

        def kname(k):
            return names.get(f"kiosk:{k}") if k else None

        with self.lock:
            # jen obchody spárované se změnou zůstatku = skutečně proběhly
            rows = self.db.execute(
                # nákup sám na změně zůstatku: náklad = skutečně stržená částka (vč. přirážky za auto-load)
                "SELECT e.id, e.ts, e.type, e.item, e.kiosk, e.qty, "
                "CASE WHEN e.type='tdd_buy' AND (SELECT COUNT(*) FROM events x WHERE x.balance_id=e.balance_id)=1 "
                "THEN -(SELECT b.diff FROM balance b WHERE b.id=e.balance_id) ELSE e.amount END FROM events e "
                "WHERE e.env=? AND e.type IN ('tdd_buy','tdd_sell') AND e.balance_id IS NOT NULL ORDER BY e.ts",
                (env,)).fetchall()
            terminals = sorted({n for k, n in self.db.execute("SELECT key, name FROM names WHERE key LIKE 'kiosk:%'")})

        trades = []
        for eid, ts, typ, item, kiosk, qty, amount in rows:
            qty = qty or 0
            trades.append({"id": eid, "ts": ts, "type": typ, "guid": item,
                           "name": names.get(item) or f"komodita {item[:8]}", "kiosk": kiosk,
                           "kiosk_name": kname(kiosk), "qty": qty, "amount": amount,
                           "unit": amount / qty if qty else None, "mode": mode_at(ts)})
        self._group_sales(trades)

        with self.lock:
            wo_rows = self.db.execute("SELECT id, ts, guid, note, qty FROM writeoffs WHERE env=? ORDER BY ts", (env,)).fetchall()
        timeline = [(t["ts"], 0, t) for t in trades] + \
                   [(ts, 1, {"type": "writeoff", "id": wid, "ts": ts, "guid": g, "note": note, "qty": wq})
                    for wid, ts, g, note, wq in wo_rows] + \
                   [(w["ts"], -1, {"type": "wipe"}) for w in self.wipes(env) if w["cargo"]]
        timeline.sort(key=lambda x: (x[0], x[1]))

        # FIFO: nákupy tvoří „loty“, prodeje a odpisy je spotřebovávají. Náklad čeká klidně týdny (sklad).
        lots, trips, losses = {}, [], []
        for _, _, t in timeline:
            if t["type"] == "wipe":  # wipe smazal sklady: starý náklad se nepáruje ani neukazuje jako nevyprodaný
                lots = {}
                continue
            if t["type"] == "tdd_buy":
                lots.setdefault(t["guid"], []).append(
                    {"qty": t["qty"], "unit": t["unit"] or 0, "ts": t["ts"], "kiosk": t["kiosk"], "kiosk_name": t["kiosk_name"]})
                continue
            q = lots.get(t["guid"], [])
            if t["type"] == "writeoff":  # ručně odepsaný (ztracený) náklad – zadané množství nebo vše neprodané
                need = sum(l["qty"] for l in q) if t["qty"] is None else t["qty"]
                qty = cost = 0.0
                while need > 1e-9 and q:  # FIFO: ztratí se nejstarší náklad
                    lot = q[0]
                    take = min(need, lot["qty"])
                    qty += take
                    cost += take * lot["unit"]
                    lot["qty"] -= take
                    need -= take
                    if lot["qty"] <= 1e-9:
                        q.pop(0)
                losses.append({"id": t["id"], "ts": t["ts"], "guid": t["guid"],
                               "name": names.get(t["guid"]) or f"komodita {t['guid'][:8]}",
                               "qty": qty, "cost": round(cost), "note": t["note"]})
                continue
            need, cost, sources, src_kiosks, first_ts = t["qty"], 0.0, [], [], None
            while need > 1e-9 and q:
                lot = q[0]
                take = min(need, lot["qty"])
                cost += take * lot["unit"]
                first_ts = lot["ts"] if first_ts is None else min(first_ts, lot["ts"])
                src = lot["kiosk_name"] or (f"kiosk {lot['kiosk']}" if lot["kiosk"] else "?")
                if src not in sources:
                    sources.append(src)
                    src_kiosks.append({"kiosk": lot["kiosk"], "name": lot["kiosk_name"]})
                lot["qty"] -= take
                need -= take
                if lot["qty"] <= 1e-9:
                    q.pop(0)
            bought = t["qty"] - need
            trips.append({
                "ts": t["ts"], "guid": t["guid"], "name": t["name"], "qty": t["qty"],
                "bought_qty": bought, "unbought_qty": need,  # need > 0 = prodej bez nákupu (těžba, rafinérie, sběr…)
                "cost": round(cost), "revenue": t["amount"], "profit": round(t["amount"] - cost),
                "from": ", ".join(sources) if sources else None, "from_kiosks": src_kiosks,
                "to": t["kiosk_name"] or (f"kiosk {t['kiosk']}" if t["kiosk"] else "?"),
                "to_kiosk": t["kiosk"], "start": first_ts, "duration": (t["ts"] - first_ts) if first_ts else None,
                "mode": t["mode"], "sell_id": t["id"], "group": t.get("group", t["id"]),
                "unit": t["unit"], "ref_from": t.get("ref_from"),
                "parts": [{"ts": t["ts"], "nominal": t.get("nominal", t["qty"]), "qty": t["qty"], "revenue": t["amount"]}],
            })

        # jeden prodej po bednách = jeden řádek (položky zůstanou v „parts“)
        merged = {}
        for tr in trips:
            m = merged.get(tr["group"])
            if not m:
                merged[tr["group"]] = tr
                continue
            for k in ("qty", "bought_qty", "unbought_qty", "cost", "revenue", "profit"):
                m[k] += tr[k]
            for k in tr["from_kiosks"]:
                if k not in m["from_kiosks"]:
                    m["from_kiosks"].append(k)
            m["from"] = ", ".join(k["name"] or (f"kiosk {k['kiosk']}" if k["kiosk"] else "?")
                                  for k in m["from_kiosks"]) or None
            if tr["start"] and (not m["start"] or tr["start"] < m["start"]):
                m["start"] = tr["start"]
            m["ts"] = max(m["ts"], tr["ts"])
            m["duration"] = (m["ts"] - m["start"]) if m["start"] else None
            m["parts"] += tr["parts"]
        trips = list(merged.values())
        for tr in trips:
            tr["estimated"] = any(p["qty"] < (p["nominal"] or 0) * 0.99 for p in tr["parts"]) or bool(tr["ref_from"])

        trips_in = [tr for tr in trips if tr["ts"] >= since]
        trades_in = [t for t in trades if t["ts"] >= since]
        losses_in = [lo for lo in losses if lo["ts"] >= since]

        # suroviny
        com = {}
        for t in trades_in:
            c = com.setdefault(t["guid"], {"guid": t["guid"], "name": t["name"], "buy_qty": 0, "buy_amount": 0,
                                           "sell_qty": 0, "sell_amount": 0, "trades": 0, "last": 0, "profit": 0,
                                           "lost": 0})
            k = "buy" if t["type"] == "tdd_buy" else "sell"
            c[f"{k}_qty"] += t["qty"]
            c[f"{k}_amount"] += t["amount"]
            c["trades"] += 1 if t.get("group", t["id"]) == t["id"] else 0  # prodej po bednách = jeden obchod
            c["last"] = max(c["last"], t["ts"])
        for tr in trips_in:
            if tr["guid"] in com:
                com[tr["guid"]]["profit"] += tr["profit"]
        for lo in losses_in:  # odepsaný náklad = ztráta suroviny
            if lo["guid"] in com:
                com[lo["guid"]]["profit"] -= lo["cost"]
                com[lo["guid"]]["lost"] += lo["cost"]
        for c in com.values():
            c["avg_buy"] = c["buy_amount"] / c["buy_qty"] if c["buy_qty"] else None
            c["avg_sell"] = c["sell_amount"] / c["sell_qty"] if c["sell_qty"] else None

        # trasy (jen cesty s nákupem)
        routes = {}
        for tr in trips_in:
            if not tr["from"]:
                continue
            r = routes.setdefault((tr["from"], tr["to"]), {"from": tr["from"], "to": tr["to"], "trips": 0,
                                                           "qty": 0, "profit": 0, "duration": 0, "goods": set()})
            r["trips"] += 1
            r["qty"] += tr["bought_qty"]
            r["profit"] += tr["profit"]
            r["duration"] += tr["duration"] or 0
            r["goods"].add(tr["name"])
        routes = [dict(r, goods=sorted(r["goods"])) for r in routes.values()]

        # nevyprodaný náklad (po surovinách) – čeká, dokud se neprodá nebo ručně neodepíše
        open_lots = []
        for g, q in lots.items():
            qty = sum(l["qty"] for l in q)
            if qty > 1e-9:
                open_lots.append({"guid": g, "name": names.get(g) or f"komodita {g[:8]}", "qty": qty,
                                  "cost": round(sum(l["qty"] * l["unit"] for l in q)),
                                  "since": min(l["ts"] for l in q)})
        open_lots.sort(key=lambda o: -o["since"])

        return {
            "commodities": sorted(com.values(), key=lambda c: -(c["buy_amount"] + c["sell_amount"])),
            "trips": sorted(trips_in, key=lambda t: -t["ts"]),
            "routes": sorted(routes, key=lambda r: -r["profit"]),
            "open": open_lots,
            "losses": sorted(losses_in, key=lambda lo: -lo["ts"]),
            "prices": [{"ts": t["ts"], "guid": t["guid"], "type": t["type"], "unit": t["unit"], "qty": t["qty"],
                        "kiosk_name": t["kiosk_name"]} for t in trades_in if t["unit"] and t["type"] == "tdd_buy"]
                      + [{"ts": tr["ts"], "guid": tr["guid"], "type": "tdd_sell", "unit": tr["unit"], "qty": tr["qty"],
                          "kiosk_name": None if tr["to"].startswith("kiosk ") else tr["to"], "estimated": tr["estimated"]}
                         for tr in trips_in if tr["unit"]],
            "terminals": terminals,
        }

    @locked
    def unassigned_count(self, env: str, now: float | None = None) -> int:
        now = now or time.time()
        return self.db.execute(
            "SELECT COUNT(*) FROM balance WHERE env=? AND kind='tx' AND category IS NULL AND ts < ?",
            (env, now - FINAL_AFTER_S)).fetchone()[0]

    def rows(self, env: str, section: str = "all", since: float = 0, limit: int = 50, offset: int = 0, q: str = ""):
        where, args = ["env=?", "ts >= ?"], [env, since]
        if section == "none":
            where += ["kind='tx'", "category IS NULL", "ts < ?"]
            args.append(time.time() - FINAL_AFTER_S)
        elif section != "all":
            where += ["kind='tx'", "category=?"]
            args.append(section)
        if q:
            where.append("(label LIKE ? OR note LIKE ?)")
            args += [f"%{q}%", f"%{q}%"]
        w = " AND ".join(where)
        with self.lock:
            total = self.db.execute(f"SELECT COUNT(*) FROM balance WHERE {w}", args).fetchone()[0]
            rows = self.db.execute(
                f"SELECT id, ts, value, diff, kind, category, label, note, source, session_id FROM balance "
                f"WHERE {w} ORDER BY ts DESC, id DESC LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()
            ids = [r[0] for r in rows]
            evs = {}
            if ids:
                ph = ",".join("?" * len(ids))
                for r in self.db.execute(
                        f"SELECT balance_id, type, item, shop, kiosk, qty, amount FROM events "
                        f"WHERE balance_id IN ({ph}) ORDER BY ts", ids):
                    evs.setdefault(r[0], []).append(
                        dict(zip(("type", "item", "shop", "kiosk", "qty", "amount"), r[1:])))
        names = self.names()
        out = []
        for r in rows:
            d = dict(zip(("id", "ts", "value", "diff", "kind", "category", "label", "note", "source", "session"), r))
            d["events"] = evs.get(r[0], [])
            for e in d["events"]:
                e["name"] = names.get(e["item"]) or (pretty(e["item"]) if e["type"] not in ("tdd_buy", "tdd_sell") else None)
                e["kiosk_name"] = names.get(f"kiosk:{e['kiosk']}") if e["kiosk"] else None
            out.append(d)
        return {"total": total, "rows": out}
