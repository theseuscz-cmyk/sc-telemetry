"""Falešný GameTelemetryService pro testování bez spuštěné hry.

Posílá ~20 snímků/s. Zůstatek aUEC se mění podle náhodných „akcí“ (nákup, prodej, TDD, kontrakt,
tankování…) a k většině z nich zapíše odpovídající řádek do falešného Game.log (LOG_DIR/Game.log),
stejně jako to dělá skutečná hra.
"""
import random
import sys
import time
from concurrent import futures
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "gen"))

import os  # noqa: E402
import grpc  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc  # noqa: E402

LOG_DIR = None  # nastaví app.py v režimu --mock

SHOP_ITEMS = [("SCShop_Entity_CubbyBlast_Area18", "ksar_smg_energy_01_mag", 298),
              ("SCShop_HotDogBar_Food_RestStop", "Food_hotdog_01_breakfast_a", 16),
              ("SCShop_CasabaOutlet_Lorville", "cds_armor_heavy_core_01", 8_750),
              ("SCShop_LiveFireWeapons_NewBabbage", "behr_rifle_ballistic_01", 4_200),
              ("SCShop_Refinery_Store", "grin_multitool_01_tractorbeam", 450)]
SHIP_PARTS = [("SCShop_ShipWeapon_HDShowcase_Lorville", "KLWE_LaserRepeater_S3", 21_500),
              ("SCShop_Platinum_Bay_PortOlisar", "POWR_JSPN_S02_QuadraCell", 33_000)]
VEHICLES = [("SCShop_AstroArmada_Area18", "ARGO_ATLS", 75_600),
            ("SCShop_NewDeal_Interior_Lorville", "DRAK_Cutlass_Black", 2_116_800)]
COMMODITIES = [("7f4599b0-a2b2-4178-8c7e-13292054ab20", 27.5), ("dc6fbcbb-5990-4ed5-82ee-93152dab7845", 23.4),
               ("60f116f4-c02a-45b2-9ded-333747795124", 5.89), ("accacd33-3a1a-4ec7-8b4a-14b9f028047c", 1.2)]
KIOSKS = ["926800491776", "4658977958720"]
CONTRACTS = ["Pomoc s ochranou oblasti", "MALÁ OBJEDNÁVKA: MATERIÁLY Z MANUAL. MININGU", "OVĚŘENÁ ODMĚNA: Dwight Turlington"]


def action(ts: float):
    """Náhodná akce -> (změna zůstatku, [události ve formátu logwatch], hint)."""
    r = random.random()
    if r < 0.25:
        shop, item, unit = random.choice(SHOP_ITEMS)
        q = random.choice((1, 1, 2, 5))
        return -unit * q, [dict(ts=ts, type="shop_buy", item=item, shop=shop, kiosk="1", qty=q, amount=unit * q)], None
    if r < 0.32:
        shop, item, price = random.choice(SHIP_PARTS)
        return -price, [dict(ts=ts, type="shop_buy", item=item, shop=shop, kiosk="2", qty=1, amount=price)], None
    if r < 0.34:
        shop, item, price = random.choice(VEHICLES[:1])
        return -price, [dict(ts=ts, type="vehicle_buy", item=item, shop=shop, kiosk="3", qty=1, amount=price)], None
    if r < 0.40:
        shop, item, price = random.choice(SHIP_PARTS)
        p = price // 4
        return p, [dict(ts=ts, type="shop_sell", item=item, shop=shop, kiosk="2", qty=1, amount=p)], None
    if r < 0.50:
        guid, unit = random.choice(COMMODITIES)
        scu = random.choice((32, 64, 128, 256))
        amt = round(unit * 100 * scu)
        return -amt, [dict(ts=ts, type="tdd_buy", item=guid, shop="TDD_SCShop-001", kiosk=KIOSKS[0], qty=scu, amount=amt)], None
    if r < 0.60:
        guid, unit = random.choice(COMMODITIES)
        scu = random.choice((32, 64, 128, 256))
        amt = round(unit * 100 * scu * random.uniform(1.1, 1.5))
        return amt, [dict(ts=ts, type="tdd_sell", item=guid, shop="TDD_SCShop-001", kiosk=KIOSKS[1], qty=scu, amount=amt)], None
    if r < 0.70:
        return 500, [dict(ts=ts, type="reward", item="Odměna", amount=500)], None
    if r < 0.78:
        pay = random.randint(15_000, 90_000)
        return pay, [dict(ts=ts - 4, type="contract_done", item=random.choice(CONTRACTS), amount=None)], None
    if r < 0.88:
        return -random.randint(800, 6_000), [], "fuel"
    return (random.randint(300, 20_000) * random.choice((-1, -1, 1))), [], None  # bez záznamu -> nezařazené


