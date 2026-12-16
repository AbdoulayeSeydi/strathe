"""
stress/dds_fastdds_102.py -- messages made by eProsima's Fast DDS, which shares no code with Strathe's decoder or with
CycloneDDS (PROJECT_STATUS.md #102). Only the proof needs it: Strathe itself reads DDS files with no DDS installed.

    python stress/dds_fastdds_102.py build                       build stress/dds_fastdds_102.cpp against Fast DDS
    python stress/dds_fastdds_102.py types OUT.jsonl [N] [SEED]  random types, random values
    python stress/dds_fastdds_102.py generated OUT.jsonl [SEED]  every type in eProsima's own test set
    python stress/dds_fastdds_102.py sample OUT.json.gz          the small set the tests read (tests/fixtures/dds)
    python stress/run_94.py peers fastdds-types fastdds-generated fastdds-live-uri    reads them back

Fast DDS is built from source into FASTDDS (~/strathe_fastdds): src/ holds foonathan_memory_vendor v1.4.1, Fast-CDR v2.5.0
and Fast-DDS v3.6.3 with its submodules, install/ the result of cmake on each in that order (-DBUILD_SHARED_LIBS=ON; for
Fast-DDS also -DTHIRDPARTY_Asio=FORCE -DTHIRDPARTY_TinyXML2=FORCE -DSQLITE3_SUPPORT=OFF). The two kinds of type take different roads through it:
- types: types made with its DynamicTypeBuilder at run time, encoded by its DynamicPubSubType;
- generated: the C++ that fastddsgen wrote from github.com/eProsima/dds-types-test, which is what a vehicle's program runs.
"""
import glob
import gzip
import json
import os
import random
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FASTDDS = os.path.expanduser("~/strathe_fastdds")
SRC = os.path.join(FASTDDS, "src", "Fast-DDS")
GEN = os.path.join(SRC, "test", "dds-types-test")               # fastddsgen's C++, as eProsima keeps it
IDL = os.path.join(SRC, "thirdparty", "dds-types-test", "IDL")  # and the IDL it was made from
TOOL = os.path.join(FASTDDS, "tool", "dds_fastdds_102")
MADE_BY = "Fast DDS 3.6.3"


def _write(path: str, text: str) -> None:
    if not os.path.exists(path) or open(path).read() != text:      # an unchanged file isn't compiled again
        open(path, "w").write(text)


DRAWN = {"optional": "", "external": "", "declarations": "", "annotations": "", "maps": "Map(WString|InnerAliasBoundedWString)"}
# the files, and in maps.idl the types, that can't be built at run time


