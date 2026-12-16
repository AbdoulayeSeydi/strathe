"""
dds_cdr.py -- DDS message types (OMG IDL, or ROS 2 .msg text) and the CDR bytes they're sent as (PROJECT_STATUS.md
#102; calibration/LOG_FORMATS.md). Used by dds_reader.py. Read only: nothing here talks to a network or encodes.

Two encodings exist, and a message's first 4 bytes say which it uses: XCDR1 (plain CDR, what ROS 2 sends) and XCDR2
(XTypes 1.3). They align 8-byte numbers differently, so a decoder that ignores those bytes returns wrong numbers without
an error. Every decode here is therefore strict: each length written in the message, and the end of the message, must
agree with the type, and whatever isn't understood raises CdrError.

Some bytes depend on the program that wrote them, not only on the type:
  - a nested type with no @final/@appendable/@mutable (XCDR2): the standard says appendable, some tools write it as final;
  - which lists, arrays and maps carry a size header (XCDR2): see HEADERS;
  - where 8-byte numbers are aligned from after an optional member or a @mutable part (XCDR1): CycloneDDS counts from
    where it did before that part, eProsima's Fast DDS goes on counting from the part's last member;
  - whether a wstring's length is in bytes, as the standard says, or in characters, as Fast DDS writes it (XCDR2).
`Codec` tries each reading on a sample of the messages and keeps the one that fits. If two fit and give different
values, it refuses, unless it's told which program wrote them.
"""
from __future__ import annotations

import ast
import hashlib
import math
import re
import struct
from dataclasses import dataclass, field
from typing import NamedTuple, Optional


class IdlError(ValueError):
    pass


class CdrError(ValueError):
    pass


# --- types -----------------------------------------------------------------------------------------------------------
class NotRead(CdrError):
    """A part of the type that isn't read, whatever the bytes."""


@dataclass(frozen=True)
class Prim:
    name: str
    code: str
    size: int


@dataclass
class Str:
    wide: bool = False


@dataclass
class Enum:
    name: str
    values: dict                 # {number: EnumValue}
    size: int = 4


@dataclass
class Bits:
    """A bitmask (each flag one bit) or a bitset (fields of several bits) in one unsigned number."""
    name: str
    fields: list                 # [(name, first bit, width, is it signed)]
    size: int = 4
    is_set: bool = False
    width: int = 0                                   # a bitset's bits in all, the unnamed ones too


@dataclass
class Seq:
    elem: object
    bound: Optional[int] = None


@dataclass
class Arr:
    elem: object
    dims: tuple
    levels: tuple = ()               # of an array of a typedef'd array: how many of dims each definition gave


@dataclass
class Map:
    key: object
    value: object
    bound: Optional[int] = None


@dataclass
class Member:
    name: str
    type: object
    id: int = 0
    key: bool = False
    optional: bool = False


@dataclass
class Struct:
    name: str
    members: list = field(default_factory=list)      # the base type's first
    ext: Optional[str] = None                        # final | appendable | mutable; None: the definition doesn't say


@dataclass
class Union:
    name: str
    disc: object
    cases: list = field(default_factory=list)        # [(labels, Member)]; None among the labels is `default:`
    ext: Optional[str] = None


@dataclass
class Unsupported:
    what: str


class EnumValue(int):
    """An enum's number, which also knows its name (so a column can select by either)."""
    name: str = ""


PRIMS = {n: Prim(n, c, s) for n, c, s in (
    ("boolean", "?", 1), ("octet", "B", 1), ("uint8", "B", 1), ("int8", "b", 1), ("char", "c", 1),
    ("short", "h", 2), ("int16", "h", 2), ("unsigned short", "H", 2), ("uint16", "H", 2),
    ("long", "i", 4), ("int32", "i", 4), ("unsigned long", "I", 4), ("uint32", "I", 4),
    ("long long", "q", 8), ("int64", "q", 8), ("unsigned long long", "Q", 8), ("uint64", "Q", 8),
    ("float", "f", 4), ("double", "d", 8))}
EXTENSIBILITY = ("final", "appendable", "mutable")


def _enum(name: str, pairs: list, size: int) -> Enum:
    values = {}
    for n, v in pairs:
        e = EnumValue(v)
        e.name = n
        values[v] = e
    return Enum(name, values, size)


