"""DDS recordings (.mcap) read directly (PROJECT_STATUS.md #102; LOG_FORMATS.md). The reader is checked against three
things that aren't it: files and bytes made by the rosbags library, XCDR2 bytes worked out by hand from the standard
(OMG DDS-XTypes 1.3, 7.4), and a test recorder written apart from it (tests/format_writers.py)."""
import os
import shutil
import struct
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import data_ingestion as di  # noqa: E402
import dds_cdr as cdr  # noqa: E402
import dds_reader as dr  # noqa: E402
from format_writers import DDS_STYLES, Topic, write_dds, write_mcap  # noqa: E402

T = 1.7e9 + np.arange(0, 20, 0.1)
S = T - T[0]


def top(idl, name):
    return cdr.parse_idl([(idl, "test")])[name]


def dec(idl, name, data):
    c = cdr.Codec(top(idl, name), [data])
    assert not c.why_not(), c.why_not()
    return c.decode(data)


def refused(idl, name, data):
    c = cdr.Codec(top(idl, name), [data])
    assert c.why_not()
    with pytest.raises(cdr.CdrError):
        c.decode(data)
    return c.why_not()


def le(hexes):
    return bytes.fromhex(hexes.replace(" ", ""))


# --- whole files -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("compression", ["zstd", "lz4", "none", "chunks"])
@pytest.mark.parametrize("style", DDS_STYLES)
def test_every_encoding_and_compression(tmp_path, style, compression):
    p = str(tmp_path / "a.mcap")
    write_dds(p, {"UMAA::SA::Nav": Topic(T, {"u": S, "a[0]": 2 * S, "a[1]": 0 * S, "o.x": 3 * S, "o.y": 0 * S + 0.5})},
              styles=(style,), compression=compression)
    cols = ["UMAA::SA::Nav.u", "UMAA::SA::Nav.a[0]", "UMAA::SA::Nav.o.x", "UMAA::SA::Nav.o.y"]
    df, rep = dr.read_log(p, cols, 10)
    assert len(df) == len(T) and not rep["warnings"] and rep["clock"] == "the message's own stamp"
    for c, want in zip(cols, (S, 2 * S, 3 * S, 0 * S + 0.5)):
        assert np.allclose(df[c], want, atol=1e-5), c
    assert rep["recording_start_unix_s"] == pytest.approx(T[0])


