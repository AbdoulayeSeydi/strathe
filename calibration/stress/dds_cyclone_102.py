"""
stress/dds_cyclone_102.py -- messages made by CycloneDDS, a DDS implementation that shares no code with Strathe's decoder
(PROJECT_STATUS.md #102). Run it in an environment of its own (python -m venv; pip install cyclonedds==11.1.1):

    python stress/dds_cyclone_102.py types OUT.json [how many, 3000] [seed, 102]   random types, random values, every encoding
    python stress/dds_cyclone_102.py live IN.json OUT.json                         a vehicle's topics sent over a real DDS network
    python stress/run_94.py peers                                                  reads both back (Strathe's own environment)

types: each type is built twice from one random recipe, as a CycloneDDS class and as IDL text. CycloneDDS encodes the
values; the file holds the IDL, the bytes and the values. live: one process publishes and another, joined only by DDS,
takes the serialized bytes as CycloneDDS's C core received and checked them: what a DDS recorder writes down.
"""
import json
import math
import random
import struct
import sys
import time
from typing import Optional

PRIMS = {"boolean": ("bool", 1), "octet": ("byte", 1), "int8": ("int8", 1), "uint8": ("uint8", 1), "short": ("int16", 2),
         "unsigned short": ("uint16", 2), "long": ("int32", 4), "unsigned long": ("uint32", 4), "long long": ("int64", 8),
         "unsigned long long": ("uint64", 8), "float": ("float32", 4), "double": ("float64", 8), "char": ("char", 1)}


class Maker:
    """One random type: IDL text and CycloneDDS classes side by side."""

    def __init__(self, rnd: random.Random, k: int):
        self.r, self.k, self.n, self.idl = rnd, k, 0, []

    def name(self, p):
        self.n += 1
        return f"{p}{self.k}_{self.n}"

    def prim(self, skip=()):
        import cyclonedds.idl.types as ct
        idl = self.r.choice([p for p in PRIMS if p not in skip])
        cy, size = PRIMS[idl]
        t = bool if cy == "bool" else getattr(ct, cy)
        return idl, t, lambda: self.value(idl, size)

    def value(self, idl, size):
        r = self.r
        if idl == "boolean":
            return r.random() < .5
        if idl == "char":
            return chr(r.randint(32, 126))
        if idl in ("float", "double"):
            x = r.choice([0.0, -0.0, 1.0, r.gauss(0, 1), r.gauss(0, 1) * 10.0 ** r.randint(-30, 30), math.inf, -math.inf])
            return struct.unpack("<f", struct.pack("<f", x))[0] if size == 4 else x
        signed = idl in ("int8", "short", "long", "long long")
        lo, hi = (-(1 << 8 * size - 1), (1 << 8 * size - 1) - 1) if signed else (0, (1 << 8 * size) - 1)
        return r.choice([lo, hi, 0, 1, r.randint(lo, hi)])

    def any(self, depth):
        """(IDL before the name, IDL after it, CycloneDDS type, maker of (its value, the plain value))."""
        import cyclonedds.idl.types as ct
        r = self.r
        kind = r.choices(("prim", "string", "seq", "array", "struct", "enum", "bitmask", "union"),
                         (9, 3, 4, 3, 4 if depth < 3 else 0, 2, 1, 2 if depth < 3 else 0))[0]
        same = lambda f: (lambda: (lambda v: (v, v))(f()))
        if kind == "prim":
            idl, t, f = self.prim()
            return idl, "", t, same(f)
        if kind == "string":
            b = r.choice([None, None, 20])
            f = lambda: "".join(r.choice("abcXYZ 0189_é") for _ in range(r.randint(0, 9)))
            return (f"string<{b}>" if b else "string"), "", (ct.bounded_str[b] if b else str), same(f)
        if kind in ("seq", "array"):
            if r.random() < .6:
                idl, t, f1 = self.prim()
                f = same(f1)
            else:
                idl, after, t, f = self.any(depth + 1)
                if after or idl.startswith("sequence"):      # a list of lists goes through a typedef in IDL
                    a = self.name("T")
                    self.idl.append(f"typedef {idl} {a}{after};")
                    idl = a
            if kind == "seq":
                b = r.choice([None, None, 6])
                many = lambda: [f() for _ in range(r.randint(0, 5))]
                return (f"sequence<{idl}, {b}>" if b else f"sequence<{idl}>"), "", (ct.sequence[t, b] if b else ct.sequence[t]), \
                    lambda: tuple(list(x) for x in zip(*(many() or [])))[:2] or ([], [])
            n = r.randint(1, 5)
            return idl, f"[{n}]", ct.array[t, n], lambda: tuple(list(x) for x in zip(*[f() for _ in range(n)]))
        if kind == "struct":
            return self.struct(depth + 1)
        if kind == "enum":
            return self.enum()
        if kind == "bitmask":
            return self.bitmask()
        return self.union(depth + 1)

    def enum(self):
        from cyclonedds.idl import make_idl_enum
        nm, n = self.name("E"), self.r.randint(2, 5)
        vals, v = {}, -1
        for i in range(n):
            v += self.r.choice([1, 1, 3])
            vals[f"{nm}_v{i}"] = v
        self.idl.append(f"enum {nm} {{ {', '.join(f'@value({v}) {a}' for a, v in vals.items())} }};")
        e = make_idl_enum(nm, nm, vals)
        return nm, "", e, lambda: (lambda a: (e[a], vals[a]))(self.r.choice(list(vals)))

    def bitmask(self):
        from cyclonedds.idl import make_idl_bitmask
        nm, n = self.name("B"), self.r.randint(1, 8)
        bits = [f"{nm}_f{i}" for i in range(n)]
        self.idl.append(f"bitmask {nm} {{ {', '.join(bits)} }};")
        b = make_idl_bitmask(nm, nm, bits)
        return nm, "", b, lambda: (lambda d: (b(**d), {k: int(v) for k, v in d.items()}))({k: self.r.random() < .5 for k in bits})

    def union(self, depth):
        from cyclonedds.idl import make_idl_union
        import cyclonedds.idl.annotations as an
        import cyclonedds.idl.types as ct
        nm, ext = None, self.r.choice(("final", "appendable"))
        cases, fields, idl = [], {}, []
        for i in range(self.r.randint(1, 4)):
            before, after, t, f = self.any(depth)
            cases.append((i * 2, f"c{i}", f))
            fields[f"c{i}"] = ct.case[i * 2, t]
            idl.append(f"case {i * 2}: {before} c{i}{after};")
        nm = self.name("U")
        u = make_idl_union(nm, nm, fields, ct.int32)
        getattr(an, ext)(u)
        self.idl.append(f"@{ext} union {nm} switch (long) {{ {' '.join(idl)} }};")

        def value():
            d, c, f = self.r.choice(cases)
            a, b = f()
            return u(discriminator=d, value=a), {"_d": d, c: b}
        return nm, "", u, value

    def struct(self, depth, top=False):
        from cyclonedds.idl import make_idl_struct
        import cyclonedds.idl.annotations as an
        r = self.r
        ext = r.choice(("final", "appendable", "mutable"))
        fields, ann, makers, idl, mid = {}, {}, [], [], 0
        for i in range(r.randint(1, 7 if top else 4)):
            before, after, t, f = self.any(depth)
            note = ""
            if ext == "mutable" and r.random() < .3:
                mid += r.randint(1, 900)
                ann[f"m{i}"] = {"id": mid}
                note = f"@id({mid}) "
            mid += 1
            opt = r.random() < .2
            if opt:
                t, note = Optional[t], note + "@optional "
            fields[f"m{i}"] = t
            makers.append((f"m{i}", f, opt))
            idl.append(f"{note}{before} m{i}{after};")
        nm = self.name("S")
        s = make_idl_struct(nm, nm, fields, field_annotations=ann or None)
        getattr(an, ext)(s)
        self.idl.append(f"@{ext} struct {nm} {{ {' '.join(idl)} }};")

        def value():
            a, b = {}, {}
            for n, f, opt in makers:
                a[n], b[n] = (None, None) if opt and r.random() < .4 else f()
            return s(**a), b
        return nm, "", s, value


