"""Kontrola, jestli schéma telemetrie ve spuštěné hře odpovídá tomu, co aplikace používá.

Hra má schéma (FileDescriptorProto) zabudované v StarCitizen.exe. Po patchi ho vytáhneme a pro každý
údaj, který aplikace čte, porovnáme číslo pole a typ s naším vygenerovaným kódem (gen/). Protobuf
čte data podle čísla pole, takže:
    ok       – číslo i typ sedí
    renamed  – číslo i typ sedí, jen se pole jmenuje jinak -> dál funguje (jen informace)
    broken   – pole chybí nebo má jiný typ -> data by byla nesmyslná, funkce se vypne
    unknown  – schéma se nepodařilo vytáhnout (nic se nevypíná)
Výsledek se ukládá do cache podle cesty, velikosti a času exe, takže se počítá jen po patchi.
"""
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

from google.protobuf import descriptor_pb2

from paths import RES as ROOT  # noqa: E402
sys.path.insert(0, str(ROOT / "gen"))
from sc.game.telemetry.v1 import api_pb2  # noqa: E402

PROTO_FILES = (b"sc/game/telemetry/v1/types.proto", b"sc/game/telemetry/v1/api.proto")

# funkce aplikace -> údaje (cesta od TelemetryStreamResponse), na kterých závisí
FEATURES = {
    "balance": {"label": "Zůstatek aUEC", "paths": ["actor.state.uec_balance"],
                "effect": "zápis zůstatku je pozastavený, aby se do historie nedostala nesmyslná čísla"},
    "fuel": {"label": "Rozpoznání tankování", "effect": "platby za palivo skončí v Nezařazených",
             "paths": ["vehicle.state.name", "vehicle.state.class_name", "vehicle.state.flight.state.is_landed",
                       "vehicle.state.flight.instruments.hydrogen_fuel",
                       "vehicle.state.flight.instruments.quantum_fuel"]},
    "cm": {"label": "Rozpoznání doplnění protiopatření", "effect": "platby za munici skončí v Nezařazených",
           "paths": ["vehicle.state.name", "vehicle.state.flight.state.is_landed", "weapons.countermeasures.amount"]},
    "deaths": {"label": "Počítání sražení na zem", "effect": "sražení na zem se nepočítají",
               "paths": ["events.events.type"]},
}


# ------------------------------------------------------------ vytažení schématu z exe
def _read_varint(b, i):
    shift = val = 0
    while True:
        c = b[i]
        i += 1
        val |= (c & 0x7F) << shift
        if not c & 0x80:
            return val, i
        shift += 7


def _try_parse(data, start):
    """Serializovaný descriptor: projde pole až na přirozený konec zprávy, vrátí (konec, FileDescriptorProto)."""
    best = None
    i, end = start, len(data)
    while i < end:
        tag = data[i]
        wt, fn = tag & 7, tag >> 3
        if fn == 0 or fn > 15 or wt not in (0, 2):
            break
        try:
            if wt == 2:
                ln, j = _read_varint(data, i + 1)
                if ln > 2_000_000:
                    break
                i = j + ln
            else:
                _, i = _read_varint(data, i + 1)
        except IndexError:
            break
        fd = descriptor_pb2.FileDescriptorProto()
        try:
            fd.ParseFromString(data[start:i])
            if fd.message_type or fd.service or fd.enum_type:
                best = (i, fd)
        except Exception:  # noqa: BLE001
            pass
    return best


def extract(data: bytes) -> dict:
    """Najde v binárce schéma telemetrie. Vrací {název souboru: FileDescriptorProto}."""
    results = {}
    for name in PROTO_FILES:
        pos = 0
        while True:
            k = data.find(name, pos)
            if k < 0:
                break
            pos = k + 1
            start = k - 2  # 0x0a + 1bajtová délka
            if start >= 0 and data[start] == 0x0A and data[start + 1] == len(name):
                r = _try_parse(data, start)
                if r:
                    end, fd = r
                    prev = results.get(fd.name)
                    if not prev or end - start > prev[0]:
                        results[fd.name] = (end - start, fd)
    return {n: fd for n, (_, fd) in results.items()}


