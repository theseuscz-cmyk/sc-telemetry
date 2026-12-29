"""Issue #1 (5.0): nákup komodity s auto-loadem do lodi a claim pojistky.

Spuštění: .venv\\Scripts\\python.exe -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import logwatch  # noqa: E402
from app import Store  # noqa: E402

GUID = "7f4599b0-a2b2-4178-8c7e-13292054ab20"  # Laranite
# řádky ze snapshotu reportéra (29. 12. 2026, 5.0.205.51942), playerId vynechán
BUY = ("<2026-12-29T12:52:19.677Z> [Notice] <CEntityComponentCommodityUIProvider::SendCommodityBuyRequest> "
       "Sending SShopCommodityBuyRequest - playerId[x] shopId[989347423848] shopName[SCShop_Admin_lt_base_g] "
       "kioskId[989347423847] price[1243091.000000] shopPricePerCentiSCU[73.993500] "
       f"resourceGUID[{GUID}] autoLoading[1] quantity[16800.000000 cSCU] Cargo Box Data: "
       "boxSize[8.000000] | unitAmount[21] [Team_CoreGameplayFeatures][Shops][UI]")
CLAIM = ("<2026-12-29T12:51:23.606Z> [Notice] <Claim request sent> Sending claim request "
         "[451e591e-c837-d48e-8daf-2632e6dccb85] to server for entitlement "
         "[urn:sc:global:entitlement:uuid:019e75fa-2791-7043-a796-29218f7aaa99]. Expedited: 0 "
         "[Team_GameServices][ASOP][Entitlement][Insurance]")


class Issue1(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.led = self.store.ledger

    def tx(self, ts, diff):
        cur = self.store.db.execute(
            "INSERT INTO balance(ts, env, value, diff, kind) VALUES (?, 'LIVE', 0, ?, 'tx')", (ts, diff))
        return cur.lastrowid

    def test_autoload_buy_matches_real_charge(self):
        e = logwatch.parse_line(BUY)
        self.assertEqual((e["type"], e["qty"], e["amount"]), ("tdd_buy", 168.0, 1243091))
        self.led.add_events("LIVE", [e])
        tx = self.tx(e["ts"] + 2, -1247231)  # strženo podle reportéra: +0,33 % proti logu
        self.led.match(now=e["ts"] + 600, since=0)
        cat = self.store.db.execute("SELECT category FROM balance WHERE id=?", (tx,)).fetchone()[0]
        self.assertEqual(cat, "tdd")
        # náklad v přehledu TDD = skutečně stržená částka, ne cena z logu
        c = self.led.tdd("LIVE")["commodities"][0]
        self.assertEqual(c["buy_amount"], 1247231)

    def test_surcharge_only_upwards(self):
        e = logwatch.parse_line(BUY)
        self.led.add_events("LIVE", [e])
        tx = self.tx(e["ts"] + 2, -1243091 + 5000)  # levnější než log = cizí platba
        self.led.match(now=e["ts"] + 600, since=0)
        cat = self.store.db.execute("SELECT category FROM balance WHERE id=?", (tx,)).fetchone()[0]
        self.assertNotEqual(cat, "tdd")

    def test_claim_50_format(self):
        e = logwatch.parse_line(CLAIM)
        self.assertEqual(e["type"], "claim")
        self.assertEqual(e["item"], "019e75fa-2791-7043-a796-29218f7aaa99")


if __name__ == "__main__":
    unittest.main()