def _draws(stem: str) -> list:
    """C++ that sets every member of every type in a file (dds_fastdds_102.hpp): the declarations, then the bodies."""
    union = {name: re.findall(r"case \w+:\s*[^;]*?(\w+);", body) for name, body in
             re.findall(r"union (\w+) switch \(\w+\)\s*\{(.*?)\};", idl_text(stem + ".idl"), re.S)}
    first, then = [], []
    for f in (os.path.join(GEN, "helpers", "basic_inner_types.hpp"), os.path.join(GEN, f"{stem}.hpp")):
        space = ""
        for m in re.finditer(r"(?ms)^namespace (\w+) \{|^\} // namespace|^class (\w+)\n\{(.*?)^\};", open(f).read()):
            if not m[2]:
                space = f"{m[1]}::" if m[1] else ""
                continue
            if stem == "maps" and not f.endswith("basic_inner_types.hpp") and not re.match(DRAWN[stem], m[2]):
                continue
            name, fields = space + m[2], re.findall(r"(?m)^    \S.*\bm_(\w+)(?:\{.*\})?;", m[3].partition("private:")[2])
            if f.endswith("basic_inner_types.hpp") and (name not in ("InnerStructureHelper", "InnerUnionHelper") or stem == "declarations"):
                continue
            first.append(f"template <> inline std::string draw<{name}>({name}&);")
            then += [f"template <> inline std::string draw<{name}>({name}& v)", "{"]
            if m[2] in union:
                cases = union[m[2]]
                then += ["    std::string s;", f"    switch (pick({len(cases)}))", "    {",
                         *(f"        case {k}: {{ std::decay_t<decltype(v.{x}())> x{{}}; s = \"\\\"{x}\\\": \" + draw(x); v.{x}(x); break; }}"
                           for k, x in enumerate(cases)), "    }",
                         '    return "{\\"_d\\": " + std::to_string(int64_t(v._d())) + ", " + s + "}";', "}"]
            else:
                then += ['    std::string s = "{";', *(f'    s += "{", " if k else ""}\\"{x}\\": " + draw(v.{x}());' for k, x in enumerate(fields)),
                         '    return s + "}";', "}"]
    if stem == "maps":                                     # the one type of these that isn't a class
        then += ["template <> inline std::string draw<InnerBitsetHelper>(InnerBitsetHelper& v)", "{",
                 "    v.a = uint8_t(pick(8)); v.b = pick(2); v.c = uint16_t(pick(1024)); v.d = int16_t(int64_t(pick(4096)) - 2048);",
                 '    return "{\\"a\\": " + std::to_string(v.a) + ", \\"b\\": " + std::to_string(int(v.b)) + ", \\"c\\": "',
                 '        + std::to_string(v.c) + ", \\"d\\": " + std::to_string(v.d) + "}";', "}"]
    return first + then


def _draw_call(stem: str, t: str, draws: list) -> str:
    if not draws or not re.match(DRAWN[stem], t):
        return "nullptr"
    if t.endswith("InnerBitMaskHelperPubSubType"):         # in C++ it's a plain number, so draw() can't tell
        return '[](void*) -> std::string { throw std::runtime_error("a bitmask under a wide map key, which can\'t be set at run time"); }'
    return f"[](void* v) {{ return draw(*static_cast<{t}::type*>(v)); }}"


def build() -> None:
    """The tool, with every type of eProsima's test set that is a message of its own."""
    out, n, stems = os.path.dirname(TOOL), 0, []
    os.makedirs(os.path.join(out, "obj"), exist_ok=True)
    for f in sorted(glob.glob(os.path.join(GEN, "*PubSubTypes.hpp"))):
        stem, scope, types = os.path.basename(f)[:-len("PubSubTypes.hpp")], [], []
        for line in open(f):
            if m := re.match(r"\s*namespace (\w+)", line):
                scope.append(m[1])
            elif re.match(r"\s*\}\s*//\s*namespace", line):
                scope.pop()
            elif m := re.match(r"\s*class (\w+PubSubType) : public", line):
                types.append("::".join([*scope, m[1]]))
        if not types:
            continue
        draws = _draws(stem) if stem in DRAWN else []
        text = "\n".join([f'#include "{stem}PubSubTypes.hpp"', f'#include "{stem}CdrAux.hpp"', '#include "dds_fastdds_102.hpp"', *draws,
                          f"void gen_{stem}(int rounds)", "{",
                          *(f'    generated_one(new {t}(), [](eprosima::fastcdr::Cdr& c, const void* v) {{ c << *static_cast<const {t}::type*>(v); }}, '
                            + _draw_call(stem, t, draws)
                            + f', "{stem}.idl", rounds);' for t in types), "}", ""])
        _write(os.path.join(out, f"gen_{stem}.cpp"), text)
        stems.append(stem)
        n += len(types)
    _write(os.path.join(out, "gen_all.cpp"), "\n".join(f"void gen_{x}(int);" for x in stems)
           + "\nvoid generated_all(int n) { " + " ".join(f"gen_{x}(n);" for x in stems) + " }\n")
    inst = os.path.join(FASTDDS, "install")
    cxx = ["c++", "-std=c++17", "-O0", f"-I{HERE}", f"-I{out}", f"-I{GEN}", f"-I{inst}/include", "-w",
           # as Fast DDS's own CMake tells generated code
           "-DFASTCDR_DYN_LINK", "-DFASTDDS_DYN_LINK"]
    if sys.platform == "darwin":                   # its own headers, wherever this machine keeps them
        sdk = subprocess.run(["xcrun", "--show-sdk-path"], capture_output=True, text=True, check=True).stdout.strip()
        cxx += ["-isysroot", sdk, "-nostdinc++", "-isystem", f"{sdk}/usr/include/c++/v1"]
    units = [os.path.join(HERE, "dds_fastdds_102.cpp"), *(os.path.join(out, f"gen_{x}.cpp") for x in [*stems, "all"]),
             *sorted(f for f in glob.glob(os.path.join(GEN, "*.cxx")) + glob.glob(os.path.join(GEN, "helpers", "*.cxx"))
                     if "inner_const_and_typedef" not in f)]       # no messages in it, and a name annotations.idl has too
    objs, todo = [], []
    for u in units:
        o = os.path.join(out, "obj", os.path.basename(u) + ".o")
        objs.append(o)
        if not os.path.exists(o) or os.path.getmtime(o) < os.path.getmtime(u):
            todo.append([*cxx, "-c", u, "-o", o])
    running = []
    for cmd in todo + [None] * 4:                  # four at a time
        if len(running) >= 4 or cmd is None:
            if running:
                p = running.pop(0)
                if p.wait():
                    raise SystemExit(f"can't compile {p.args[-3]}")
        if cmd:
            running.append(subprocess.Popen(cmd))
    subprocess.run([*cxx, *objs, "-o", TOOL, f"-L{inst}/lib", f"-Wl,-rpath,{inst}/lib", "-lfastdds", "-lfastcdr"], check=True)
    print(f"built {TOOL}: {n} generated types")


