"""Čtení Game.log: rozpoznání ekonomických událostí (nákupy, prodeje, TDD, kontrakty, odměny, pojistka).

Každá událost je dict:
    ts      – unix čas
    type    – shop_buy | vehicle_buy | shop_sell | tdd_buy | tdd_sell | reward |
              contract_accept | contract_done | contract_fail | claim |
              asop (otevřený terminál ASOP – claim/zrychlení claimu se od 4.x do logu nezapisuje)
    item    – název předmětu / komodity (GUID) / kontraktu
    shop    – název obchodu
    kiosk   – id kiosku (u TDD stálé pro jedno místo)
    qty     – množství (u TDD v SCU)
    amount  – částka v aUEC (kladná), None u událostí bez částky
"""
from i18n import T
import calendar
import logging
import re
import threading
import time
from pathlib import Path

TS = re.compile(r"^<(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d+))?Z>")
FIELD = re.compile(r"(\w+)\[([^\]]*)\]")

# obchody s vozidly (dealeři) – podle názvu obchodu
VEHICLE_SHOPS = re.compile(r"AstroArmada|NewDeal|Teach|Dealership|Vantage|Showroom|CousinCrow|CrusaderShowroom|Shipyard|Rental", re.I)

NOTIF = re.compile(r'Added notification "([^"\r\n]*)')  # text může pokračovat na dalším řádku (bez uzavírací ")
CONTRACT = re.compile(r"^(KONTRAKT PŘIJAT|KONTRAKT DOKONČEN|KONTRAKT SELHAL|KONTRAKT ZRUŠEN|CONTRACT ACCEPTED|CONTRACT COMPLETE[D]?|"
                      r"CONTRACT FAILED|CONTRACT ABANDONED|CONTRACT WITHDRAWN):\s*(.*?)\s*:?\s*$", re.I)
REWARD = re.compile(r"^(UDĚLENO|AWARDED|RECEIVED)\D*?([\d][\d  ,.]*)\s*aUEC", re.I)
# v logu (cs, 11/2026) je aUEC v hlášení jen u odměn; anglický tvar zatím neověřen -> obecný záchyt kladné částky
ANY_AUEC = re.compile(r"(?<![-−\d])(\d[\d  ,.]*)\s*aUEC", re.I)
HAND = re.compile(r"Attachment\[[^,\]]+, ((?:Food|Drink)_[^,\]]+),")
CORPSE = "CSCActorCorpseUtils::PopulateItemPortForItemRecoveryEntitlement"  # vlastní smrt (telemetrie DEAD nechodí)
REFUEL_DONE = re.compile(r"^(?:ÚKOL SPLNĚN|OBJECTIVE COMPLETED?):\s*Refuel\s+(.+)$", re.I)  # EN tvar neověřen
GAMERULES = re.compile(r'Context Establisher Done> establisher="Network".*?gamerules="([^"]+)"')  # menu vs. vesmír
# start expedice „po události“: povolení ATC (hlášku hra dává při přistání i při odletu, ve dvojici; CZ i EN, [n] je jen pořadí)
# Zóna příměří se nehodí – opouští se už výstupem z výtahu do hangáru.
EXP_TRIGGER = (("hangar", re.compile(r"^(POŽADAVEK NA HANGÁR DOKONČEN|Hangar Request Completed)", re.I)),)
# získaný blueprint – HUD hláška je anglicky i v české hře (ověřeno 4/2026–12/2026)
# (název může obsahovat uvozovky: Arclight "Midnight" Pistol -> NOTIF nestačí, konec je až `: " [n]`)
# konec mise – jazykově nezávislý řádek (4.x i 5.0). V 5.0 už není notifikace „KONTRAKT DOKONČEN:“, jen tohle.
END_MISSION = re.compile(r"<EndMission> Ending mission for player\. MissionId\[([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\].*?CompletionType\[(\w+)\]")
NOTIF_MISSION = re.compile(r"MissionId: \[([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\]")
END_TYPES = {"Complete": "contract_done", "Fail": "contract_fail", "Abandon": "contract_cancel"}  # Deactivate = bez výplaty
_missions: dict = {}   # MissionId -> název z „KONTRAKT PŘIJAT“
_ended: dict = {}      # MissionId -> čas (konec už zapsaný – 4.x má notifikaci i EndMission, počítat jednou)
_dup = [False]         # poslední parse_line vrátil None jen kvůli dedupe -> diagnostika ho počítá jako přečtený


def _remember(store: dict, key, value, limit=500):
    store[key] = value
    if len(store) > limit:
        store.pop(next(iter(store)))


