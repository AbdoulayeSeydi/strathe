"""
tests/format_writers.py -- write recordings as PX4 (.ulg), MOOS-IvP (.alog), LCM and DDS (.mcap) logs, for the readers' tests and
the round-trip proof (PROJECT_STATUS.md #94, #102; stress/run_94.py). Test-only: Strathe reads these formats, it never
writes them.

The ULog writer follows PX4's published file format (docs.px4.io, "ULog File Format") and doesn't use pyulog, so
pyulog reading what it writes checks the writer independently of Strathe's reader.

A recording is given as topics: {name: Topic(times_s, {field: values}, rate tag, instance)}. Each topic keeps its own
times, as a vehicle's logs do (attitude faster than velocity, commands held between updates).
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from typing import Optional

import numpy as np


@dataclass
class Topic:
    times_s: np.ndarray                       # Unix seconds (or seconds since boot for a PX4 log without GPS)
    fields: dict                              # {field name: values}; "q[0]".."q[3]" for arrays
    instance: int = 0
    string_fields: dict = field(default_factory=dict)   # MOOS: {VAR: [strings]} posted as key=value text


# --- PX4 ULog ----------------------------------------------------------------------------------------------------------
_MAGIC = b"ULog\x01\x12\x35"


def _msg(kind: bytes, payload: bytes) -> bytes:
    return struct.pack("<HB", len(payload), kind[0]) + payload


def _ulog_fields(fields: dict) -> list:
    """{'q[0]': .., 'q[1]': .., 'vx': ..} -> [('float', 'q', 2), ('float', 'vx', 0)] (arrays grouped; double precision
    for the round trip, so nothing is lost to float32)."""
    out, seen = [], {}
    for name in fields:
        base, _, idx = name.partition("[")
        if idx:
            seen[base] = max(seen.get(base, 0), int(idx.rstrip("]")) + 1)
            if base not in [o[1] for o in out]:
                out.append(("double", base, None))
        else:
            out.append(("double", base, 0))
    return [(t, b, seen.get(b, 0)) for t, b, _ in out]


def write_ulog(path: str, topics: dict, utc_offset_s: Optional[float] = None, info: Optional[dict] = None,
               start_us: int = 0) -> None:
    """Topics' times are seconds since boot. With utc_offset_s, a sensor_gps topic carries UTC (time_utc_usec), as a
    log with a GPS fix does."""
    topics = dict(topics)
    if utc_offset_s is not None:
        any_t = next(iter(topics.values())).times_s
        t = np.linspace(any_t[0], any_t[-1], 20)
        topics["sensor_gps"] = Topic(t, {"time_utc_usec": (t + utc_offset_s) * 1e6})
    out = bytearray(_MAGIC + bytes([1]) + struct.pack("<Q", start_us))
    out += _msg(b"B", bytes(8) + bytes(8) + struct.pack("<QQQ", 0, 0, 0))
    for key, value in (info or {"sys_name": "PX4", "ver_hw": "STRATHE_TEST"}).items():
        v = value.encode()
        k = f"char[{len(v)}] {key}".encode()
        out += _msg(b"I", bytes([len(k)]) + k + v)
    layouts = {}
    for key, tp in topics.items():   # a key "name#n" logs the topic again as another instance
        name = key.split("#")[0]
        if name in layouts:
            continue
        fl = _ulog_fields(tp.fields) if name != "sensor_gps" else [("uint64_t", "time_utc_usec", 0)]
        spec = "uint64_t timestamp;" + "".join(f"{t}{f'[{n}]' if n else ''} {b};" for t, b, n in fl)
        out += _msg(b"F", f"{name}:{spec}".encode())
        layouts[name] = fl
    data = []
    for msg_id, (key, tp) in enumerate(topics.items()):
        name = key.split("#")[0]
        out += _msg(b"A", struct.pack("<BH", tp.instance, msg_id) + name.encode())
        fl = layouts[name]
        for k, t in enumerate(tp.times_s):
            row = struct.pack("<Q", int(round(t * 1e6)))
            for typ, base, n in fl:
                if typ == "uint64_t":
                    row += struct.pack("<Q", int(round(tp.fields[base][k])))
                elif n:
                    row += struct.pack(f"<{n}d", *(tp.fields[f"{base}[{i}]"][k] for i in range(n)))
                else:
                    row += struct.pack("<d", tp.fields[base][k])
            data.append((int(round(t * 1e6)), msg_id, row))
    for _, msg_id, row in sorted(data, key=lambda x: (x[0], x[1])):   # logged in time order, as PX4 does
        out += _msg(b"D", struct.pack("<H", msg_id) + row)
    open(path, "wb").write(bytes(out))


# --- MOOS-IvP alog -----------------------------------------------------------------------------------------------------
def write_alog(path: str, topics: dict, logstart: float, sources: Optional[dict] = None) -> None:
    """Each numeric field is its own MOOS variable (NAME = the field); string_fields post key=value text."""
    lines = []
    for name, tp in topics.items():
        src = (sources or {}).get(name, "pStratheTest")
        for f, vals in tp.fields.items():
            lines += [(t - logstart, f, src, repr(float(v))) for t, v in zip(tp.times_s, vals)]
        for var, texts in tp.string_fields.items():
            lines += [(t - logstart, var, src, s) for t, s in zip(tp.times_s, texts)]
    lines.sort(key=lambda x: x[0])
    with open(path, "w", encoding="utf-8") as f:
        f.write("%%------------------------------------------------\n%% LOG FILE:       strathe_test.alog\n"
                f"%% FILE OPENED ON  test\n%% LOGSTART           {logstart:.6f}\n"
                "%%------------------------------------------------\n")
        for t, var, src, val in lines:
            f.write(f"{t:.6f}   {var:<24} {src:<16} {val}\n")


# --- LCM ---------------------------------------------------------------------------------------------------------------
def lcm_type_text(package: str, name: str, fields: dict, with_utime: bool = True) -> str:
    """An .lcm definition for a channel's fields: doubles, arrays for name[i], and one level of nested types for
    sub.x (struct name_sub)."""
    arrays, scalars, nested = {}, [], {}
    for f in fields:
        if "." in f:
            sub, leaf = f.split(".", 1)
            nested.setdefault(sub, []).append(leaf)
            continue
        base, _, idx = f.partition("[")
        if idx:
            arrays[base] = max(arrays.get(base, 0), int(idx.rstrip("]")) + 1)
        elif f not in scalars:
            scalars.append(f)
    subs = "".join(f"struct {name}_{sub}\n{{\n" + "".join(f"    double {x};\n" for x in leaves) + "}\n\n"
                   for sub, leaves in nested.items())
    body = ("    int64_t utime;\n" if with_utime else "") + "".join(f"    double {s};\n" for s in scalars) + \
        "".join(f"    double {b}[{n}];\n" for b, n in arrays.items()) + \
        "".join(f"    {name}_{sub} {sub};\n" for sub in nested)
    return f"package {package};\n\n{subs}struct {name}\n{{\n{body}}}\n"


def write_lcm(path: str, types_dir: str, topics: dict, with_utime: bool = True, receive_delay_s: float = 0.0) -> list:
    """One channel per topic; writes the .lcm type files into types_dir and returns their paths. The message's own
    utime is the topic's time; the receive time is that plus receive_delay_s."""
    import lcm_reader
    os.makedirs(types_dir, exist_ok=True)
    files = []
    for name, tp in topics.items():
        tname = name.lower()
        p = os.path.join(types_dir, f"{tname}.lcm")
        open(p, "w").write(lcm_type_text("strathe_test", tname, tp.fields, with_utime))
        files.append(p)
    types = lcm_reader.load_types(files)
    by_name = {cls.__name__: cls for cls in types.values()}
    import lcm
    log = lcm.EventLog(path, "w", overwrite=True)
    events = []
    for name, tp in topics.items():
        cls = by_name[name.lower()]
        for k, t in enumerate(tp.times_s):
            m = cls()
            if with_utime:
                m.utime = int(round(t * 1e6))
            arrays = {}
            for f, vals in tp.fields.items():
                if "." in f:   # a nested type's field
                    sub, leaf = f.split(".", 1)
                    if not isinstance(getattr(m, sub), by_name[f"{name.lower()}_{sub}"]):
                        setattr(m, sub, by_name[f"{name.lower()}_{sub}"]())
                    setattr(getattr(m, sub), leaf, float(vals[k]))
                    continue
                base, _, idx = f.partition("[")
                if idx:
                    arrays.setdefault(base, {})[int(idx.rstrip("]"))] = float(vals[k])
                else:
                    setattr(m, f, float(vals[k]))
            for b, d in arrays.items():
                setattr(m, b, [d[i] for i in range(len(d))])
            events.append((int(round((t + receive_delay_s) * 1e6)), name, m.encode()))
    for ts, ch, data in sorted(events, key=lambda e: e[0]):
        log.write_event(ts, ch, data)
    log.close()
    return files


