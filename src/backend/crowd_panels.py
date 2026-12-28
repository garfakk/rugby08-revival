"""The panels a stadium's crowd is drawn on, and its seats.

The game draws the crowd as flat panels over the seats: the meshes tagged
rwh0..rwh3 in a scene pack's Stadium.o (rwa, rwn: never used). A panel shows
a strip of the crowd's picture, two rows of SEATS people each (crowd_fans.py),
from v 0 (top) to v 1.

Stock stadiums store the panels as triangle strips, the ones made with the
community's tools as plain lists of triangles; the reading that gives
undistorted panels is the right one. Panels that touch are joined in blocks of
seats, and the seats are laid out again by the panels' real length: people
have the same size in every stadium, and none is cut where a block ends.
"""
import struct

import numpy as np

CROWD_TAGS = ("rwh", "rwa", "rwn")
PICTURE = 550.5             # game units a picture of the crowd is wide, as in the stock stadiums
SEATS = 18                  # people of a row in it
SEAT = PICTURE / SEATS      # room for one
HEIGHTS = (130.0, 145.0)    # of a panel
BLOCK = 30                  # seats of a block, at most
UV = 16                     # where a vertex of the crowd has its texture coordinates (24 bytes)


class Block:
    """Panels of a mesh side by side. quads: [(mesh, vertices, tops, ends)], per vertex
    whether it is on the top edge, and how many seats lie before it, from
    left to right as seen from the pitch; seats: how many it has; centre;
    facing: the way its people look, level; spare: not to be shown."""

    def __init__(self, quads, seats, centre, along):
        way = np.array([-along[2], 0.0, along[0]])
        way /= max(np.linalg.norm(way), 1e-6)
        if way @ centre < 0:                                # they look at the pitch
            facing = way
        else:
            facing = -way
        if along @ np.array([facing[2], 0.0, -facing[0]]) < 0:
            quads = [(m, ids, tops, seats - ends) for m, ids, tops, ends in quads]
        self.quads, self.seats, self.centre, self.facing = quads, seats, centre, facing
        self.spare = False


def crowd_meshes(meshes):
    return [m for m in meshes if (m.shapename or "")[:3] in CROWD_TAGS and len(m.triangles) and m.stride == 24]


def _uvs(blob, mesh):
    n = len(mesh.positions)
    raw = np.frombuffer(blob, np.uint8, n * mesh.stride, mesh.vertex_offset).reshape(n, mesh.stride)
    return raw[:, UV:UV + 8].copy().view("<f4").reshape(n, 2).astype(np.float64)


def _undistorted(pos, uv, tris):
    """Per triangle, True when the crowd's picture is on it at a natural size
    (a strip's joins, and a list read as a strip, stretch it)."""
    p, t = pos[tris], uv[tris]
    e1, e2, d1, d2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    flat = np.abs(det) < 1e-9
    det = np.where(flat, 1, det)[:, None]
    wide = np.linalg.norm((e1 * d2[:, 1:] - e2 * d1[:, 1:]) / det, axis=1)
    high = np.linalg.norm((e2 * d1[:, :1] - e1 * d2[:, :1]) / det, axis=1)
    return ~flat & (wide > 100) & (wide < 1500) & (high > 60) & (high < 300)


def triangles(mesh, uv):
    """(n, 3) vertex numbers: the triangles of a crowd mesh, joins left out."""
    pos = np.array(mesh.positions, np.float64)
    readings = [np.array(mesh.triangles, np.int64).reshape(-1, 3)]
    index = np.array(mesh.indices, np.int64)
    if len(index) % 3 == 0:
        listed = index.reshape(-1, 3)
        readings.insert(0, listed[(listed.max(1) < len(pos)) & (listed[:, 0] != listed[:, 1]) &
                               (listed[:, 1] != listed[:, 2]) & (listed[:, 0] != listed[:, 2])])
    best, found = -1.0, readings[0][:0]                     # as good as one another: the list
    for tris in readings:
        if not len(tris):
            continue
        p = pos[tris]
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
        good = _undistorted(pos, uv, tris)
        # the wrong reading stretches the picture, or leaves corners out
        share = area[good].sum() / max(area.sum(), 1e-6) * len(np.unique(tris[good])) / len(pos)
        if share > best + 1e-3:
            best, found = share, tris[good]
    return found