BLUEPRINT = re.compile(r'Added notification "Received Blueprint:\s*(.+?)\s*:?\s*" \[\d+\]', re.I)


def blueprint(raw: str):
    """(název, ts) z řádku s HUD hláškou o blueprintu, jinak None."""
    if "Received Blueprint" not in raw:
        return None
    m = BLUEPRINT.search(raw)
    ts = parse_ts(raw) if m else None
    if ts is None:
        return None
    return " ".join(m.group(1).replace("\xa0", " ").split()), ts
CLAIM = re.compile(r"New Insurance Claim Request - entitlementURN: (\S+?),")
# 5.0: „<Claim request sent> Sending claim request [id] to server for entitlement [urn:…]. Expedited: 0“
CLAIM_50 = re.compile(r"<Claim request sent> .*?for entitlement \[([^\]]+)\]\.\s*Expedited:\s*(\d)")


def parse_ts(line: str):
    m = TS.match(line)
    if not m:
        return None
    y, mo, d, h, mi, s, frac = m.groups()
    t = calendar.timegm((int(y), int(mo), int(d), int(h), int(mi), int(s)))
    return t + (float("0." + frac) if frac else 0.0)


def _num(s):
    try:
        return float(s.split()[0].replace(",", ""))
    except (ValueError, AttributeError, IndexError):
        return None


# pronájem lodi: offering = index volby délky. 0 = 1 den a 1 = 3 dny sedí s cenami (Cutlass 52 920 / 142 884);
# 2 = 7 a 3 = 30 dní podle nabídky ve hře (zatím neviděno). Pronájem zdarma na IAE trvá 48 h (ověřeno 28. 11. 2026).
RENT_DAYS = {0: 1, 1: 3, 2: 7, 3: 30}
IAE_RENT_DAYS = 2


def rental_event(ts, f):
    price = _num(f.get("client_price"))
    shop = f.get("shopName", "")
    try:
        offering = int(f.get("offering", "0"))
    except ValueError:
        offering = 0
    days = IAE_RENT_DAYS if "IAE" in shop or not price else RENT_DAYS.get(offering)
    return {"ts": ts, "type": "rental", "item": f.get("itemName", ""), "shop": shop, "kiosk": f.get("kioskId"),
            "qty": days, "amount": round(price) if price else None}  # zdarma = bez platby k párování