# --- DDS recordings (.mcap) ---------------------------------------------------------------------------------------------
# Written from the specifications (mcap.dev/spec; OMG DDS-XTypes 1.3, 7.4), apart from dds_reader.py and dds_cdr.py,
# so a mistake in the reader isn't repeated here. tests/test_dds_reader.py also checks the reader on files and bytes
# made by rosbags, which is neither.
DDS_STYLES = ("xcdr1", "xcdr1_mutable", "xcdr2_final", "xcdr2_appendable", "xcdr2_mutable", "xcdr1_big")
_ENC = {"xcdr1": b"\0\1", "xcdr1_big": b"\0\0", "xcdr1_mutable": b"\0\3", "xcdr2_final": b"\0\7",
        "xcdr2_appendable": b"\0\x09", "xcdr2_mutable": b"\0\x0b"}


def dds_layout(fields: dict) -> list:
    """{'q[0]'.., 'vx', 'pose.x'} -> [(name, 0 | array length | [leaves of a nested type])]."""
    out = {}
    for f in fields:
        if "." in f:
            sub, leaf = f.split(".", 1)
            out.setdefault(sub, []).append(leaf)
        elif "[" in f:
            base, idx = f.rstrip("]").split("[")
            out[base] = max(out.get(base, 0), int(idx) + 1)
        else:
            out[f] = 0
    return list(out.items())