class Idl:
    """One random type twice: as IDL text for Strathe, and as steps for Fast DDS's own type builder (its run-time IDL parser
    reads only part of IDL). Optional members are left out: types built at run time don't support them in Fast DDS 3.6.3
    ("is_optional is not implemented yet"); the generated types have them."""
    PRIMS = {"boolean": 1, "octet": 2, "short": 3, "long": 4, "long long": 5, "unsigned short": 6, "unsigned long": 7,
             "unsigned long long": 8, "float": 9, "double": 10, "int8": 12, "uint8": 13, "char": 16}       # its TypeKind

    def __init__(self, r: random.Random, k: int):
        self.r, self.k, self.n, self.text, self.steps = r, k, 0, [], []

    def name(self, p):
        self.n += 1
        return f"{p}{self.k}_{self.n}"

    def prim(self):
        p = self.r.choice(list(self.PRIMS))
        return p, "", f"p {self.PRIMS[p]}"

    def plain(self, depth):
        """A type that can stand inside < >: IDL wants a typedef for a list of lists."""
        idl, after, step = self.any(depth)
        if after or "<" in idl:
            a = self.name("T")
            self.text.append(f"typedef {idl} {a}{after};")
            idl = a
        return idl, step

    def any(self, depth: int) -> tuple:
        """(IDL before the name, IDL after it, the builder's steps)."""
        r = self.r
        kind = r.choices(("prim", "string", "seq", "array", "struct", "enum", "bitmask", "bitset", "union", "map"),
                         (9, 3, 4, 3, 4 if depth < 3 else 0, 2, 1, 1, 2 if depth < 3 else 0, 1 if depth < 3 else 0))[0]
        if kind == "prim":
            return self.prim()
        if kind == "string":
            b = r.choice((0, 0, 20))
            return f"string<{b}>" if b else "string", "", f"s {b}"
        if kind in ("seq", "array"):
            idl, step = self.prim()[::2] if r.random() < .6 else self.plain(depth + 1)
            if kind == "seq":
                b = r.choice((0, 0, 6))
                return f"sequence<{idl}, {b}>" if b else f"sequence<{idl}>", "", f"q {b} {step}"
            dims = [r.randint(1, 4) for _ in range(r.choice((1, 1, 2)))]
            return idl, "".join(f"[{d}]" for d in dims), f"a {len(dims)} {' '.join(map(str, dims))} {step}"
        if kind == "map":
            idl, step = self.plain(depth + 1)
            key, kstep = r.choice((("long", "p 4"), ("string", "s 0"), ("unsigned short", "p 6")))
            return f"map<{key}, {idl}>", "", f"m 0 {kstep} {step}"
        nm = getattr(self, kind)(depth + 1)
        return nm, "", f"n {nm}"

    def enum(self, _):
        nm, v, vals, bits = self.name("E"), -1, [], self.r.choice((32, 32, 8, 16))
        for i in range(self.r.randint(2, 5)):
            v += self.r.choice((1, 1, 3))
            vals.append((f"{nm}_v{i}", v))
        self.text.append(f"{f'@bit_bound({bits}) ' if bits < 32 else ''}enum {nm} {{ {', '.join(f'@value({v}) {a}' for a, v in vals)} }};")
        self.steps.append(f"enum {nm} {bits} {len(vals)} " + " ".join(f"{a} {v}" for a, v in vals))
        return nm

    def bitmask(self, _):
        nm, bound = self.name("B"), self.r.choice((8, 16, 32, 64))
        at = sorted(self.r.sample(range(bound), self.r.randint(1, 6)))
        self.text.append(f"@bit_bound({bound}) bitmask {nm} {{ {', '.join(f'@position({p}) {nm}_f{p}' for p in at)} }};")
        self.steps.append(f"bitmask {nm} {bound} {len(at)} " + " ".join(f"{nm}_f{p} {p}" for p in at))
        return nm

    def bitset(self, _):
        nm, left, f, at = self.name("W"), self.r.choice((8, 16, 32, 64)), [], 0
        while left > 0 and len(f) < 5:
            w = self.r.randint(1, min(left, 20))
            f.append((f"b{len(f)}", at, w))
            left, at = left - w, at + w
        self.text.append(f"bitset {nm} {{ {' '.join(f'bitfield<{w}> {a};' for a, _, w in f)} }};")
        self.steps.append(f"bitset {nm} {len(f)} " + " ".join(f"{a} {p} {w}" for a, p, w in f))
        return nm

    def union(self, depth):
        body = [(i * 2, *self.any(depth)) for i in range(self.r.randint(1, 4))]
        nm, ext = self.name("U"), self.r.choice(("final", "appendable"))
        self.text.append(f"@{ext} union {nm} switch (long) {{ {' '.join(f'case {i}: {a} c{i}{b};' for i, a, b, _ in body)} }};")
        self.steps.append(f"union {nm} {ext} {len(body)} " + " ".join(f"c{i} {i} {x}" for i, _, _, x in body))
        return nm

    def struct(self, depth, top=False):
        r, body, steps, mid = self.r, [], [], 0
        ext = r.choice(("final", "appendable", "mutable"))
        for i in range(r.randint(1, 7 if top else 4)):
            before, after, step = self.any(depth)
            note = ""
            if ext == "mutable" and r.random() < .3:
                mid += r.randint(1, 900)
                note = f"@id({mid}) "
            body.append(f"    {note}{before} m{i}{after};")
            steps.append(f"m{i} {mid} {step}")
            mid += 1
        nm = self.name("S")
        self.text.append("\n".join([f"@{ext}", f"struct {nm}", "{", *body, "};"]))
        self.steps.append(f"struct {nm} {ext} {len(steps)} " + " ".join(steps))
        return nm


