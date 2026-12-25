"""
backend/ad_scroll.py — scrolling or static ad boards
=====================================================
Ad boards are meshes of a scene pack's Stadium.o. Some stock grounds
(Twickenham, the Australian, New Zealand and South African ones...) draw a
few of them with the "ScrollTexture2x" material: the engine moves the
model's variable "Coordinate4::0001_0000::UVOffset" and the ads slide. All
the others use the plain "Texture2x".

  static     the variable's entry in the model's table points at a spare
             value: the engine moves that one, the boards stand still
  scrolling  each ad board gets the scrolling material: its material block
             and draw commands are those of a stock scrolling board (`donor`,
             from the player's own game) on the board's own buffers; the
             variables are added to the model's table

Model layout (all in .data, pointers relocated, names in .symtab):
  __geoprimdatabuffer_*  draw commands, then the material's name
  __RenderMethod:::*     +0x00 commands+4, +0x08 microcode, +0x10 parent,
                         +0x24 commands, +0x2c name, +0x38 itself, +0x3c pairs
                         (count, pointer): the material's parameters, the
                         vertex buffer (count 0x..., +84/+74), the indices
  __Model:::Stadium      +0x00 variable table, +0x04 how many; an entry is
                         (name, type, count, value)
The model's list of meshes points at each material block + 0x38.
"""
import io
import re
import struct

from shared.log import get_logger

log = get_logger(__name__)

MODES = ("static", "scrolling")
DONOR = "stadiums/twickenham.day"            # the stock ground the scrolling board is taken from
OFFSET, MATRIX = b"Coordinate4::0001_0000::UVOffset", b"Matrix::0001_0000::UVMatrix"
SCROLL_RM, SCROLL_CODE = "ParentRM_ScrollTexture2x", "ScrollTexture2x__EAGLMicroCode"
PLAIN_RM = "ParentRM_Texture2x"
SHAPE = "SHAPENAME=ads"
FRAMES = {"wc": "ads6", "std": "ads3"}       # the board frame textures carry no ad


class _Elf:
    """A .o with one .data: read, edited (data, symbols, relocations), written."""

    def __init__(self, blob):
        from elftools.elf.elffile import ELFFile
        self.blob = blob
        elf = ELFFile(io.BytesIO(blob))
        self.sections = [s.name for s in elf.iter_sections()]
        self.data = bytearray(elf.get_section_by_name(".data").data())
        self.strtab = bytearray(elf.get_section_by_name(".strtab").data())
        raw = elf.get_section_by_name(".symtab").data()
        self.syms = [list(struct.unpack_from("<IIIBBH", raw, i)) for i in range(0, len(raw), 16)]
        self.rel = {}                                       # site -> [type, symbol]
        for r in elf.get_section_by_name(".rel.data").iter_relocations():
            self.rel[r["r_offset"]] = [r["r_info_type"], r["r_info_sym"]]
        self.names = [self._str(s[0]) for s in self.syms]
        self.base = next(i for i, s in enumerate(self.syms) if s[5] == 1 and (s[3] & 15) == 3)

    def _str(self, off):
        return self.strtab[off:self.strtab.index(0, off)].decode("latin-1")

    def u32(self, off):
        return struct.unpack_from("<I", self.data, off)[0]

    def external(self, site):
        """The name of the outside symbol `site` points at, else None."""
        r = self.rel.get(site)
        return self.names[r[1]] if r and self.syms[r[1]][5] == 0 else None

    def target(self, site):
        """Where in .data `site` points, else None."""
        r = self.rel.get(site)
        return self.u32(site) + self.syms[r[1]][1] if r and self.syms[r[1]][5] == 1 else None

    def point(self, site, target):
        struct.pack_into("<I", self.data, site, target)
        self.rel[site] = [2, self.base]

    def point_external(self, site, name):
        struct.pack_into("<I", self.data, site, 0)
        self.rel[site] = [2, self.symbol(name)]

    def _add_string(self, text):
        off = len(self.strtab)
        self.strtab += text.encode("latin-1") + b"\0"
        return off

    def symbol(self, name):
        if name not in self.names:
            self.syms.append([self._add_string(name), 0, 0, 0x10, 0, 0])
            self.names.append(name)
        return self.names.index(name)

    def rename(self, i, name):
        self.syms[i][0] = self._add_string(name)
        self.names[i] = name

    def append(self, raw, align=16):
        self.data += b"\0" * (-len(self.data) % align)
        at = len(self.data)
        self.data += raw
        return at

    def write(self):
        self.data += b"\0" * (-len(self.data) % 16)
        new = {".data": bytes(self.data), ".strtab": bytes(self.strtab),
               ".symtab": b"".join(struct.pack("<IIIBBH", *s) for s in self.syms),
               ".rel.data": b"".join(struct.pack("<II", off, (sym << 8) | t)
                                     for off, (t, sym) in sorted(self.rel.items()))}
        shoff = struct.unpack_from("<I", self.blob, 0x20)[0]
        heads = [list(struct.unpack_from("<10I", self.blob, shoff + 40 * i)) for i in range(len(self.sections))]
        out = bytearray(self.blob[:0x34])
        for i in sorted(range(1, len(heads)), key=lambda k: heads[k][4]):
            h = heads[i]
            body = new.get(self.sections[i], self.blob[h[4]:h[4] + h[5]])
            out += b"\0" * (-len(out) % 16)
            h[4], h[5] = len(out), len(body)
            out += body
        out += b"\0" * (-len(out) % 16)
        struct.pack_into("<I", out, 0x20, len(out))
        for h in heads:
            out += struct.pack("<10I", *h)
        return bytes(out)


