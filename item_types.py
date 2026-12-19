"""Data pro stránku Blueprinty ze souborů hry (assets/item_types.json):

- types: zobrazovaný název předmětu -> typ (řádek „Item Type: …“ v popisu v anglickém global.ini)
- keys:  „@item_Name…“ -> název (hra bez textu předmětu zapíše do logu interní klíč)
- craftable: název -> kategorie fabrikátoru, všechny blueprinty, které jde vyrobit (Game2.dcb:
  CraftingBlueprintRecord -> výstupní předmět -> jeho Localization.Name -> global.ini)

Po patchi spustit znovu (~15 s):

    .venv\\Scripts\\pip install zstandard        # jen pro čtení Data.p4k
    .venv\\Scripts\\python item_types.py "C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE\\Data.p4k"

Místo Data.p4k jde zadat i už vytažené soubory: item_types.py global.ini [Game2.dcb]
"""
import collections
import json
import mmap
import re
import struct
import sys
from pathlib import Path

INI = "data/localization/english/global.ini"
DCB_FILE = "data/game2.dcb"
OUT = Path(__file__).parent / "assets" / "item_types.json"
RECIPES = Path(__file__).parent / "assets" / "recipes.json"


def from_p4k(p4k: str, wanted: str) -> bytes:
    """Najde a rozbalí jeden soubor z Data.p4k (ZIP64, komprese zstd = metoda 100)."""
    import zstandard
    with open(p4k, "rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        tail = mm[len(mm) - 65536 - 22:]
        loc = tail.rfind(b"PK\x06\x07")
        eocd = struct.unpack_from("<Q", tail, loc + 8)[0]
        _, cd_size, cd_off = struct.unpack_from("<QQQ", mm, eocd + 32)
        pos, end = cd_off, cd_off + cd_size
        while pos < end:
            (method, csize, usize, nlen, xlen, clen, lho) = (
                struct.unpack_from("<H", mm, pos + 10)[0], *struct.unpack_from("<II", mm, pos + 20),
                *struct.unpack_from("<HHH", mm, pos + 28), struct.unpack_from("<I", mm, pos + 42)[0])
            name = mm[pos + 46:pos + 46 + nlen].decode("utf-8", "replace").replace("\\", "/").lower()
            if name == wanted:
                extra, e = mm[pos + 46 + nlen:pos + 46 + nlen + xlen], 0
                while e + 4 <= len(extra):  # zip64: skutečné velikosti / offset v extra poli
                    hid, hl = struct.unpack_from("<HH", extra, e)
                    if hid == 1:
                        o = e + 4
                        if usize == 0xFFFFFFFF: usize = struct.unpack_from("<Q", extra, o)[0]; o += 8
                        if csize == 0xFFFFFFFF: csize = struct.unpack_from("<Q", extra, o)[0]; o += 8
                        if lho == 0xFFFFFFFF: lho = struct.unpack_from("<Q", extra, o)[0]
                    e += 4 + hl
                ln, lx = struct.unpack_from("<HH", mm, lho + 26)
                data = bytes(mm[lho + 30 + ln + lx:lho + 30 + ln + lx + csize])
                if method == 100:
                    data = zstandard.ZstdDecompressor().decompress(data, max_output_size=max(usize, 1) * 2)
                return data
            pos += 46 + nlen + xlen + clen
    raise SystemExit(f"{wanted} v Data.p4k nenalezen")


def parse_ini(text: str) -> dict:
    kv = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.split(",")[0]] = v
    return kv


def norm(s: str) -> str:
    return " ".join(s.replace("\xa0", " ").split())


def build(kv: dict) -> dict:
    found = collections.defaultdict(collections.Counter)
    keys = {}  # „@item_Name…“ -> název: hra bez textu předmětu zapíše do HUD/logu interní klíč
    for k, v in kv.items():
        # tři tvary klíčů: item_NameX / item_DescX, X_Name / X_Desc, X / X_Desc (těžební hlavy, moduly)
        descs = [k + "_Desc", k + "_desc"]
        if k.lower().startswith("item_name"):
            base = re.sub(r"_SCItem$", "", k[9:], flags=re.I)  # item_NamePOWR_…_SCItem / item_DescPOWR_…
            descs += ["item_Desc" + base, "item_desc" + base]
        elif k.endswith("_Name"):
            descs.append(k[:-5] + "_Desc")
        for dk in descs:
            m = re.search(r"Item Type:\s*([^\\\n]+)", kv.get(dk, ""))
            if m and norm(v) and not v.startswith("@"):
                found[norm(v).lower()][m.group(1).strip()] += 1
                keys["@" + k.lower()] = norm(v)
    return {"types": {n: c.most_common(1)[0][0] for n, c in sorted(found.items())}, "keys": dict(sorted(keys.items()))}


