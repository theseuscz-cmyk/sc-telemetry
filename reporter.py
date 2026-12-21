"""Issue Reporter – podklady pro Issue Council bez přerušení hraní.

Hráč stiskne zkratku (nebo „Nový report“ na stránce) -> vznikne rozpracovaný report:
  data/reports/<id>/report.json   pole formuláře (Title, Steps, …), čas, prostředí
  data/reports/<id>/timeline.json časová osa z telemetrie (stav hry, lokace, loď, kontrakt, události)
  data/reports/<id>/log.txt       výřez Game.log (−5 min / +30 s), anonymizovaný
  data/reports/<id>/summary.json  shrnutí: build, shard, notifikace hry, chyby

Nic se nikam neodesílá – hráč report vyplní a do Issue Council vloží sám.
Jméno hráče, GEID a accountId se v logu i v časové ose vždy nahradí (<PLAYER>, <GEID>, <ACCOUNT>).
"""
import json
import logging
import re
import shutil
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from paths import DATA

REPORTS = DATA / "reports"
BEFORE_S, AFTER_S = 300, 30     # výřez logu kolem okamžiku zachycení
KEEP_S = 30 * 60                # jak dlouho drží časová osa z API (kvůli ručnímu reportu „před chvílí“)
PERF_EVERY_S = 15               # ping / FPS serveru se mění pořád -> zapisovat jen jednou za chvíli

IC_LIMITS = {"title": 60, "step": 150, "steps": 10, "happened": 520, "expected": 320, "workaround": 320}
FIELDS = ("title", "steps", "happened", "expected", "workaround", "severity", "category", "notes")

_lock = threading.Lock()


# ---------------------------------------------------------------- časová osa z telemetrie
def _enum(enum_type, value) -> str:
    """GAME_STATE_IN_GAME -> IN_GAME (zkrátí společnou předponu enumu)."""
    try:
        name = enum_type.values_by_number[value].name
    except KeyError:
        return str(value)
    prefix = re.sub(r"(?<!^)(?=[A-Z])", "_", enum_type.name).upper() + "_"
    return name[len(prefix):] if name.startswith(prefix) else name


def _drop_unspecified(d: dict) -> dict:
    return {k: v for k, v in d.items() if v != "UNSPECIFIED"}


