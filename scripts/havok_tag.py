"""HELLDIVERS 2 physics resources: the Stingray wrapper and the Havok 2019.01 tagfile (TAG0) inside it.

  r = PhysicsResource(bytes)       r.head, r.tag (bytes of the TAG0 section), r.tail
  t = Tagfile(r.tag)               t.types (list of Type), t.items (list of Item), t.data (bytes of DATA)
  t.to_bytes()                     the TAG0 section again (from t.data / t.items / t.patches; TYPE kept as read)
  t.value(item_index)              decoded objects of an item, as dicts / lists / numbers

Tagfile layout (Havok 2015+; HavokLib by PredatorCZ and SoulsFormats describe the same):
  section = u32 big-endian (bit 30: leaf, low 30 bits: size including this header) + 4-char tag
  TAG0 { SDKV, DATA, TYPE { TPTR, TST1, TNA1, FST1, TBDY, THSH, TPAD }, INDX { ITEM, PTCH } }
"""
import struct

# ---------------------------------------------------------------------------------------------------------------- #
# sections

def read_sections(b, start, end):
    out = []
    i = start
    while i < end:
        word = struct.unpack_from(">I", b, i)[0]
        size, leaf = word & 0x3FFFFFFF, bool(word & 0x40000000)
        tag = b[i + 4:i + 8].decode("ascii")
        body = (i + 8, i + size)
        kids = None if leaf else read_sections(b, i + 8, i + size)
        out.append([tag, body, kids, word & 0xC0000000])
        i += size
    return out


def write_section(tag, payload, leaf=True, flags=None):
    size = len(payload) + 8
    top = (0x40000000 if leaf else 0) if flags is None else flags
    return struct.pack(">I", top | size) + tag.encode("ascii") + payload


# ---------------------------------------------------------------------------------------------------------------- #
# packed integers (TNA1, TBDY, THSH)

def read_packed(b, i):
    x = b[i]
    if x < 0x80:
        return x, i + 1
    lead = x >> 3
    if 0x10 <= lead <= 0x17:
        return ((x & 0x3F) << 8) | b[i + 1], i + 2
    if 0x18 <= lead <= 0x1B:
        return ((x & 0x1F) << 16) | (b[i + 1] << 8) | b[i + 2], i + 3
    if lead == 0x1C:
        return ((x & 7) << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3], i + 4
    if lead == 0x1D:
        return ((x & 7) << 32) | int.from_bytes(b[i + 1:i + 5], "big"), i + 5
    if lead == 0x1E:
        return ((x & 7) << 56) | int.from_bytes(b[i + 1:i + 8], "big"), i + 8
    if x == 0xF8:
        return int.from_bytes(b[i + 1:i + 9], "big"), i + 9
    raise ValueError(f"packed int lead {x:#x} at {i}")


# ---------------------------------------------------------------------------------------------------------------- #
# types

T_VOID, T_OPAQUE, T_BOOL, T_STRING, T_INT, T_FLOAT, T_POINTER, T_CLASS, T_ARRAY, T_TUPLE = range(10)
KIND_NAMES = "void opaque bool string int float pointer class array tuple".split()


class Member:
    __slots__ = ("name", "flags", "offset", "type", "extra")

    def __repr__(self):
        return f"{self.name}@{self.offset:#x}:{self.type.name if self.type else None}"


class Type:
    def __init__(self, index):
        self.index = index
        self.name = None
        self.templates = []       # [(name, value)]: 't'-names hold a Type, 'v'-names an int
        self.parent = None
        self.flags = 0
        self.sub = None           # subtype flags (kind in the low 5 bits)
        self.pointer = None       # pointee / element type
        self.version = None
        self.size = None
        self.align = None
        self.abstract = None
        self.members = []
        self.interfaces = []
        self.hash = None

    # inherited lookups --------------------------------------------------------------------------------------------
    def get_sub(self):
        t = self
        while t is not None:
            if t.sub is not None:
                return t.sub
            t = t.parent
        return 0

    def kind(self):
        return self.get_sub() & 0xF

    def is_tuple(self):
        return bool(self.get_sub() & 0x20)

    def get_pointer(self):
        t = self
        while t is not None:
            if t.pointer is not None:
                return t.pointer
            t = t.parent
        return None

    def get_size(self):
        t = self
        while t is not None:
            if t.size is not None:
                return t.size, t.align
            t = t.parent
        raise ValueError(f"no size for {self}")

    def all_members(self):
        chain, t = [], self
        while t is not None:
            chain.append(t); t = t.parent
        out = []
        for t in reversed(chain):
            out += t.members
        return out

    def tuple_count(self):
        return self.get_sub() >> 8

    def full_name(self):
        if not self.templates:
            return self.name
        args = []
        for n, v in self.templates:
            args.append(v.full_name() if isinstance(v, Type) else str(v))
        return f"{self.name}<{', '.join(args)}>"

    def __repr__(self):
        return f"Type#{self.index}({self.full_name()})"