# --- OMG IDL -----------------------------------------------------------------------------------------------------------
_TOKEN = re.compile(r"""\s+|//[^\n]*|/\*.*?\*/|L?(?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
                    r"""|(?P<num>0[xX][0-9a-fA-F]+|\d+\.\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\d+(?:[eE][+-]?\d+)?)[fFdDlLuU]*"""
                    r"""|(?P<id>[A-Za-z_]\w*)|(?P<op>::|<<|>>|[{}()\[\]<>;:,=@+\-*/%|&^~?])""", re.S)
_KEY_MARK = re.compile(r"//[ \t]*@key\b[^\n]*")                             # RTI's older style: `long id; //@key`
_KEY_COMMENT = re.compile(r"([A-Za-z_:][^;{}%]*;)\s*%key%")
_OLD_COMMENT = re.compile(r"//[ \t]*@(Extensibility|ID|Optional)\b", re.I)


def _tokens(text: str, where: str) -> list:
    if _OLD_COMMENT.search(text):
        raise IdlError(f"{where}: uses RTI's older //@{_OLD_COMMENT.search(text).group(1)} comments; write them as "
                       f"annotations before the member or type (@appendable, @id(3), @optional)")
    if _KEY_MARK.search(text):     # other comments go first, so the member before a //@key is the member itself
        text = _KEY_MARK.sub(" %key% ", text)
        text = _KEY_COMMENT.sub(r"@key \1", re.sub(r"//[^\n]*|/\*.*?\*/", " ", text, flags=re.S))
    # preprocessor lines (#include, include guards) and the separators between a ros2idl schema's files
    text = re.sub(r"^(?:[ \t]*#(?:[^\n]*\\\n)*[^\n]*|={20,}|IDL: [^\n]*)$", "", text, flags=re.M)
    out, i = [], 0
    while i < len(text):
        m = _TOKEN.match(text, i)
        if not m:
            raise IdlError(f"{where}: can't read {text[i:i + 30]!r}")
        if m.lastgroup:
            out.append((m.lastgroup, m.group(m.lastgroup)))
        i = m.end()
    return out


class _Idl:
    """Parses IDL text into definitions by scoped name; names are resolved afterwards, so files can come in any order."""

    def __init__(self):
        self.defs: dict = {}         # {"a::b::T": (kind, scope, body)}
        self.done: dict = {}
        self.consts: dict = {}

    def add(self, text: str, where: str) -> None:
        self.t, self.i, self.where = _tokens(text, where), 0, where
        while self.i < len(self.t):
            self._definition(())

    # the token stream
    def _peek(self, k: int = 0):
        return self.t[self.i + k][1] if self.i + k < len(self.t) else None

    def _next(self, want: Optional[str] = None) -> str:
        if self.i >= len(self.t):
            raise IdlError(f"{self.where}: ends in the middle of a definition")
        v = self.t[self.i][1]
        if want is not None and v != want:
            near = " ".join(x[1] for x in self.t[max(0, self.i - 6):self.i + 4])
            raise IdlError(f"{self.where}: expected {want!r}, found {v!r} near `{near}`")
        self.i += 1
        return v

    def _take(self, v: str) -> bool:
        if self._peek() == v:
            self.i += 1
            return True
        return False

    def _annotations(self) -> dict:
        out = {}
        while self._take("@"):
            name = self._next()
            while self._take("::"):
                name = self._next()
            args = []
            if self._take("("):
                depth = 1
                while True:
                    v = self._next()
                    depth += (v == "(") - (v == ")")
                    if not depth:
                        break
                    args.append(v)
            out[name.lower()] = args
        return out

    def _close(self) -> None:
        """The `>` that ends a type's parameters, which may be the first half of a `>>`."""
        if self._peek() == ">>":
            kind = self.t[self.i][0]
            self.t[self.i:self.i + 1] = [(kind, ">", *self.t[self.i][2:])] * 2
        self._next(">")

    def _until(self, *stops) -> list:
        out, depth = [], 0
        if ">" in stops:                               # sequence<string<20>>: two closings, not a shift, as in C++11
            stops += (">>",)
        while depth or self._peek() not in stops:
            v = self._next()
            depth += (v == "(") - (v == ")")
            out.append(v)
        return out

    def _put(self, scope: tuple, name: str, kind: str, body) -> None:
        full = "::".join(scope + (name,))
        if full in self.defs and (self.defs[full][0], self.defs[full][2]) != (kind, body):
            raise IdlError(f"{self.where}: {full} is defined twice, differently")
        self.defs[full] = (kind, scope, body)

    def _definition(self, scope: tuple) -> None:
        if self._take(";"):
            return
        if self._peek() == "@" and self.t[self.i + 1][1] == "annotation":      # what a custom annotation looks like
            while self._next() != "{":
                pass
            depth = 1
            while depth:
                v = self._next()
                depth += (v == "{") - (v == "}")
            return
        ann = self._annotations()
        kw = self._next()
        if kw == "module":
            name = self._next()
            self._next("{")
            while not self._take("}"):
                self._definition(scope + (name,))
        elif kw in ("struct", "valuetype"):
            name = self._next()
            if self._peek() == ";":                    # a forward declaration
                return self._next() and None
            base = self._scoped() if self._take(":") else None
            self._next("{")
            members = []
            while not self._take("}"):
                members += self._members()
            self._put(scope, name, "struct", (base, members, ann))
        elif kw == "union":
            name = self._next()
            if self._peek() == ";":
                return self._next() and None
            self._next("switch")
            self._next("(")
            self._annotations()
            disc = self._type()
            self._next(")")
            self._next("{")
            cases = []
            while not self._take("}"):
                labels = []
                while self._peek() in ("case", "default"):
                    labels.append(None if self._next() == "default" else self._until(":"))
                    self._next(":")
                ms = self._members()
                if len(ms) != 1 or not labels:
                    raise IdlError(f"{self.where}: union {name}: each case holds one field")
                cases.append((labels, ms[0]))
            self._put(scope, name, "union", (disc, cases, ann))
        elif kw == "enum":
            name = self._next()
            self._next("{")
            items = []
            while not self._take("}"):
                a = self._annotations()
                items.append((self._next(), a.get("value")))
                self._take(",")
            self._put(scope, name, "enum", (items, ann))
            for k, (item, _) in enumerate(items):      # an enum's names are also constants in its scope
                self._put(scope, item, "enumerator", ("::".join(scope + (name,)), k))
        elif kw == "bitmask":
            name = self._next()
            self._next("{")
            items = []
            while not self._take("}"):
                a = self._annotations()
                items.append((self._next(), a.get("position")))
                self._take(",")
            self._put(scope, name, "bitmask", (items, ann))
        elif kw == "bitset":
            name = self._next()
            base = self._scoped() if self._take(":") else None
            self._next("{")
            items = []
            while not self._take("}"):
                self._annotations()
                self._next("bitfield")
                self._next("<")
                width, kind = self._until(",", ">"), []
                if self._take(","):
                    kind = self._until(">")
                self._next(">")
                signed = " ".join(kind) in ("int8", "short", "int16", "long", "int32", "long long", "int64")
                names = []
                while self._peek() != ";":
                    names.append(self._next())
                    self._take(",")
                self._next(";")
                items.append((width, names, signed))
            self._put(scope, name, "bitset", (items, ann, base))
        elif kw == "typedef":
            base = self._type()
            while True:
                name = self._next()
                self._put(scope, name, "typedef", (base, self._dims()))
                if not self._take(","):
                    break
        elif kw == "const":
            self._type()
            name = self._next()
            self._next("=")
            self._put(scope, name, "const", self._until(";"))
        else:
            raise IdlError(f"{self.where}: `{kw}` isn't read (types only: module, struct, union, enum, bitmask, "
                           f"bitset, typedef, const)")
        self._next(";")

    def _members(self) -> list:
        ann = self._annotations()
        typ = self._type()
        out = []
        while True:
            name = self._next()
            out.append((name, typ, self._dims(), ann))
            if not self._take(","):
                break
        self._next(";")
        return out

    def _dims(self) -> list:
        out = []
        while self._take("["):
            out.append(self._until("]"))
            self._next("]")
        return out

    def _scoped(self) -> str:
        name = "::" if self._take("::") else ""
        name += self._next()
        while self._take("::"):
            name += "::" + self._next()
        return name

    def _bound(self):
        if not self._take(","):
            return None
        return self._until(">")

    def _type(self):
        self._annotations()
        v = self._peek()
        if v in ("sequence", "map"):
            self._next()
            self._next("<")
            a = self._type()
            if v == "map":
                self._next(",")
                a = (a, self._type())
            b = self._bound()
            self._close()
            return (v, a, b)
        if v in ("string", "wstring"):
            self._next()
            if self._take("<"):
                self._until(">")
                self._close()
            return (v,)
        if v in ("unsigned", "long", "short"):
            words = [self._next()]
            while self._peek() in ("long", "short", "double"):
                words.append(self._next())
            return ("prim", " ".join(words))
        if v in PRIMS or v in ("wchar", "fixed", "any", "Object"):
            self._next()
            if v == "fixed" and self._take("<"):
                self._until(">")
                self._close()
            return ("prim", v)
        if self.i < len(self.t) and (self.t[self.i][0] == "id" or v == "::"):
            return ("name", self._scoped())
        raise IdlError(f"{self.where}: expected a type, found {v!r}")

    # resolving
    def _find(self, name: str, scope: tuple) -> str:
        if name.startswith("::"):
            if name[2:] in self.defs:
                return name[2:]
        else:
            for k in range(len(scope), -1, -1):
                full = "::".join(scope[:k] + (name,))
                if full in self.defs:
                    return full
        raise IdlError(f"type {name} isn't defined: add the .idl file that defines it to dds_types")

    def number(self, toks: list, scope: tuple) -> int:
        """An integer constant expression: a literal, a constant's name, or arithmetic on them."""
        parts, i = [], 0
        while i < len(toks):
            v = toks[i]
            if re.match(r"[A-Za-z_]|::$", v) and not re.match(r"0[xX]", v):
                name = v
                while i + 1 < len(toks) and (toks[i + 1] == "::" or name.endswith("::")):
                    i += 1
                    name += toks[i]
                kind, sc, body = self.defs[self._find(name, scope)]
                if kind == "enumerator":
                    v = str([int(x) for x in self.type_of(body[0]).values][body[1]])
                elif kind == "const":
                    v = f"({self.number(body, sc)})"
                else:
                    raise IdlError(f"{name} isn't a constant")
            parts.append("//" if v == "/" else v)
            i += 1
        ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
               ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b, ast.BitOr: lambda a, b: a | b,
               ast.BitAnd: lambda a, b: a & b, ast.BitXor: lambda a, b: a ^ b,
               ast.LShift: lambda a, b: a << min(b, 64), ast.RShift: lambda a, b: a >> min(b, 64)}

        def ev(n):
            if isinstance(n, ast.Constant) and type(n.value) is int:
                return n.value
            if isinstance(n, ast.BinOp) and type(n.op) in ops:
                return ops[type(n.op)](ev(n.left), ev(n.right))
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd, ast.Invert)):
                x = ev(n.operand)
                return -x if isinstance(n.op, ast.USub) else ~x if isinstance(n.op, ast.Invert) else x
            raise ValueError
        text = " ".join(str(int(p, 8)) if re.fullmatch(r"0[0-7]+", p) else p for p in parts)
        try:
            return ev(ast.parse(text, mode="eval").body)
        except (ValueError, SyntaxError, ZeroDivisionError, RecursionError):
            raise IdlError(f"can't work out the number `{' '.join(toks)}`") from None

    def _resolve(self, t, scope: tuple, dims=()):
        if t[0] == "prim":
            r = PRIMS.get(t[1]) or Unsupported(t[1])
        elif t[0] in ("string", "wstring"):
            r = Str(t[0] == "wstring")
        elif t[0] == "sequence":
            r = Seq(self._resolve(t[1], scope), None if t[2] is None else self.number(t[2], scope))
        elif t[0] == "map":
            r = Map(self._resolve(t[1][0], scope), self._resolve(t[1][1], scope),
                    None if t[2] is None else self.number(t[2], scope))
        else:
            r = self.type_of(self._find(t[1], scope))
        return _array(r, tuple(self.number(d, scope) for d in dims))

    def type_of(self, full: str):
        if full not in self.done:
            try:
                self.done[full] = self._build(full)
            except IdlError:
                self.done.pop(full, None)              # never leave a half-built type to be used
                raise
        return self.done[full]

    def _build(self, full: str):
        kind, scope, body = self.defs[full]
        inner = tuple(full.split("::"))
        if kind == "struct":
            base, members, ann = body
            s = self.done[full] = Struct(full, ext=_ext(ann, full))      # before its members: types can be recursive
            if base is not None:
                b = self.type_of(self._find(base, scope))
                if not isinstance(b, Struct):
                    raise IdlError(f"{full} inherits from {base}, which isn't a struct")
                s.members += b.members
            hashed = "autoid" in ann and (not ann["autoid"] or ann["autoid"][-1].lower() == "hash")      # bare: HASH
            for name, typ, dims, a in members:
                s.members.append(Member(name, self._resolve(typ, inner, dims), self._id(name, a, hashed, s.members, inner),
                                        _flag(a, "key"), _flag(a, "optional")))
            return s
        if kind == "union":
            disc, cases, ann = body
            u = self.done[full] = Union(full, self._resolve(disc, scope), ext=_ext(ann, full))
            for labels, (name, typ, dims, a) in cases:
                sc = inner
                if isinstance(u.disc, Enum):           # labels are the enum's names, in the enum's own scope
                    sc = tuple(u.disc.name.split("::")[:-1])
                u.cases.append(([None if x is None else self._label(x, sc) for x in labels],
                                Member(name, self._resolve(typ, inner, dims))))
            return u
        if kind == "enum":
            items, ann = body
            pairs, v = [], -1
            for name, given in items:
                v = self.number(given, scope) if given else v + 1
                pairs.append((name, v))
            bits = self.number(ann["bit_bound"], scope) if "bit_bound" in ann else 32
            e = _enum(full, pairs, 1 if bits <= 8 else 2 if bits <= 16 else 4)
        elif kind == "bitmask":
            items, ann = body
            pos, fields = -1, []
            for name, given in items:
                pos = self.number(given, scope) if given else pos + 1
                fields.append((name, pos, 1, False))
            e = Bits(full, fields, _holder(self.number(ann["bit_bound"], scope) if "bit_bound" in ann else 32))
        elif kind == "bitset":
            at, fields = 0, []
            if body[2] is not None:                    # the base type's bits come first
                b = self.type_of(self._find(body[2], scope))
                if not (isinstance(b, Bits) and b.is_set):
                    raise IdlError(f"{full} inherits from {body[2]}, which isn't a bitset")
                at, fields = b.width, list(b.fields)
            for width, names, signed in body[0]:
                w = self.number(width, scope)
                fields += [(n, at + k * w, w, signed) for k, n in enumerate(names)]
                at += w * max(1, len(names))           # one without a name is a gap
            e = Bits(full, fields, _holder(at), is_set=True, width=at)
        elif kind == "typedef":
            e = self._resolve(body[0], scope, body[1])
        else:
            raise IdlError(f"{full} is a {kind}, not a type")
        return e

    def _label(self, toks: list, scope: tuple) -> object:
        if toks in (["TRUE"], ["FALSE"]):
            return toks == ["TRUE"]
        if len(toks) == 1 and toks[0][0] == "'":
            return toks[0][1:-1]
        return self.number(toks, scope)

    def _id(self, name: str, ann: dict, hashed: bool, before: list, scope: tuple) -> int:
        if ann.get("id"):
            return self.number(ann["id"], scope)
        if "hashid" in ann or hashed:
            text = ann["hashid"][0].strip("\"'") if ann.get("hashid") else name
            return int.from_bytes(hashlib.md5(text.encode()).digest()[:4], "little") & 0x0FFFFFFF
        return before[-1].id + 1 if before else 0