def test_a_lone_mcap_made_by_rosbags_reads_as_the_rosbag_reader_reads_it(tmp_path):
    """An independent writer's file, encoding and type text; the rosbag reader needs the folder, this one the file."""
    pytest.importorskip("rosbags")
    import rosbag_reader as rb
    from rosbags.rosbag2 import StoragePlugin, Writer
    from rosbags.typesys import Stores, get_typestore
    ts = get_typestore(Stores.ROS2_HUMBLE)
    Odo, Hdr, Tm = (ts.types[f"{x}"] for x in ("nav_msgs/msg/Odometry", "std_msgs/msg/Header", "builtin_interfaces/msg/Time"))
    G = {n: ts.types[f"geometry_msgs/msg/{n}"] for n in ("PoseWithCovariance", "Pose", "Point", "Quaternion",
                                                         "TwistWithCovariance", "Twist", "Vector3")}
    rng = np.random.default_rng(0)
    bag = tmp_path / "bag"
    with Writer(bag, version=9, storage_plugin=StoragePlugin.MCAP) as w:
        c = w.add_connection("/odom", "nav_msgs/msg/Odometry", typestore=ts)
        for t in T:
            ns = int(round(t * 1e9))
            v, q = rng.normal(size=6), rng.normal(size=4)
            m = Odo(Hdr(Tm(ns // 10 ** 9, ns % 10 ** 9), "odom"), "base",
                    G["PoseWithCovariance"](G["Pose"](G["Point"](*v[:3]), G["Quaternion"](*(q / np.linalg.norm(q)))), rng.normal(size=36)),
                    G["TwistWithCovariance"](G["Twist"](G["Vector3"](*v[:3]), G["Vector3"](*v[3:])), rng.normal(size=36)))
            w.write(c, ns + 5_000_000, ts.serialize_cdr(m, "nav_msgs/msg/Odometry"))
    lone = tmp_path / "lone.mcap"
    shutil.copy(next(bag.glob("*.mcap")), lone)
    cols = ["/odom.twist.twist.linear.x", "/odom.twist.twist.angular.z", "/odom.pose.covariance[35]", "/odom.pose.pose.position.y"]
    quat = [[f"/odom.pose.pose.orientation.{k}" for k in "xyzw"]]
    for stamp in ("header", "receive"):
        a, ra = dr.read_log(str(lone), cols + quat[0], 20, quaternion_groups=quat, stamp=stamp)
        b, rbp = rb.read_bag(str(bag), cols + quat[0], 20, stamp, quaternion_groups=quat)
        assert np.array_equal(a.to_numpy(), b.to_numpy()) and ra["span_s"] == rbp["span_s"], stamp


def test_xcdr1_against_rosbags_own_encoder_on_many_types():
    """Every standard ROS 2 type with a definition we can write out, random contents, encoded by rosbags."""
    pytest.importorskip("rosbags")
    from rosbags.interfaces import Nodetype
    from rosbags.typesys import Stores, get_typestore
    ts = get_typestore(Stores.ROS2_HUMBLE)
    rng = np.random.default_rng(1)

    def value(desc):
        kind, sub = desc
        if kind == Nodetype.BASE:
            n = sub[0]
            if n == "string":
                return "ab" * int(rng.integers(0, 4))
            if n == "bool":
                return bool(rng.integers(2))
            return float(np.float32(rng.normal())) if n.startswith("float") else int(rng.integers(0, 100))
        if kind == Nodetype.NAME:
            return msg(sub)
        elem, n = sub
        n = n if kind == Nodetype.ARRAY else int(rng.integers(0, 4))
        vals = [value(elem) for _ in range(n)]
        if elem[0] == Nodetype.BASE and elem[1][0] != "string":
            return np.array(vals, dtype={"bool": np.bool_, "byte": np.uint8, "octet": np.uint8, "char": np.uint8}.get(elem[1][0]) or np.dtype(elem[1][0]))
        return vals

    def msg(name):
        return ts.types[name](**{f: value(d) for f, d in ts.fielddefs[name][1]})

    def same(a, b):
        if isinstance(a, dict):
            return all(same(v, getattr(b, k)) for k, v in a.items() if k != "structure_needs_at_least_one_member")
        if isinstance(b, (list, np.ndarray)):
            return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
        return a == b
    checked = 0
    for name in sorted(ts.types):
        if not name.split("/")[0] in ("sensor_msgs", "nav_msgs", "geometry_msgs", "std_msgs", "diagnostic_msgs", "trajectory_msgs", "actuator_msgs"):
            continue
        text, _ = ts.generate_msgdef(name, ros_version=2)
        types = cdr.parse_msg(text, name)
        t = dr._pick_type(name, types)
        for big in (False, True):
            m = msg(name)
            raw = bytes(ts.serialize_cdr(m, name, little_endian=not big))
            c = cdr.Codec(t, [raw])
            assert not c.why_not(), (name, c.why_not())
            assert same(c.decode(raw), m), name
        checked += 1
    assert checked > 60


# --- XCDR2 by hand ----------------------------------------------------------------------------------------------------
def test_xcdr2_bytes_worked_out_by_hand():
    # 8-byte numbers align to 4 in XCDR2 and to 8 in XCDR1: the same type, the same values, different bytes
    idl = "@final struct A { long id; double u; };"
    assert dec(idl, "A", le("0007 0000 07000000 000000000000f83f")) == {"id": 7, "u": 1.5}
    assert dec(idl, "A", le("0001 0000 07000000 00000000 000000000000f83f")) == {"id": 7, "u": 1.5}
    # appendable: the size comes first (12 bytes)
    idl = "@appendable struct A { long id; double u; };"
    assert dec(idl, "A", le("0009 0000 0c000000 07000000 000000000000f83f")) == {"id": 7, "u": 1.5}
    # mutable: each member has a header: length code (2: 4 bytes, 3: 8 bytes) << 28 | id
    idl = "@mutable struct A { long id; @id(9) double u; };"
    assert dec(idl, "A", le("000b 0000 14000000 00000020 07000000 09000030 000000000000f83f")) == {"id": 7, "u": 1.5}
    # in any order, a member that isn't there, and one the type doesn't know
    assert dec(idl, "A", le("000b 0000 14000000 09000030 000000000000f83f 63000020 01000000")) == {"id": None, "u": 1.5}
    # length code 5: the size is the member's own count; 6: its count of 4-byte items
    idl = "@mutable struct A { string s; sequence<long> v; };"
    assert dec(idl, "A", le("000b 0000 20000000 00000050 03000000 6f6b0000 01000060 03000000 010000000200000003000000")) == \
        {"s": "ok", "v": (1, 2, 3)}
    # an optional member: a byte saying whether it's there
    idl = "@final struct A { @optional long a; @optional long b; };"
    assert dec(idl, "A", le("0007 0000 00 01 0000 05000000")) == {"a": None, "b": 5}


def test_a_list_of_strings_by_hand():
    # header 18 bytes: count 2, "a" (length 2, 'a\\0', 2 pad), "b" (length 2, 'b\\0'); then pad 2, count 2, two shorts
    idl = "@final struct A { sequence<string> s; sequence<short> n; };"
    data = le("0007 0000 12000000 02000000 02000000 6100 0000 02000000 6200 0000 02000000 0100 0200")
    assert dec(idl, "A", data) == {"s": ["a", "b"], "n": (1, 2)}


def test_xcdr1_parameters_by_hand():
    # optional in XCDR1: a 4-byte header (id, length), length 0 when absent; alignment starts again after it
    idl = "@final struct A { long a; @optional double u; @optional double w; };"
    data = le("0001 0000 01000000 0100 0800 000000000000f83f 0200 0000")
    assert dec(idl, "A", data) == {"a": 1, "u": 1.5, "w": None}
    # mutable: a list of the same, closed by 0x3f02; the long form of the header is 0x3f01
    idl = "@mutable struct A { long a; double u; };"
    data = le("0003 0000 017f 0800 01000000 08000000 000000000000f83f 0000 0400 07000000 023f 0000")
    assert dec(idl, "A", data) == {"a": 7, "u": 1.5}


# --- IDL ----------------------------------------------------------------------------------------------------------------
def test_idl_as_people_write_it():
    idl = """
    #ifndef NAV_IDL
    #define NAV_IDL
    #include "other.idl"
    // a comment, then module m { struct Nope
    module m {
      const long N = 2 * (1 + 1);     /* four */
      enum Kind { DVL, @value(5) USBL, GPS };
      typedef double Vec[3];
      typedef sequence<float, 8> Temps;
      bitmask Flags { A, @position(3) B };
      struct Fwd;
      @final struct Base { @key long id; };
      module inner {
        @final struct Nav : ::m::Base {
          Kind kind; Vec vel, acc; unsigned short n[N]; Temps temps; Flags flags; long long big;
          m::Kind also; char c; octet raw[2]; float grid[2][3];
        };
      };
    };
    #endif
    """
    t = top(idl, "m::inner::Nav")
    assert [m.name for m in t.members] == ["id", "kind", "vel", "acc", "n", "temps", "flags", "big", "also", "c", "raw", "grid"]
    assert dr._key_paths(t) == ["id"]
    body = struct.pack("<ii", 3, 6) + struct.pack("<6d", *range(6)) + struct.pack("<4H", 1, 2, 3, 4) + \
        struct.pack("<I2f", 2, 1.5, 2.5) + struct.pack("<I", 0b1001) + struct.pack("<q", -5) + struct.pack("<i", 0) + \
        b"x" + bytes([8, 9]) + b"\0" + struct.pack("<6f", *range(6))
    m = dec(idl, "m::inner::Nav", b"\0\1\0\0" + body)
    assert m["kind"] == 6 and m["kind"].name == "GPS" and m["also"].name == "DVL" and m["id"] == 3
    assert m["acc"] == (3, 4, 5) and m["n"] == (1, 2, 3, 4) and m["temps"] == (1.5, 2.5)
    assert m["flags"] == {"A": 1, "B": 1} and m["big"] == -5 and m["raw"] == bytes([8, 9]) and m["c"] == "x"
    assert dr._get(m, "grid[1][2]", "r") == 5


def test_unions_maps_old_key_comments_and_what_isnt_read():
    idl = """enum K { A, B };
    @final union U switch (K) { case A: double d; default: long other; };
    @final struct M { U u; map<string, long> m; };
    struct Old { // which one
      long id; //@key
      double v; };
    struct W { wstring s; }; struct L { long double x; }; struct Missing { not::there x; };
    struct Uses { Missing m; };"""
    body = struct.pack("<iId", 0, 0, 2.5) + struct.pack("<II2s2xi", 1, 2, b"k\0", 9)
    assert dec(idl, "M", b"\0\1\0\0" + body) == {"u": {"_d": 0, "d": 2.5}, "m": {"k": 9}}
    body = struct.pack("<ii", 1, 4) + struct.pack("<I", 0)
    assert dec(idl, "M", b"\0\1\0\0" + body)["u"] == {"_d": 1, "other": 4}
    assert [m.key for m in top(idl, "Old").members] == [True, False]
    assert "wstring in XCDR1" in refused(idl, "W", b"\0\1\0\0" + struct.pack("<I", 0))
    assert "long double" in refused(idl, "L", b"\0\1\0\0" + bytes(16))
    types = cdr.parse_idl([(idl, "t")])
    assert all(isinstance(types[n], cdr.IdlError) and "there" in str(types[n]) for n in ("Missing", "Uses"))
    for bad in ("struct A { long x }", "interface A {};", "struct A { @@ };", "struct A { long x; }; struct A { double x; };",
                "//@Extensibility MUTABLE_EXTENSIBILITY\nstruct A { long x; };"):
        with pytest.raises(cdr.IdlError):
            cdr.parse_idl([(bad, "t")])


def test_what_the_definition_leaves_open_is_settled_on_the_messages():
    """A nested type that doesn't say final or appendable, and lists of enums, are written two ways by different tools."""
    idl = "struct V { double x; }; @final struct A { V v; long n; };"
    appendable = le("0007 0000 08000000 000000000000f83f 05000000")
    final = le("0007 0000 000000000000f83f 05000000")
    assert dec(idl, "A", appendable) == dec(idl, "A", final) == {"v": {"x": 1.5}, "n": 5}
    idl = "enum K { P, Q }; @final struct A { sequence<K> k; long n; };"
    with_size = le("0007 0000 0c000000 02000000 01000000 00000000 05000000")
    without = le("0007 0000 02000000 01000000 00000000 05000000")
    assert dec(idl, "A", with_size) == dec(idl, "A", without) == {"k": [1, 0], "n": 5}
    # two readings that both fit, with different values: refused, not guessed
    idl = "struct V { long a; sequence<octet> b; }; @final struct A { V v; };"
    assert "two ways" in refused(idl, "A", le("0007 0000 08000000 04000000 00000000"))   # {4, []} or {8, 4 zero bytes}


# --- never wrong numbers -----------------------------------------------------------------------------------------------
def test_a_type_that_doesnt_fit_is_refused_not_misread():
    v1, v2 = le("0001 0000 07000000 00000000 000000000000f83f"), le("0007 0000 07000000 000000000000f83f")
    for data in (v1, v2):
        for wrong in ("long id; float u;", "long id;", "double u;", "long id; double u; double v;", "long id; string u;"):
            refused(f"@final struct A {{ {wrong} }};", "A", data)
    # XCDR2 bytes labelled as XCDR1 would give 5.3e-315 in a decoder that doesn't check the end
    refused("@final struct A { long id; double u; double v; };", "A", b"\0\1\0\0" + struct.pack("<idd", 7, 1.5, 0.25))
    assert "encoding" in refused("@final struct A { long id; };", "A", le("0010 0000 07000000"))
    assert refused("@final struct A { boolean b; };", "A", le("0001 0000 07"))


def test_random_bytes_never_crash_the_decoder():
    idl = """enum K { P, Q }; @mutable struct N { sequence<string> s; @optional K k; };
    union U switch (long) { case 1: N n; default: string s; };
    struct A { @key long id; N n; sequence<U> u; map<long, N> m; double d[3]; boolean b; };"""
    t = top(idl, "A")
    rng = np.random.default_rng(2)
    for enc in cdr.ENCAPSULATIONS:
        for k in range(150):
            data = enc.to_bytes(2, "big") + b"\0\0" + bytes(rng.integers(0, 256 if k % 2 else 3, int(rng.integers(0, 200)), dtype=np.uint8))
            c = cdr.Codec(t, [data])
            try:
                c.decode(data)
            except cdr.CdrError:
                pass


# --- topics, instances, types, time --------------------------------------------------------------------------------------
def test_a_keyed_topic_must_say_which_instance(tmp_path):
    p = str(tmp_path / "k.mcap")
    write_dds(p, {"Thr": Topic(T, {"rpm": S})}, extra={"Thr": {2: Topic(T + 0.01, {"rpm": 100 + S})}})
    with pytest.raises(dr.DdsLogError, match=r"2 instances, told apart by unit; pick one.*Thr\[unit=1\].*Thr\[unit=2\]"):
        dr.read_log(p, ["Thr.rpm"], 10)
    df, rep = dr.read_log(p, ["Thr[unit=1].rpm", "Thr[unit=2].rpm"], 10)
    assert np.allclose(df["Thr[unit=2].rpm"] - df["Thr[unit=1].rpm"], 100, atol=0.02) and set(rep["topics"]) == {"Thr[unit=1]", "Thr[unit=2]"}
    assert len(dr.read_log(p, ["Thr[*].rpm"], 10)[0])
    with pytest.raises(dr.DdsLogError, match="no messages with .unit=3.*unit=1.*unit=2"):
        dr.read_log(p, ["Thr[unit=3].rpm"], 10)
    with pytest.raises(dr.DdsLogError, match="isn't a way to pick"):
        dr.read_log(p, ["Thr[2].rpm"], 10)


def _one(path, idl, name, rows, topic="X", enc="omgidl", **kw):
    """rows: [(seconds, bytes)]."""
    write_mcap(str(path), [(topic, name, enc, idl, "cdr")], [(0, int(t * 1e9), int(t * 1e9), d) for t, d in rows], **kw)
    return str(path)


def test_keys_by_enum_name_guid_bytes_and_nested_fields(tmp_path):
    idl = """enum K { DVL, USBL }; @final struct Src { octet guid[4]; long n; };
    @final struct A { @key K kind; @key Src source; double v; };"""
    rows = [(t, b"\0\1\0\0" + struct.pack("<i4si4xd", k, bytes([0xAB, 0, 0, k]), k, 10.0 * k)) for t in T for k in (0, 1)]
    p = _one(tmp_path / "a.mcap", idl, "A", [(t + 1e-3 * i, d) for i, (t, d) in enumerate(rows)])
    for sel in ("kind=USBL", "kind=1", "source.guid=ab000001", "source.n=1, kind=USBL"):
        df, _ = dr.read_log(p, [f"X[{sel}].v"], 10)
        assert set(df[f"X[{sel}].v"]) == {10.0}, sel
    with pytest.raises(dr.DdsLogError, match="told apart by kind, source.guid, source.n"):
        dr.read_log(p, ["X.v"], 10)


def test_types_from_your_own_idl_and_plain_errors(tmp_path):
    p = str(tmp_path / "a.mcap")
    files = write_dds(p, {"Nav": Topic(T, {"u": S})}, idl_dir=str(tmp_path / "idl"))
    with pytest.raises(dr.DdsLogError, match="doesn't define Nav's type.*dds_types"):
        dr.read_log(p, ["Nav.u"], 10)
    assert dr.read_log(p, ["Nav.u"], 10, type_files=files)[0]["Nav.u"].iloc[5] == pytest.approx(0.5)
    with pytest.raises(dr.DdsLogError, match="no IDL files match"):
        dr.read_log(p, ["Nav.u"], 10, type_files=["nope/*.idl"])
    text = open(files[0]).read()
    open(files[0], "w").write(text.replace("double u", "float u"))
    with pytest.raises(dr.DdsLogError, match="don't fit its type"):
        dr.read_log(p, ["Nav.u"], 10, type_files=files)
    open(files[0], "w").write(text)
    for ref, word in (("Nope.u", r"doesn't name a topic.*\['Nav'\]"), ("Nav.v", "no field 'v'.*'u'"), ("Nav.note", "is text"),
                      ("Nav.stamp", "nested type"), ("Nav.u[0]", "isn't a list"), ("Nav.a b", "can't read the field")):
        with pytest.raises(dr.DdsLogError, match=word):
            dr.read_log(p, [ref], 10, type_files=files)
    for name, data, word in (("empty", b"", "empty"), ("rti.db", b"SQLite format 3\0" + bytes(100), "RTI.*Converter"),
                             ("x.mcap", b"hello, not a log", "not an MCAP")):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(dr.DdsLogError, match=word):
            dr.read_log(str(tmp_path / name), ["Nav.u"], 10)
    q = str(tmp_path / "j.mcap")
    write_mcap(q, [("J", "J", "jsonschema", "{}", "json")], [(0, int(t * 1e9), 0, b"{}") for t in T])
    with pytest.raises(dr.DdsLogError, match="encoded as 'json'"):
        dr.read_log(q, ["J.u"], 10)


def test_optional_commands_hold_and_optional_readings_are_gaps(tmp_path):
    idl = "@final struct A { @optional double cmd; @optional double depth; double u; };"

    def row(k):
        out = b"\0\7\0\0"
        for here, v in ((k >= 5 and k % 2 == 1, float(k)), (k % 4 == 0, -float(k))):
            out += (b"\1" + bytes(-(len(out) + 1) % 4) + struct.pack("<d", v)) if here else b"\0"
        return out + bytes(-len(out) % 4) + struct.pack("<d", 1.0)
    p = _one(tmp_path / "a.mcap", idl, "A", [(t, row(k)) for k, t in enumerate(T)])
    df, rep = dr.read_log(p, ["X.cmd", "X.depth", "X.u"], 10, hold_columns=["X.cmd"], native_columns=["X.depth"])
    assert df["X.cmd"].iloc[:4].tolist() == [5, 5, 7, 7] and len(df) == len(T) - 5
    times, vals = rep["native"]["X.depth"]
    assert vals[0] == -8 and len(vals) == 48 and any("last command holds" in w for w in rep["warnings"])


def test_which_clock(tmp_path):
    idl = "@final struct Stamped { long sec; unsigned long nanosec; }; @final struct A { Stamped timeStamp; double u; };"
    own = [(t + 3.0, b"\0\1\0\0" + struct.pack("<iId", int(t), int(round((t % 1) * 1e9)), t - T[0])) for t in T]
    p = _one(tmp_path / "a.mcap", idl, "A", own)
    df, rep = dr.read_log(p, ["X.u"], 10)
    assert rep["clock"] == "the message's own stamp" and rep["recording_start_unix_s"] == pytest.approx(T[0], abs=1e-6)
    _, rep = dr.read_log(p, ["X.u"], 10, stamp="receive")
    assert rep["clock"] == "the recorder's time" and rep["recording_start_unix_s"] == pytest.approx(T[0] + 3, abs=1e-6)
    # a replayed recording: one topic has its own stamps, the other only the replay's times, an hour late
    other = "@final struct B { double w; };"
    q = str(tmp_path / "b.mcap")
    late = 3600.0
    msgs = sorted([(0, int((t + late) * 1e9), int((t + late) * 1e9), d) for t, (_, d) in zip(T, own)] +
                  [(1, int((t + late) * 1e9), int((t + late) * 1e9), b"\0\1\0\0" + struct.pack("<d", 2 * (t - T[0]))) for t in T],
                  key=lambda m: m[1])
    write_mcap(q, [("X", "A", "omgidl", idl, "cdr"), ("Y", "B", "omgidl", other, "cdr")], msgs)
    df, rep = dr.read_log(q, ["X.u", "Y.w"], 10)
    assert np.allclose(df["Y.w"], 2 * df["X.u"], atol=1e-3) and any("replayed" in w for w in rep["warnings"])
    assert rep["recording_start_unix_s"] == pytest.approx(T[0], abs=1e-3)


def test_damaged_files_are_read_up_to_the_damage(tmp_path):
    p = str(tmp_path / "a.mcap")
    t = 1.7e9 + np.arange(0, 1000, 0.1)
    write_dds(p, {"Nav": Topic(t, {"u": t - t[0]})}, styles=("xcdr2_appendable",))
    raw = open(p, "rb").read()
    (tmp_path / "cut.mcap").write_bytes(raw[:len(raw) // 2])
    df, rep = dr.read_log(str(tmp_path / "cut.mcap"), ["Nav.u"], 10)
    assert 2000 <= len(df) < len(t) and np.allclose(df["Nav.u"], np.arange(len(df)) / 10, atol=1e-5)
    assert any("cut off" in w for w in rep["warnings"])
    b = bytearray(raw)
    b[len(b) // 2] ^= 0xFF
    (tmp_path / "flip.mcap").write_bytes(bytes(b))
    df, rep = dr.read_log(str(tmp_path / "flip.mcap"), ["Nav.u"], 10)
    assert np.allclose(df["Nav.u"], np.arange(len(df)) / 10, atol=1e-4) and any("damaged block" in w for w in rep["warnings"])


def test_the_template_loads_and_nothing_here_can_send():
    spec = di.load_ingest_spec(os.path.join(os.path.dirname(HERE), "templates", "ingest_dds_mcap.yaml"))
    assert spec.source.format == "dds" and len(spec.columns()) >= 12
    for mod in (dr, cdr):      # a reader of files: no sockets, no processes, no DDS library
        src = open(mod.__file__, encoding="utf-8").read()
        assert not any(f"import {x}" in src for x in ("socket", "subprocess", "cyclonedds", "fastdds", "rti")), mod
        assert "open(" not in src or all('"w' not in ln for ln in src.splitlines() if "open(" in ln)


def test_broken_idl_is_refused_plainly():
    """Token-by-token damage to a definition that uses everything: parsed or refused as IdlError, never another error."""
    import random
    import re
    idl = """module m { const long N = 2*(1+1); enum K { P, @value(5) Q }; typedef double V[3];
    bitmask F { X, @position(3) Y }; @mutable struct B { @key @id(4) long id; @hashid("q") string<5> s; };
    @final union U switch(K) { case P: double d; default: long o; }; bitset BS { bitfield<3> a; bitfield<4,long> b; };
    @appendable struct S : B { K k; V a, b; sequence<U,N> u; map<string,long> mm; @optional unsigned long long z; octet r[N][2]; }; };"""
    toks, rnd = re.findall(r"\w+|\S", idl), random.Random(5)
    assert cdr.parse_idl([(idl, "t")])["m::S"].members[0].id == 4
    for _ in range(4000):
        t = toks[:]
        for _ in range(rnd.randint(1, 4)):
            j, w = rnd.randrange(len(t)), rnd.random()
            t[j:j + 1] = [] if w < 0.35 else [rnd.choice(toks)] if w < 0.7 else [rnd.choice(toks), t[j]]
        try:
            cdr.parse_idl([(" ".join(t), "t")])
        except cdr.IdlError:
            pass


def test_times_are_the_nearest_double_to_the_nanoseconds_sent(tmp_path):
    """A log time is whole nanoseconds. ns * 1e-9 is one step (0.24 us) off for 4 times in 10, and forces that change
    fast then come out different from the same log as a CSV: divide whole numbers instead (found by V-dds-stamp-receive)."""
    from fractions import Fraction
    rng = np.random.default_rng(0)
    ns = sorted(int(x) for x in 1_700_000_000 * 10 ** 9 + rng.integers(0, 10 ** 15, 3000))
    msgs = [(0, n, n + 7, b"\0\1\0\0" + struct.pack("<iId", n // 10 ** 9, n % 10 ** 9, 1.0)) for n in ns]
    idl = "struct Tm { long sec; unsigned long nanosec; }; struct M { Tm stamp; double x; };"
    p = str(tmp_path / "t.mcap")
    write_mcap(p, [("T", "M", "omgidl", idl, "cdr")], msgs)
    topics, ch, ms, sc, _ = dr._read_mcap(p, lambda t: True)
    got, _ = dr._decode_topic(p, "T", topics["T"], ch, ms, sc, {}, {"warnings": []})
    assert len(got) == len(ns)
    for n, (log, pub, m) in zip(ns, got):
        assert log == float(Fraction(n, 10 ** 9)) and pub == float(Fraction(n + 7, 10 ** 9))
        assert dr._own_stamp(m) == float(Fraction(n, 10 ** 9))