class Item:
    __slots__ = ("type", "flags", "offset", "count")

    def __init__(self, type_, flags, offset, count):
        self.type, self.flags, self.offset, self.count = type_, flags, offset, count

    def __repr__(self):
        return f"Item({self.type}, flags={self.flags:#x}, off={self.offset:#x}, n={self.count})"


def strings(raw):
    return raw.rstrip(b"\0").split(b"\0") if raw else []


class Tagfile:
    def __init__(self, b):
        self.raw = b
        top = read_sections(b, 0, len(b))
        assert len(top) == 1 and top[0][0] == "TAG0", [s[0] for s in top]
        self.top_flags = top[0][3]
        secs = {s[0]: s for s in top[0][2]}
        self.order = [s[0] for s in top[0][2]]
        self.sdk = b[slice(*secs["SDKV"][1])].decode()
        d0, d1 = secs["DATA"][1]
        self.data = bytearray(b[d0:d1])
        self.type_section = b[secs["TYPE"][1][0] - 8:secs["TYPE"][1][1]]
        tsec = {s[0]: s for s in secs["TYPE"][2]}
        self.type_order = [s[0] for s in secs["TYPE"][2]]
        self._parse_types(b, tsec)
        isec = {s[0]: s for s in secs["INDX"][2]}
        self.index_flags = secs["INDX"][3]
        self._parse_index(b, isec)

    # -------------------------------------------------------------------------------------------------------------- #
    def _parse_types(self, b, tsec):
        tst = strings(b[slice(*tsec["TST1"][1])])
        fst = strings(b[slice(*tsec["FST1"][1])])
        self.tst, self.fst = tst, fst
        s, e = tsec["TNA1"][1]
        n, i = read_packed(b, s)
        self.types = [None] + [Type(k) for k in range(1, n)]
        for k in range(1, n):
            t = self.types[k]
            ni, i = read_packed(b, i); t.name = tst[ni].decode()
            tc, i = read_packed(b, i)
            for _ in range(tc):
                an, i = read_packed(b, i); av, i = read_packed(b, i)
                aname = tst[an].decode()
                t.templates.append((aname, av))
        for t in self.types[1:]:
            t.templates = [(nm, self.types[v] if nm.startswith("t") else v) for nm, v in t.templates]
        s, e = tsec["TBDY"][1]
        i = s
        while i < e:
            ti, i = read_packed(b, i)
            if ti == 0:
                continue
            t = self.types[ti]
            p, i = read_packed(b, i); t.parent = self.types[p] if p else None
            t.flags, i = read_packed(b, i)
            if t.flags & 1:
                t.sub, i = read_packed(b, i)
            if t.flags & 2:
                p, i = read_packed(b, i); t.pointer = self.types[p] if p else None
            if t.flags & 4:
                t.version, i = read_packed(b, i)
            if t.flags & 8:
                t.size, i = read_packed(b, i); t.align_raw, i = read_packed(b, i)
                t.align = t.align_raw & 0xFF   # high bits are flags (0x4010 on hkVector4f, 0x3008 seen)
            if t.flags & 0x10:
                t.abstract, i = read_packed(b, i)
            if t.flags & 0x20:
                mc, i = read_packed(b, i)
                for _ in range(mc):
                    m = Member()
                    mn, i = read_packed(b, i); m.name = fst[mn].decode()
                    m.flags, i = read_packed(b, i)
                    m.extra = None
                    if m.flags & 0x80:          # one more packed value (seen as 3 on compressed mass properties)
                        m.extra, i = read_packed(b, i)
                    m.offset, i = read_packed(b, i)
                    mt, i = read_packed(b, i); m.type = self.types[mt] if mt else None
                    t.members.append(m)
            if t.flags & 0x40:
                ic, i = read_packed(b, i)
                for _ in range(ic):
                    a, i = read_packed(b, i); v, i = read_packed(b, i)
                    t.interfaces.append((self.types[a], v))
            if t.flags & ~0x7F:
                raise ValueError(f"unknown type flags {t.flags:#x} for {t}")
        if "THSH" in tsec:
            s, e = tsec["THSH"][1]
            n, i = read_packed(b, s)
            for _ in range(n):
                ti, i = read_packed(b, i)
                self.types[ti].hash = struct.unpack_from("<I", b, i)[0]; i += 4

    def _parse_index(self, b, isec):
        s, e = isec["ITEM"][1]
        self.items = []
        for o in range(s, e, 12):
            tf, off, cnt = struct.unpack_from("<III", b, o)
            ti, fl = tf & 0xFFFFFF, tf >> 24
            self.items.append(Item(self.types[ti] if ti else None, fl, off, cnt))
        self.patches = []   # [(type, [offsets])]
        if "PTCH" in isec:
            s, e = isec["PTCH"][1]
            i = s
            while i < e:
                ti, n = struct.unpack_from("<II", b, i); i += 8
                offs = list(struct.unpack_from(f"<{n}I", b, i)); i += 4 * n
                self.patches.append((self.types[ti], offs))
        self.index_order = list(isec)

    def type_named(self, name):
        return [t for t in self.types[1:] if t.name == name]

    # -------------------------------------------------------------------------------------------------------------- #
    # decoding values

    def read_value(self, t, off):
        k = t.kind()
        sub = t.get_sub()
        d = self.data
        if k == T_BOOL:
            size, _ = t.get_size()
            return bool(int.from_bytes(d[off:off + size], "little"))
        if k == T_INT:
            size, _ = t.get_size()
            signed = bool(sub & 0x200)
            return int.from_bytes(d[off:off + size], "little", signed=signed)
        if k == T_FLOAT:
            size, _ = t.get_size()
            if size == 4:
                return struct.unpack_from("<f", d, off)[0]
            if size == 8:
                return struct.unpack_from("<d", d, off)[0]
            if size == 2:
                return ("half", int.from_bytes(d[off:off + 2], "little"))
            return ("float?", bytes(d[off:off + size]))
        if k == T_POINTER:
            return ("ptr", struct.unpack_from("<Q", d, off)[0])
        if k == T_STRING:
            return ("str", struct.unpack_from("<Q", d, off)[0])
        if t.is_tuple():
            et = t.get_pointer(); n = t.tuple_count()
            es, _ = et.get_size()
            return [self.read_value(et, off + j * es) for j in range(n)]
        if k == T_ARRAY:
            return ("arr", struct.unpack_from("<Q", d, off)[0])
        if k == T_TUPLE:
            et = t.get_pointer(); n = t.tuple_count()
            es, _ = et.get_size()
            return [self.read_value(et, off + j * es) for j in range(n)]
        if k == T_CLASS:
            out = {}
            for m in t.all_members():
                if m.type is None:
                    continue
                out[m.name] = self.read_value(m.type, off + m.offset)
            return out
        size, _ = t.get_size()
        return ("raw", bytes(d[off:off + size]))

    def value(self, item_index):
        it = self.items[item_index]
        size, _ = it.type.get_size()
        return [self.read_value(it.type, it.offset + j * size) for j in range(it.count)]

    # -------------------------------------------------------------------------------------------------------------- #
    # writing (TYPE section kept verbatim)

    def to_bytes(self):
        items = b"".join(struct.pack("<III", ((it.flags << 24) | (it.type.index if it.type else 0)), it.offset, it.count)
                         for it in self.items)
        parts = [write_section("ITEM", items)]
        if "PTCH" in self.index_order:
            ptch = b"".join(struct.pack("<II", t.index, len(o)) + struct.pack(f"<{len(o)}I", *o) for t, o in self.patches)
            parts.append(write_section("PTCH", ptch))
        indx = write_section("INDX", b"".join(parts), flags=self.index_flags)
        body = []
        for tag in self.order:
            if tag == "SDKV":
                body.append(write_section("SDKV", self.sdk.encode()))
            elif tag == "DATA":
                body.append(write_section("DATA", bytes(self.data)))
            elif tag == "TYPE":
                body.append(self.type_section)
            elif tag == "INDX":
                body.append(indx)
            else:
                raise ValueError(tag)
        return write_section("TAG0", b"".join(body), flags=self.top_flags)


# ---------------------------------------------------------------------------------------------------------------- #
# the Stingray wrapper around it

PHYSICS_MAGIC = 0x5F7203C8F280DAB8


class PhysicsResource:
    """head (everything before TAG0), tag (the TAG0 section), tail (after it). The TAG0 size also sits in the
    wrapper (see tag_size_fields), which to_bytes keeps in step."""

    def __init__(self, b):
        self.raw = b
        assert struct.unpack_from("<Q", b, 0)[0] == PHYSICS_MAGIC, "not a physics resource"
        i = b.find(b"TAG0")
        if i < 0:
            self.head, self.tag, self.tail = b, b"", b""
            return
        start = i - 4
        size = struct.unpack_from(">I", b, start)[0] & 0x3FFFFFFF
        self.head, self.tag, self.tail = b[:start], b[start:start + size], b[start + size:]

    def to_bytes(self, tag=None):
        tag = self.tag if tag is None else tag
        return self.head + tag + self.tail