def types(out: str, n: int = 3000, seed: int = 102) -> None:
    from cyclonedds.idl._support import Endianness
    rnd, rows, refused = random.Random(seed), [], {}
    for k in range(n):
        m = Maker(random.Random(rnd.random()), k)
        nm, _, cls, value = m.struct(0, top=True)
        for v2 in (True, False):
            for end in (Endianness.Little, Endianness.Big):
                msgs = []
                for _ in range(4):
                    a, b = value()
                    try:
                        msgs.append([a.serialize(use_version_2=v2, endianness=end).hex(), b])
                    except Exception as e:                   # CycloneDDS itself won't send it: counted, never hidden
                        w = f"{type(e).__name__}: {e}"[:90]
                        refused[w] = refused.get(w, 0) + 1
                if msgs:
                    rows.append({"type": nm, "idl": "\n".join(m.idl), "xcdr": 2 if v2 else 1, "messages": msgs})
    json.dump({"made_by": "cyclonedds 11.1.1", "refused_by_cyclonedds": refused, "rows": rows}, open(out, "w"))
    print(f"{n} types, {sum(len(r['messages']) for r in rows)} messages; CycloneDDS refused {refused}")


LOOPBACK = ("<CycloneDDS><Domain><General><Interfaces><NetworkInterface name='lo0' multicast='true'/></Interfaces>"
            "</General></Domain></CycloneDDS>")        # this computer only