def _flag(ann: dict, name: str) -> bool:
    return name in ann and [a.upper() for a in ann[name]] not in (["FALSE"], ["VALUE", "=", "FALSE"])


def _ext(ann: dict, full: str) -> Optional[str]:
    for e in EXTENSIBILITY:
        if e in ann:
            return e
    if "extensibility" in ann:
        e = ann["extensibility"][-1].lower() if ann["extensibility"] else ""
        if e not in EXTENSIBILITY:
            raise IdlError(f"{full}: @extensibility({e}) isn't FINAL, APPENDABLE or MUTABLE")
        return e
    return None


def _holder(bits: int) -> int:
    return 1 if bits <= 8 else 2 if bits <= 16 else 4 if bits <= 32 else 8


def _array(t, dims: tuple):
    if not dims:
        return t
    if isinstance(t, Arr):           # an array of a typedef'd array is one array
        return Arr(t.elem, dims + t.dims, (len(dims),) + (t.levels or (len(t.dims),)))
    return Arr(t, dims)


def parse_idl(texts) -> dict:
    """{scoped name: Struct} for every struct in the IDL texts ([(text, where it came from)]). A type that can't be
    worked out is left as its IdlError, raised only if a message needs it."""
    p = _Idl()
    for text, where in texts:
        p.add(text, where)
    out = {}
    for full, (kind, _, _) in p.defs.items():
        if kind in ("struct", "typedef", "union"):
            try:
                t = p.type_of(full)
            except IdlError as e:
                out[full] = e
                continue
            except RecursionError:
                out[full] = IdlError(f"{full}: defined in terms of itself")
                continue
            if isinstance(t, (Struct, Union)):
                out[full] = t
    return out