def _model(e):
    return next(s[1] for s, n in zip(e.syms, e.names) if n.startswith("__Model:::"))


def _variables(e):
    """[site of each entry] of the model's variable table."""
    at = _model(e)
    table = e.target(at)
    return [table + 16 * i for i in range(e.u32(at + 4))] if table is not None else []


def _text(e, off):
    return bytes(e.data[off:e.data.index(0, off)])


def _offsets(e):
    """The table entries that slide the ads: the stock model has one, a custom
    one can have one a board, under its own name ("Coordinate4::adboard::UVOffset")."""
    return [v for v in _variables(e) if e.target(v) is not None
            and re.fullmatch(rb"Coordinate4::.*::UVOffset", _text(e, e.target(v)))]


def _boards(e, parent):
    """[(material block, ad texture tag)] of the ad boards drawn with `parent`."""
    starts = sorted(s[1] for s, n in zip(e.syms, e.names) if n.startswith("__RenderMethod"))
    out = []
    for rm in starts:
        if e.external(rm + 0x10) != parent:
            continue
        at = rm + 0x40
        while e.external(at) or e.target(at) is not None:
            name = e.external(at) or ""
            if SHAPE in name:
                out.append((rm, name.split("SHAPENAME=")[1][:4]))
                break
            at += 8
    return out


def _buffers(e, rm):
    """(site of the vertex pointer, site of the index pointer) of a material
    block: the last two of its pairs, each (count, pointer)."""
    at = rm + 0x40
    while at + 8 in e.rel and e.u32(at + 4) < 0x100000:
        at += 8
    return at - 8, at


def _plain_vertices(e, rm):
    """The board's vertices are laid out as a scrolling board's (24 bytes)."""
    first = e.target(rm + 0x24)
    return bytes(e.data[first:rm]).find(struct.pack("<4I", 0x0004000C, 0, 0x18, 0x142)) >= 0


def mode_of(blob):
    """"scrolling" | "static" of a Stadium.o."""
    e = _Elf(blob)
    used = {e.target(rm + 0x50) for rm, _t in _boards(e, SCROLL_RM)}
    return "scrolling" if any(e.target(v + 12) in used for v in _offsets(e)) else "static"


def make_static(blob):
    e = _Elf(blob)
    offsets = _offsets(e)
    if not offsets:
        return blob
    for v in offsets:
        e.point(v + 12, e.append(b"\0" * 16))
    return e.write()


