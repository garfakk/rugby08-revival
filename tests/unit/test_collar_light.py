"""The back of the collars doesn't face straight up (tools/fix_collar_light.py):
the sun turned it into a pale gap behind the neck."""
from pathlib import Path

from shared.omodel.olib import parse_o

ROOT = Path(__file__).resolve().parents[2]


def test_collar_backs_do_not_face_the_sun():
    collars = [m for p in (ROOT / "src/assets/static_files").glob("*.o")
               for m in parse_o(p.read_bytes()) if m.group in ("03", "04", "05")]
    assert len(collars) == 12
    for mesh in collars:
        assert all(n[1] <= 0.7501 for (_, _, z), n in zip(mesh.positions, mesh.normals) if z <= 1.5)