def parse_line(line: str):
    _dup[0] = False
    if "[Notice]" not in line:
        return None
    ts = parse_ts(line)
    if ts is None:
        return None

    if "SendShopBuyRequest" in line or "SendStandardItemBuyRequest" in line or "SendShopSellRequest" in line:
        f = dict(FIELD.findall(line))
        shop, item = f.get("shopName", ""), f.get("itemName", "")
        price = _num(f.get("client_price"))
        if price is None:
            return None
        if "SellRequest" in line:
            typ = "shop_sell"
        elif VEHICLE_SHOPS.search(shop):
            typ = "vehicle_buy"
        else:
            typ = "shop_buy"
        return {"ts": ts, "type": typ, "item": item, "shop": shop, "kiosk": f.get("kioskId"),
                "qty": _num(f.get("quantity")), "amount": round(price)}

    if "populating refinery list flash" in line:  # otevřený terminál rafinérie (zakázka rafinace se nezapisuje)
        return {"ts": ts, "type": "refinery_open", "item": "", "shop": None, "kiosk": None, "qty": None, "amount": None}

    if "Sending SShopRefineryRequest" in line:  # „Prodat rafinérii“ – částka v logu není, páruje se podle času
        f = dict(FIELD.findall(line))
        return {"ts": ts, "type": "refinery_sell", "item": "", "shop": f.get("shopName"), "kiosk": f.get("kioskId"),
                "qty": None, "amount": None}

    if "SendRentalRequest" in line:
        f = dict(FIELD.findall(line))
        return rental_event(ts, f)

    if "SendCommodityBuyRequest" in line or "SendCommoditySellRequest" in line:
        f = dict(FIELD.findall(line))
        buy = "BuyRequest" in line
        amount = _num(f.get("price") if buy else f.get("amount"))
        qty = _num(f.get("quantity"))
        if amount is None:
            return None
        if buy and qty is not None and "cSCU" in f.get("quantity", ""):
            qty = qty / 100  # centiSCU -> SCU
        return {"ts": ts, "type": "tdd_buy" if buy else "tdd_sell", "item": f.get("resourceGUID", ""),
                "shop": f.get("shopName", ""), "kiosk": f.get("kioskId"), "qty": qty, "amount": round(amount)}

    if "<OnRequestFetchVehicles> Fetching player vehicle list" in line:
        return {"ts": ts, "type": "asop", "item": "Terminál ASOP", "shop": None, "kiosk": None,
                "qty": None, "amount": None}

    if "<Claim request sent>" in line:
        m = CLAIM_50.search(line)
        if m:
            return {"ts": ts, "type": "claim", "item": m.group(1).rsplit(":", 1)[-1], "shop": None,
                    "kiosk": None, "qty": None, "amount": None}
        return None

    if "CWallet::ProcessClaimToNextStep" in line:
        m = CLAIM.search(line)
        if m:
            return {"ts": ts, "type": "claim", "item": m.group(1).rsplit(":", 1)[-1], "shop": None,
                    "kiosk": None, "qty": None, "amount": None}
        return None

    if "<AttachmentReceived>" in line and "weapon_attach_hand_right" in line:
        # stánek s jídlem/pitím se jako nákup neloguje – koupené se ale hned objeví v ruce (párování ±10 s)
        m = HAND.search(line)
        if m:
            return {"ts": ts, "type": "food", "item": m.group(1), "shop": None, "kiosk": None,
                    "qty": None, "amount": None}
        return None

    if CORPSE in line and "Class(body_" in line:
        # při smrti hra zapíše blok řádků (jeden na každý předmět); tělo postavy je v každém bloku právě
        # jednou (68/68 smrtí v logu, undersuit jen 67/68) – dedupe_deaths() je jen pojistka
        return {"ts": ts, "type": "death", "item": "", "shop": None, "kiosk": None,
                "qty": None, "amount": None}

    if "<EndMission> Ending mission" in line:
        m = END_MISSION.search(line)
        typ = END_TYPES.get(m.group(2)) if m else None
        if not typ or m.group(1) in _ended:
            _dup[0] = bool(typ)
            return None
        _remember(_ended, m.group(1), ts)
        return {"ts": ts, "type": typ, "item": _missions.get(m.group(1), ""), "shop": None, "kiosk": None,
                "qty": None, "amount": None}

    if "<SHUDEvent_OnNotification> Added notification" in line:
        m = NOTIF.search(line)
        if not m:
            return None
        text = m.group(1).strip()
        f = REFUEL_DONE.match(text)
        if f:  # tankovací kontrakt: za každou dotankovanou loď platba hned (ve stejné sekundě), bez částky v logu
            return {"ts": ts, "type": "refuel_done", "item": f.group(1).strip(" :"), "shop": None, "kiosk": None,
                    "qty": None, "amount": None}
        r = REWARD.match(text) or ANY_AUEC.search(text)  # jiný jazyk hry: jakékoli „N aUEC“ v hlášení
        if r:
            amount = _num(r.group(r.lastindex).replace(" ", "").replace(" ", ""))
            if amount:
                return {"ts": ts, "type": "reward", "item": "Odměna", "shop": None, "kiosk": None,
                        "qty": None, "amount": round(amount)}
        c = CONTRACT.match(text)
        if c:
            kind = c.group(1).upper()
            typ = "contract_done" if ("DOKON" in kind or "COMPLETE" in kind) else \
                  "contract_fail" if ("SELHAL" in kind or "FAIL" in kind) else \
                  "contract_cancel" if ("ZRUŠEN" in kind or "ABANDON" in kind or "WITHDRAWN" in kind) else "contract_accept"
            mid = NOTIF_MISSION.search(line)
            mid = mid.group(1) if mid and not mid.group(1).startswith("00000000-") else None
            if mid and typ == "contract_accept":
                _remember(_missions, mid, c.group(2).strip(" :"))
            elif mid:
                if mid in _ended:
                    _dup[0] = True
                    return None  # konec už zapsal řádek EndMission
                _remember(_ended, mid, ts)
            return {"ts": ts, "type": typ, "item": c.group(2).strip(" :"), "shop": None, "kiosk": None,
                    "qty": None, "amount": None}
    return None