def run(*args, out=None) -> None:
    if not os.path.exists(TOOL):
        raise FileNotFoundError(f"{TOOL} isn't built: python stress/dds_fastdds_102.py build")
    r = subprocess.run([TOOL, *map(str, args)], stdout=open(out, "w") if out else None, stderr=subprocess.PIPE, text=True, timeout=1800)
    if r.returncode:
        raise RuntimeError(f"{MADE_BY}: exit {r.returncode} {(r.stderr or '')[-300:]}")


def types(out: str, n: int = 3000, seed: int = 103) -> None:
    folder, rnd = out + ".idl", random.Random(seed)
    os.makedirs(folder, exist_ok=True)
    with open(out + ".list", "w") as f:
        for k in range(n):
            m = Idl(random.Random(rnd.random()), k)
            nm, p = m.struct(0, top=True), os.path.join(folder, f"{k}.idl")
            open(p, "w").write("\n".join(m.text) + "\n")
            f.write("\n".join([*m.steps, f"top {nm} {p}", ""]))
    run("runtime", out + ".list", seed, out=out)


def generated(out: str, seed: int = 103, rounds: int = 8) -> None:
    run("generated", seed, rounds, out=out)


def sample(out: str) -> None:
    """A small set for the tests (tests/fixtures/dds): 160 random types, and every tenth of eProsima's own."""
    with tempfile.TemporaryDirectory() as tmp:
        types(os.path.join(tmp, "t"), 160, 7)
        generated(os.path.join(tmp, "g"), 7, 3)
        rows, idl, names = [], {}, {}
        for f in ("t", "g"):
            for line in open(os.path.join(tmp, f), encoding="utf-8"):
                r = json.loads(line)
                if f == "g" and (names.setdefault(r["type"], len(names)) % 10 or "refused" in r):
                    continue
                name = os.path.basename(r.pop("file"))
                idl[name] = open(os.path.join(tmp, "t.idl", name)).read() if f == "t" else idl_text(name)
                rows.append({**r, "file": name})
    with gzip.GzipFile(out, "wb", mtime=0) as g:
        g.write(json.dumps({"made_by": MADE_BY, "idl": idl, "rows": rows}, separators=(",", ":")).encode())