# ------------------------------------------------------------ porovnání
def _messages(fds: dict) -> dict:
    out = {}

    def walk(prefix, msgs):
        for m in msgs:
            full = f"{prefix}.{m.name}"
            out[full] = m
            walk(full, m.nested_type)

    for fd in fds.values():
        walk("." + fd.package, fd.message_type)
    return out


def _repeated(f) -> bool:
    rep = getattr(f, "is_repeated", None)
    if rep is not None:
        return rep
    return f.label == 3


def check_path(path: str, msgs: dict):
    """-> (status, popis) pro jednu cestu, např. 'actor.state.uec_balance'."""
    ours = api_pb2.TelemetryStreamResponse.DESCRIPTOR
    game = msgs.get(".sc.game.telemetry.v1.TelemetryStreamResponse")
    if game is None:
        return "broken", "ve hře chybí TelemetryStreamResponse"
    status, notes = "ok", []
    for part in path.split("."):
        f = ours.fields_by_name[part]
        g = next((x for x in game.field if x.number == f.number), None)
        if g is None:
            return "broken", f"{path}: pole {part} (#{f.number}) ve hře chybí"
        if g.type != f.type or (g.label == 3) != _repeated(f):
            return "broken", f"{path}: pole {part} (#{f.number}) má ve hře jiný typ"
        if g.name != part:
            status = "renamed"
            notes.append(f"{part} -> {g.name}")
        if f.message_type is not None:
            game = msgs.get(g.type_name)
            if game is None:
                return "broken", f"{path}: typ {g.type_name} ve hře chybí"
            ours = f.message_type
    return status, (f"{path}: přejmenováno ({', '.join(notes)})" if notes else "")


def check(fds: dict) -> dict:
    msgs = _messages(fds)
    svc = [m.name for fd in fds.values() for s in fd.service for m in s.method]
    features = {}
    for key, spec in FEATURES.items():
        worst, issues = "ok", []
        for p in spec["paths"]:
            st, note = check_path(p, msgs)
            if note:
                issues.append(note)
            if st == "broken" or (st == "renamed" and worst == "ok"):
                worst = st
        features[key] = {"label": spec["label"], "status": worst, "issues": issues,
                         "effect": spec["effect"] if worst == "broken" else None}
    if "TelemetryStream" not in svc:
        for f in features.values():
            f["status"], f["issues"] = "broken", ["ve hře chybí metoda TelemetryStream"]
    return {"status": max((f["status"] for f in features.values()),
                          key=("ok", "renamed", "broken").index), "features": features}


# ------------------------------------------------------------ s cache
_lock = threading.Lock()


def check_exe(exe: Path, cache: Path) -> dict:
    """Zkontroluje schéma v daném exe. Výsledek ukládá do cache (klíč = cesta + velikost + čas změny)."""
    with _lock:
        try:
            st = exe.stat()
        except OSError:
            return {"status": "unknown", "features": {}, "error": f"nenalezeno {exe}"}
        key = f"{exe}|{st.st_size}|{int(st.st_mtime)}"
        try:
            store = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            store = {}
        if key in store:
            return store[key]
        t0 = time.time()
        try:
            fds = extract(exe.read_bytes())
            res = check(fds) if fds else {"status": "unknown", "features": {},
                                         "error": "schéma telemetrie se v exe nepodařilo najít"}
        except Exception as e:  # noqa: BLE001
            logging.exception("schema_check")
            res = {"status": "unknown", "features": {}, "error": repr(e)}
        res.update(exe=str(exe), checked_at=time.time())
        logging.info("kontrola schématu %s: %s (%.1f s)", exe, res["status"], time.time() - t0)
        # drž jen poslední záznam pro každé exe (LIVE, PTU…)
        store = {k: v for k, v in store.items() if not k.startswith(f"{exe}|")}
        store[key] = res
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, cache)
        return res


if __name__ == "__main__":
    # test: python schema_check.py <StarCitizen.exe>
    r = check(extract(Path(sys.argv[1]).read_bytes()))
    print(json.dumps(r, ensure_ascii=False, indent=1))