# diagnostika: podle čeho poznám řádek, který *měl* být rozpoznán (i když se formát změní)
LOG_SOURCES = {
    "shop_buy": ("Nákupy v obchodech", lambda l: "SendShopBuyRequest" in l),
    "vehicle_buy": ("Nákupy vozidel", lambda l: "SendStandardItemBuyRequest" in l),
    "shop_sell": ("Prodej v obchodech", lambda l: "SendShopSellRequest" in l),
    "rental": ("Pronájmy lodí", lambda l: "SendRentalRequest" in l),
    "refinery_sell": ("Prodej rafinérii", lambda l: "Sending SShopRefineryRequest" in l),
    "tdd_buy": ("TDD nákupy", lambda l: "SendCommodityBuyRequest" in l),
    "tdd_sell": ("TDD prodeje", lambda l: "SendCommoditySellRequest" in l),
    "claim": ("Pojistka", lambda l: "New Insurance Claim Request" in l or "<Claim request sent>" in l),
    "asop": ("Terminál ASOP", lambda l: "<OnRequestFetchVehicles> Fetching player vehicle list" in l),
    "death": ("Vlastní smrt", lambda l: "CSCActorCorpseUtils" in l and "body_" in l),
    "contract": ("Kontrakty", lambda l: ("Added notification" in l and
                  re.search(r'"(KONTRAKT (PŘIJAT|DOKONČEN|SELHAL)|CONTRACT (ACCEPTED|COMPLETE|FAILED))', l, re.I))
                  or ("<EndMission> Ending mission" in l and re.search(r"CompletionType\[(Complete|Fail|Abandon)\]", l))),
    "reward": ("Odměny", lambda l: "Added notification" in l and re.search(r'"[^"]*\d\s*aUEC', l, re.I)),
}


def classify(line: str):
    """Ke kterému zdroji řádek patří (nezávisle na tom, jestli ho parse_line umí přečíst)."""
    if "[Notice]" not in line:
        return None
    for key, (_, test) in LOG_SOURCES.items():
        if test(line):
            return key
    return None


DEATH_GAP = 60  # řádky smrti blíž než tolik sekund od předchozího = stejná smrt


def dedupe_deaths(ev, last: list) -> bool:
    """True = událost nechat. Ze smrti nechá jen první řádek bloku (last = [čas posledního řádku smrti])."""
    if ev["type"] != "death":
        return True
    prev, last[0] = last[0], ev["ts"]
    return ev["ts"] - prev > DEATH_GAP


def parse_file(path: Path):
    last = [0]
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            ev = parse_line(line)
            if ev and dedupe_deaths(ev, last):
                yield ev