# --- ROS 2 .msg text (a ros2msg schema) ------------------------------------------------------------------------------
_MSG_FIELD = re.compile(r"(?P<type>[\w/]+)(?:<=\d+)?(?P<arr>\[(?:<=)?\d*\])?\s+(?P<name>\w+)\s*(?P<rest>.*)$")
_MSG_PRIMS = {"bool": "boolean", "byte": "octet", "char": "uint8", "float32": "float", "float64": "double",
              **{f"{u}int{n}": f"{u}int{n}" for u in ("", "u") for n in (8, 16, 32, 64)}}


def parse_msg(text: str, name: str) -> dict:
    """{'pkg::msg::Type': Struct} from a ros2msg schema: the type, then each type it uses after `MSG: pkg/Type`."""
    def full(n, pkg):
        parts = n.split("/")[-3:]                    # eProsima's recorder writes fastdds/std_msgs/msg/Header
        if n == "Header":
            parts = ["std_msgs", "Header"]
        if n in ("time", "duration"):
            parts = ["builtin_interfaces", n.capitalize()]
        return f"{parts[0] if len(parts) > 1 else pkg}::msg::{parts[-1]}"
    blocks, cur = {}, full(name.replace("::", "/"), "")
    blocks[cur] = []
    for line in text.splitlines():
        if line.startswith("MSG: "):
            cur = full(line[5:].strip(), "")
            blocks[cur] = []
        elif not line.startswith("====="):
            blocks[cur].append(line.split("#")[0].strip())
    out = {n: Struct(n, ext="final") for n in blocks}
    for n, lines in blocks.items():
        pkg = n.split("::")[0]
        for line in filter(None, lines):
            m = _MSG_FIELD.match(line)
            if not m:
                raise IdlError(f"{n}: can't read the field {line!r}")
            if m["rest"].startswith("="):            # a constant
                continue
            t = m["type"]
            typ = (Str(t == "wstring") if t in ("string", "wstring") else PRIMS[_MSG_PRIMS[t]] if t in _MSG_PRIMS
                   else out.get(full(t, pkg)))
            if typ is None:
                raise IdlError(f"{n}: type {t} isn't in the log's own definition")
            a = m["arr"]
            if a:
                k = a[1:-1]
                typ = Seq(typ) if not k else Seq(typ, int(k[2:])) if k.startswith("<=") else Arr(typ, (int(k),))
            out[n].members.append(Member(m["name"], typ, len(out[n].members)))
        if not out[n].members:                       # ROS 2 puts one byte in an empty message
            out[n].members.append(Member("structure_needs_at_least_one_member", PRIMS["uint8"]))
    return out