def _vehicle_topics(d: dict) -> dict:
    """IN.json's {topic: {"ext", "xcdr", "fields": ["x", "vel[0]", ...], "rows": [[ns, value, ...], ...]}} as CycloneDDS
    classes: {topic: (class, IDL text, maker of a message from a row)}."""
    import cyclonedds.idl.annotations as an
    import cyclonedds.idl.types as ct
    from cyclonedds.idl import make_idl_struct
    tm = make_idl_struct("Stamp", "peer::Stamp", {"sec": ct.int32, "nanosec": ct.uint32})
    an.final(tm)
    out = {}
    for topic, x in d.items():
        arrays = {}
        for k, f in enumerate(x["fields"]):
            base, _, i = f.rstrip("]").partition("[")
            arrays.setdefault(base, []).append(k)
        nm = "".join(c for c in topic if c.isalnum())
        fields = {"unit": ct.uint32, "valid": bool, "stamp": tm, "note": str,
                  **{b: ct.float64 if "[" not in x["fields"][ks[0]] else ct.array[ct.float64, len(ks)] for b, ks in arrays.items()}}
        cls = make_idl_struct(nm, f"peer::{nm}", fields, field_annotations={"unit": {"key": True}})
        getattr(an, x["ext"])(cls)
        idl = ("module peer { @final struct Stamp { long sec; unsigned long nanosec; }; @%s struct %s { @key unsigned long unit; "
               "boolean valid; Stamp stamp; string note; %s }; };" % (x["ext"], nm, " ".join(
                   f"double {b};" if "[" not in x["fields"][ks[0]] else f"double {b}[{len(ks)}];" for b, ks in arrays.items())))

        def make(row, cls=cls, arrays=arrays, names=x["fields"]):
            ns, *v = row
            return cls(unit=1, valid=True, stamp=tm(sec=ns // 10 ** 9, nanosec=ns % 10 ** 9), note="ok",
                       **{b: v[ks[0]] if "[" not in names[ks[0]] else [v[k] for k in ks] for b, ks in arrays.items()})
        out[topic] = (cls, idl, make, nm)
    return out


def _qos(x):
    from cyclonedds.core import Policy, Qos
    from cyclonedds.util import duration
    return Qos(Policy.Reliability.Reliable(duration(seconds=60)), Policy.History.KeepAll, Policy.Durability.TransientLocal,
               Policy.DataRepresentation(use_cdrv0_representation=x["xcdr"] == 1, use_xcdrv2_representation=x["xcdr"] == 2))


def send(inp: str) -> None:
    """The vehicle: publishes every topic's messages in time order, and waits until they have been received."""
    from cyclonedds.domain import DomainParticipant
    from cyclonedds.pub import DataWriter
    from cyclonedds.topic import Topic
    from cyclonedds.util import duration
    d = json.load(open(inp))
    dp, w, todo = DomainParticipant(102), {}, []
    for topic, (cls, _, make, nm) in _vehicle_topics(d).items():
        w[topic] = DataWriter(dp, Topic(dp, nm, cls, qos=_qos(d[topic])), qos=_qos(d[topic]))
        todo += [(row[0], topic, make(row)) for row in d[topic]["rows"]]
    t0 = time.time()
    while any(not x.get_matched_subscriptions() for x in w.values()):
        if time.time() - t0 > 30:
            raise SystemExit("no receiver appeared")
        time.sleep(.05)
    for ns, topic, m in sorted(todo, key=lambda x: x[0]):
        w[topic].write(m, timestamp=ns)
    for x in w.values():
        x.wait_for_acks(duration(seconds=60))
    time.sleep(1)


def live(inp: str, out: str) -> None:
    """The recorder: another process, joined to the vehicle only by DDS, keeping the bytes as they arrived."""
    import os
    import subprocess
    os.environ["CYCLONEDDS_URI"] = LOOPBACK
    from cyclonedds._clayer import ddspy_take
    from cyclonedds.core import InstanceState, SampleState, ViewState
    from cyclonedds.domain import DomainParticipant
    from cyclonedds.sub import DataReader
    from cyclonedds.topic import Topic
    d = json.load(open(inp))
    dp, rd, got, idl = DomainParticipant(102), {}, {t: [] for t in d}, {}
    for topic, (cls, text, _, nm) in _vehicle_topics(d).items():
        rd[topic], idl[topic] = DataReader(dp, Topic(dp, nm, cls, qos=_qos(d[topic])), qos=_qos(d[topic])), [f"peer::{nm}", text]
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "send", inp])
    want, last = sum(len(x["rows"]) for x in d.values()), time.time()
    while sum(map(len, got.values())) < want and time.time() - last < 60:
        for topic, r in rd.items():
            ret = ddspy_take(r._ref, SampleState.Any | ViewState.Any | InstanceState.Any, 500)
            if isinstance(ret, int):
                raise SystemExit(f"CycloneDDS: error {ret}")
            for data, info in ret:
                if info.valid_data:
                    got[topic].append([info.source_timestamp, bytes(data).hex()])
                    last = time.time()
        time.sleep(.001)
    p.wait(90)
    json.dump({"made_by": "cyclonedds 11.1.1, over DDS", "types": idl, "messages": got}, open(out, "w"))
    print(f"sent {want}, received {sum(map(len, got.values()))}; sender exit {p.returncode}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["types"]:
        types(sys.argv[2], *map(int, sys.argv[3:5]))
    elif sys.argv[1:2] == ["live"]:
        live(*sys.argv[2:4])
    elif sys.argv[1:2] == ["send"]:
        send(sys.argv[2])
    else:
        raise SystemExit(__doc__)