class LogWatcher(threading.Thread):
    """Průběžně čte Game.log prostředí, ve kterém běží hra, a předává události do úložiště."""

    def __init__(self, store, collector, interval: float = 1.0):
        super().__init__(daemon=True)
        self.store, self.collector, self.interval = store, collector, interval
        self.path = None
        self.env = None
        self.pos = 0
        self.file_id = None  # (čas vytvoření souboru) – nový běh hry = nový soubor
        self.reset_stats()

    def reset_stats(self):
        self.lines = 0
        self.seen = {k: 0 for k in LOG_SOURCES}    # řádky, které vypadají jako daný zdroj
        self.parsed = {k: 0 for k in LOG_SOURCES}  # …a podařilo se je přečíst
        self.events = 0
        self.last_event = None
        self._logged = set()
        self._last_death = [0]

    def account(self, raw: str, ev):
        """Statistika pro diagnostiku formátu logu."""
        self.lines += 1
        if ev:
            self.events += 1
            self.last_event = ev["ts"]
        key = classify(raw)
        if key is None:
            return
        self.seen[key] += 1
        if ev or _dup[0]:  # dedupe (konec kontraktu zapsaný dvakrát) = přečteno
            self.parsed[key] += 1
        elif key not in self._logged:  # ukázka nerozpoznaného řádku – pro rychlou opravu po patchi
            self._logged.add(key)
            logging.warning("Game.log: nerozpoznaný řádek (%s): %s", key, raw[:400])

    def diag(self) -> dict:
        """Zdroj je podezřelý, když se v tomto běhu hry objevil (≥2×), ale nepodařilo se přečíst nic."""
        out = []
        for key, (label, _) in LOG_SOURCES.items():
            seen, ok = self.seen[key], self.parsed[key]
            status = "broken" if seen >= 2 and ok == 0 else "partial" if seen >= 3 and ok < seen * 0.5 else                      "ok" if seen else "unseen"
            out.append({"key": key, "label": T(f"src.{key}"), "seen": seen, "parsed": ok, "status": status})
        return {"file": str(self.path) if self.path else None, "lines": self.lines, "events": self.events,
                "last_event": self.last_event, "sources": out}

    def _log_target(self):
        d = getattr(self.collector, "env_dir", None)
        return (Path(d) / "Game.log", self.collector.env) if d else (None, None)

    def run(self):
        while True:
            try:
                self.poll()
                self.store.match()  # spárovat nové události se změnami zůstatku
            except Exception:  # noqa: BLE001
                logging.exception("logwatch")
            time.sleep(self.interval)

    def _backfill_rentals(self, env_dir: Path, env):
        """Pronájmy trvají až 30 dní -> dohledat je i ve starších logech (logbackups), aby běžel odpočet."""
        since = time.time() - 31 * 86400
        evs = []
        for p in (env_dir / "logbackups").glob("*.log"):
            try:
                if p.stat().st_mtime < since:
                    continue
                with open(p, encoding="utf-8", errors="replace") as fh:
                    evs += [ev for line in fh if "SendRentalRequest" in line
                            for ev in [parse_line(line)] if ev and ev["ts"] >= since]
            except OSError:
                pass
        if evs:
            self.store.add_events(env, evs)
            logging.info("pronájmy ze starších logů: %d", len(evs))

    def _backfill_blueprints(self, env_dir: Path, env):
        """Blueprinty ze všech starších logů; každý soubor v logbackups se čte jen jednou (už se nemění)."""
        if not hasattr(self.store, "add_blueprints"):
            return
        done, found, files = self.store.scanned_logs(env), [], []
        for p in (env_dir / "logbackups").glob("*.log"):
            if p.name in done:
                continue
            try:
                with open(p, "rb") as fh:
                    for line in fh:
                        if b"Received Blueprint" in line:
                            bp = blueprint(line.decode("utf-8", errors="replace"))
                            if bp:
                                found.append(bp)
                files.append(p.name)
            except OSError:
                pass
        if found:
            self.store.add_blueprints(env, found)
        if files:
            self.store.mark_scanned(env, files)
            logging.info("blueprinty ze starších logů: %d (%d souborů)", len(found), len(files))

    def poll(self):
        path, env = self._log_target()
        if path is None or not path.exists():
            return
        st = path.stat()
        file_id = getattr(st, "st_birthtime", None) or st.st_ctime
        if path != self.path or file_id != self.file_id or st.st_size < self.pos:
            if env != self.env:
                self._backfill_rentals(path.parent, env)
            self._backfill_blueprints(path.parent, env)  # i po restartu hry: předchozí Game.log je teď v logbackups
            self.path, self.env, self.file_id, self.pos = path, env, file_id, 0
            self.reset_stats()
            if self.collector is not None:
                self.collector.in_menu = True  # nový běh hry začíná v menu; čtení logu od začátku stav upřesní
        if st.st_size == self.pos:
            return
        events, bps = [], []
        with open(path, "rb") as fh:
            fh.seek(self.pos)
            chunk = fh.read()
        end = chunk.rfind(b"\n")
        if end < 0:
            return
        self.pos += end + 1
        for raw in chunk[: end + 1].decode("utf-8", errors="replace").splitlines():
            m = GAMERULES.search(raw)
            if m and self.collector is not None:
                self.collector.in_menu = m.group(1) != "SC_Default"  # SC_Frontend = hlavní menu, EA_* = Arena Commander
            if "SHUDEvent_OnNotification" in raw and hasattr(self.store, "expedition_trigger"):  # store = Ledger
                n = NOTIF.search(raw)
                for kind, rx in EXP_TRIGGER:
                    if n and rx.match(n.group(1)):
                        ts = parse_ts(raw)
                        if ts is not None:
                            self.store.expedition_trigger(kind, ts)
                bp = blueprint(raw)
                if bp:
                    bps.append(bp)
            ev = parse_line(raw)
            self.account(raw, ev)
            if ev and dedupe_deaths(ev, self._last_death):
                events.append(ev)
        if events:
            self.store.add_events(self.env, events)
        if bps:
            self.store.add_blueprints(self.env, bps)


if __name__ == "__main__":
    # test: python logwatch.py <Game.log nebo složka s logbackups>
    import sys
    from collections import Counter

    p = Path(sys.argv[1])
    files = [p] if p.is_file() else [p / "Game.log", *sorted((p / "logbackups").glob("*.log"))]
    cnt, sums, ex = Counter(), Counter(), {}
    for f in files:
        if not f.exists():
            continue
        for ev in parse_file(f):
            cnt[ev["type"]] += 1
            sums[ev["type"]] += ev["amount"] or 0
            ex.setdefault(ev["type"], []).append(ev)
    for t in sorted(cnt):
        print(f"{t:16} {cnt[t]:6}×  suma {sums[t]:>14,.0f}".replace(",", " "))
        for e in ex[t][-2:]:
            print("     ", time.strftime("%Y-%m-%d %H:%M", time.localtime(e["ts"])), e["item"][:60], "|", e["shop"], "| qty", e["qty"], "| ", e["amount"])