class Timeline:
    """Kruhový buffer stavů z telemetrie: ~1× za sekundu, ukládá se jen změna (+ události z každého snímku).
    Jméno hráče drží jen v paměti kvůli anonymizaci, nikam se neukládá."""

    def __init__(self):
        self.items = deque(maxlen=4000)
        self.lock = threading.Lock()
        self.player = None
        self._last_sample = 0.0
        self._last_key = None
        self._last_perf = 0.0
        self._contract = {}  # revize -> podrobnosti (hra je posílá jen jednou za revizi)
        self.last = None     # poslední vzorek {"t", "state", "perf"} – „v okamžiku stisku“

    def feed(self, resp, now: float):
        evs = []
        if resp.HasField("events"):
            for ev in resp.events.events:
                evs.append(_enum(ev.DESCRIPTOR.fields_by_name["type"].enum_type, ev.type))
        if resp.HasField("actor") and resp.actor.HasField("state"):
            st = resp.actor.state
            if st.player_name:
                self.player = st.player_name
            if st.HasField("tracked_contract") and st.tracked_contract.HasField("details"):
                self._contract[st.tracked_contract.revision] = st.tracked_contract.details
        if not evs and now - self._last_sample < 1:
            return
        self._last_sample = now
        state, perf = self._state(resp)
        key = json.dumps(state, sort_keys=True, ensure_ascii=False)
        with self.lock:
            self.last = {"t": round(now, 2), "state": state, "perf": perf}
            if evs:
                self.items.append({"t": round(now, 2), "events": evs})
            if key != self._last_key:
                self._last_key = key
                self.items.append({"t": round(now, 2), "state": state})
            if perf and now - self._last_perf >= PERF_EVERY_S:
                self._last_perf = now
                self.items.append({"t": round(now, 2), "perf": perf})
            while self.items and now - self.items[0]["t"] > KEEP_S:
                self.items.popleft()

    def _state(self, resp) -> tuple[dict, dict]:
        s, perf = {}, {}
        if resp.HasField("game"):
            g = resp.game
            s["game"] = _enum(g.DESCRIPTOR.fields_by_name["state"].enum_type, g.state)
            if g.menu_open:
                s["menu"] = True
            if g.game_mode:
                s["mode"] = g.game_mode
            if g.HasField("debug"):
                d = g.debug
                if d.shard_name or d.shard_id:
                    s["shard"] = d.shard_name or d.shard_id
                # jen to, co hra opravdu poslala (část „server“ chodí až ve hře, ne při načítání)
                perf = {"client_fps": round(d.fps, 1), "frame_ms": round(d.frame_time_ms, 1)}
                if d.HasField("network"):
                    perf.update(ping_ms=round(d.network.ping_ms), loss_pct=round(d.network.packet_loss_percent, 1))
                if d.HasField("server"):
                    perf.update(server_fps=round(d.server.fps, 1), server_frame_max_ms=round(d.server.max_frame_time_ms),
                                server_hitches=d.server.hitch_count)
        if resp.HasField("actor") and resp.actor.HasField("state"):
            a = resp.actor.state
            f = a.DESCRIPTOR.fields_by_name
            s["on"] = _enum(f["locomotion"].enum_type, a.locomotion)
            if a.operator_mode:
                s["op_mode"] = _enum(f["operator_mode"].enum_type, a.operator_mode)
            if a.seat_name:
                s["seat"] = a.seat_name
            if a.HasField("location"):
                loc = a.location
                names = []
                for h in loc.hierarchy:  # „Stanton > Stanton > ArcCorp“ (soustava a hvězda) -> jednou
                    n = h.display_name or h.id
                    if not names or names[-1] != n:
                        names.append(n)
                s["location"] = " > ".join(names)
                if loc.HasField("jurisdiction"):
                    s["jurisdiction"] = loc.jurisdiction.display_name or loc.jurisdiction.id
                if loc.armistice_zone:
                    s["armistice"] = True
            if a.crime_stat:
                s["crimestat"] = a.crime_stat
            if a.HasField("tracked_contract"):
                tc = a.tracked_contract
                d = self._contract.get(tc.revision)
                c = {"rev": tc.revision}
                if d:
                    c.update(title=d.title, giver=d.giver_name, done=d.objectives_completed, total=d.objectives_total)
                    if d.HasField("current_objective"):
                        c["objective"] = d.current_objective.text
                s["contract"] = c
        if resp.HasField("vehicle") and resp.vehicle.HasField("state"):
            v = resp.vehicle.state
            s["ship"] = v.name or v.class_name
            if v.HasField("flight"):
                s["landed"] = v.flight.state.is_landed
            s["hull"] = round(v.health, 2)
            if v.HasField("quantum_travel"):
                q = v.quantum_travel
                qs = _enum(q.DESCRIPTOR.fields_by_name["state"].enum_type, q.state)
                if qs not in ("OFF", "IDLE", "UNSPECIFIED"):
                    s["qt"] = qs + (f" > {q.destination.display_name}" if q.HasField("destination") else "")
        return _drop_unspecified(s), perf

    def at(self, ts: float) -> dict | None:
        """Stav a výkon v okamžiku `ts`: čerstvý poslední vzorek, jinak poslední záznamy před `ts` z bufferu."""
        with self.lock:
            if self.last and abs(self.last["t"] - ts) < 5:
                return json.loads(json.dumps(self.last))
            st = next((i for i in reversed(self.items) if "state" in i and i["t"] <= ts), None)
            pf = next((i for i in reversed(self.items) if "perf" in i and i["t"] <= ts), None)
        if not st or ts - st["t"] > KEEP_S:
            return None
        return {"t": st["t"], "state": st["state"], "perf": pf["perf"] if pf and ts - pf["t"] < 60 else {}}

    def window(self, t0: float, t1: float) -> list:
        with self.lock:
            return [dict(i) for i in self.items if t0 <= i["t"] <= t1]


TIMELINE = Timeline()


# ---------------------------------------------------------------- Game.log
TS_RE = re.compile(r"^<(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z>")


