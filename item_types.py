"""Tabulka „zobrazovaný název předmětu -> typ“ pro stránku Blueprinty (assets/item_types.json).

Typ bere z anglického global.ini hry: popis předmětu má řádek „Item Type: Shield Generator“ apod.
Po patchi spustit znovu:

    .venv\\Scripts\\pip install zstandard        # jen pro čtení Data.p4k
    .venv\\Scripts\\python item_types.py "C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE\\Data.p4k"

Místo Data.p4k jde zadat i už vytažený global.ini.
"""
import collections
import json
import mmap
import re
import struct
import sys
from pathlib import Path

INI = "data/localization/english/global.ini"
OUT = Path(__file__).parent / "assets" / "item_types.json"


def ini_from_p4k(p4k: str) -> str:
    """Najde a rozbalí global.ini z Data.p4k (ZIP64, komprese zstd = metoda 100)."""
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
            if name == INI:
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
                return data.decode("utf-8-sig", "replace")
            pos += 46 + nlen + xlen + clen
    raise SystemExit("global.ini v Data.p4k nenalezen")


def build(text: str) -> dict:
    kv = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.split(",")[0]] = v
    norm = lambda s: " ".join(s.replace("\xa0", " ").split())
    found = collections.defaultdict(collections.Counter)
    for k, v in kv.items():
        # tři tvary klíčů: item_NameX / item_DescX, X_Name / X_Desc, X / X_Desc (těžební hlavy, moduly)
        descs = [k + "_Desc", k + "_desc"]
        if k.lower().startswith("item_name"):
            descs += ["item_Desc" + k[9:], "item_desc" + k[9:]]
        elif k.endswith("_Name"):
            descs.append(k[:-5] + "_Desc")
        for dk in descs:
            m = re.search(r"Item Type:\s*([^\\\n]+)", kv.get(dk, ""))
            if m and norm(v) and not v.startswith("@"):
                found[norm(v).lower()][m.group(1).strip()] += 1
    return {n: c.most_common(1)[0][0] for n, c in sorted(found.items())}


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__)
    text = ini_from_p4k(src) if src.lower().endswith(".p4k") else Path(src).read_text("utf-8-sig", "replace")
    types = build(text)
    OUT.write_text(json.dumps(types, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{len(types)} předmětů -> {OUT}")
