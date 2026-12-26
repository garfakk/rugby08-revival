"""Tilt the shading of the back of the players' collars outwards.

    python3 tools/fix_collar_light.py [folder of the body .o files]

In the game's own models it points straight up: the sun washed the collar out
to a pale patch that looked like a gap behind the neck. Running it again
changes nothing.
"""
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from shared.omodel.olib import parse_o  # noqa: E402

COLLARS = ("03", "04", "05")
UP = 0.75          # the most a normal may point up (1 = straight up)
FRONT = 1.5        # z from which the collar is left as it is
NECK_Z = 0.5       # the neck's axis


def _normal_offset(blob, mesh):
    for off in (0x0c, 0x10):
        if struct.unpack_from("<3f", blob, mesh.vertex_offset + off) == tuple(mesh.normals[0]):
            return off
    raise ValueError(f"no normals in {mesh.name}")


def fix(blob):
    """The body model with its collars' normals tilted, and how many changed."""
    data, count = bytearray(blob), 0
    flat = math.sqrt(1 - UP * UP)
    for mesh in parse_o(blob):
        if mesh.group not in COLLARS:
            continue
        off = _normal_offset(blob, mesh)
        for i, ((x, _, z), normal) in enumerate(zip(mesh.positions, mesh.normals)):
            if normal[1] <= UP + 1e-4 or z > FRONT:
                continue
            length = math.hypot(x, z - NECK_Z) or 1
            struct.pack_into("<3f", data, mesh.vertex_offset + i * mesh.stride + off,
                             x / length * flat, UP, (z - NECK_Z) / length * flat)
            count += 1
    return bytes(data), count


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "src/assets/static_files"
    for path in sorted(folder.glob("*.o")):
        data, count = fix(path.read_bytes())
        if count:
            path.write_bytes(data)
            print(path.name, count)