def line_ts(line: str) -> float | None:
    m = TS_RE.match(line)
    if not m:
        return None
    return datetime.fromisoformat(m.group(1)).replace(tzinfo=timezone.utc).timestamp()


def identity(lines) -> dict:
    """Kdo je hráč podle logu: jméno postavy, GEID, accountId (jen kvůli anonymizaci, neukládá se)."""
    who = {"names": set(), "geids": set(), "accounts": set()}
    for ln in lines:
        if "AccountLoginCharacterStatus_Character" in ln:
            m = re.search(r"geid (\d+) - accountId (\d+) - name (\S+)", ln)
            if m:
                who["geids"].add(m.group(1))
                who["accounts"].add(m.group(2))
                who["names"].add(m.group(3))
        elif 'nickname="' in ln:
            m = re.search(r'nickname="([^"]+)"', ln)
            if m:
                who["names"].add(m.group(1))
            m = re.search(r"playerGEID=(\d+)", ln)
            if m:
                who["geids"].add(m.group(1))
    return who


def redact(text: str, who: dict, extra_names=()) -> str:
    for n in sorted({*who["names"], *(x for x in extra_names if x)}, key=len, reverse=True):
        if len(n) >= 3:
            text = re.sub(re.escape(n), "<PLAYER>", text, flags=re.I)
    for g in who["geids"]:
        text = text.replace(g, "<GEID>")
    for a in who["accounts"]:
        text = re.sub(rf"\b{re.escape(a)}\b", "<ACCOUNT>", text)
    # zbytky, které by hráče prozradily i bez známého jména
    text = re.sub(r'nickname="[^"]*"', 'nickname="<PLAYER>"', text)
    text = re.sub(r"playerGEID=\d+", "playerGEID=<GEID>", text)
    text = re.sub(r"accountId \d+", "accountId <ACCOUNT>", text)
    return text


def _log_files(env_dir: Path) -> list[Path]:
    files = [env_dir / "Game.log"]
    backups = sorted((env_dir / "logbackups").glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [p for p in files + backups[:3] if p.exists()]


def read_window(env_dir: Path, t0: float, t1: float) -> tuple[list[str], list[str]]:
    """(řádky v okně, celý soubor kvůli hlavičce a identitě). Řádky bez času patří k předchozímu řádku.
    Když okno začíná před začátkem Game.log (hra se mezitím restartovala), sáhne do logbackups."""
    for p in _log_files(env_dir):
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        first = next((line_ts(x) for x in lines[:50] if line_ts(x)), None)
        if first is None or first > t1 or p.stat().st_mtime < t0:
            continue
        out, inside = [], False
        for ln in lines:
            ts = line_ts(ln)
            if ts is not None:
                inside = t0 <= ts <= t1
                if ts > t1:
                    break
            if inside:
                out.append(ln)
        return out, lines
    return [], []


NOTE_RE = re.compile(r'<SHUDEvent_OnNotification> Added notification "([^"]*)"')


def summarize(win: list[str], full: list[str], t_capture: float) -> dict:
    s = {"version": None, "branch": None, "changelist": None, "env_tag": None, "shard": None, "server": None,
         "notifications": [], "errors": [], "quit": []}
    for ln in full[:400]:
        if s["version"] is None and "FileVersion:" in ln:
            s["version"] = ln.split("FileVersion:", 1)[1].strip()
        elif s["branch"] is None and "Branch:" in ln:
            s["branch"] = ln.split("Branch:", 1)[1].strip()
        elif s["changelist"] is None and "Changelist:" in ln:
            s["changelist"] = ln.split("Changelist:", 1)[1].strip()
        elif s["env_tag"] is None and "[Trace] Environment:" in ln:
            s["env_tag"] = ln.split("Environment:", 1)[1].strip()
    for ln in full:  # poslední shard před zachycením
        if "<Join PU>" in ln:
            ts = line_ts(ln)
            if ts and ts > t_capture:
                break
            m = re.search(r"shard\[([^\]]+)\]", ln)
            if m:
                s["shard"] = m.group(1)
            m = re.search(r"address\[([^\]]+)\] port\[(\d+)\]", ln)
            if m:
                s["server"] = f"{m.group(1)}:{m.group(2)}"
    errors = {}
    for ln in win:
        ts = line_ts(ln)
        m = NOTE_RE.search(ln)
        if m and ts:
            s["notifications"].append({"t": ts, "text": m.group(1).rstrip(": ").strip()})
        if "[Error]" in ln or "<Error>" in ln:
            body = TS_RE.sub("", ln).strip()
            key = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "#", body)[:160]
            e = errors.setdefault(key, {"t": ts, "count": 0, "text": body[:300]})
            e["count"] += 1
        if re.search(r"SystemQuit|Disconnect(ed)?\b|ERROR_SERVER_|connection lost|crash", ln, re.I):
            s["quit"].append({"t": ts, "text": TS_RE.sub("", ln).strip()[:300]})
    s["errors"] = sorted(errors.values(), key=lambda e: -e["count"])[:30]
    s["quit"] = s["quit"][:20]
    return s