def _panels(blob, meshes):
    """[(mesh, vertices, top (bool each), u each, positions each)]: the
    panels' four corners (or more, when they come twice)."""
    out = []
    for m in meshes:
        uv, pos = _uvs(blob, m), np.array(m.positions, np.float64)
        tris = triangles(m, uv)
        spots = {}                                          # the triangles at every corner
        places = [[tuple(c) for c in t] for t in pos[tris].round().astype(int).tolist()]
        for k, three in enumerate(places):
            for place in three:
                spots.setdefault(place, []).append(k)
        lowest, highest, rows = uv[tris][..., 0].min(1), uv[tris][..., 0].max(1), np.floor(uv[tris][..., 1].min(1) + 0.1)
        done = set()
        for k, tri in enumerate(tris.tolist()):
            if k in done:
                continue
            done.add(k)
            near = [j for place in places[k] for j in spots[place] if j not in done]
            for j in near:                                  # its other half: two corners, the same people
                if near.count(j) >= 2 and rows[j] == rows[k] and abs(lowest[j] - lowest[k]) < 0.02 \
                        and abs(highest[j] - highest[k]) < 0.02:
                    tri = tri + tris[j].tolist()
                    done.add(j)
                    break
            ids = sorted(set(tri))
            out.append((m, ids, uv[ids, 1] - rows[k] < 0.5, uv[ids, 0], pos[ids]))
    return out


def _sides(panel):
    """((bottom, top) at the lowest u, (bottom, top) at the highest u);
    None for half a panel."""
    _m, _ids, top, u, pos = panel
    left = u < (u.min() + u.max()) / 2
    corners = []
    for side in (left, ~left):
        for edge in (~top, top):
            pick = side & edge
            if not pick.any():
                return None
            corners.append(pos[pick][0])
    return (corners[0], corners[1]), (corners[2], corners[3])


def _natural_height(panels):
    """Panels lower or higher than the stock ones usually are, put right (in
    their mesh's positions): people keep their proportions."""
    out = []
    for m, ids, top, u, pos in panels:
        sides = _sides((m, ids, top, u, pos))
        if sides:
            up = (sides[0][1] - sides[0][0] + sides[1][1] - sides[1][0]) / 2
            high = np.linalg.norm(up)
            if high > 1 and not HEIGHTS[0] <= high <= HEIGHTS[1]:
                pos = pos + np.where(top[:, None], up * (np.clip(high, *HEIGHTS) / high - 1), 0)
                for i, p in zip(ids, pos.tolist()):
                    m.positions[i] = tuple(p)
        out.append((m, ids, top, u, pos))
    return out


def _length(sides):
    (b0, t0), (b1, t1) = sides
    return (np.linalg.norm(b1 - b0) + np.linalg.norm(t1 - t0)) / 2


def _joined(one, other):
    return one[0] is other[0] and not set(one[1]).isdisjoint(other[1])


def _runs(panels, sides):
    """Lists of panel numbers, each touching the next one of its mesh (the
    meshes don't show the same picture at the same time)."""
    key = [tuple((id(p[0]), *(np.concatenate(end) / 4).round().astype(int).tolist()) for end in s)
           for p, s in zip(panels, sides)]
    starts = {}
    for i, (first, _last) in enumerate(key):
        starts.setdefault(first, []).append(i)
    follows, preceded = {}, set()
    for i, (_first, last) in enumerate(key):
        for j in starts.get(last, ()):
            if j != i and j not in preceded:
                follows[i] = j
                preceded.add(j)
                break
    out, seen = [], set()
    for i in [i for i in range(len(key)) if i not in preceded] + list(range(len(key))):
        run = []
        while i is not None and i not in seen:
            seen.add(i)
            run.append(i)
            i = follows.get(i)
        if run:
            out.append(run)
    return out