# --- decoding --------------------------------------------------------------------------------------------------------
# the 2-byte encapsulation identifier: (XCDR version, little-endian, what it says of the outermost type)
ENCAPSULATIONS = {0x0000: (1, False, None), 0x0001: (1, True, None), 0x0002: (1, False, "mutable"),
                  0x0003: (1, True, "mutable"), 0x0006: (2, False, "final"), 0x0007: (2, True, "final"),
                  0x0008: (2, False, "appendable"), 0x0009: (2, True, "appendable"),
                  0x000A: (2, False, "mutable"), 0x000B: (2, True, "mutable")}
_EMPTY = object()
# Which lists, arrays and maps start with their own size in XCDR2. None of plain numbers does, and every list or array of
# strings, structs, unions, lists or maps does; what's left is where programs differ:
#   standard  one of enums or bitmasks does; a map does unless its keys and values are both plain numbers
#   bare      one of enums or bitmasks doesn't
#   fastdds   eProsima's Fast DDS: as bare, and a map goes by its values alone
#   levels    Fast DDS's types built at run time: as fastdds, and each typedef'd level of an array has its own
HEADERS = ("standard", "bare", "fastdds", "levels")
WRITERS = {"cyclonedds": (("standard", "bare"), (True,), (1,)),          # each one's headers, returns and wide (Reading)
           "fastdds": (("fastdds", "levels"), (False,), (2,))}
ANY_WRITER = HEADERS, (True, False), (1, 2)


class Reading(NamedTuple):
    """One way to read what a type leaves to the program that wrote its messages. The defaults are the standard's."""
    nested_ext: str = "appendable"                     # a nested type's, where it doesn't say
    headers: str = "standard"                          # of HEADERS
    returns: bool = True                               # alignment goes back after an XCDR1 parameter
    wide: int = 1                                      # what a wstring's length counts: 1 bytes, 2 characters


