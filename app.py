"""SC Telemetry – sledování aUEC zůstatku s lokální webovou stránkou.

Spuštění:
    .venv\\Scripts\\python app.py            # připojí se ke hře na 127.0.0.1:2942
    .venv\\Scripts\\python app.py --mock     # testovací režim bez hry (falešný gRPC server)

Stránka: http://localhost:8765

Typy záznamů v tabulce `balance.kind`:
    tx         běžná změna zůstatku (nákup, prodej…) – počítá se do bilance
    sync       první hodnota po připojení ke hře – jen srovná zůstatek, do bilance se nepočítá
    wipe       potvrzený wipe – do bilance se nepočítá
    wipe?tx    podezření na wipe z běžné změny (jen starší záznamy – od 0.13 se hlídá jen při připojení)
    wipe?sync  podezření na wipe, čeká na potvrzení (ze synchronizace)
"""
import argparse
import html
import json
import logging
import re
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from paths import DATA, RES as ROOT  # noqa: E402  (ROOT = soubory aplikace, DATA = uživatelská data)
sys.path.insert(0, str(ROOT / "gen"))

import grpc  # noqa: E402
import i18n  # noqa: E402
from i18n import T  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2  # noqa: E402
import reporter  # noqa: E402

HOUR = 3600
WIPE_MAX = 25_000          # zůstatek po wipe ~ startovní kredit
WIPE_MIN_DROP = 50_000     # a zároveň musel spadnout aspoň o tolik
SESSION_MERGE_S = 15 * 60  # opětovné připojení do 15 min = stejné sezení (pád hry apod.)
DEBOUNCE_S = 2.0           # nová hodnota se uloží, až vydrží aspoň takhle dlouho
HEARTBEAT_S = 30           # jak často se prodlužuje konec běžícího sezení
_GE = types_pb2.GameEvent
# sražení na zem; smrt telemetrie spolehlivě neposílá (27.11. nepřišla) -> bere se z Game.log (logwatch.CORPSE)
DEATH_EVENTS = {_GE.GAME_EVENT_TYPE_ACTOR_DOWNED: "downed"}


# ---------------------------------------------------------------- prostředí hry
def detect_env() -> tuple[str, str] | None:
    """Najde běžící StarCitizen.exe a vrátí (název složky prostředí, cesta ke složce), např. ("LIVE", "C:/.../LIVE")."""
    import ctypes
    import ctypes.wintypes as w

    k = ctypes.windll.kernel32

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD),
                    ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.OpenProcess.restype = ctypes.c_void_p
    snap = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return None
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(pe)
        ok = k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(pe))
        while ok:
            if pe.szExeFile.lower() == "starcitizen.exe":
                h = k.OpenProcess(0x1000, False, pe.th32ProcessID)  # PROCESS_QUERY_LIMITED_INFORMATION
                if h:
                    try:
                        buf = ctypes.create_unicode_buffer(1024)
                        size = w.DWORD(len(buf))
                        if k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(size)):
                            # ...\StarCitizen\LIVE\Bin64\StarCitizen.exe -> LIVE
                            d = Path(buf.value).parent.parent
                            return d.name.upper(), str(d)
                    finally:
                        k.CloseHandle(ctypes.c_void_p(h))
            ok = k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(pe))
    finally:
        k.CloseHandle(ctypes.c_void_p(snap))
    return None


# ---------------------------------------------------------------- heslo telemetrie (od 5.0)
# Hra chce u každého volání metadata „authorization: Bearer <heslo>“. Heslo hráč vidí ve hře (Options -> Comms, FOIP,
# VR & Head Tracking -> Game Telemetry Passphrase). Apka ho nikdy nevrací přes svoje API ani ho nikam neposílá.
PASS_FILE = DATA / "telemetrie.json"
_pass_lock = threading.Lock()


def valid_passphrase(p: str) -> bool:
    return 0 < len(p) <= 128 and p == p.strip() and all(32 <= ord(c) <= 126 for c in p)  # tisknutelné ASCII (dokumentace)


def load_saved_passphrase() -> str | None:
    try:
        p = str(json.loads(PASS_FILE.read_text(encoding="utf-8")).get("passphrase") or "")
        return p if valid_passphrase(p) else None
    except (OSError, ValueError, AttributeError):
        return None


def save_passphrase(p: str | None) -> bool:
    """Uloží heslo zadané hráčem do data/ (None = smazat)."""
    with _pass_lock:
        if p is None:
            PASS_FILE.unlink(missing_ok=True)
            return True
        p = p.strip()
        if not valid_passphrase(p):
            return False
        PASS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PASS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"passphrase": p}), encoding="utf-8")
        tmp.replace(PASS_FILE)
        return True


def game_passphrases(env_dir: str | None) -> list[tuple[str, str]]:
    """Heslo, které hráč nastavil přímo ve hře: [(zdroj, heslo)]. Jen čtení – do souborů hry nic nezapisujeme.
    user.cfg: server.game.telemetry.passphrase = …  (dokumentace CIG)
    attributes.xml profilu: atribut s „TelemetryPassphrase“ v názvu (název podle exe 5.0 – ověřit na živé hře)."""
    if not env_dir:
        return []
    out = []
    try:
        for line in (Path(env_dir) / "user.cfg").read_text(encoding="utf-8", errors="replace").splitlines():
            # komentář za hodnotou („… = Heslo   ; poznámka“, jako v dokumentaci CIG) do hesla nepatří
            m = re.match(r"\s*server\.game\.telemetry\.passphrase\s*=?\s*(.*?)(?:\s+;.*)?\s*$", line)
            if m and valid_passphrase(m.group(1)):
                out.append(("user.cfg", m.group(1)))
    except OSError:
        pass
    try:
        attrs = (Path(env_dir) / "user" / "client" / "0" / "Profiles" / "default" / "attributes.xml").read_text(
            encoding="utf-8", errors="replace")
        for name, val in re.findall(r'<Attr name="([A-Za-z]*TelemetryPassphrase)" value="([^"]*)"', attrs):
            val = html.unescape(val)
            if valid_passphrase(val):
                out.append(("profil hry", val))
    except OSError:
        pass
    return out