def blocks(blob, meshes, size=BLOCK):
    """The [Block] of a Stadium.o (`meshes`: parse_o of its bytes `blob`;
    the heights of the odd panels are corrected in them)."""
    panels = _natural_height(_panels(blob, crowd_meshes(meshes)))
    sides = [_sides(p) for p in panels]
    keep = [i for i, s in enumerate(sides) if s is not None and _length(s) > 1]
    halves = [i for i, s in enumerate(sides) if s is None]
    panels, sides, halves = [panels[i] for i in keep], [sides[i] for i in keep], [panels[i] for i in halves]
    out = []
    for run in _runs(panels, sides):
        cuts, part, total = [], [], 0.0
        for i in run:                                       # long runs in blocks
            length = _length(sides[i])
            # never between two panels with corners in common: they show one picture
            if part and total + length > size * SEAT and not _joined(panels[part[-1]], panels[i]):
                cuts.append(part)
                part, total = [], 0.0
            part.append(i)
            total += length
        for part in cuts + [part]:
            lengths = [_length(sides[i]) for i in part]
            seats = max(1, round(sum(lengths) / SEAT))
            ends = np.concatenate([[0], np.cumsum(lengths)]) * seats / sum(lengths)
            quads = []
            for k, i in enumerate(part):
                m, ids, top, u, _pos = panels[i]
                left = u < (u.min() + u.max()) / 2
                quads.append((m, ids, top, np.where(left, ends[k], ends[k + 1])))
            out.append(Block(quads, seats, np.mean([np.mean(sides[i], (0, 1)) for i in part], 0),
                             sides[part[-1]][1][0] - sides[part[0]][0][0]))
    for m, ids, top, u, pos in halves:                      # a lone triangle
        seats = (u - u.min()) * SEATS                       # its own share of the picture
        out.append(Block([(m, ids, top, seats)], max(1, round(float(seats.max()))), pos.mean(0),
                         pos[u.argmax()] - pos[u.argmin()]))
    return _apart(out)


def _apart(found):
    """The blocks, those with corners in common made one; what can't go on
    from its neighbour becomes `spare`, never shown."""
    out, corner = [], {}                                    # a mesh's vertex: (its block, seats before it)
    for block in sorted(found, key=lambda b: -b.seats):
        shared = [(*corner[id(m), i], e) for m, ids, _t, ends in block.quads for i, e in zip(ids, ends)
                  if (id(m), i) in corner]
        host, shift = block, 0
        if shared:
            host, there, here = shared[0]
            shift = round(there - here)
            if any(h is not host or abs(t - e - shift) > 0.05 for h, t, e in shared) or host.facing @ block.facing < 0.5:
                block.spare = True
                out.append(block)
                continue
            quads = [(m, ids, top, ends + shift) for m, ids, top, ends in block.quads]
            first = min(0, shift)                           # seats are counted from the first one
            for q in quads + host.quads:
                q[3][:] -= first
            host.centre = (host.centre * host.seats + block.centre * block.seats) / (host.seats + block.seats)
            host.seats = max(host.seats, block.seats + shift) - first
            host.quads += quads
            if first:
                for key, (h, seat) in corner.items():
                    if h is host:
                        corner[key] = h, seat - first
        else:
            quads = block.quads
            out.append(block)
        for m, ids, _t, ends in quads:
            for i, e in zip(ids, ends):
                corner[id(m), i] = host, float(e)
    return out


def corners(quad):
    """((bottom, top), seats before) at both ends of a Block's quad, None for a triangle."""
    m, ids, top, ends = quad
    pos = np.array([m.positions[i] for i in ids], np.float64)
    sides = _sides((m, ids, top, ends, pos))
    return sides and (sides[0], float(ends.min()), sides[1], float(ends.max()))


def write(data, mesh, vertex, u, v):
    """Vertex `vertex` as crowd_panels left it, showing (u, v)."""
    at = mesh.vertex_offset + vertex * mesh.stride
    struct.pack_into("<3f", data, at, *mesh.positions[vertex])
    struct.pack_into("<2f", data, at + UV, u, v)


def collapse(data, block, kept):
    """The block's panels made empty; kept: {(mesh id, vertex)} shown by others."""
    for m, ids, _top, _ends in block.quads:
        to = next((i for i in ids if (id(m), i) in kept), ids[0])
        for i in ids:
            if (id(m), i) not in kept:
                struct.pack_into("<3f", data, m.vertex_offset + i * m.stride, *m.positions[to])