def make_scrolling(blob, donor):
    """`blob` (a Stadium.o) with its ad boards scrolling as `donor`'s. The
    blob itself when it has none to change."""
    e = _Elf(blob)
    own = _boards(e, SCROLL_RM)
    if own:                                                 # made static before: moving again
        offsets = _offsets(e)
        for v in offsets:
            e.point(v + 12, e.target(own[0][0] + 0x50))
        return e.write() if offsets else blob
    boards = _boards(e, PLAIN_RM)
    tags = {t for _rm, t in boards}
    frame = FRAMES["wc" if tags & {"ads6", "ads7", "ads8"} else "std"]
    boards = [(rm, t) for rm, t in boards if t != frame and _plain_vertices(e, rm)]
    if not boards:
        return blob
    d = _Elf(donor)
    src = _boards(d, SCROLL_RM)[0][0]
    first = d.target(src + 0x24)                            # commands, name, material block
    d_vert, d_ind = _buffers(d, src)
    end = d_ind + 4
    counts = d.target(src + 0x40)
    offset, matrix = e.append(b"\0" * 16), e.append(b"\0" * 64)
    for i, name in enumerate(list(e.names)):                # the picture goes round
        if SHAPE in name and "PCCM_CLAMP" in name:
            e.rename(i, name.replace("PCCM_CLAMP", "PCCM_WRAP"))
    users = {}
    for site in e.rel:
        t = e.target(site)
        if t is not None:
            users.setdefault(t, []).append(site)
    for rm, _tag in boards:
        vert, ind = _buffers(e, rm)
        new = e.append(d.data[first:end])
        move = {d.target(d_vert): (e.target(vert), d.u32(d_vert - 4), e.u32(vert - 4)),
                d.target(d_ind): (e.target(ind), d.u32(d_ind - 4), e.u32(ind - 4)),
                counts: (e.target(rm + 0x40), None, None),
                d.target(src + 0x50): (offset, None, None), d.target(src + 0x58): (matrix, None, None)}
        own = [e.external(x) or "" for x in range(rm + 0x40, vert, 8)]
        shape = next(n for n in own if SHAPE in n)
        state = next(n for n in own if "GeoPrimState" in n)
        for site in range(first, end, 4):
            if site not in d.rel:
                continue
            at = new + site - first
            name = d.external(site)
            if name is not None:
                e.point_external(at, shape if SHAPE in name else state if "GeoPrimState" in name else name)
                continue
            to = d.target(site)
            if first <= to < end:
                e.point(at, new + to - first)
                continue
            to, was, now = move[to]
            e.point(at, to)
            if was is not None:                             # its count: after it, before it in the block's pairs
                near = at - 4 if site in (d_vert, d_ind) else at + 4
                if e.u32(near) != was:
                    raise ValueError("ad boards: unexpected material block")
                struct.pack_into("<I", e.data, near, now)
        new_rm = new + src - first
        for site in users.get(rm + 0x38, []):
            if site != rm + 0x38:
                e.point(site, new_rm + 0x38)
        for s, n in zip(e.syms, e.names):
            if s[5] == 1 and s[1] == rm and n.startswith("__RenderMethod"):
                s[1] = new_rm
            elif s[5] == 1 and s[1] == e.target(rm + 0x24) and n.startswith("__geoprimdatabuffer"):
                s[1] = new
    # the table: in name order, as the exporter writes it
    entries = _variables(e)
    name_offset, name_matrix = e.append(OFFSET + b"\0", 4), e.append(MATRIX + b"\0", 4)
    table = e.append(b"\0" * 16 * (len(entries) + 2))
    rows = [(name_offset, 0x00010010, offset)] + entries + [(name_matrix, 0x00010040, matrix)]
    for i, row in enumerate(rows):
        at = table + 16 * i
        if isinstance(row, tuple):
            struct.pack_into("<4I", e.data, at, 0, row[1], 1, 0)
            e.point(at, row[0])
            e.point(at + 12, row[2])
        else:
            e.data[at:at + 16] = e.data[row:row + 16]
            for k in range(0, 16, 4):
                if row + k in e.rel:
                    e.rel[at + k] = list(e.rel[row + k])
    e.point(_model(e), table)
    struct.pack_into("<I", e.data, _model(e) + 4, len(rows))
    return e.write()


def donor_model():
    """The stock scrolling Stadium.o, None without the game."""
    from backend.stadium_scene import stock_pack_path
    from shared.omodel.bigfile import BigArchive
    path = stock_pack_path(DONOR)
    return BigArchive.open(path).read("Stadium.o") if path else None


def apply(path, mode):
    """The scene pack at `path` with its ads "static" or "scrolling".
    True when it was changed."""
    from shared.omodel.bigfile import BigArchive, pack_big
    if mode not in MODES:
        return False
    big = BigArchive.open(path)
    name = big.find("Stadium.o")
    if not name:
        return False
    old = big.read(name)
    if mode_of(old) == mode:
        return False
    if mode == "static":
        new = make_static(old)
    else:
        donor = donor_model()
        new = make_scrolling(old, donor) if donor else old
    if new == old:
        return False
    data = pack_big([(n, new if n == name else big.read(n)) for n in big.entries])
    with open(path, "wb") as fh:
        fh.write(data)
    return True
