"""ui/pixmap_utils.py — small QPixmap helpers.

Sizes in the UI are logical pixels, and a display at 150 % shows 1.5 real ones
for each. A picture shrunk to its logical size is therefore blown up again on
the screen: logos go through fit_pixmap (made once, drawn at a point) or
draw_fitted (drawn in a rectangle), which keep every real pixel."""
from collections import OrderedDict

import numpy as np
from PyQt5.QtCore import QPointF, QRect, QRectF, Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QApplication

_FITTED = OrderedDict()         # (pixmap, real width, real height) -> scaled
_FITTED_MAX = 256


def screen_ratio():
    """Real pixels per logical one, on the sharpest display."""
    app = QApplication.instance()
    return app.devicePixelRatio() if app is not None else 1.0


def canvas(w, h=None, ratio=None):
    """A transparent pixmap of w x h logical pixels, to paint on."""
    ratio = ratio or screen_ratio()
    pix = QPixmap(max(1, round(w * ratio)), max(1, round((h or w) * ratio)))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.transparent)
    return pix


def logical_size(pix):
    ratio = pix.devicePixelRatio()
    return pix.width() / ratio, pix.height() / ratio


def fit_pixmap(pix, w, h=None, ratio=None):
    """`pix` as large as fits in w x h logical pixels, sharp on this display."""
    if pix.isNull():
        return pix
    ratio = ratio or screen_ratio()
    out = pix.scaled(max(1, round(w * ratio)), max(1, round((h or w) * ratio)),
                     Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out.setDevicePixelRatio(ratio)
    return out


def draw_fitted(p, rect, pix):
    """Draw the whole of `pix` centred in `rect`, as large as fits: scaled to
    the real pixels it covers (a painter's own scaling is jagged past half
    size) and set on them."""
    if pix is None or pix.isNull():
        return
    rect = QRectF(rect)
    to_device = p.deviceTransform()
    sx, sy = to_device.m11(), to_device.m22()
    k = min(rect.width() / pix.width(), rect.height() / pix.height())
    w, h = pix.width() * k, pix.height() * k
    if to_device.isRotating() or sx <= 0 or sy <= 0:
        p.drawPixmap(QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h), pix, QRectF(pix.rect()))
        return
    real = (max(1, round(w * sx)), max(1, round(h * sy)))
    key = (pix.cacheKey(),) + real
    scaled = _FITTED.get(key)
    if scaled is None:
        scaled = pix.scaled(real[0], real[1], Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(1.0)
        _FITTED[key] = scaled
        if len(_FITTED) > _FITTED_MAX:
            _FITTED.popitem(last=False)
    else:
        _FITTED.move_to_end(key)
    centre = to_device.map(rect.center())
    x, y = round(centre.x() - real[0] / 2), round(centre.y() - real[1] / 2)
    at = to_device.inverted()[0].map(QPointF(x, y))
    p.drawPixmap(QRectF(at.x(), at.y(), real[0] / sx, real[1] / sy), scaled, QRectF(scaled.rect()))


def trim_transparent(pix: QPixmap):
    """(trimmed pixmap, QRect of the kept area in `pix` coordinates): `pix`
    cropped to the bounding box of its non-transparent pixels. Returns
    (pix, its own rect) when there is nothing to trim."""
    whole = QRect(0, 0, pix.width(), pix.height())
    if pix.isNull():
        return pix, whole
    img = pix.toImage().convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    raw = np.frombuffer(img.constBits().asstring(img.bytesPerLine() * h), dtype=np.uint8)
    alpha = raw.reshape(h, img.bytesPerLine())[:, : w * 4].reshape(h, w, 4)[:, :, 3]
    rows, cols = np.where(alpha.any(axis=1))[0], np.where(alpha.any(axis=0))[0]
    if not len(rows) or not len(cols):
        return pix, whole
    rect = QRect(int(cols[0]), int(rows[0]), int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))
    return pix.copy(rect), rect