# ---------------------------------------------------------------- reporty na disku
def _dir(rid: str) -> Path:
    if not re.fullmatch(r"\d{8}-\d{6}(-\d+)?", rid or ""):
        raise ValueError("bad id")
    return REPORTS / rid


def _write(path: Path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------- snímky obrazovky
PAUSE_SHOT = "snimek-pri-stisku.jpg"   # snímek monitoru se hrou v okamžiku stisku zkratky
ATTACH_DIR = "prilohy"                  # vybrané přílohy (kopie) – tuhle složku hráč přetáhne do IC
SHOT_BEFORE_S, SHOT_AFTER_S = 600, 900  # herní screenshoty (PrintScreen) se nabízejí z okna −10 / +15 min
SHOT_RE = re.compile(r"^ScreenShot-(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)-[0-9A-Fa-f]+\.jpg$")


def grab_game_screen(path: Path) -> bool:
    """Snímek monitoru, na kterém je okno v popředí (hra). Exkluzivní fullscreen může dát černý obraz."""
    try:
        import ctypes
        import ctypes.wintypes as w
        from PIL import ImageGrab
        u = ctypes.windll.user32
        u.MonitorFromWindow.restype = ctypes.c_void_p

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]
        mon = u.MonitorFromWindow(u.GetForegroundWindow(), 2)  # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        bbox = None
        if mon and u.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi)):
            r = mi.rcMonitor
            bbox = (r.left, r.top, r.right, r.bottom)
        img = ImageGrab.grab(bbox=bbox, all_screens=True)
        img.convert("RGB").save(path, "JPEG", quality=85)
        return True
    except Exception:  # noqa: BLE001  (snímek je bonus – report vznikne i bez něj)
        logging.exception("snímek obrazovky")
        return False


def _shot_ts(name: str) -> float | None:
    m = SHOT_RE.match(name)
    return datetime(*map(int, m.groups())).timestamp() if m else None  # hra pojmenovává místním časem


def shots(rep: dict) -> list:
    """Snímky k reportu: snímek při stisku + herní screenshoty z okna kolem stisku. attached = je v přílohách."""
    d = _dir(rep["id"])
    att = {p.name for p in (d / ATTACH_DIR).glob("*")} if (d / ATTACH_DIR).exists() else set()
    out = []
    if (d / PAUSE_SHOT).exists():
        out.append({"name": PAUSE_SHOT, "ts": rep["ts"], "src": "pause", "attached": PAUSE_SHOT in att})
    folder = Path(rep["env_dir"]) / "screenshots" if rep.get("env_dir") else None
    if folder and folder.exists():
        for f in folder.glob("ScreenShot-*.jpg"):
            t = _shot_ts(f.name)
            if t and rep["ts"] - SHOT_BEFORE_S <= t <= rep["ts"] + SHOT_AFTER_S:
                out.append({"name": f.name, "ts": t, "src": "game", "attached": f.name in att})
    return sorted(out, key=lambda x: x["ts"])


