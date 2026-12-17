"""Minimální čtečka Star Citizen DataCore (Game2.dcb v6+) – jen pro item_types.py (katalog blueprintů).

Record = 36 B: jméno (blob), soubor (text), tag, index struktury, GUID, index instance. Ověřeno na LIVE 4.x (12/2026).
"""
import struct
import uuid


class DCB:
    def __init__(self, data):
        """data = obsah Game2.dcb (bytes) nebo cesta k němu."""
        b = self.b = data if isinstance(data, (bytes, bytearray)) else open(data, "rb").read()
        o = 0
        _, self.version = struct.unpack_from("<ii", b, o); o += 8
        o += 8  # 4x u16
        names = ["struct", "prop", "enum", "mapping", "record", "bool", "i8", "i16", "i32", "i64",
                 "u8", "u16", "u32", "u64", "f32", "f64", "guid", "string", "locale", "enumv",
                 "strong", "weak", "ref", "enumopt", "textlen", "bloblen"]
        c = dict(zip(names, struct.unpack_from("<" + "I" * len(names), b, o))); o += 4 * len(names)
        self.c = c
        def tbl(fmt, n):
            nonlocal o
            sz = struct.calcsize(fmt)
            r = [struct.unpack_from(fmt, b, o + i * sz) for i in range(n)]
            o += sz * n
            return r
        self.structs = tbl("<IIHHI", c["struct"])
        self.props = tbl("<IHHHH", c["prop"])
        self.enums = tbl("<IHH", c["enum"])
        self.mappings = tbl("<II", c["mapping"])
        self.records = tbl("<IIII16sHH", c["record"])
        def arr(fmt, n):
            nonlocal o
            sz = struct.calcsize(fmt)
            r = list(struct.iter_unpack(fmt, b[o:o + sz * n])) if n else []
            o += sz * n
            return [x[0] if len(x) == 1 else x for x in r]
        self.v = {}
        self.v["i8"] = arr("<b", c["i8"]); self.v["i16"] = arr("<h", c["i16"])
        self.v["i32"] = arr("<i", c["i32"]); self.v["i64"] = arr("<q", c["i64"])
        self.v["u8"] = arr("<B", c["u8"]); self.v["u16"] = arr("<H", c["u16"])
        self.v["u32"] = arr("<I", c["u32"]); self.v["u64"] = arr("<Q", c["u64"])
        self.v["bool"] = arr("<?", c["bool"]); self.v["f32"] = arr("<f", c["f32"])
        self.v["f64"] = arr("<d", c["f64"]); self.v["guid"] = arr("<16s", c["guid"])
        self.v["string"] = arr("<I", c["string"]); self.v["locale"] = arr("<I", c["locale"])
        self.v["enumv"] = arr("<I", c["enumv"]); self.v["strong"] = arr("<II", c["strong"])
        self.v["weak"] = arr("<II", c["weak"]); self.v["ref"] = arr("<I16s", c["ref"])
        self.v["enumopt"] = arr("<I", c["enumopt"])
        self.text_off = o; o += c["textlen"]
        self.blob_off = o; o += c["bloblen"]
        # struct instance layout
        self.attrs = [self._attrs(i) for i in range(len(self.structs))]
        self.size = {}
        for i in range(len(self.structs)):
            self._size(i)
        self.inst_off = {}
        for cnt, si in self.mappings:
            self.inst_off[si] = (o, cnt)
            o += cnt * self.size[si]
        self.end = o
        self.rec_by_guid = {r[4]: r for r in self.records}

    def _str(self, base, off):
        e = self.b.index(b"\0", base + off)
        return self.b[base + off:e].decode("utf-8", "replace")
    def text(self, off): return self._str(self.text_off, off)
    def blob(self, off): return self._str(self.blob_off, off)

    def _attrs(self, si):
        chain = []
        while si != 0xFFFFFFFF:
            chain.append(si); si = self.structs[si][1]
        out = []
        for s in reversed(chain):
            _, _, n, first, _ = self.structs[s]
            out += list(range(first, first + n))
        return out

    SZ = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 2, 8: 4, 9: 8, 0xA: 4, 0xB: 4, 0xC: 8, 0xD: 4,
          0xE: 16, 0xF: 4, 0x110: 8, 0x210: 8, 0x310: 20}
    def _size(self, si):
        if si in self.size: return self.size[si]
        t = 0
        for p in self.attrs[si]:
            _, psi, dt, conv, _ = self.props[p]
            if conv != 0: t += 8
            elif dt == 0x10: t += self._size(psi)
            else: t += self.SZ[dt]
        self.size[si] = t
        return t

    def sname(self, si): return self.blob(self.structs[si][0])
    def pname(self, p): return self.blob(self.props[p][0])

    ARRKEY = {1: "bool", 2: "i8", 3: "i16", 4: "i32", 5: "i64", 6: "u8", 7: "u16", 8: "u32", 9: "u64",
              0xA: "string", 0xB: "f32", 0xC: "f64", 0xD: "locale", 0xE: "guid", 0xF: "enumv",
              0x110: "strong", 0x210: "weak", 0x310: "ref"}

    def _scalar(self, dt, raw):
        if dt == 0xA or dt == 0xD or dt == 0xF: return self.text(raw)
        if dt == 0xE: return str(uuid.UUID(bytes_le=raw))
        return raw

    def instance(self, si, idx, depth=0, maxdepth=6):
        if si == 0xFFFFFFFF or idx == 0xFFFFFFFF: return None
        base, cnt = self.inst_off[si]
        return self._read(si, base + idx * self.size[si], depth, maxdepth)

    def _ptr(self, dt, val, depth, maxdepth):
        if dt == 0x110:
            si, ix = val
            if depth >= maxdepth: return f"<{self.sname(si) if si != 0xFFFFFFFF else None}>"
            return self.instance(si, ix, depth + 1, maxdepth)
        if dt == 0x310:
            _, g = val
            r = self.rec_by_guid.get(g)
            return f"@{self.blob(r[0])}" if r else None
        if dt == 0x210: return "<weak>"
        return val

    def _read(self, si, o, depth, maxdepth):
        d = {"_type": self.sname(si)}
        b = self.b
        for p in self.attrs[si]:
            name = self.pname(p)
            _, psi, dt, conv, _ = self.props[p]
            if conv != 0:
                cnt, first = struct.unpack_from("<II", b, o); o += 8
                if dt == 0x10:
                    d[name] = [self.instance(psi, first + i, depth + 1, maxdepth) for i in range(cnt)] if depth < maxdepth else f"[{cnt}]"
                else:
                    a = self.v[self.ARRKEY[dt]]
                    vals = a[first:first + cnt]
                    if dt == 0xF:  # enum arrays hold text offsets
                        d[name] = [self.text(x) for x in vals]
                    elif dt in (0x110, 0x310, 0x210):
                        d[name] = [self._ptr(dt, x, depth, maxdepth) for x in vals]
                    elif dt in (0xA, 0xD):
                        d[name] = [self.text(x) for x in vals]
                    elif dt == 0xE:
                        d[name] = [str(uuid.UUID(bytes_le=x)) for x in vals]
                    else:
                        d[name] = vals
            elif dt == 0x10:
                d[name] = self._read(psi, o, depth + 1, maxdepth) if depth < maxdepth else "<inline>"
                o += self.size[psi]
            else:
                sz = self.SZ[dt]
                fmt = {1: "<?", 2: "<b", 3: "<h", 4: "<i", 5: "<q", 6: "<B", 7: "<H", 8: "<I", 9: "<Q",
                       0xA: "<I", 0xB: "<f", 0xC: "<d", 0xD: "<I", 0xE: "<16s", 0xF: "<I",
                       0x110: "<II", 0x210: "<II", 0x310: "<I16s"}[dt]
                val = struct.unpack_from(fmt, b, o)
                val = val[0] if len(val) == 1 else val
                if dt in (0x110, 0x210, 0x310): d[name] = self._ptr(dt, val, depth, maxdepth)
                else: d[name] = self._scalar(dt, val)
                o += sz
        return d

    def rname(self, r): return self.blob(r[0])   # „CraftingBlueprintRecord.BP_CRAFT_…“
    def rfile(self, r): return self.text(r[1])   # „libs/foundry/records/…xml“

    def record(self, r, maxdepth=6):
        return self.instance(r[3], r[5], 0, maxdepth)