# ---------------------------------------------------------------- úložiště
def locked(fn):
    """Čtení z databáze pod zámkem: spojení sdílí tray, web i čtení Game.logu (souběh = náhodné chyby sqlite)."""
    import functools

    @functools.wraps(fn)
    def wrap(self, *a, **k):
        with self.lock:
            return fn(self, *a, **k)
    return wrap


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.RLock()
        cols = [r[1] for r in self.db.execute("PRAGMA table_info(balance)")]
        if cols and "kind" not in cols:  # stará verze databáze – odložit stranou
            self.db.execute("ALTER TABLE balance RENAME TO balance_v1")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY, env TEXT NOT NULL,
                start_ts REAL NOT NULL, end_ts REAL NOT NULL,
                start_value INTEGER NOT NULL, end_value INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS balance (
                id INTEGER PRIMARY KEY, ts REAL NOT NULL, env TEXT NOT NULL, session_id INTEGER,
                value INTEGER NOT NULL, diff INTEGER NOT NULL, kind TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS balance_env_ts ON balance(env, ts);
            CREATE INDEX IF NOT EXISTS balance_session ON balance(session_id);
            CREATE INDEX IF NOT EXISTS sessions_env ON sessions(env, start_ts);
        """)
        self.db.commit()
        self.db.execute("CREATE TABLE IF NOT EXISTS modes (ts REAL NOT NULL, mode TEXT NOT NULL)")
        # čas sezení, kdy se nehrálo (hlavní menu, výpadek hry do 15 min) – délka sezení = konec − začátek − pauza
        if "pause_s" not in [r[1] for r in self.db.execute("PRAGMA table_info(sessions)")]:
            self.db.execute("ALTER TABLE sessions ADD COLUMN pause_s REAL NOT NULL DEFAULT 0")
        self.db.commit()
        import ledger
        self.ledger = ledger.Ledger(self)

    # -- styl hry (časová osa: od kdy platí který mód)
    @locked
    def mode(self) -> str:
        r = self.db.execute("SELECT mode FROM modes ORDER BY ts DESC LIMIT 1").fetchone()
        return r[0] if r else "default"

    def set_mode(self, mode: str) -> bool:
        if mode != "default" and not any(s["id"] == mode for s in load_styles()):
            return False
        with self.lock:
            if mode != self.mode():
                self.db.execute("INSERT INTO modes VALUES (?, ?)", (time.time(), mode))
                self.db.commit()
        return True

    @locked
    def mode_spans(self, since: float, until: float):
        """[[od, do, mód], ...] pro interval – na podbarvení grafu."""
        rows = self.db.execute("SELECT ts, mode FROM modes ORDER BY ts").fetchall()
        spans, cur_mode, cur_from = [], "default", since
        for ts, mode in rows:
            if ts <= since:
                cur_mode = mode
                continue
            if ts >= until:
                break
            spans.append([cur_from, ts, cur_mode])
            cur_mode, cur_from = mode, ts
        spans.append([cur_from, until, cur_mode])
        return [sp for sp in spans if sp[1] > sp[0]]

    def play_rate(self, env: str, window_s: float = 3600) -> dict:
        """Tempo za posledních `window_s` sekund HRANÍ (jde zpět přes sezení, pauzy mezi nimi se přeskakují)."""
        with self.lock:
            sess = self.db.execute("SELECT start_ts, end_ts, pause_s FROM sessions WHERE env=? ORDER BY start_ts DESC",
                                   (env,)).fetchall()
            secs, net = 0.0, 0
            for s, e, pause in sess:  # živé sezení: end_ts drží heartbeat
                e = max(e or s, s)
                play = max(0.0, 1 - (pause or 0) / (e - s)) if e > s else 1.0  # podíl hraní (bez menu), přibližně
                lo = max(s, e - (window_s - secs) / max(play, 0.05))
                if e > lo:
                    secs += (e - lo) * play
                    net += self.db.execute("SELECT COALESCE(SUM(diff), 0) FROM balance WHERE env=? AND kind='tx' "
                                           "AND ts >= ? AND ts <= ?", (env, lo, e + 60)).fetchone()[0]
                if secs >= window_s - 1:
                    break
        return {"net": net, "secs": round(secs)}

    # -- zápis
    @locked
    def last_value(self, env: str):
        r = self.db.execute(
            "SELECT value FROM balance WHERE env=? ORDER BY ts DESC, id DESC LIMIT 1", (env,)
        ).fetchone()
        return r[0] if r else None

    @staticmethod
    def looks_like_wipe(prev, value) -> bool:
        return prev is not None and value <= WIPE_MAX and prev - value >= WIPE_MIN_DROP

    def _insert(self, ts, env, sid, value, diff, kind):
        self.db.execute(
            "INSERT INTO balance(ts, env, session_id, value, diff, kind) VALUES (?,?,?,?,?,?)",
            (ts, env, sid, value, diff, kind),
        )

    def _touch(self, sid, ts, value=None):
        self.db.execute(
            "UPDATE sessions SET end_ts=MAX(end_ts, ?), end_value=COALESCE(?, end_value) WHERE id=?",
            (ts, value, sid),
        )

    def begin_session(self, env: str, value: int, ts: float | None = None) -> int:
        """První stabilní hodnota po připojení ke hře: založí (nebo naváže) sezení a uloží synchronizaci."""
        ts = ts or time.time()
        with self.lock:
            last = self.db.execute(
                "SELECT id, end_ts FROM sessions WHERE env=? ORDER BY end_ts DESC LIMIT 1", (env,)
            ).fetchone()
            if last and ts - last[1] <= SESSION_MERGE_S:
                sid = last[0]  # navázání po výpadku – mezera se nepočítá jako hraní
                self.db.execute("UPDATE sessions SET pause_s = pause_s + ? WHERE id=?", (max(0.0, ts - last[1]), sid))
            else:
                sid = self.db.execute(
                    "INSERT INTO sessions(env, start_ts, end_ts, start_value, end_value) VALUES (?,?,?,?,?)",
                    (env, ts, ts, value, value),
                ).lastrowid
            prev = self.last_value(env)
            if prev != value:
                diff = value - prev if prev is not None else 0
                self._insert(ts, env, sid, value, diff, "wipe?sync" if self.looks_like_wipe(prev, value) else "sync")
            self._touch(sid, ts, value)
            self.db.commit()
            return sid

    def record(self, env: str, sid: int, value: int, ts: float | None = None):
        """Změna zůstatku během sezení."""
        ts = ts or time.time()
        with self.lock:
            prev = self.last_value(env)
            if prev != value:
                if prev is None:
                    kind, diff = "sync", 0
                else:
                    # během hraní se na wipe neptáme: wipe přijde s patchem, tedy mezi sezeními (begin_session).
                    # Propad skoro na nulu uprostřed hraní je nákup (Taurus + Ursa ;)
                    diff, kind = value - prev, "tx"
                self._insert(ts, env, sid, value, diff, kind)
            self._touch(sid, ts, value)
            self.db.commit()

    def touch(self, sid: int, ts: float | None = None, pause: float = 0):
        with self.lock:
            self._touch(sid, ts or time.time())
            if pause > 0:
                self.db.execute("UPDATE sessions SET pause_s = pause_s + ? WHERE id=?", (pause, sid))
            self.db.commit()

    def resolve_wipe(self, row_id: int, is_wipe: bool, blueprints: bool = True, cargo: bool = True) -> bool:
        """Ano = wipe (+ co smazal: blueprinty / náklad ve skladech -> od teď nová epocha, starší data zůstanou
        k prohlížení). Ne = zpět na tx / sync. Ne u už potvrzeného wipu = zrušit wipe (-> sync)."""
        with self.lock:
            r = self.db.execute("SELECT kind FROM balance WHERE id=?", (row_id,)).fetchone()
            if not r or not (r[0].startswith("wipe?") or (r[0] == "wipe" and not is_wipe)):
                return False
            new = "wipe" if is_wipe else "sync" if r[0] == "wipe" else r[0].split("?", 1)[1]
            self.db.execute("UPDATE balance SET kind=? WHERE id=?", (new, row_id))
            if is_wipe:
                self.db.execute("INSERT OR REPLACE INTO wipe_scope(balance_id, blueprints, cargo) VALUES (?,?,?)",
                                (row_id, int(blueprints), int(cargo)))
            else:
                self.db.execute("DELETE FROM wipe_scope WHERE balance_id=?", (row_id,))
            self.db.commit()
            return True

    # -- čtení
    @locked
    def envs(self):
        found = [r[0] for r in self.db.execute("SELECT DISTINCT env FROM balance")]
        return sorted(found, key=lambda e: (e != "LIVE", e))  # LIVE vždy první

    def snapshot(self, env: str, range_s: float | None, live_sid: int | None = None):
        now = time.time()
        with self.lock:
            q = self.db.execute
            cur = self.last_value(env)
            first_ts = q("SELECT MIN(ts) FROM balance WHERE env=?", (env,)).fetchone()[0]

            # bilance za poslední hodinu = součet skutečných transakcí (bez synchronizací a wipe)
            delta_1h = window_s = None
            if cur is not None:
                delta_1h = q("SELECT COALESCE(SUM(diff), 0) FROM balance WHERE env=? AND kind='tx' AND ts > ?",
                             (env, now - HOUR)).fetchone()[0]
                window_s = min(HOUR, now - first_ts)

            # průběh zůstatku pro graf – jen čas, kdy hra běžela (sezení); rozsah = herní čas
            online = []
            for sid_, a, b in q("SELECT id, start_ts, end_ts FROM sessions WHERE env=? ORDER BY start_ts DESC",
                                (env,)):
                b = now if sid_ == live_sid else b
                if range_s:
                    left = range_s - sum(y - x for x, y in online)
                    if left <= 0:
                        break
                    a = max(a, b - left)
                online.append([a, b])
            online.reverse()
            since = online[0][0] if range_s and online else (now - range_s if range_s else 0)
            rows = q("SELECT ts, value FROM balance WHERE env=? AND ts >= ? ORDER BY ts, id",
                     (env, since)).fetchall()
            prev = q("SELECT ts, value FROM balance WHERE env=? AND ts < ? ORDER BY ts DESC, id DESC LIMIT 1",
                     (env, since)).fetchone() if range_s else None
            series = ([[since, prev[1]]] if prev else []) + [list(r) for r in rows]

            # bilance po hodinách (posledních 24)
            top = (int(now) // HOUR) * HOUR
            hourly = [list(r) for r in q(
                "SELECT CAST(ts / 3600 AS INTEGER) * 3600 AS h, SUM(diff) FROM balance "
                "WHERE env=? AND kind='tx' AND ts >= ? GROUP BY h ORDER BY h",
                (env, top - 23 * HOUR))]

            # herní sezení (posledních 30)
            sessions = [
                {"id": r[0], "start": r[1], "end": r[2], "start_value": r[3], "end_value": r[4],
                 "income": r[5], "expense": r[6], "net": r[5] + r[6], "tx": r[7], "wipe": bool(r[8]),
                 "live": r[0] == live_sid, "play": max(0.0, r[2] - r[1] - r[9])}
                for r in q("""
                    SELECT s.id, s.start_ts, s.end_ts, s.start_value, s.end_value,
                           COALESCE(SUM(CASE WHEN b.kind='tx' AND b.diff > 0 THEN b.diff END), 0),
                           COALESCE(SUM(CASE WHEN b.kind='tx' AND b.diff < 0 THEN b.diff END), 0),
                           COUNT(CASE WHEN b.kind='tx' THEN 1 END),
                           MAX(CASE WHEN b.kind='wipe' THEN 1 ELSE 0 END), s.pause_s
                    FROM sessions s LEFT JOIN balance b ON b.session_id = s.id
                    WHERE s.env=? GROUP BY s.id ORDER BY s.start_ts DESC LIMIT 30""", (env,))
            ]

            # podíl stylů hry v sezení (sekundy podle časové osy stylů; pauzy v menu se nerozlišují)
            for s in sessions:
                share = {}
                for a, b, m in self.mode_spans(s["start"], now if s["live"] else s["end"]):
                    share[m] = share.get(m, 0) + (b - a)
                s["styles"] = sorted(([m, round(v)] for m, v in share.items() if v >= 1), key=lambda x: -x[1])

            # rekordy: nejlepší aUEC/h ze všech sezení (aspoň hodina hraní, ať nevyhraje krátké sezení
            # s jedním prodejem) a nejvyšší zůstatek od posledního wipe
            best = None
            for sid_, a, b, ps, net in q("""
                    SELECT s.id, s.start_ts, s.end_ts, s.pause_s,
                           COALESCE(SUM(CASE WHEN b.kind='tx' THEN b.diff END), 0)
                    FROM sessions s LEFT JOIN balance b ON b.session_id = s.id
                    WHERE s.env=? GROUP BY s.id""", (env,)):
                play = max(0.0, (now if sid_ == live_sid else b) - a - (ps or 0))
                if play >= HOUR:
                    ph = net / (play / HOUR)
                    if not best or ph > best["per_hour"]:
                        best = {"per_hour": round(ph), "start": a, "play": play, "net": net}
            wipe_ts = q("SELECT MAX(ts) FROM balance WHERE env=? AND kind='wipe'", (env,)).fetchone()[0] or 0
            pk = q("SELECT value, ts FROM balance WHERE env=? AND ts >= ? AND value IS NOT NULL "
                   "ORDER BY value DESC, ts LIMIT 1", (env, wipe_ts)).fetchone()
            records = {"best_session": best, "peak": {"value": pk[0], "ts": pk[1]} if pk else None}

            recent = [list(r) for r in q(
                "SELECT id, ts, value, diff, kind FROM balance WHERE env=? ORDER BY ts DESC, id DESC LIMIT 10",
                (env,))]
            pending = [list(r) for r in q(  # ze všech prostředí – ať ti neuteče wipe na PTU
                "SELECT id, ts, value, diff, env FROM balance WHERE kind LIKE 'wipe?%' ORDER BY ts")]

        return {
            "now": now, "env": env, "current": cur,
            "delta_1h": delta_1h, "delta_1h_window_s": window_s,
            "series": series, "online": online, "since": since, "hourly": hourly, "sessions": sessions,
            "recent": recent, "pending_wipes": pending, "records": records,
        }


# ---------------------------------------------------------------- sběr z hry
class Hints:
    """Odvozené události z telemetrie: natankování, doplnění protiopatření a oprava trupu (jen na zemi)."""

    def __init__(self):
        self.fuel = {}   # (loď, druh) -> poslední hodnota
        self.cm = {}     # loď -> počet protiopatření
        self.hull = {}   # loď -> zdraví trupu 0–1 (oprava na plošině je od 5.0 placená)
        self.last = {}   # typ -> čas posledního hintu

    def _emit(self, typ, now, item):
        if now - self.last.get(typ, 0) < 20:
            return []
        self.last[typ] = now
        return [{"ts": now, "type": typ, "item": item, "amount": None}]

    def feed(self, resp, now, off=frozenset()):
        """off = funkce, které kontrola schématu vypnula ("fuel", "cm")."""
        out = []
        if not resp.HasField("vehicle") or not resp.vehicle.HasField("state"):
            return out
        st = resp.vehicle.state
        ship = st.name or st.class_name
        landed = st.HasField("flight") and st.flight.state.is_landed
        if st.HasField("flight") and "fuel" not in off:
            ins = st.flight.instruments
            try:  # 5.0: quantum_fuel je optional (loď bez QT ho neposílá); 4.10 schéma HasField nezná
                has_qt = ins.HasField("quantum_fuel")
            except ValueError:
                has_qt = True
            for kind, val in (("hydrogen", ins.hydrogen_fuel), ("quantum", ins.quantum_fuel if has_qt else None)):
                if val is None:
                    continue
                prev = self.fuel.get((ship, kind))
                self.fuel[(ship, kind)] = val
                if landed and prev is not None and val > prev + max(0.01, abs(prev) * 0.02):
                    out += self._emit("fuel_up", now, f"{kind} {ship}")
        if resp.HasField("weapons") and "cm" not in off:
            total = sum(c.amount for c in resp.weapons.countermeasures)
            prev = self.cm.get(ship)
            self.cm[ship] = total
            if landed and prev is not None and total > prev:
                out += self._emit("cm_up", now, ship)
        if st.health > 0:  # 0 = hra hodnotu neposlala
            prev = self.hull.get(ship)
            self.hull[ship] = st.health
            if landed and prev is not None and st.health > prev + 0.005:
                out += self._emit("repair_up", now, ship)
        return out


class Collector(threading.Thread):
    def __init__(self, store: Store, target: str, env_override: tuple[str, str] | None = None):
        super().__init__(daemon=True)
        self.store, self.target, self.env_override = store, target, env_override
        self.env_dir = None  # složka prostředí (kvůli Game.log)
        self.status = "odpojeno"
        self.error = None
        self.last_frame = None
        self.env = None   # prostředí aktuálně připojené hry
        self.sid = None   # id běžícího sezení
        self.schema = None  # výsledek kontroly schématu (None = probíhá)
        self.game_env = None    # běžící StarCitizen.exe (LIVE/PTU…), i když telemetrie neodpovídá
        self.game_since = None  # od kdy tak běží
        self.game_dir = None    # jeho složka (kvůli heslu v user.cfg / profilu)
        self.logwatch = None
        # heslo: None = neřešeno (hra neposlouchá) | ok | missing | wrong | no_pass (hra heslo ještě nemá) | throttled
        self.auth = None
        self.auth_source = None  # odkud je heslo, se kterým se povedlo připojit (app / user.cfg / profil hry)
        self._pass_i = 0         # kolikátého kandidáta na heslo zkoušet
        self.wake = threading.Event()  # nové heslo z webu -> zkusit hned, nečekat 5 s
        self.in_menu = False  # nastavuje logwatch podle Game.log (gamerules ≠ SC_Default = menu / Arena Commander)

    def off(self) -> frozenset:
        """Funkce, které nesedí se schématem hry -> vypnuté."""
        feats = (self.schema or {}).get("features", {})
        return frozenset(k for k, f in feats.items() if f["status"] == "broken")

    def _check_schema(self, env_dir):
        import schema_check
        exe = Path(env_dir) / "Bin64" / "StarCitizen.exe" if env_dir else None
        if exe is None:
            self.schema = {"status": "unknown", "features": {}, "error": "neznámá složka hry"}
            return
        self.schema = schema_check.check_exe(exe, DATA / "schema_check.json")

    @property
    def live(self) -> bool:
        return self.last_frame is not None and time.time() - self.last_frame < 5

    def passphrases(self) -> list[tuple[str, str]]:
        """Kandidáti na heslo v pořadí: zadané v apce, pak z nastavení hry. Bez duplicit."""
        out, seen = [], set()
        saved = load_saved_passphrase()
        for src, p in ([("app", saved)] if saved else []) + game_passphrases(self.game_dir or self.env_dir):
            if p not in seen:
                seen.add(p)
                out.append((src, p))
        return out

    def _stream(self, cand: tuple[str, str] | None):
        committed = None   # poslední uložená hodnota v tomto připojení
        pending = None     # (hodnota, od kdy) – čeká na ustálení
        last_beat = 0.0
        last_death = {}
        with grpc.insecure_channel(self.target) as ch:
            stub = api_pb2_grpc.GameTelemetryServiceStub(ch)
            md = (("authorization", f"Bearer {cand[1]}"),) if cand else None
            for resp in stub.TelemetryStream(api_pb2.TelemetryStreamRequest(), metadata=md):
                now = time.time()
                if self.status != "připojeno":
                    self.status, self.error = "připojeno", None
                    self.auth, self.auth_source = "ok", cand[0] if cand else None
                    found = self.env_override or detect_env()
                    self.env, self.env_dir = found if found else ("NEZNÁMÉ", None)
                    if found and not self.env_override:
                        remember_game(*found)
                    hints = Hints()
                    self.schema = None
                    threading.Thread(target=self._check_schema, args=(self.env_dir,), daemon=True).start()
                self.last_frame = now
                try:
                    reporter.TIMELINE.feed(resp, now)  # časová osa pro Issue Reporter (jen v paměti)
                except Exception:  # noqa: BLE001
                    logging.exception("timeline")
                if self.schema is None:  # kontrola schématu ještě běží (≈1 s) – počkat, ať nic nezapíšu naslepo
                    continue
                off = self.off()
                for h in hints.feed(resp, now, off):
                    self.store.ledger.add_events(self.env, [h])
                if resp.HasField("events") and "deaths" not in off:
                    for ev in resp.events.events:
                        typ = DEATH_EVENTS.get(ev.type)
                        # pojistka: kdyby hra stejnou událost posílala ve víc snímcích, počítá se jednou za 30 s
                        if typ and now - last_death.get(typ, 0) > 30:
                            last_death[typ] = now
                            logging.info("telemetrie: %s", typ)
                            self.store.ledger.add_events(self.env, [{"ts": now, "type": typ, "item": ""}])

                if resp.HasField("actor") and resp.actor.HasField("state"):
                    bal = resp.actor.state.uec_balance
                    if bal > 0 and "balance" not in off:  # 0 = hra hodnotu zatím neposílá (menu, načítání)
                        if pending is None or pending[0] != bal:
                            pending = (bal, now)
                        elif bal != committed and now - pending[1] >= DEBOUNCE_S:
                            if self.sid is None:
                                self.sid = self.store.begin_session(self.env, bal, pending[1])
                            else:
                                self.store.record(self.env, self.sid, bal, pending[1])
                            committed = bal

                if self.sid is not None and now - last_beat >= HEARTBEAT_S:
                    # v hlavním menu (Game.log: gamerules SC_Frontend) běží telemetrie dál, ale nehraje se -> pauza
                    pause = now - last_beat if last_beat and self.in_menu else 0
                    self.store.touch(self.sid, now, pause)
                    last_beat = now

    def run(self):
        while True:
            if self.game_dir is None:
                self._watch_game()  # složka hry kvůli heslu z profilu – hned při startu, ne až po prvním neúspěchu
            cands = self.passphrases()
            cand = cands[self._pass_i % len(cands)] if cands else None
            try:
                self.status = "připojování"
                self._stream(cand)
                self.status = "stream ukončen"
            except grpc.RpcError as e:
                self.status, self.error = "odpojeno", e.code().name
                self._auth_error(e, cand, len(cands))
            except Exception as e:  # noqa: BLE001
                self.status, self.error = "chyba", repr(e)
            if self.sid is not None and self.last_frame:
                self.store.touch(self.sid, self.last_frame)
            self.sid = None
            self._watch_game()
            if self.wake.wait(5):
                self.wake.clear()
                self._pass_i = 0  # nové heslo z apky je první kandidát

    def _auth_error(self, e: grpc.RpcError, cand, n: int):
        code, details = e.code(), (e.details() or "")
        if code == grpc.StatusCode.UNAUTHENTICATED:
            new = "wrong" if cand else "missing"
            if new != self.auth:  # do logu jen změna stavu, ne každý pokus po 5 s
                logging.info("telemetrie: heslo %s (%s)", "nesedí" if cand else "chybí", cand[0] if cand else "-")
            self.auth = new
            self._pass_i += 1  # příště další kandidát (bez dávky špatných pokusů – hra by na 1 s blokovala)
        elif code == grpc.StatusCode.RESOURCE_EXHAUSTED:
            self.auth = "throttled"
        elif code == grpc.StatusCode.UNAVAILABLE and "passphrase" in details.lower():
            self.auth = "no_pass"  # „Game telemetry has no passphrase yet. Retry later.“
        elif code == grpc.StatusCode.UNAVAILABLE:
            self.auth = None  # hra neběží / telemetrie ve hře vypnutá (port neposlouchá)

    def _watch_game(self):
        """Telemetrie neodpovídá – běží vůbec hra? (rozliší „hra neběží“ od „hra běží, ale API je vypnuté“)"""
        try:
            found = self.env_override or detect_env()
        except Exception:  # noqa: BLE001
            found = None
        now = time.time()
        if found:
            if self.game_env != found[0]:
                self.game_env, self.game_since = found[0], now
            self.game_dir = found[1]
        else:
            self.game_env = self.game_since = self.game_dir = None


def active_rentals(store: Store, env: str):
    """Pronájmy z Game.log, které ještě běží (nebo skončily před méně než hodinou). Konec = začátek + délka."""
    import ledger
    now = time.time()
    since = max(now - 31 * 86400, store.ledger.wipe_ts(env))  # pronájmy z doby před wipem už neplatí
    with store.lock:
        rows = store.db.execute(
            "SELECT id, ts, item, qty FROM events WHERE env=? AND type='rental' AND qty IS NOT NULL AND ts > ?",
            (env, since)).fetchall()
    out = [{"id": r[0], "ship": ledger.ship_name(r[2]), "start": r[1], "end": r[1] + r[3] * 86400} for r in rows]
    return sorted((r for r in out if r["end"] > now - 3600), key=lambda r: r["end"])


def build_state(store: Store, collector: Collector, env: str | None, range_s: float | None):
    envs = store.envs()
    if collector.live and collector.env and collector.env not in envs:
        envs.append(collector.env)
    env = env or (collector.env if collector.live and collector.env else None) or (envs[0] if envs else "LIVE")
    live_sid = collector.sid if collector.live and collector.env == env else None
    data = store.snapshot(env, range_s, live_sid)
    import ledger
    sess = next((s for s in data["sessions"] if s["live"]), data["sessions"][0] if data["sessions"] else None)
    data["section_names"] = i18n.categories()
    data["lang"] = i18n.get_lang()
    data["goal"] = load_goal()
    data["rentals"] = active_rentals(store, env)
    data["refinery"] = store.ledger.refinery(env)
    data["expeditions"] = store.ledger.expeditions()
    if data["goal"] and data["goal"]["rate"] == "hour":
        data["hour_rate"] = store.play_rate(env, 3600)
    data["sections_session"] = store.ledger.sections(env, sess["start"]) if sess else {}
    data["sections_all"] = store.ledger.sections(env, 0)
    lg, rng = store.ledger, ((sess["start"], None if sess["live"] else sess["end"] + 60) if sess else None)
    k_all = lg.kills(env)
    data["combat"] = {
        "kills": lg.kills(env, *rng)["count"] if rng else 0, "kills_all": k_all["count"], "cta_active": k_all["active"],
        "deaths": lg.count_events(env, "death", *rng) if rng else 0, "deaths_all": lg.count_events(env, "death"),
        "downed": lg.count_events(env, "downed", *rng) if rng else 0, "downed_all": lg.count_events(env, "downed"),
    }
    data["unassigned"] = store.ledger.unassigned_count(env)
    data["mode"] = store.mode()
    data["styles"] = load_styles()
    first = data["series"][0][0] if data["series"] else data["now"]
    data["mode_spans"] = store.mode_spans(data["since"] if range_s else first, data["now"])
    data.update(envs=envs, live_env=collector.env if collector.live else None,
                status=collector.status, error=collector.error, last_frame=collector.last_frame)
    # hra běží přes minutu, ale telemetrie neodpovídá (PTU / nová verze s vypnutým API / chybí proměnná)
    gs = collector.game_since
    data["game_no_telemetry"] = (collector.game_env if not collector.live and gs and data["now"] - gs > 60
                                 else None)
    # heslo telemetrie: stav + jestli je nějaké uložené v apce (samotné heslo se nikdy neposílá)
    data["telemetry_auth"] = {"state": collector.auth, "source": collector.auth_source,
                              "saved": load_saved_passphrase() is not None, "game": collector.game_env}
    data["diag"] = diagnostics(collector, sess if collector.live and collector.env == env else None)
    data["update"] = update_info()
    return data


def diagnostics(collector: Collector, live_sess) -> dict:
    """Sedí schéma telemetrie a formát Game.logu? Rozbitý zdroj = jen ta část nefunguje, zbytek běží dál."""
    warnings, info = [], []
    sch = collector.schema if collector.live else None
    if sch:
        for k, f in sch.get("features", {}).items():
            if f["status"] == "broken":
                warnings.append(T("diag.feat_broken", label=T(f"feat.{k}"), issues="; ".join(f["issues"]),
                                  effect=T(f"feat.{k}.effect")))
            elif f["status"] == "renamed":
                info.append(T("diag.feat_renamed", label=T(f"feat.{k}"), issues="; ".join(f["issues"])))
        if sch["status"] == "unknown" and collector.env_dir and "mock" not in str(collector.env_dir):
            info.append(T("diag.schema_unknown", error=sch.get("error")))
    log = collector.logwatch.diag() if collector.logwatch else None
    if collector.live and collector.env_dir and log:
        if not log["file"] and not (Path(collector.env_dir) / "Game.log").exists():
            warnings.append(T("diag.no_log"))
        for src in log["sources"]:
            if src["status"] == "broken":
                warnings.append(T("diag.src_broken", label=src["label"], seen=src["seen"]))
            elif src["status"] == "partial":
                warnings.append(T("diag.src_partial", label=src["label"], parsed=src["parsed"], seen=src["seen"]))
        if live_sess and live_sess.get("tx", 0) >= 8 and log["events"] == 0 and log["lines"] > 500:
            warnings.append(T("diag.no_events"))
    return {"warnings": warnings, "info": info, "schema": sch, "log": log}


# ---------------------------------------------------------------- web
def make_handler(store: Store, collector: Collector):
    page = ROOT / "web" / "index.html"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body: bytes, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/":
                self.send(200, page.read_bytes(), "text/html; charset=utf-8")
            elif path == "/i18n.js":
                self.send(200, (ROOT / "web" / "i18n.js").read_bytes(), "text/javascript; charset=utf-8")
            elif path == "/tdd":
                self.send(200, (ROOT / "web" / "tdd.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/suroviny":
                self.send(200, (ROOT / "web" / "resources.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/resources":
                self.send(200, json.dumps({**load_resources(), "lang": i18n.get_lang()}).encode(), "application/json")
            elif path == "/reporty":
                self.send(200, (ROOT / "web" / "reports.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/reports":
                self.send(200, json.dumps({"items": reporter.list_reports(), "limits": reporter.IC_LIMITS,
                                           "hotkey": hotkey_info(), "lang": i18n.get_lang()}).encode(),
                          "application/json")
            elif path.startswith("/api/reports/"):
                rid, _, sub = path[len("/api/reports/"):].partition("/")
                try:
                    if sub == "shot":
                        from urllib.parse import parse_qs
                        f = reporter.shot_path(rid, parse_qs(query).get("f", [""])[0])
                        if f and f.exists():
                            self.send(200, f.read_bytes(), "image/jpeg")
                        else:
                            self.send(404, b"no image", "text/plain")
                    elif sub == "log":
                        txt = reporter.log_text(rid)
                        if txt is None:
                            self.send(404, b"no log", "text/plain")
                        else:
                            self.send(200, txt.encode("utf-8"), "text/plain; charset=utf-8")
                    elif sub == "text":
                        r = reporter.get(rid)
                        self.send(200 if r else 404, (reporter.as_text(r) if r else "").encode("utf-8"),
                                  "text/plain; charset=utf-8")
                    else:
                        r = reporter.get(rid)
                        self.send(200 if r else 404, json.dumps(r).encode(), "application/json")
                except ValueError:
                    self.send(400, b"bad id", "text/plain")
            elif path == "/blueprinty":
                self.send(200, (ROOT / "web" / "blueprints.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/blueprints/names":
                self.send(200, json.dumps({"names": store.ledger.item_names()}).encode(), "application/json")
            elif path == "/api/blueprints/recipes":
                import gamedata
                self.send(200, json.dumps({"recipes": gamedata.recipes(), "status": gamedata.status()},
                                          ensure_ascii=False).encode("utf-8"), "application/json")
            elif path == "/api/blueprints/catalog":
                self.send(200, json.dumps({"items": store.ledger.bp_catalog()}).encode(), "application/json")
            elif path == "/api/blueprints":
                from urllib.parse import parse_qs
                qs = parse_qs(query)
                env = qs.get("env", [None])[0] or build_state(store, collector, None, HOUR)["env"]
                before = qs.get("before", ["0"])[0] == "1"
                wipe = next((w for w in reversed(store.ledger.wipes(env)) if w["blueprints"]), None)
                self.send(200, json.dumps({"env": env, "items": store.ledger.blueprints(env, before_wipe=before and bool(wipe)),
                                           "notes": store.ledger.bp_notes(), "lang": i18n.get_lang(), "before": before and bool(wipe),
                                           "wipe": wipe and {**wipe, "before_count": len(store.ledger.blueprints(env, before_wipe=True))}
                                           }).encode(), "application/json")
            elif path == "/api/tdd":
                from urllib.parse import parse_qs
                p = {k: v[0] for k, v in parse_qs(query).items()}
                env = p.get("env") or build_state(store, collector, None, HOUR)["env"]
                try:
                    since = float(p.get("since", 0))
                except ValueError:
                    since = 0
                data = store.ledger.tdd(env, since)
                data.update(env=env, envs=store.envs(), now=time.time(), lang=i18n.get_lang(), styles=load_styles(),
                            live_env=collector.env if collector.live else None)
                self.send(200, json.dumps(data).encode(), "application/json")
            elif path == "/api/ledger":
                from urllib.parse import parse_qs
                p = {k: v[0] for k, v in parse_qs(query).items()}
                env = p.get("env") or build_state(store, collector, None, HOUR)["env"]
                try:
                    since = float(p.get("since", 0))
                    limit, offset = min(int(p.get("limit", 25)), 500), int(p.get("offset", 0))
                except ValueError:
                    since, limit, offset = 0, 25, 0
                data = store.ledger.rows(env, p.get("section", "all"), since, limit, offset, p.get("q", ""))
                for r in data["rows"]:
                    r["label"] = i18n.localize_label(r["label"])
                self.send(200, json.dumps(data).encode(), "application/json")
            elif path == "/api/state":
                params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
                try:
                    rng = float(params.get("range", HOUR * 6)) or None
                except ValueError:
                    rng = HOUR * 6
                data = build_state(store, collector, params.get("env") or None, rng)
                self.send(200, json.dumps(data).encode(), "application/json")
            else:
                self.send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path == "/api/update":
                # {check: true} = zeptat se GitHubu (jen na kliknutí) | {dismiss: true} = skrýt připomínku po patchi
                out, code = {"ok": False}, 400
                if self.headers.get("Content-Type", "").startswith("application/json"):
                    try:
                        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                        if body.get("check"):
                            out, code = {"ok": True, **check_update()}, 200
                        elif body.get("dismiss"):
                            UPDATE_HINT.unlink(missing_ok=True)
                            out, code = {"ok": True}, 200
                    except Exception:  # noqa: BLE001
                        logging.exception("update POST")
                self.send(code, json.dumps(out).encode(), "application/json")
                return
            if self.path == "/api/blueprints/recipes":
                # {name, recipe} = ruční úprava | {name, reset: true} = zpět podle hry | {refresh: true} = načíst ze hry
                import gamedata
                out, code = {"ok": False}, 400
                if self.headers.get("Content-Type", "").startswith("application/json"):
                    try:
                        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                        if body.get("refresh"):
                            d = Path(collector.env_dir or collector.game_dir or "") if (collector.env_dir or collector.game_dir) \
                                else gamedata._game_dir()
                            if collector.live or collector.game_env:
                                out, code = {"ok": False, "error": "game_running"}, 200
                            elif d:
                                threading.Thread(target=gamedata.refresh, args=(d, True), daemon=True).start()
                                out, code = {"ok": True}, 200
                        else:
                            ok = gamedata.save_edit(body.get("name"), None if body.get("reset") else body.get("recipe"))
                            out, code = {"ok": ok}, 200 if ok else 400
                    except Exception:  # noqa: BLE001
                        logging.exception("recipes POST")
                self.send(code, json.dumps(out).encode(), "application/json")
                return
            if self.path == "/api/hotkey":
                out, code = {"ok": False}, 400
                if self.headers.get("Content-Type", "").startswith("application/json") and HOTKEY is not None:
                    try:
                        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                        ok, err = HOTKEY.change(int(body["mods"]), int(body["vk"]))
                        out, code = {"ok": ok, "error": err, "hotkey": hotkey_info()}, 200
                    except Exception:  # noqa: BLE001
                        logging.exception("hotkey POST")
                self.send(code, json.dumps(out).encode(), "application/json")
                return
            if self.path == "/api/reports" or self.path.startswith("/api/reports/"):
                # jen JSON (cizí stránka by kvůli CORS preflightu požadavek neposlala)
                out, code = {"ok": False}, 400
                if self.headers.get("Content-Type", "").startswith("application/json"):
                    try:
                        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                        if self.path == "/api/reports":
                            ts = float(body["ts"]) if body.get("ts") else None
                            if ts is not None and not (time.time() - 7 * 86400 < ts <= time.time() + 60):
                                raise ValueError("ts")
                            out, code = {"ok": True, "id": capture_report(collector, ts, "web")}, 200
                        else:
                            rid = self.path[len("/api/reports/"):]
                            if body.get("delete"):
                                ok = reporter.delete(rid)
                            elif "attach" in body:
                                ok = reporter.attach(rid, str(body["attach"]), bool(body.get("on")))
                            elif body.get("open"):
                                folder = reporter.folder(rid)
                                if folder and body.get("open") == "att" and (Path(folder) / reporter.ATTACH_DIR).exists():
                                    folder = str(Path(folder) / reporter.ATTACH_DIR)
                                ok = folder is not None
                                if ok:
                                    import os
                                    os.startfile(folder)  # noqa: S606 – složka reportu (log.txt) v Průzkumníku
                            elif body.get("export"):
                                folder = reporter.export(rid)
                                ok = bool(folder)
                                if ok:
                                    import os
                                    os.startfile(folder)  # noqa: S606 – otevřít složku v Průzkumníku
                            else:
                                ok = reporter.save(rid, body)
                            out, code = {"ok": ok}, 200 if ok else 400
                    except Exception:  # noqa: BLE001
                        logging.exception("reports POST")
                self.send(code, json.dumps(out).encode(), "application/json")
                return
            if self.path == "/api/telemetry-passphrase":
                # {passphrase: "…"} | {clear: true}. Jen JSON: cizí stránka v prohlížeči by kvůli CORS preflightu
                # (na OPTIONS neodpovídáme) požadavek vůbec neposlala.
                ok = False
                if self.headers.get("Content-Type", "").startswith("application/json"):
                    try:
                        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                        ok = save_passphrase(None if body.get("clear") else str(body.get("passphrase", "")))
                    except Exception:  # noqa: BLE001
                        ok = False
                if ok:
                    collector.wake.set()
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/goal":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    ok = save_goal(None if body.get("clear") else body)
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/resources":
                try:
                    ok = change_resources(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/blueprints":
                # {key, text}: poznámka (prázdný text = smazat) | {add: název} / {delete: název}: ručně přidaný blueprint
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    env = body.get("env") or build_state(store, collector, None, HOUR)["env"]
                    added = 0
                    if "add_many" in body:
                        added = store.ledger.bp_add_many(env, [str(n) for n in body["add_many"]])
                        ok = True
                    elif "add" in body:
                        ok = store.ledger.bp_add_manual(env, str(body["add"]))
                    elif "delete" in body:
                        ok = store.ledger.bp_delete_manual(env, str(body["delete"]))
                    else:
                        store.ledger.set_bp_note(str(body["key"]), str(body.get("text") or ""))
                        ok = True
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok, "added": added if ok else 0}).encode(), "application/json")
                return
            if self.path == "/api/lang":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    ok = i18n.set_lang(str(body["lang"]))
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/mode":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    ok = store.set_mode(str(body["mode"]))
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/styles":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    ok = change_styles(body, store)
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok, "styles": load_styles()}).encode(), "application/json")
                return
            if self.path == "/api/writeoff":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    if body.get("undo"):
                        store.ledger.undo_writeoff(int(body["undo"]))
                    else:
                        store.ledger.writeoff(str(body["env"]), str(body["guid"]), body.get("note"),
                                             float(body["qty"]) if body.get("qty") is not None else None)
                    ok = True
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/refinery":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    act = body.get("action")
                    if act == "add":
                        bid = body.get("balance_id")
                        store.ledger.refinery_add(str(body["env"]), float(body["seconds"]), str(body.get("note") or ""),
                                                  int(bid) if bid is not None else None)
                    elif act == "skip":
                        store.ledger.refinery_skip(str(body["env"]), int(body["balance_id"]))
                    elif act == "hide":
                        store.ledger.refinery_hide(int(body["id"]))
                    else:
                        raise ValueError(act)
                    ok = True
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/expedition":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    act = body.get("action")
                    if act == "start":
                        store.ledger.expedition_start(str(body.get("name") or ""), str(body.get("phase") or ""),
                                                      body.get("trigger") or None)
                    elif act == "go":  # čekající expedice -> začít hned
                        if not store.ledger.expedition_trigger(None, time.time()):
                            raise ValueError("nothing waiting")
                    elif act == "phase":
                        store.ledger.expedition_phase(str(body.get("label") or ""))
                    elif act == "stop":
                        scu = body.get("scu")
                        store.ledger.expedition_stop(float(scu) if scu not in (None, "") else None)
                    elif act == "hide":
                        store.ledger.expedition_hide(int(body["id"]))
                    else:
                        raise ValueError(act)
                    ok = True
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path in ("/api/tx", "/api/name"):
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    if self.path == "/api/tx":
                        ok = store.ledger.set_category(int(body["id"]), body.get("category"),
                                                       body.get("label"), body.get("note"))
                    else:
                        store.ledger.set_name(str(body["key"]), str(body.get("name", "")))
                        ok = True
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
                return
            if self.path == "/api/wipe":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                    ok = store.resolve_wipe(int(body["id"]), bool(body["wipe"]),
                                            bool(body.get("blueprints", True)), bool(body.get("cargo", True)))
                except Exception:  # noqa: BLE001
                    ok = False
                self.send(200 if ok else 400, json.dumps({"ok": ok}).encode(), "application/json")
            else:
                self.send(404, b"not found", "text/plain")

    return Handler


def parse_args(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default="127.0.0.1:2942", help="adresa telemetrie hry")
    ap.add_argument("--port", type=int, default=8765, help="port webové stránky")
    ap.add_argument("--db", default=str(DATA / "auec.sqlite"))
    ap.add_argument("--mock", action="store_true", help="testovací režim s falešnou hrou")
    return ap.parse_args(argv)


# ---------------------------------------------------------------- cíl (na co šetřím)
GOAL_FILE = DATA / "cil.json"
GOAL_RATES = ("session", "last3", "hour")  # z čeho se počítá tempo pro odhad času


def load_goal() -> dict | None:
    try:
        g = json.loads(GOAL_FILE.read_text(encoding="utf-8"))
        return {"name": str(g.get("name") or ""), "amount": int(g["amount"]),
                "rate": g.get("rate") if g.get("rate") in GOAL_RATES else "session"}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_goal(g: dict | None) -> bool:
    """g = {"name": "Taurus", "amount": 3900000}; None = zrušit cíl."""
    if g is None:
        GOAL_FILE.unlink(missing_ok=True)
        return True
    old = load_goal() or {}
    amount = int(g.get("amount", old.get("amount", 0)))
    if amount <= 0:
        return False
    rate = g.get("rate", old.get("rate", "session"))
    GOAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    GOAL_FILE.write_text(json.dumps({"name": str(g.get("name", old.get("name")) or "")[:60].strip(), "amount": amount,
                                     "rate": rate if rate in GOAL_RATES else "session"},
                                    ensure_ascii=False), encoding="utf-8")
    return True


# ---------------------------------------------------------------- vlastní styly hry (Default je pevný)
STYLES_FILE = DATA / "styly.json"
STYLES_MAX = 8
STYLES_PRESET = [{"id": "profit", "name": "Profit", "color": "#0aac23"},
                 {"id": "fun", "name": "For Fun", "color": "#257de0"}]
_styles_lock = threading.Lock()


def load_styles() -> list:
    """[{"id", "name", "color"}, …] – bez Default. Dokud si hráč nic nezmění, platí Profit a For Fun."""
    try:
        doc = json.loads(STYLES_FILE.read_text(encoding="utf-8"))
        return [s for s in doc if isinstance(s, dict) and s.get("id") and s.get("name")
                and re.fullmatch(r"#[0-9a-f]{6}", str(s.get("color", "")))]
    except (OSError, ValueError, TypeError):
        return [dict(s) for s in STYLES_PRESET]


def change_styles(body: dict, store=None) -> bool:
    """{"add": {name, color}} | {"edit": {id, name, color}} | {"delete": id}"""
    with _styles_lock:
        styles = load_styles()
        if "add" in body or "edit" in body:
            src = body.get("add") or body.get("edit")
            name, color = _clean(src.get("name"), 20), str(src.get("color", "")).lower()
            if not name or not re.fullmatch(r"#[0-9a-f]{6}", color) or name.lower() == "default":
                return False
            if any(s["name"].lower() == name.lower() and s["id"] != src.get("id") for s in styles):
                return False  # dva styly se stejným jménem by se pletly
            if "add" in body:
                if len(styles) >= STYLES_MAX:
                    return False
                styles.append({"id": f"s{int(time.time() * 1000):x}", "name": name, "color": color})
            else:
                hit = next((s for s in styles if s["id"] == src.get("id")), None)
                if not hit:
                    return False
                hit.update(name=name, color=color)
        elif "delete" in body:
            sid = str(body["delete"])
            if not any(s["id"] == sid for s in styles):
                return False
            styles = [s for s in styles if s["id"] != sid]
            if store and store.mode() == sid:
                store.set_mode("default")  # smazaný styl už nejde dál „hrát“; historie zůstane (zešedne)
        else:
            return False
        tmp = STYLES_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(styles, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STYLES_FILE)
        return True


# ---------------------------------------------------------------- suroviny (kde co těžit – ruční poznámky hráče)
RES_FILE = DATA / "suroviny.json"
_res_lock = threading.Lock()


def _clean(s, n) -> str:
    return " ".join(str(s or "").split())[:n]


def load_resources() -> dict:
    """{"items": [{"id": 1, "res": "Aslarite", "loc": "Arc-L5", "note": "", "ts": 1764700000}, …],
        "setups": {"aslarite": "Helix, …"}}  – doporučený setup patří k surovině (klíč malými písmeny), ne k lokaci"""
    try:
        doc = json.loads(RES_FILE.read_text(encoding="utf-8"))
        items = [i for i in doc.get("items", []) if isinstance(i, dict) and i.get("res") and i.get("loc")]
        setups = {str(k): str(v) for k, v in (doc.get("setups") or {}).items() if v}
        return {"items": items, "setups": setups}
    except (OSError, ValueError, AttributeError):
        return {"items": [], "setups": {}}


def change_resources(body: dict) -> bool:
    """{"add": {res, loc, note}} | {"edit": {id, res, loc, note}} | {"delete": id} | {"setup": {res, text}}"""
    with _res_lock:
        doc = load_resources()
        items = doc["items"]
        if "add" in body or "edit" in body:
            src = body.get("add") or body.get("edit")
            res, loc, note = _clean(src.get("res"), 60), _clean(src.get("loc"), 80), _clean(src.get("note"), 120)
            if not res or not loc:
                return False
            if "add" in body:
                if any(i["res"].lower() == res.lower() and i["loc"].lower() == loc.lower() for i in items):
                    return True  # už tam je
                items.append({"id": max((i.get("id", 0) for i in items), default=0) + 1,
                              "res": res, "loc": loc, "note": note, "ts": int(time.time())})
            else:
                hit = next((i for i in items if i.get("id") == int(src["id"])), None)
                if not hit:
                    return False
                hit.update(res=res, loc=loc, note=note)
        elif "delete" in body:
            doc["items"] = [i for i in items if i.get("id") != int(body["delete"])]
        elif "setup" in body:
            res, text = _clean(body["setup"].get("res"), 60).lower(), _clean(body["setup"].get("text"), 200)
            if not res:
                return False
            if text:
                doc["setups"][res] = text
            else:
                doc["setups"].pop(res, None)
        else:
            return False
        RES_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = RES_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(RES_FILE)
        return True


def app_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "dev"


def backup_on_upgrade(db: Path, keep: int = 3):
    """Při prvním spuštění nové verze zazálohuje databázi (zalohy/auec-pred-<verze>.sqlite), drží posledních `keep`.
    Chrání nasbíraná data před chybou v úpravě databáze, kterou by nová verze mohla přinést."""
    ver = app_version()
    mark = db.parent / "verze.txt"
    try:
        last = mark.read_text(encoding="utf-8").strip()
    except OSError:
        last = None
    if last == ver:
        return
    try:
        if db.exists() and db.stat().st_size:
            folder = db.parent / "zalohy"
            folder.mkdir(exist_ok=True)
            out = folder / f"{db.stem}-pred-{ver}.sqlite"
            src, dst = sqlite3.connect(db), sqlite3.connect(out)
            with dst:
                src.backup(dst)  # konzistentní kopie i se zapsaným WAL
            src.close()
            dst.close()
            logging.info("záloha databáze před verzí %s (předtím %s): %s", ver, last or "?", out)
            for old in sorted(folder.glob(f"{db.stem}-pred-*.sqlite"), key=lambda p: p.stat().st_mtime)[:-keep]:
                old.unlink()
        mark.write_text(ver, encoding="utf-8")
    except Exception:  # noqa: BLE001  (záloha nesmí zabránit spuštění)
        logging.exception("záloha databáze")


HOTKEY = None  # hotkey.Hotkey – zakládá tray.py (bez lišty, např. start.bat, zkratka není)


def hotkey_info() -> dict:
    if HOTKEY is None:
        return {"label": None, "active": False, "error": None}
    return {"label": HOTKEY.label, "active": HOTKEY.active, "error": HOTKEY.error}


LAST_GAME = DATA / "posledni_hra.json"


def remember_game(env: str, env_dir: str):
    """Kde hra naposled běžela (report chyby po pádu / restartu) a jaká to byla verze. Když se verze hry od minula
    změnila (patch), zapíše připomínku „zkontroluj novou verzi aplikace“ (žádné připojení k internetu)."""
    import gamedata
    try:
        last = json.loads(LAST_GAME.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    ver = gamedata._version(Path(env_dir))
    try:
        if ver and last.get("version") and last.get("env") == env and last["version"] != ver:
            UPDATE_HINT.write_text(json.dumps({"env": env, "from": last["version"], "to": ver, "ts": time.time()}),
                                   encoding="utf-8")
            logging.info("hra aktualizována %s -> %s (%s)", last["version"], ver, env)
        LAST_GAME.write_text(json.dumps({"env": env, "dir": env_dir, "version": ver or last.get("version")}),
                             encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------- kontrola aktualizace (jen na kliknutí)
UPDATE_HINT = DATA / "aktualizace_hry.json"   # připomínka po patchi hry (smaže se skrytím nebo kontrolou)
RELEASES = "https://github.com/theseuscz-cmyk/sc-telemetry/releases/latest"
UPDATE = {"checked": None, "latest": None, "newer": False, "error": None}


def _ver_tuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3])


def check_update() -> dict:
    """Zeptá se GitHubu na poslední vydání. Volá se JEN po kliknutí hráče; neposílá nic než běžný dotaz."""
    import urllib.request
    try:
        req = urllib.request.Request("https://api.github.com/repos/theseuscz-cmyk/sc-telemetry/releases/latest",
                                     headers={"User-Agent": "SC-Telemetry", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 (pevná https adresa)
            tag = json.loads(r.read().decode("utf-8")).get("tag_name", "")
        latest = tag.lstrip("v")
        UPDATE.update(checked=time.time(), latest=latest, error=None,
                      newer=_ver_tuple(latest) > _ver_tuple(app_version()) if latest and app_version() != "dev" else False)
        UPDATE_HINT.unlink(missing_ok=True)  # zkontrolováno -> připomínka po patchi splnila účel
    except Exception as e:  # noqa: BLE001
        UPDATE.update(checked=time.time(), error=type(e).__name__)
    logging.info("kontrola aktualizace: %s", UPDATE)
    return dict(UPDATE)


def update_info() -> dict:
    try:
        hint = json.loads(UPDATE_HINT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        hint = None
    return {"current": app_version(), "url": RELEASES, "game_updated": hint, **UPDATE}


def capture_report(collector, ts=None, source="hotkey") -> str:
    env = collector.env or collector.game_env
    env_dir = collector.env_dir or collector.game_dir
    if not env_dir:
        try:
            last = json.loads(LAST_GAME.read_text(encoding="utf-8"))
            env, env_dir = env or last["env"], last["dir"]
        except (OSError, ValueError, KeyError):
            default = Path(r"C:\Program Files\Roberts Space Industries\StarCitizen\LIVE")
            if (default / "Game.log").exists():
                env, env_dir = env or "LIVE", str(default)
    return reporter.capture(env, env_dir, ts, source)


def start_services(args):
    """Spustí sběr z hry a webový server na pozadí. Vrací (store, collector, server)."""
    env_override = None
    if args.mock:
        import mock_server
        args.game = mock_server.start()
        env_override = ("LIVE", str(DATA / "mock-env"))
        mock_server.LOG_DIR = Path(env_override[1])
        if args.db == str(DATA / "auec.sqlite"):
            args.db = str(DATA / "mock.sqlite")

    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    if not args.mock:
        backup_on_upgrade(Path(args.db))
    store = Store(Path(args.db))
    if args.mock:
        mock_server.seed(store)
    collector = Collector(store, args.game, env_override)
    collector.start()
    import logwatch
    collector.logwatch = logwatch.LogWatcher(store.ledger, collector)
    collector.logwatch.start()
    reporter.resume_pending()
    if not args.mock:
        import gamedata
        gamedata.watch(lambda: bool(collector.live or collector.game_env))  # po patchi obnovit recepty z Data.p4k

    srv = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store, collector))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return store, collector, srv


def main():
    args = parse_args()
    store, collector, srv = start_services(args)
    print(f"Telemetrie: {args.game}{'  (MOCK)' if args.mock else ''}")
    print(f"Databáze:   {args.db}")
    print(f"Stránka:    http://localhost:{args.port}   (Ctrl+C ukončí)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