def dds_idl(name: str, fields: dict, style: str) -> str:
    """The type as OMG IDL. The 1-byte `valid` sits before the 8-byte numbers, so alignment matters."""
    ext = {"xcdr1": "@final", "xcdr1_big": "@final", "xcdr2_final": "@final", "xcdr2_appendable": "@appendable"}.get(style, "@mutable")
    subs, body = "", ""
    for base, kind in dds_layout(fields):
        if isinstance(kind, list):
            subs += f"{ext}\nstruct {name}_{base} {{\n" + "".join(f"  double {x};\n" for x in kind) + "};\n"
            body += f"  {name}_{base} {base};\n"
        else:
            body += f"  double {base}{f'[{kind}]' if kind else ''};\n"
    return (f"module strathe_test {{\n{ext}\nstruct {name}_Stamp {{\n  long sec;\n  unsigned long nanosec;\n}};\n{subs}{ext}\n"
            f"struct {name} {{\n  @key unsigned long unit;\n  {name}_Stamp stamp;\n  string note;\n  boolean valid;\n{body}}};\n}};\n")


class _Cdr:
    def __init__(self, style: str):
        self.big, self.v2 = style.endswith("_big"), style.startswith("xcdr2")
        self.kind = style.split("_")[1] if "_" in style else "final"
        self.o = bytearray()
        self.base = 0

    def pad(self, n):
        while (len(self.o) - self.base) % (min(n, 4) if self.v2 else n):
            self.o.append(0)

    def put(self, code, *v):
        self.pad(struct.calcsize(code[-1]))
        self.o += struct.pack((">" if self.big else "<") + code, *v)

    def text(self, s):
        self.put("I", len(s) + 1)
        self.o += s.encode() + b"\0"

    def members(self, parts):
        """parts: [(size class, write)], the struct's members in order, laid out as its extensibility says."""
        if self.kind == "mutable" and not self.v2:
            for i, (_, write) in enumerate(parts):
                self.pad(4)
                self.put("HH", i, 0)
                at, outer, self.base = len(self.o), self.base, len(self.o)
                write()
                self.pad(4)
                self.base = outer
                self.o[at - 2:at] = struct.pack("<H", len(self.o) - at)
            self.pad(4)
            self.put("HH", 0x3F02, 0)
            return
        if self.kind in ("appendable", "mutable") and self.v2:
            self.put("I", 0)
            at = len(self.o)
            for i, (size, write) in enumerate(parts):
                if self.kind == "mutable":
                    self.pad(4)
                    if size in (1, 2, 4, 8):
                        self.put("I", {1: 0, 2: 1, 4: 2, 8: 3}[size] << 28 | i)
                    else:
                        self.put("II", 4 << 28 | i, 0)
                        m = len(self.o)
                        write()
                        self.o[m - 4:m] = struct.pack("<I", len(self.o) - m)
                        continue
                write()
            self.o[at - 4:at] = struct.pack("<I", len(self.o) - at)
            return
        for _, write in parts:
            write()