def log_line(e) -> str:
    t = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(e["ts"])) + f".{int(e['ts'] % 1 * 1000):03d}Z"
    pre = f"<{t}> [Notice] "
    typ = e["type"]
    if typ in ("shop_buy", "vehicle_buy"):
        tag = "CEntityComponentShoppingProvider::SendStandardItemBuyRequest" if typ == "vehicle_buy" else "CEntityComponentShopUIProvider::SendShopBuyRequest"
        return (pre + f"<{tag}> Sending SShopBuyRequest - player[1] shopId[1] shopName[{e['shop']}] kioskId[{e['kiosk']}] "
                f"client_price[{e['amount']:.6f}] itemClassGUID[x] itemName[{e['item']}] quantity[{e['qty']}]  [Team][Shops][UI]")
    if typ == "shop_sell":
        return (pre + f"<CEntityComponentShopUIProvider::SendShopSellRequest> Sending SShopSellRequest - player[1] shopId[1] shopName[{e['shop']}] "
                f"kioskId[{e['kiosk']}] client_price[{e['amount']:.6f}] itemClassGUID[x] itemName[{e['item']}] quantity[{e['qty']}]  [Team][Shops][UI]")
    if typ == "tdd_buy":
        return (pre + f"<CEntityComponentCommodityUIProvider::SendCommodityBuyRequest> Sending SShopCommodityBuyRequest - player[1] shopId[1] "
                f"shopName[{e['shop']}] kioskId[{e['kiosk']}] price[{e['amount']:.6f}] shopPricePerCentiSCU[1] resourceGUID[{e['item']}] "
                f"autoLoading[1] quantity[{e['qty'] * 100:.6f} cSCU] Cargo Box Data: [Team][Shops][UI]")
    if typ == "tdd_sell":
        return (pre + f"<CEntityComponentCommodityUIProvider::SendCommoditySellRequest> Sending SShopCommoditySellRequest - player[1] shopId[1] "
                f"shopName[{e['shop']}] kioskId[{e['kiosk']}] amount[{e['amount']:.6f}] resourceGUID[{e['item']}] autoLoading[0] "
                f"quantity[{e['qty']}] transactionMode[Location] Cargo Box Data: [Team][Shops][UI]")
    if typ == "reward":
        return pre + f'<SHUDEvent_OnNotification> Added notification "UDĚLENO {e["amount"]} aUEC: " [21] to queue. MissionId: [0] [Missions]'
    if typ == "contract_done":
        return pre + f'<SHUDEvent_OnNotification> Added notification "KONTRAKT DOKONČEN: {e["item"]}: " [5] to queue. MissionId: [1] [Missions]'
    return ""