def shot_path(rid: str, name: str) -> Path | None:
    """Cesta k nabízenému snímku (jen ty, které shots() k reportu opravdu nabízí)."""
    try:
        rep = json.loads((_dir(rid) / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for s in shots(rep):
        if s["name"] == name:
            return _dir(rid) / name if s["src"] == "pause" else Path(rep["env_dir"]) / "screenshots" / name
    return None


def attach(rid: str, name: str, on: bool) -> bool:
    src = shot_path(rid, name)
    if not src or not src.exists():
        return False
    dst = _dir(rid) / ATTACH_DIR / name
    if on:
        dst.parent.mkdir(exist_ok=True)
        shutil.copy2(src, dst)
    else:
        dst.unlink(missing_ok=True)
    return True


def capture(env: str | None, env_dir: str | None, ts: float | None = None, source: str = "hotkey") -> str:
    """Založí report k okamžiku `ts` (výchozí = teď). Výřez logu se dopíše, až uplyne +30 s."""
    now = time.time()
    ts = ts or now
    with _lock:
        REPORTS.mkdir(parents=True, exist_ok=True)
        rid = datetime.fromtimestamp(ts).strftime("%Y%m%d-%H%M%S")
        base, n = rid, 1
        while (REPORTS / rid).exists():
            n += 1
            rid = f"{base}-{n}"
        d = REPORTS / rid
        d.mkdir()
        rep = {"id": rid, "ts": ts, "created": now, "env": env, "source": source, "status": "draft",
               "log_ready": False, "env_dir": env_dir, "at": TIMELINE.at(ts),
               "fields": {"title": "", "steps": [""], "happened": "", "expected": "", "workaround": "",
                          "severity": "", "category": "", "notes": ""}}
        _write(d / "report.json", rep)
    if now - ts < 5:  # stisk „teď“ (ne zpětný report) -> snímek obrazovky se hrou
        grab_game_screen(d / PAUSE_SHOT)
    logging.info("report %s založen (%s, %s)", rid, source, env)
    delay = max(0.0, ts + AFTER_S - time.time())
    threading.Thread(target=_finish, args=(rid, delay), daemon=True).start()
    return rid


def _finish(rid: str, delay: float):
    time.sleep(delay)
    try:
        d = _dir(rid)
        rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
        t0, t1 = rep["ts"] - BEFORE_S, rep["ts"] + AFTER_S
        win, full, who = [], [], {"names": set(), "geids": set(), "accounts": set()}
        if rep.get("env_dir"):
            win, full = read_window(Path(rep["env_dir"]), t0, t1)
            who = identity(full)
        extra = (TIMELINE.player,)
        if win:
            (d / "log.txt").write_text(redact("\n".join(win), who, extra) + "\n", encoding="utf-8")
            summ = summarize(win, full, rep["ts"])
            summ = json.loads(redact(json.dumps(summ, ensure_ascii=False), who, extra))
            _write(d / "summary.json", summ)
        tl = TIMELINE.window(t0, t1)
        if tl:
            _write(d / "timeline.json", json.loads(redact(json.dumps(tl, ensure_ascii=False), who, extra)))
        with _lock:
            rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
            rep.update(log_ready=True, log_lines=len(win), timeline_items=len(tl))
            _write(d / "report.json", rep)
        logging.info("report %s: log %d řádků, časová osa %d záznamů", rid, len(win), len(tl))
    except Exception:  # noqa: BLE001
        logging.exception("report %s", rid)


def resume_pending():
    """Po restartu aplikace dokončí reporty, kterým se nestihl uložit výřez logu."""
    if not REPORTS.exists():
        return
    for d in REPORTS.iterdir():
        try:
            rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
            if not rep.get("log_ready"):
                threading.Thread(target=_finish, args=(rep["id"], 0), daemon=True).start()
        except (OSError, ValueError, KeyError):
            continue


def list_reports() -> list:
    out = []
    if REPORTS.exists():
        for d in REPORTS.iterdir():
            try:
                rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({k: rep.get(k) for k in ("id", "ts", "env", "status", "log_ready", "source")}
                       | {"title": rep["fields"].get("title", "")})
    return sorted(out, key=lambda r: -r["ts"])


def get(rid: str) -> dict | None:
    d = _dir(rid)
    try:
        rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
    except OSError:
        return None
    try:
        rep["shots"] = shots(rep)
    except Exception:  # noqa: BLE001
        rep["shots"] = []
    rep.pop("env_dir", None)
    for name in ("summary", "timeline"):
        try:
            rep[name] = json.loads((d / f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rep[name] = None
    return rep


def log_text(rid: str) -> str | None:
    try:
        return (_dir(rid) / "log.txt").read_text(encoding="utf-8")
    except OSError:
        return None


def _clean(s, n) -> str:
    return str(s or "").replace("\r", "")[:n]


def save(rid: str, body: dict) -> bool:
    d = _dir(rid)
    with _lock:
        try:
            rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
        except OSError:
            return False
        f = rep["fields"]
        src = body.get("fields") or {}
        # limity IC se jen ukazují (nic se potichu neořezává); tady jen pojistka proti nesmyslům
        for k in ("title", "happened", "expected", "workaround", "severity", "category", "notes"):
            if k in src:
                f[k] = _clean(src[k], 4000)
        if "steps" in src and isinstance(src["steps"], list):
            f["steps"] = [_clean(x, 1000) for x in src["steps"][:30]] or [""]
        if body.get("status") in ("draft", "done"):
            rep["status"] = body["status"]
        _write(d / "report.json", rep)
    return True


def delete(rid: str) -> bool:
    d = _dir(rid)
    if not d.exists():
        return False
    shutil.rmtree(d)
    return True


def folder(rid: str) -> str | None:
    d = _dir(rid)
    return str(d) if (d / "report.json").exists() else None


def export(rid: str) -> str | None:
    """Složka s textem reportu a výřezem logu do Dokumentů (k přiložení / archivaci)."""
    rep = get(rid)
    if not rep:
        return None
    docs = Path.home() / "Documents" / "SC Telemetry reports"
    out = docs / rid
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.txt").write_text(as_text(rep), encoding="utf-8")
    src = _dir(rid) / "log.txt"
    if src.exists():
        shutil.copy2(src, out / "Game-log-excerpt.txt")
    for f in (_dir(rid) / ATTACH_DIR).glob("*") if (_dir(rid) / ATTACH_DIR).exists() else []:
        shutil.copy2(f, out / f.name)
    return str(out)


def _utc(t) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC") if t else "?"


def _shard(rep: dict) -> str:
    st = ((rep.get("at") or {}).get("state") or {})
    return st.get("shard") or (rep.get("summary") or {}).get("shard") or "?"


def perf_text(pf: dict) -> str:
    out = []
    if "server_fps" in pf:
        out.append(f"server {pf['server_fps']} fps (max frame {pf.get('server_frame_max_ms', '?')} ms, hitches {pf.get('server_hitches', 0)})")
    if "ping_ms" in pf:
        out.append(f"ping {pf['ping_ms']} ms" + (f", packet loss {pf['loss_pct']} %" if pf.get("loss_pct") else ""))
    if "client_fps" in pf:
        out.append(f"client {pf['client_fps']} fps")
    return ", ".join(out)


def as_text(rep: dict) -> str:
    f, s = rep["fields"], rep.get("summary") or {}
    steps = [x for x in f.get("steps", []) if x.strip()]
    lines = [f"Title: {f.get('title', '')}", "", "Steps to reproduce:"]
    lines += [f"{i}. {x}" for i, x in enumerate(steps, 1)] or ["-"]
    lines += ["", "What happened:", f.get("happened", ""), "", "Expected:", f.get("expected", ""), "",
              "Workaround:", f.get("workaround", "") or "-", "",
              f"Severity: {f.get('severity') or '-'}   Category: {f.get('category') or '-'}", "",
              f"Time: {_utc(rep['ts'])}   Environment: {rep.get('env') or '?'}",
              f"Build: {s.get('version') or '?'} ({s.get('branch') or '?'}, CL {s.get('changelist') or '?'})",
              f"Shard: {_shard(rep)}"]
    at = rep.get("at") or {}
    st, pf = at.get("state") or {}, at.get("perf") or {}
    if st.get("location"):
        lines.append(f"Location: {st['location']}" + (f" (jurisdiction {st['jurisdiction']})" if st.get("jurisdiction") else "")
                     + (", armistice zone" if st.get("armistice") else ""))
    if st.get("ship"):
        lines.append(f"Ship: {st['ship']}" + (" (landed)" if st.get("landed") else ""))
    if pf:
        lines.append("Performance at the time: " + perf_text(pf))
    if f.get("notes"):
        lines += ["", "Notes:", f["notes"]]
    return "\n".join(lines) + "\n"