def whole_ns(t: float) -> int:
    """Unix seconds -> whole nanoseconds. Not round(t * 1e9): a double that large only holds multiples of 256 ns."""
    s = int(t // 1)
    return s * 10 ** 9 + round((t - s) * 1e9)


def dds_message(style: str, layout: list, row: dict, t: float, unit: int = 1) -> bytes:
    c = _Cdr(style)
    ns = whole_ns(float(t))
    parts = [(4, lambda: c.put("I", unit)),
             (0, lambda: c.members([(4, lambda: c.put("i", ns // 10 ** 9)), (4, lambda: c.put("I", ns % 10 ** 9))])),
             (0, lambda: c.text("ok")), (1, lambda: c.put("B", 1))]
    for base, kind in layout:
        if isinstance(kind, list):
            parts.append((0, lambda b=base, k=kind: c.members([(8, lambda x=x: c.put("d", row[f"{b}.{x}"])) for x in k])))
        elif kind:
            parts.append((0, lambda b=base, k=kind: c.put(f"{k}d", *(row[f"{b}[{i}]"] for i in range(k)))))
        else:
            parts.append((8, lambda b=base: c.put("d", row[b])))
    c.members(parts)
    return _ENC[style] + b"\0\0" + bytes(c.o)


def _rec(op: int, data: bytes) -> bytes:
    return bytes([op]) + struct.pack("<Q", len(data)) + data


def _s(x) -> bytes:
    x = x.encode() if isinstance(x, str) else x
    return struct.pack("<I", len(x)) + x


def write_mcap(path: str, channels: list, messages: list, compression: str = "zstd", chunk: int = 2000,
               closed: bool = True) -> None:
    """channels: [(topic, type name, schema encoding, schema text, message encoding)]; messages: [(channel number,
    log ns, publish ns, bytes)] in log order."""
    import zlib
    out = bytearray(b"\x89MCAP0\r\n" + _rec(1, _s("") + _s("strathe test")))
    head = b"".join(_rec(3, struct.pack("<H", i + 1) + _s(tname) + _s(enc) + _s(text)) +
                    _rec(4, struct.pack("<HH", i, i + 1) + _s(topic) + _s(menc) + struct.pack("<I", 0))
                    for i, (topic, tname, enc, text, menc) in enumerate(channels))
    for k in range(0, max(1, len(messages)), chunk):
        part = messages[k:k + chunk]
        body = (head if not k else b"") + b"".join(
            _rec(5, struct.pack("<HIQQ", ch, k + j, log, pub) + data) for j, (ch, log, pub, data) in enumerate(part))
        if compression == "none":                      # no chunks at all: records straight in the file
            out += body
            continue
        if compression == "zstd":
            import zstandard
            packed = zstandard.ZstdCompressor().compress(body)
        elif compression == "lz4":
            import lz4.frame
            packed = lz4.frame.compress(body)
        else:
            packed = body
        times = [m[1] for m in part] or [0]
        out += _rec(6, struct.pack("<QQQI", min(times), max(times), len(body), zlib.crc32(body)) +
                    _s("" if compression == "chunks" else compression) + struct.pack("<Q", len(packed)) + packed)
    if closed:
        out += _rec(0x0F, struct.pack("<I", 0)) + _rec(2, struct.pack("<QQI", 0, 0, 0)) + b"\x89MCAP0\r\n"
    open(path, "wb").write(bytes(out))


def write_dds(path: str, topics: dict, styles=DDS_STYLES, compression: str = "zstd", idl_dir: Optional[str] = None,
              extra: Optional[dict] = None, receive_delay_s: float = 0.0, raw: Optional[dict] = None) -> list:
    """One DDS topic per Topic, each in the next of `styles`, its type in the log, or with idl_dir in .idl files there
    instead (their paths are returned). extra: {topic: {unit number: Topic}}, more instances of a keyed topic.
    raw: {topic: (type name, IDL, [(time, message)])}, topics whose messages are already made."""
    chans, msgs, files = [], [], []
    for k, (name, tp) in enumerate(topics.items()):
        style = styles[k % len(styles)]
        tname = "".join(x for x in name if x.isalnum()) + "Msg"
        text = dds_idl(tname, tp.fields, style)
        if idl_dir is not None:
            os.makedirs(idl_dir, exist_ok=True)
            files.append(os.path.join(idl_dir, f"{tname}.idl"))
            open(files[-1], "w").write(text)
        chans.append((name, f"strathe_test::{tname}", "" if idl_dir is not None else "omgidl",
                      "" if idl_dir is not None else text, "cdr"))
        layout = dds_layout(tp.fields)
        for unit, src in {1: tp, **(extra or {}).get(name, {})}.items():
            for i, t in enumerate(src.times_s):
                row = {f: float(v[i]) for f, v in src.fields.items()}
                ns = whole_ns(float(t)) + whole_ns(receive_delay_s)
                msgs.append((k, ns, ns, dds_message(style, layout, row, t, unit)))
    for name, (tname, text, made) in (raw or {}).items():
        chans.append((name, tname, "omgidl", text, "cdr"))
        msgs += [(len(chans) - 1, whole_ns(float(t)), whole_ns(float(t)), m) for t, m in made]
    write_mcap(path, chans, sorted(msgs, key=lambda m: m[1]), compression)
    return files