def live(inp: str, n: int) -> dict:
    """{topic: [(source time in ns, the message's bytes)]}, sent by one process and received by another, on this computer only."""
    out = inp + ".out"
    with open(out, "w") as f:
        rx = subprocess.Popen([TOOL, "receive", inp, str(n)], stdout=f, stderr=subprocess.PIPE, text=True)
        tx = subprocess.run([TOOL, "send", inp], capture_output=True, text=True, timeout=600)
        err = rx.communicate(timeout=120)[1]
    if tx.returncode or rx.returncode:
        raise RuntimeError(f"{MADE_BY}: sender exit {tx.returncode} {tx.stderr[-200:]}, receiver exit {rx.returncode} {err[-200:]}")
    got = {}
    for line in open(out):
        topic, ns, b = line.split()
        got.setdefault(topic, []).append((int(ns), bytes.fromhex(b)))
    os.remove(out)
    return got


def idl_text(file: str) -> str:
    """An IDL file of eProsima's test set with what it includes written in, which is what a recorder stores."""
    def read(path, seen):
        if path in seen:
            return ""
        seen.add(path)
        s = open(path, encoding="utf-8").read()
        return re.sub(r'(?m)^\s*#include\s+"([^"]+)".*$', lambda m: read(os.path.normpath(os.path.join(os.path.dirname(path), m[1])), seen), s)
    return read(os.path.join(IDL, file), set())


if __name__ == "__main__":
    cmd, rest = sys.argv[1:2], sys.argv[2:]
    if cmd == ["build"]:
        build()
    elif cmd == ["types"] and rest:
        types(rest[0], *map(int, rest[1:]))
    elif cmd == ["generated"] and rest:
        generated(rest[0], *map(int, rest[1:]))
    elif cmd == ["sample"] and len(rest) == 1:
        sample(rest[0])
    else:
        raise SystemExit(__doc__)