def _loc(low: dict, key) -> str:
    """„@crafting_ui_slotname_case“ -> „Case“ (global.ini); neznámé -> klíč bez @."""
    k = str(key or "").lstrip("@")
    v = norm(low.get(k.lower(), ""))
    return v if v and not v.startswith(("@", "<")) and "PLACEHOLDER" not in v else ""


def recipes(db, low: dict, ents: dict, bps: list) -> dict:
    """Název předmětu -> recept: {"t": čas v s, "slots": [{"n": slot, "opts": [...], "mods": [...]}], "pick": …}
    opts: {"r": surovina, "scu": množství, "q": min. kvalita} nebo {"i": předmět, "qty": kusů, "q": …}
    mods: kterou vlastnost výsledku kvalita suroviny ve slotu mění: {"p": vlastnost, "a": násobek při kvalitě 0,
          "b": při 1000}. Kvalita suroviny je 0–1000."""
    rnames, pnames, inames = {}, {}, {}
    for r in db.records:
        s = db.sname(r[3])
        if s == "ResourceType":
            rnames[db.rname(r)] = _loc(low, (db.record(r, maxdepth=1) or {}).get("displayName")) or db.rname(r).split(".")[-1]
        elif s == "CraftingGameplayPropertyDef":
            pnames[db.rname(r)] = _loc(low, (db.record(r, maxdepth=1) or {}).get("propertyName")) or db.rname(r).split(".")[-1]

    def item_name(ec):
        ec = str(ec or "").lstrip("@")
        if ec not in inames:
            ent = ents.get(ec)
            m = re.search(r'"Localization": \{"_type": "SCItemLocalization", "Name": "@([^"]+)"',
                          json.dumps(db.record(ent, maxdepth=5), default=str)) if ent else None
            inames[ec] = (_loc(low, m.group(1)) if m else "") or ec.split(".")[-1]
        return inames[ec]

    def mods(node):
        out = []
        for c in node.get("context") or []:
            if not isinstance(c, dict):
                continue
            for m in ((c.get("gameplayPropertyModifiers") or {}).get("gameplayPropertyModifiers") or []):
                rng = next((x for x in (m or {}).get("valueRanges") or [] if isinstance(x, dict)), None)
                if not rng:
                    continue
                mod = {"p": pnames.get(str(m.get("gameplayPropertyRecord")).lstrip("@"), "?")}
                for k, v in rng.items():  # Linear: modifierAtStart/End (násobek); IntegerAdditive: jiné klíče
                    if k.endswith("AtStart") and isinstance(v, (int, float)):
                        mod["a"] = round(v, 3)
                    elif k.endswith("AtEnd") and isinstance(v, (int, float)):
                        mod["b"] = round(v, 3)
                if "Additive" in str(rng.get("_type")):
                    mod["add"] = True  # přičítá se (celé číslo), nenásobí
                out.append(mod)
        return out

    def cost(node, slots):
        t = node.get("_type")
        if t == "CraftingCost_Resource":
            return {"r": rnames.get(str(node.get("resource")).lstrip("@"), "?"),
                    "scu": round((node.get("quantity") or {}).get("standardCargoUnits", 0), 4), "q": node.get("minQuality", 0)}
        if t == "CraftingCost_Item":
            return {"i": item_name(node.get("entityClass")), "qty": node.get("quantity", 1), "q": node.get("minQuality", 0)}
        if t == "CraftingCost_Select":
            opts = node.get("options") or []
            leaf = [cost(o, slots) for o in opts if o.get("_type") != "CraftingCost_Select"]
            name = _loc(low, (node.get("nameInfo") or {}).get("displayName")) or str((node.get("nameInfo") or {}).get("debugName") or "").title()
            if leaf:  # slot: vybírá se `count` z možností (většinou 1 z 1)
                slots.append({"n": name, "opts": [x for x in leaf if x], "need": node.get("count", 1), "mods": mods(node)})
            subs = [o for o in opts if o.get("_type") == "CraftingCost_Select"]
            if subs and node.get("count", len(subs)) < len(subs):
                slots.append({"n": "", "choose": node.get("count"), "of": len(subs)})  # „vyber N z M slotů:“ (před nimi)
            for o in subs:
                cost(o, slots)
        return None

    out = {}
    for r in bps:
        bp = (db.record(r, maxdepth=14) or {}).get("blueprint") or {}
        ent = ents.get(str((bp.get("processSpecificData") or {}).get("entityClass") or "").lstrip("@")) \
            if isinstance(bp.get("processSpecificData"), dict) else None
        tiers = bp.get("tiers") or []
        if not ent or not tiers:
            continue
        name = item_name((bp.get("processSpecificData") or {}).get("entityClass"))
        if not name or name in out:
            continue
        costs = ((tiers[0].get("recipe") or {}).get("costs") or {})
        ct = costs.get("craftTime") or {}
        slots = []
        cost(costs.get("mandatoryCost") or {}, slots)
        out[name] = {"t": round(ct.get("days", 0) * 86400 + ct.get("hours", 0) * 3600 + ct.get("minutes", 0) * 60
                                + ct.get("seconds", 0)), "slots": slots}
    return dict(sorted(out.items(), key=lambda x: x[0].lower()))