def _headed(t, rule: str) -> bool:
    """Whether this list, array or map starts with its size."""
    def one(e) -> bool:
        if isinstance(e, (Prim, Unsupported)):
            return False
        if isinstance(e, (Enum, Bits)):
            return rule == "standard" or (isinstance(e, Bits) and e.is_set)
        return True
    if isinstance(t, Map):
        return one(t.value) or (rule in ("standard", "bare") and one(t.key))
    return one(t.elem) or (rule == "levels" and isinstance(t, Arr) and bool(t.levels))


class _Reader:
    def __init__(self, b: bytes, version: int, little: bool, how: Reading, look: bool = False):
        self.b, self.p, self.end, self.origin = b, 4, len(b), 4
        self.v2, self.e = version == 2, "<" if little else ">"
        self.max_align = 4 if self.v2 else 8
        self.nested_ext, self.headers, self.returns, self.wide = how
        self.depth = 0
        self.undeclared = 0                            # enum values and bitmask bits the type doesn't have, text with zeros
        self.look, self.filled = look, 0               # padding that isn't zeros: counted only while settling a type

    def align(self, n: int) -> None:
        n = min(n, self.max_align)
        skip = -(self.p - self.origin) % n
        if self.look and any(self.b[self.p:self.p + skip]):
            self.filled += 1
        self.p += skip

    def num(self, code: str, size: int, n: int = 1):
        self.align(size)
        q = self.p + size * n
        if q > self.end:
            raise CdrError("the message ends before its type does")
        v = struct.unpack_from(f"{self.e}{n}{code}", self.b, self.p)
        self.p = q
        return v

    def u32(self) -> int:
        return self.num("I", 4)[0]

    def prims(self, t: Prim, n: int):
        if not n:
            return ()
        if t.code == "B":                              # bytes stay bytes: images and blobs aren't unpacked
            if self.p + n > self.end:
                raise CdrError("the message ends before its type does")
            v = self.b[self.p:self.p + n]
            self.p += n
            return v
        if t.code == "?":                              # a boolean is 0 or 1: anything else is another type's bytes
            raw = self.num("B", 1, n)
            if any(x > 1 for x in raw):
                raise CdrError("a boolean that's neither 0 nor 1")
            return tuple(x == 1 for x in raw)
        v = self.num(t.code, t.size, n)
        return tuple(x.decode("latin-1") for x in v) if t.code == "c" else v

    def _sized(self, read):
        """A part that starts with its own size: it must be exactly that long."""
        n = self.u32()
        stop, outer = self.p + n, self.end
        if stop > outer:
            raise CdrError("a part is longer than the message")
        self.end = stop
        v = read()
        self.end = outer
        if self.p != stop:
            raise CdrError("a part's written size isn't its type's size")
        return v

    def _many(self, t, n: int):
        if n and isinstance(t, Unsupported):
            return self.read(t)                        # which says so
        if isinstance(t, Prim):
            return self.prims(t, n)
        if n > self.end - self.p:                      # each needs at least a byte
            raise CdrError("a list is longer than the message")
        return [self.read(t) for _ in range(n)]

    def _arr(self, t: Arr) -> object:
        dims, elem = t.dims, t.elem
        if self.headers == "levels" and t.levels:
            own, rest = t.levels[0], t.levels[1:]
            dims, elem = dims[:own], Arr(elem, dims[own:], rest if len(rest) > 1 else ())
        flat = self._many(elem, math.prod(dims))
        for d in reversed(dims[1:]):
            flat = [flat[i:i + d] for i in range(0, len(flat), d)]
        return flat

    def _seq(self, t: Seq):
        n = self.u32()
        if t.bound is not None and n > t.bound:
            raise CdrError("a sequence is longer than its type allows")
        return self._many(t.elem, n)

    def _map(self, t: Map):
        n = self.u32()
        for part in (t.key, t.value) if n else ():
            if isinstance(part, Unsupported):
                self.read(part)
        if n > self.end - self.p:
            raise CdrError("a map is longer than the message")
        return {self.read(t.key): self.read(t.value) for _ in range(n)}

    def _string(self, wide: bool) -> str:
        if wide and not self.v2:
            raise NotRead("a wstring in XCDR1, which vendors write in different ways")
        n = self.u32() * (self.wide if wide else 1)
        if self.p + n > self.end:
            raise CdrError("a string is longer than the message")
        raw = self.b[self.p:self.p + n]
        self.p += n
        if wide:
            return raw.decode("utf-16-le" if self.e == "<" else "utf-16-be", "replace")
        if n and raw[-1]:
            raise CdrError("a string without its closing zero")
        self.undeclared += b"\0" in raw[:-1]
        return raw[:-1].decode("utf-8", "replace")

    def read(self, t):
        if isinstance(t, Prim):
            return self.prims(t, 1)[0]
        if isinstance(t, Struct):
            return self.struct(t, t.ext or self.nested_ext)
        if isinstance(t, (Arr, Seq, Map)):
            def read():
                return self._arr(t) if isinstance(t, Arr) else self._seq(t) if isinstance(t, Seq) else self._map(t)
            return self._sized(read) if self.v2 and _headed(t, self.headers) else read()
        if isinstance(t, Str):
            return self._string(t.wide)
        if isinstance(t, Enum):
            v = self.num({1: "b", 2: "h", 4: "i"}[t.size], t.size)[0]
            self.undeclared += v not in t.values
            return t.values.get(v, v)
        if isinstance(t, Bits):
            v = self.num({1: "B", 2: "H", 4: "I", 8: "Q"}[t.size], t.size)[0]
            self.undeclared += v & ~sum(((1 << w) - 1) << at for _, at, w, _ in t.fields) != 0
            out = {}
            for n, at, w, signed in t.fields:
                x = (v >> at) & ((1 << w) - 1)
                out[n] = x - (1 << w) if signed and x >> (w - 1) else x
            return out
        if isinstance(t, Union):
            return self.union(t, t.ext or self.nested_ext)
        raise NotRead(f"a {t.what} field, which isn't read")

    def struct(self, s: Struct, ext: str) -> dict:
        self.depth += 1
        if self.depth > 60:
            raise CdrError("types nested over 60 deep")
        if ext == "mutable":
            out = self._sized(lambda: self._mutable2(s)) if self.v2 else self._mutable1(s)
        elif self.v2 and ext == "appendable":
            out = self._sized(lambda: self._plain(s))
        else:
            out = self._plain(s)
        self.depth -= 1
        return out

    def _plain(self, s: Struct) -> dict:
        out = {}
        for m in s.members:
            if not m.optional:
                out[m.name] = self.read(m.type)
            elif self.v2:
                out[m.name] = self.read(m.type) if self.prims(PRIMS["boolean"], 1)[0] else None
            else:
                _, n = self._param()
                if not n and not self.returns:
                    self.origin = self.p
                out[m.name] = self._param_value(m, n) if n else None
        return out

    # XCDR1 parameters: optional members, and every member of a mutable type
    def _param(self) -> tuple:
        self.align(4)
        pid, n = self.num("H", 2, 2)
        pid &= 0x3FFF
        if pid == 0x3F01:                              # the long form
            pid, n = self.num("I", 4, 2)
            pid &= 0x0FFFFFFF
        return pid, n

    def _param_value(self, m: Member, n: int):
        stop, outer, origin = self.p + n, self.end, self.origin
        if stop > outer:
            raise CdrError("a member is longer than the message")
        self.end, self.origin = stop, self.p           # alignment starts again inside a parameter
        v = self.read(m.type)
        if stop - self.p > 3:                          # parameters are padded to 4 bytes
            raise CdrError("a member's written size isn't its type's size")
        self.p, self.end = stop, outer
        if self.returns:
            self.origin = origin
        return v

    def _mutable1(self, s: Struct) -> dict:
        by_id, out = {m.id: m for m in s.members}, {m.name: None for m in s.members}
        while True:
            pid, n = self._param()
            if pid in (0x3F02, 0x0001) and (n == 0 or pid == 0x3F02):      # the end of the list
                if pid == 0x3F02 or pid not in by_id:
                    return out
            if pid in by_id:
                out[by_id[pid].name] = self._param_value(by_id[pid], n) if n else None
            else:
                self.p += n
                if self.p > self.end:
                    raise CdrError("a member is longer than the message")

    def _mutable2(self, s: Struct) -> dict:
        by_id, out = {m.id: m for m in s.members}, {m.name: None for m in s.members}
        known, some = 0, self.p < self.end
        while self.p < self.end:
            self.align(4)
            if self.p >= self.end:
                break
            h = self.u32()
            lc, mid = (h >> 28) & 7, h & 0x0FFFFFFF
            t = by_id[mid].type if mid in by_id else None
            if lc == 5 and self.headers in ("fastdds", "levels") and isinstance(t, Map) and not _headed(t, self.headers):
                # Fast DDS gives such a map of strings to numbers a wrong size: its count, as if it were a string's length
                known += 1
                out[by_id[mid].name] = self.read(t)
                continue
            if lc < 4:
                n = 1 << lc
            elif lc == 4:
                n = self.u32()
            else:                                      # the size is the member's own first number
                at = self.p
                n = 4 + self.u32() * {5: 1, 6: 4, 7: 8}[lc]
                self.p = at
            stop, outer = self.p + n, self.end
            if stop > outer:
                raise CdrError("a member is longer than the message")
            if mid in by_id:
                known += 1
                self.end = stop
                v = self.read(by_id[mid].type)
                self.end = outer
                if self.p != stop:
                    raise CdrError("a member's written size isn't its type's size")
                out[by_id[mid].name] = v
            elif h >> 31:
                raise CdrError(f"a member (id {mid}) that must be understood and isn't in the type")
            self.p = stop
        if some and not known:
            raise CdrError("none of the message's member ids are in the type")
        return out

    def union(self, u: Union, ext: str) -> dict:
        if ext == "mutable":
            raise NotRead("a mutable union, which isn't read")

        def body():
            d = self.read(u.disc)
            for want in (d, None):                     # the matching case, else `default:`
                for labels, m in u.cases:
                    if any(x == want if x is not None and want is not None else x is want for x in labels):
                        return {"_d": d, m.name: self.read(m.type)}
            return {"_d": d}
        return self._sized(body) if self.v2 and ext == "appendable" else body()


