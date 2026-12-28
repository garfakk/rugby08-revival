"""Logos keep every real pixel of the display (ui/pixmap_utils.py)."""
import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPixmap

from ui import pixmap_utils as pu


def _stripes(n=512, step=8):
    """Upright black and white stripes: blurred by any second scaling."""
    pix = QPixmap(n, n)
    pix.fill(Qt.white)
    p = QPainter(pix)
    for x in range(0, n, step * 2):
        p.fillRect(x, 0, step, n, QColor("black"))
    p.end()
    return pix


def _reds(pix, y=20):
    img = pix.toImage()
    return [img.pixelColor(x, y).red() for x in range(img.width())]


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5, 2.0])
def test_fit_pixmap_has_the_real_pixels(qapp, ratio):
    out = pu.fit_pixmap(_stripes(), 128, ratio=ratio)
    assert out.width() == round(128 * ratio) and out.devicePixelRatio() == ratio
    assert pu.logical_size(out) == (128, 128)


def test_draw_fitted_is_sharp_on_a_scaled_display(qapp):
    # 512 px into 85.33 logical at 1.5 = 128 real ones: 2 px a stripe, no greys
    screen = pu.canvas(100, ratio=1.5)
    p = QPainter(screen)
    pu.draw_fitted(p, QRectF(3.3, 0, 128 / 1.5, 128 / 1.5), _stripes())
    p.end()
    row = [v for v in _reds(screen)[8:128]]
    assert set(row) <= {0, 255}


def test_draw_fitted_keeps_the_shape_and_centres(qapp):
    wide = QPixmap(400, 100)
    wide.fill(Qt.red)
    out = pu.canvas(80, ratio=1.0)
    p = QPainter(out)
    pu.draw_fitted(p, QRectF(0, 0, 80, 80), wide)
    p.end()
    img = out.toImage()
    assert img.pixelColor(40, 40).red() == 255 and img.pixelColor(40, 28).alpha() == 0
    assert img.pixelColor(40, 31).alpha() == 255 and img.pixelColor(40, 51).alpha() == 0


def test_far_shrink_has_no_missed_lines(qapp):
    """A 512 px logo in a 20 px row: every pixel counts (an average grey),
    where a painter's own scaling picks a few."""
    out = pu.canvas(20, ratio=1.0)
    p = QPainter(out)
    pu.draw_fitted(p, QRectF(0, 0, 20, 20), _stripes(step=2))
    p.end()
    assert all(110 <= v <= 146 for v in _reds(out, 10)[1:-1])