class FakeGame(api_pb2_grpc.GameTelemetryServiceServicer):
    start_balance = 1_250_000

    def __init__(self):
        self.balance = None
        self.fuel = 0.4

    def TelemetryStream(self, request, context):
        # jako hra 5.0: s MOCK_PASSPHRASE chce metadata „authorization: Bearer <heslo>“
        want = os.environ.get("MOCK_PASSPHRASE")
        if want and dict(context.invocation_metadata()).get("authorization") != f"Bearer {want}":
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing or wrong telemetry passphrase.")
        if self.balance is None:
            self.balance = FakeGame.start_balance
        log = None
        if LOG_DIR:
            Path(LOG_DIR).mkdir(parents=True, exist_ok=True)
            log = open(Path(LOG_DIR) / "Game.log", "a", encoding="utf-8")
        next_change = time.time() + 4
        try:
            while context.is_active():
                now = time.time()
                if now >= next_change:
                    diff, evs, hint = action(now)
                    for e in evs:
                        if log:
                            log.write(log_line(e) + "\n")
                            log.flush()
                    if hint == "fuel":
                        self.fuel = min(1.0, self.fuel + 0.3)
                    self.balance = max(self.balance + diff, 1)
                    next_change = now + random.uniform(4, 9)
                resp = api_pb2.TelemetryStreamResponse()
                resp.actor.state.uec_balance = self.balance
                st = resp.vehicle.state
                st.name = "Cutlass Black"
                st.flight.state.is_landed = True
                st.flight.instruments.hydrogen_fuel = self.fuel
                st.flight.instruments.quantum_fuel = 0.8
                self.fuel = max(0.05, self.fuel - 0.0002)
                yield resp
                time.sleep(0.05)
        finally:
            if log:
                log.close()


def _play(store, env, start, hours, bal):
    """Jedno herní sezení v historii: synchronizace + akce každých pár minut (s událostmi)."""
    sid = store.begin_session(env, bal, start)
    t, end = start, start + hours * 3600
    while True:
        t += random.uniform(120, 900)
        if t >= end:
            break
        diff, evs, hint = action(t - random.uniform(1, 5))
        if hint == "fuel":
            evs = [dict(ts=t - 3, type="fuel_up", item="hydrogen Cutlass Black", amount=None)]
        if evs:
            store.ledger.add_events(env, evs)
        bal = max(bal + diff, 1)
        store.record(env, sid, bal, t)
    store.touch(sid, end)
    return bal


def seed(store, days: int = 20):
    """Naplní prázdnou testovací DB historií herních sezení, aby bylo co vidět v grafech."""
    if store.envs():
        FakeGame.start_balance = store.last_value("LIVE") or FakeGame.start_balance
        return
    now = time.time()
    day0 = now - days * 86400
    bal = 2_350_000
    last_end = 0
    for d in range(days):
        if random.random() < 0.45:  # ten den se nehrálo
            continue
        for _ in range(random.choice((1, 1, 2))):
            start = max(day0 + d * 86400 + random.uniform(10, 21) * 3600, last_end + 1800)
            hours = random.uniform(0.5, 4)
            if start + hours * 3600 > now - 3 * 3600:
                break
            if random.random() < 0.3:  # mezi sezeními jsi hrál bez aplikace -> synchronizace
                bal += random.randint(-50_000, 300_000)
            bal = _play(store, "LIVE", start, hours, bal)
            last_end = start + hours * 3600
            # styl hry: na začátku sezení a občas uprostřed přepnutý
            store.db.execute("INSERT INTO modes VALUES (?, ?)", (start, random.choice(("default", "profit", "fun"))))
            if hours > 1.5 and random.random() < 0.5:
                store.db.execute("INSERT INTO modes VALUES (?, ?)",
                                 (start + hours * 1800, random.choice(("default", "profit", "fun"))))
            store.db.commit()

    # PTU: krátká historie a na konci podezření na wipe
    _play(store, "PTU", now - 2 * 86400, 2, 15_000_000)
    _play(store, "PTU", now - 1 * 86400, 1, 20_000)
    store.db.execute("INSERT INTO modes VALUES (?, ?)", (now - 3 * 3600, "default"))
    store.db.execute("INSERT INTO modes VALUES (?, ?)", (now - 2 * 3600, "profit"))
    store.db.execute("INSERT INTO modes VALUES (?, ?)", (now - 50 * 60, "fun"))
    store.db.commit()
    store.ledger.match(now=now, since=0)
    store.ledger.set_name("kiosk:926800491776", "Lorville – Teasa TDD")
    store.ledger.set_name("kiosk:4658977958720", "Area18 – TDD")
    FakeGame.start_balance = bal


def start(port: int = 0) -> str:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    api_pb2_grpc.add_GameTelemetryServiceServicer_to_server(FakeGame(), server)
    bound = server.add_insecure_port(f"127.0.0.1:{port}")
    server.start()
    start.server = server  # drž referenci
    return f"127.0.0.1:{bound}"