def _decode(data: bytes, top, how: Reading, odd: Optional[list] = None):
    version, little, says = ENCAPSULATIONS[int.from_bytes(data[:2], "big")]
    r = _Reader(data, version, little, how, odd is not None)
    ext = says or ("final" if not r.v2 else top.ext or how.nested_ext)
    v = r.struct(top, ext) if isinstance(top, Struct) else r.union(top, ext)
    if not 0 <= r.end - r.p <= 3:                      # a message may be padded to 4 bytes
        raise CdrError(f"{r.end - r.p} bytes are left over after its type")
    if odd is not None:
        odd.append((r.undeclared, r.filled))
    return v


def _readings(top, v2: bool, writer: Optional[str] = None) -> list:
    """Every Reading of this type that could differ from the others, the standard's first; a known writer's alone."""
    headers, returns, wides = WRITERS[writer] if writer else ANY_WRITER
    seen, ext, parts, params, wide = set(), False, [], False, False
    todo = [top]
    while todo:
        t = todo.pop()
        if id(t) in seen:
            continue
        seen.add(id(t))
        if isinstance(t, (Struct, Union)):
            members = t.members if isinstance(t, Struct) else [m for _, m in t.cases]
            ext |= t is not top and t.ext is None
            params |= t.ext == "mutable" or any(m.optional for m in members)
            todo += [m.type for m in members]
        elif isinstance(t, (Seq, Arr, Map)):
            parts.append(t)
            todo += [t.key, t.value] if isinstance(t, Map) else [t.elem]
        wide |= isinstance(t, Str) and t.wide
    if not v2:
        return [Reading(returns=r) for r in (returns if params else (True,))]
    rules: dict = {}
    for rule in headers:
        nested = rule == "levels" and any(isinstance(t, Arr) and t.levels for t in parts)
        rules.setdefault((nested, *(_headed(t, rule) for t in parts)), rule)
    return [Reading(e, rule, wide=w) for e in (("appendable", "final") if ext else ("appendable",))
            for rule in rules.values() for w in (wides if wide else (1,))]