def craftable(dcb_bytes: bytes, kv: dict, types: dict) -> dict:
    """Název -> kategorie (VehicleComponentS1, FPSArmours…) pro každý vyrobitelný blueprint.
    Chybějící typy doplní do types z popisu, na který odkazuje předmět (Localization.Description)."""
    from dcb import DCB
    db = DCB(dcb_bytes)
    low = {k.lower(): v for k, v in kv.items()}
    ents, bps = {}, []
    for r in db.records:
        s = db.sname(r[3])
        if s == "EntityClassDefinition":
            ents[db.rname(r)] = r
        elif s == "CraftingBlueprintRecord":
            bps.append(r)
    out = {}
    for r in bps:
        bp = (db.record(r, maxdepth=3) or {}).get("blueprint") or {}
        psd = bp.get("processSpecificData")
        ent = ents.get(str((psd or {}).get("entityClass") or "").lstrip("@")) if isinstance(psd, dict) else None
        if not ent:
            continue  # rozebírání (dismantle) apod. – nic nevyrábí
        m = re.search(r'"Localization": \{"_type": "SCItemLocalization", "Name": "@([^"]+)"[^}]*?"Description": "@([^"]+)"',
                      json.dumps(db.record(ent, maxdepth=5), default=str))
        name = norm(low.get(m.group(1).lower(), "")) if m else ""
        if name and not name.startswith(("@", "<")) and "PLACEHOLDER" not in name:
            out.setdefault(name, str(bp.get("category") or "").split(".")[-1])
            t = re.search(r"Item Type:\s*([^\\\n]+)", low.get(m.group(2).lower(), ""))
            if t and name.lower() not in types:
                types[name.lower()] = t.group(1).strip()
    craftable.recipes = recipes(db, low, ents, bps)
    return dict(sorted(out.items(), key=lambda x: x[0].lower()))


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
    if src.lower().endswith(".p4k"):
        ini, dcb_bytes = from_p4k(src, INI), from_p4k(src, DCB_FILE)
    else:
        ini = Path(src).read_bytes()
        dcb_bytes = Path(sys.argv[2]).read_bytes() if len(sys.argv) > 2 else None
    kv = parse_ini(ini.decode("utf-8-sig", "replace"))
    out = build(kv)
    if dcb_bytes:
        out["craftable"] = craftable(dcb_bytes, kv, out["types"])
        RECIPES.write_text(json.dumps(craftable.recipes, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"{len(craftable.recipes)} receptů -> {RECIPES}")
        out["types"] = dict(sorted(out["types"].items()))
    elif OUT.exists():  # bez Game2.dcb nechat dosavadní katalog
        out["craftable"] = json.loads(OUT.read_text(encoding="utf-8")).get("craftable", {})
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{len(out['types'])} předmětů, {len(out['keys'])} klíčů, {len(out.get('craftable', {}))} blueprintů -> {OUT}")
