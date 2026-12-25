"""Pitch logos showing a cell of a larger picture (backend/pitch_logos), and
that picture written in the game's file."""
import struct

from PIL import Image

from backend import game_files_processor as GFP
from backend import pitch_logos
from backend.mod_utils import fsh_entries


class _Model:
    def vertices(self, mesh):
        if mesh == 0:
            return [(x, 0, z, u, v) for x, z, u, v in ((-1, 1, 0, 0), (1, 1, 0, 1), (-1, -1, 1, 0), (1, -1, 1, 1))]
        return [(x, 0, z, u, v) for top in (0.0, 0.5) for x, z, u, v in
                ((1, 2, 0, top + 0.5), (-1, 2, 0, top), (1, -2, 1, top + 0.5), (-1, -2, 1, top))]

    def strip(self, mesh):
        return [0, 1, 2, 3] if mesh == 0 else [0, 1, 2, 3, 3, 4, 4, 5, 6, 7]


def test_a_cell_replaces_the_half():
    cell = (0.5, 0.25, 1.0, 0.5)
    layout = pitch_logos.clean([{"kind": k, "x": 0, "z": 0, "size": 10, "angle": 0, "cell": cell}
                                for k in ("side_a", "side_b")] + [{"kind": "side_a", "size": 10}])
    assert "cell" not in layout[2]
    verts = pitch_logos._meshes(_Model(), layout)[1][0]
    for four in (verts[:4], verts[4:8]):
        assert {(v[3], v[4]) for v in four} == {(0.5, 0.25), (0.5, 0.5), (1.0, 0.25), (1.0, 0.5)}
    assert {v[4] for v in verts[8:]} == {0.0, 0.5}


def test_a_larger_sheet_is_written(tmp_path):
    from shared.config import config
    import os
    import shutil
    path, image = tmp_path / "logo.fsh", tmp_path / "sheet.png"
    shutil.copy(os.path.join(config.templates_directory, "pitch_logo.fsh"), path)
    before = fsh_entries(path.read_bytes())
    Image.new("RGBA", (512, 512), (255, 0, 0, 255)).save(image)
    GFP._write_pitch_logo_sheet(str(path), str(image))
    after = fsh_entries(path.read_bytes())
    assert [t for t, _b in after] == [t for t, _b in before]
    assert struct.unpack_from("<HH", after[1][1], 4) == (512, 512)
    assert after[0][1][:16] == before[0][1][:16]