class Codec:
    """Decodes one type's messages, having settled on a sample of them what its definition leaves open."""
    SAMPLE = 25

    def __init__(self, top, samples: list, writer: Optional[str] = None):      # writer: of WRITERS, if it's known
        self.top, self.ways, self.note, self.writer = top, {}, "", writer
        groups: dict = {}
        for d in samples:
            groups.setdefault(d[:2], []).append(d)
        for enc, ds in groups.items():
            self.ways[enc] = self._settle(enc, ds)

    def _settle(self, enc: bytes, ds: list) -> tuple:
        if len(enc) < 2 or int.from_bytes(enc, "big") not in ENCAPSULATIONS:
            return None, f"its encoding (0x{enc.hex()}) isn't one that's read (XCDR1 or XCDR2)"
        ways = _readings(self.top, ENCAPSULATIONS[int.from_bytes(enc, "big")][0] == 2, self.writer)
        step = max(1, len(ds) // self.SAMPLE)
        ds = ds[::step]
        tried = []
        why, clear = "", False
        for way in ways:
            got, odd = [], []
            for d in ds:
                try:
                    got.append(repr(_decode(d, self.top, way, odd)))
                except (CdrError, struct.error, ValueError, IndexError) as e:
                    got.append(_EMPTY)
                    if not why or (isinstance(e, NotRead) and not clear):
                        why, clear = str(e), isinstance(e, NotRead)
            tried.append((sum(g is not _EMPTY for g in got), way, got, [sum(x) for x in zip(*odd)] or [0, 0]))
        best = max(x[0] for x in tried)
        if best * 2 < len(ds) or not best:             # under half the sample: the type isn't this one
            return None, why
        fits = [(way, got, odd) for n, way, got, odd in tried if n == best]
        # More than one reading may fit. One can give itself away: by enum values that don't exist or text with zero bytes in
        # it, as a size read as an enum or a string's length gives; failing that, by data where it has only padding
        for k, sign in enumerate(("every enum value is one the type has and no text has zero bytes in it",
                                  "everything skipped as padding is zeros")):
            exts = {way.nested_ext for way, _, _ in fits}
            if any(got != fits[0][1] for _, got, _ in fits) and any(odd[k] for _, _, odd in fits):
                fits = [x for x in fits if not x[2][k]] or fits
                if all(got == fits[0][1] for _, got, _ in fits):
                    self.note = ("its messages fit their type in more than one way; the one used is the only one in which "
                                 + sign + (". State @final, @appendable or @mutable on every type to be sure" if len(exts) > 1
                                           else ". Give dds_writer (cyclonedds or fastdds) to be sure"))
        if any(got != fits[0][1] for _, got, _ in fits):
            if len({way.nested_ext for way, _, _ in fits}) > 1:
                todo = "state @final, @appendable or @mutable on every nested type and give the definition in dds_types"
            else:
                todo = "DDS programs write this type differently, so say which wrote it, with dds_writer: cyclonedds or fastdds"
            return None, f"it can be read in two ways that give different values: {todo}"
        return fits[0][0], ""

    def why_not(self) -> str:
        return "; ".join(dict.fromkeys(w for way, w in self.ways.values() if way is None))

    def decode(self, data: bytes):
        way, why = self.ways.get(data[:2], (None, "an encoding not seen in the sample"))
        if way is None:
            raise CdrError(why)
        try:
            return _decode(data, self.top, way)
        except (struct.error, IndexError) as e:
            raise CdrError(str(e)) from None
