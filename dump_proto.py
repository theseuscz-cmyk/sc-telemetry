"""Extract embedded FileDescriptorProto blobs for sc/game/telemetry from StarCitizen.exe and print them as .proto text."""
import sys, os
import schema_check

EXE = sys.argv[1]
OUT = sys.argv[2]
results = {n: (fd.ByteSize(), fd) for n, fd in schema_check.extract(open(EXE, "rb").read()).items()}

TYPES = {1:"double",2:"float",3:"int64",4:"uint64",5:"int32",6:"fixed64",7:"fixed32",8:"bool",9:"string",12:"bytes",13:"uint32",15:"sfixed32",16:"sfixed64",17:"sint32",18:"sint64"}

def ftype(f):
    if f.type in (11, 14):
        return f.type_name.lstrip(".")
    return TYPES[f.type]

def emit_enum(e, ind, out):
    out.append(f"{ind}enum {e.name} {{")
    for v in e.value:
        out.append(f"{ind}  {v.name} = {v.number};")
    out.append(f"{ind}}}")

def emit_msg(m, ind, out):
    out.append(f"{ind}message {m.name} {{")
    for e in m.enum_type:
        emit_enum(e, ind + "  ", out)
    for n in m.nested_type:
        if n.options.map_entry:
            continue
        emit_msg(n, ind + "  ", out)
    maps = {n.name: n for n in m.nested_type if n.options.map_entry}
    oneofs = {}
    for f in m.field:
        if f.HasField("oneof_index") and not f.proto3_optional:
            oneofs.setdefault(f.oneof_index, []).append(f)
    done = set()
    for f in m.field:
        if f.HasField("oneof_index") and not f.proto3_optional:
            oi = f.oneof_index
            if oi in done:
                continue
            done.add(oi)
            out.append(f"{ind}  oneof {m.oneof_decl[oi].name} {{")
            for g in oneofs[oi]:
                out.append(f"{ind}    {ftype(g)} {g.name} = {g.number};")
            out.append(f"{ind}  }}")
            continue
        tn = f.type_name.split(".")[-1]
        if f.label == 3 and tn in maps:
            k, v = maps[tn].field
            out.append(f"{ind}  map<{ftype(k)}, {ftype(v)}> {f.name} = {f.number};")
            continue
        lab = "repeated " if f.label == 3 else ("optional " if f.proto3_optional else "")
        out.append(f"{ind}  {lab}{ftype(f)} {f.name} = {f.number};")
    out.append(f"{ind}}}")

os.makedirs(OUT, exist_ok=True)
for name, (size, fd) in sorted(results.items()):
    out = [f'syntax = "{fd.syntax or "proto2"}";', f"package {fd.package};"]
    for d in fd.dependency:
        out.append(f'import "{d}";')
    for k, v in fd.options.ListFields():
        if k.name.endswith("namespace") or k.name.endswith("package"):
            out.append(f'option {k.name} = "{v}";')
    out.append("")
    for e in fd.enum_type:
        emit_enum(e, "", out); out.append("")
    for m in fd.message_type:
        emit_msg(m, "", out); out.append("")
    for s in fd.service:
        out.append(f"service {s.name} {{")
        for mt in s.method:
            cs = "stream " if mt.client_streaming else ""
            ss = "stream " if mt.server_streaming else ""
            out.append(f"  rpc {mt.name}({cs}{mt.input_type.lstrip('.')}) returns ({ss}{mt.output_type.lstrip('.')});")
        out.append("}")
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write("\n".join(out) + "\n")
    open(path + ".bin", "wb").write(fd.SerializeToString())
    print(f"{name}: {size} bytes, {len(fd.message_type)} messages, {len(fd.enum_type)} enums, {len(fd.service)} services -> {path}")
if not results:
    print("nothing parsed")
