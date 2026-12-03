"""Reusable controls: parameter sliders, colour wheels, curve editor, video scopes."""
import math

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap, QPolygonF)
from PyQt6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from . import grade as G
from . import theme as T


# ----------------------------------------------------------------- sliders
class ParamSlider(QWidget):
    """Label + slider + value. Double-click the label to reset to default."""
    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, label, lo, hi, get, set_, default, decimals=2, tip="", parent=None):
        super().__init__(parent)
        self.lo, self.hi, self.get, self.set, self.default, self.dec = lo, hi, get, set_, default, decimals
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.lab = QLabel(label)
        self.lab.setFixedWidth(88)
        self.lab.setObjectName("muted")
        self.lab.mouseDoubleClickEvent = lambda e: self.reset()
        self.sl = QSlider(Qt.Orientation.Horizontal)
        self.sl.setRange(0, 2000)
        self.val = QLabel()
        self.val.setFixedWidth(46)
        self.val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.lab)
        lay.addWidget(self.sl, 1)
        lay.addWidget(self.val)
        tip = (tip + "\n" if tip else "") + "Double-click the name to reset."
        for w in (self, self.lab, self.sl):
            w.setToolTip(tip)
        self.sl.valueChanged.connect(self._moved)
        self.sl.sliderReleased.connect(self.released.emit)
        self.refresh()

    def _to_pos(self, v):
        return int(round((v - self.lo) / (self.hi - self.lo) * 2000))

    def refresh(self):
        v = self.get()
        self.sl.blockSignals(True)
        self.sl.setValue(self._to_pos(v))
        self.sl.blockSignals(False)
        self.val.setText(("%." + str(self.dec) + "f") % v)

    def _moved(self, pos):
        v = self.lo + pos / 2000.0 * (self.hi - self.lo)
        self.set(v)
        self.val.setText(("%." + str(self.dec) + "f") % v)
        self.changed.emit()

    def reset(self):
        self.set(self.default)
        self.refresh()
        self.changed.emit()
        self.released.emit()


# ------------------------------------------------------------ colour wheel
_wheel_cache = {}


def wheel_pixmap(d):
    if d in _wheel_cache:
        return _wheel_cache[d]
    yy, xx = np.mgrid[0:d, 0:d].astype(np.float32)
    x, y = (xx - d / 2 + 0.5) / (d / 2), -(yy - d / 2 + 0.5) / (d / 2)
    r, ang = np.hypot(x, y), (np.arctan2(y, x) / (2 * np.pi)) % 1.0
    hsv = np.stack([ang.ravel(), np.clip(r, 0, 1).ravel() * 0.85, np.full(r.size, 0.55, np.float32)], 1)
    rgb = G.hsv_to_rgb(hsv).reshape(d, d, 3)
    rgb = rgb * (0.35 + 0.65 * np.clip(r, 0, 1)[..., None]) + 0.05
    a = np.clip((1.0 - r) * (d / 2), 0, 1)
    img = np.dstack([np.clip(rgb, 0, 1) * 255, a * 255]).astype(np.uint8)
    qi = QImage(img.data, d, d, d * 4, QImage.Format.Format_RGBA8888).copy()
    _wheel_cache[d] = QPixmap.fromImage(qi)
    return _wheel_cache[d]


class _WheelArea(QWidget):
    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, values):
        super().__init__()
        self.values = values
        self.setMinimumSize(86, 86)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def _geom(self):
        d = min(self.width(), self.height()) - 8
        return self.width() / 2, self.height() / 2, d / 2

    def puck(self):
        cx, cy, R = self._geom()
        r = self.values
        px = (2 / 3) * (r[0] + r[1] * math.cos(math.radians(120)) + r[2] * math.cos(math.radians(240)))
        py = (2 / 3) * (r[1] * math.sin(math.radians(120)) + r[2] * math.sin(math.radians(240)))
        m = math.hypot(px, py)
        if m > 1:
            px, py = px / m, py / m
        return cx + px * R, cy - py * R

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy, R = self._geom()
        d = int(R * 2)
        p.drawPixmap(int(cx - R), int(cy - R), wheel_pixmap(max(d, 8)).scaled(
            d, d, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
        p.setPen(QPen(QColor(T.BORDER2), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), R, R)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(cx - R, cy), QPointF(cx + R, cy))
        p.drawLine(QPointF(cx, cy - R), QPointF(cx, cy + R))
        x, y = self.puck()
        p.setPen(QPen(QColor("#000"), 2))
        p.setBrush(QBrush(QColor("#fff")))
        p.drawEllipse(QPointF(x, y), 5.5, 5.5)

    def _set(self, pos):
        cx, cy, R = self._geom()
        dx, dy = (pos.x() - cx) / R, -(pos.y() - cy) / R
        m = min(1.0, math.hypot(dx, dy))
        th = math.atan2(dy, dx)
        for i, ph in enumerate((0, 120, 240)):
            self.values[i] = m * math.cos(th - math.radians(ph))
        self.update()
        self.changed.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._set(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._set(e.position())

    def mouseReleaseEvent(self, e):
        self.released.emit()

    def mouseDoubleClickEvent(self, e):
        for i in range(4):
            self.values[i] = 0.0
        self.update()
        self.changed.emit()
        self.released.emit()


class ColorWheel(QWidget):
    changed = pyqtSignal()
    released = pyqtSignal()

    def __init__(self, title, values, tip=""):
        super().__init__()
        self.values = values
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        t = QLabel(title)
        t.setObjectName("muted")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.area = _WheelArea(values)
        self.master = QSlider(Qt.Orientation.Horizontal)
        self.master.setRange(-1000, 1000)
        self.master.setValue(int(values[3] * 1000))
        self.master.setToolTip("Master (all channels).  Double-click the wheel to reset.")
        lay.addWidget(t)
        lay.addWidget(self.area, 1)
        lay.addWidget(self.master)
        for w in (self, self.area):
            w.setToolTip(tip + ("\n" if tip else "") + "Drag the puck to tint. Double-click to reset.")
        self.master.valueChanged.connect(self._m)
        self.master.sliderReleased.connect(self.released.emit)
        self.area.changed.connect(self.changed.emit)
        self.area.released.connect(self.released.emit)

    def _m(self, v):
        self.values[3] = v / 1000.0
        self.changed.emit()

    def refresh(self):
        self.master.blockSignals(True)
        self.master.setValue(int(self.values[3] * 1000))
        self.master.blockSignals(False)
        self.area.update()

    def mouseDoubleClickEvent(self, e):
        self.area.mouseDoubleClickEvent(e)
        self.refresh()


# ------------------------------------------------------------ curve editor
class CurveEditor(QWidget):
    changed = pyqtSignal()
    released = pyqtSignal()
    M = 10

    def __init__(self):
        super().__init__()
        self.pts, self.periodic, self.neutral, self.color, self.strip = [], False, (lambda x: x), "#ffffff", False
        self.drag = -1
        self.setMinimumSize(220, 200)
        self.setMouseTracking(True)
        self.setToolTip("Click to add a point, drag to shape. Double-click (or right-click) a point to remove it.")

    def set_curve(self, pts, periodic=False, neutral=None, color="#ffffff", strip=False):
        self.pts, self.periodic, self.color, self.strip = pts, periodic, color, strip
        self.neutral = neutral or (lambda x: x)
        self.drag = -1
        self.update()

    def _box(self):
        return QRectF(self.M, self.M, self.width() - 2 * self.M, self.height() - 2 * self.M)

    def _to_px(self, x, y):
        b = self._box()
        return QPointF(b.left() + x * b.width(), b.bottom() - y * b.height())

    def _from_px(self, pos):
        b = self._box()
        return (min(1, max(0, (pos.x() - b.left()) / b.width())), min(1, max(0, (b.bottom() - pos.y()) / b.height())))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        b = self._box()
        p.fillRect(self.rect(), QColor(T.BG0))
        if self.strip:
            g = QLinearGradient(b.left(), 0, b.right(), 0)
            for i in range(7):
                c = QColor.fromHsvF(min(i / 6.0, 0.999), 0.8, 0.9)
                c.setAlpha(46)
                g.setColorAt(i / 6.0, c)
            p.fillRect(b, QBrush(g))
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        for i in range(1, 4):
            p.drawLine(QPointF(b.left() + b.width() * i / 4, b.top()), QPointF(b.left() + b.width() * i / 4, b.bottom()))
            p.drawLine(QPointF(b.left(), b.top() + b.height() * i / 4), QPointF(b.right(), b.top() + b.height() * i / 4))
        p.setPen(QPen(QColor(T.BORDER2), 1))
        p.drawRect(b)
        p.setPen(QPen(QColor(255, 255, 255, 60), 1, Qt.PenStyle.DashLine))
        p.drawLine(self._to_px(0, self.neutral(0)), self._to_px(1, self.neutral(1)))
        if not self.pts:
            return
        xs, ys = G.curve_table(self.pts, self.periodic, 256)
        path = QPainterPath(self._to_px(float(xs[0]), float(ys[0])))
        for x, y in zip(xs[1:], ys[1:]):
            path.lineTo(self._to_px(float(x), float(min(1, max(0, y)))))
        if self.periodic:
            path.lineTo(self._to_px(1.0, float(ys[0])))
        p.setPen(QPen(QColor(self.color), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        for i, (x, y) in enumerate(self.pts):
            p.setPen(QPen(QColor("#000"), 2))
            p.setBrush(QBrush(QColor("#fff") if i == self.drag else QColor(self.color)))
            p.drawEllipse(self._to_px(x, y), 4.5, 4.5)

    def _hit(self, pos):
        for i, (x, y) in enumerate(self.pts):
            q = self._to_px(x, y)
            if math.hypot(q.x() - pos.x(), q.y() - pos.y()) <= 9:
                return i
        return -1

    def _removable(self, i):
        if len(self.pts) <= 2:
            return False
        return not (self.periodic and i in (0, len(self.pts) - 1)) and not (not self.periodic and i in (0, len(self.pts) - 1))

    def mousePressEvent(self, e):
        pos = e.position()
        i = self._hit(pos)
        if e.button() == Qt.MouseButton.RightButton:
            if i >= 0 and self._removable(i):
                self.pts.pop(i)
                self.update()
                self.changed.emit()
                self.released.emit()
            return
        if i < 0 and len(self.pts) < 24:
            x, y = self._from_px(pos)
            self.pts.append([x, y])
            self.pts.sort(key=lambda q: q[0])
            i = min(range(len(self.pts)), key=lambda k: abs(self.pts[k][0] - x))
        self.drag = i
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag < 0 or not (e.buttons() & Qt.MouseButton.LeftButton):
            return
        x, y = self._from_px(e.position())
        i, n = self.drag, len(self.pts)
        if i in (0, n - 1):
            x = self.pts[i][0]
        else:
            x = min(self.pts[i + 1][0] - 0.005, max(self.pts[i - 1][0] + 0.005, x))
        self.pts[i][0], self.pts[i][1] = x, y
        if self.periodic and i in (0, n - 1):
            self.pts[0][1] = self.pts[n - 1][1] = y
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        self.drag = -1
        self.update()
        self.released.emit()

    def mouseDoubleClickEvent(self, e):
        i = self._hit(e.position())
        if i >= 0 and self._removable(i):
            self.pts.pop(i)
            self.update()
            self.changed.emit()
            self.released.emit()


# ------------------------------------------------------------------ scopes
SCOPES = ["Waveform", "RGB Parade", "Vectorscope", "Histogram"]
_LUMA8 = np.array([0.2126, 0.7152, 0.0722], np.float32)


def _wave(vals, cols, rows=256, tint=(0.6, 1.0, 0.7)):
    h, c = vals.shape
    idx = (np.arange(c)[None, :] * rows + vals.astype(np.int32)).ravel()
    cnt = np.bincount(idx, minlength=c * rows).reshape(c, rows).T[::-1].astype(np.float32)
    v = np.clip(cnt / (h * 0.035 + 1e-6), 0, 1) ** 0.55
    return v[..., None] * np.array(tint, np.float32)


def scope_image(mode, arr):
    """arr (H,W,3) uint8 -> RGB uint8 image of the scope (no graticule)."""
    h, w, _ = arr.shape
    sx, sy = max(1, w // 400), max(1, h // 200)
    a = arr[::sy, ::sx].astype(np.float32)
    if mode == "Waveform":
        y = np.clip(a @ _LUMA8, 0, 255)
        img = _wave(y, a.shape[1])
    elif mode == "RGB Parade":
        n = max(8, a.shape[1] // 3)
        s = max(1, a.shape[1] // n)
        parts = [_wave(np.clip(a[:, ::s, i][:, :n], 0, 255), n,
                       tint=[(1, .35, .35), (.35, 1, .45), (.45, .6, 1)][i]) for i in range(3)]
        img = np.concatenate(parts, 1)
    elif mode == "Vectorscope":
        f = a / 255.0
        y = f @ _LUMA8
        cb, cr = (f[..., 2] - y) / 1.8556, (f[..., 0] - y) / 1.5748
        px = np.clip((128 + cb * 2 * 115).astype(np.int32), 0, 255).ravel()
        py = np.clip((128 - cr * 2 * 115).astype(np.int32), 0, 255).ravel()
        cnt = np.bincount(py * 256 + px, minlength=65536).reshape(256, 256).astype(np.float32)
        v = np.clip(cnt / (f.shape[0] * f.shape[1] * 0.0018 + 1), 0, 1) ** 0.5
        img = v[..., None] * np.array([0.7, 1.0, 0.8], np.float32)
    else:  # Histogram
        img = np.zeros((256, 256, 3), np.float32)
        for i, col in enumerate(((1, .3, .3), (.3, 1, .4), (.4, .55, 1))):
            hist = np.bincount(a[..., i].astype(np.int32).ravel(), minlength=256)[:256].astype(np.float32)
            hist = np.log1p(hist) / max(np.log1p(hist.max()), 1e-6)
            hh = (hist * 250).astype(np.int32)
            for x in range(256):
                img[256 - hh[x]:, x] += np.array(col, np.float32) * 0.55
        img = np.clip(img, 0, 1)
    return (np.clip(img, 0, 1) * 255).astype(np.uint8)


class ScopeView(QWidget):
    def __init__(self):
        super().__init__()
        self.mode = SCOPES[0]
        self.img = None
        self.setMinimumHeight(150)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        self.combo = QComboBox()
        self.combo.addItems(SCOPES)
        self.combo.setToolTip("Scopes measure the picture objectively: use them instead of trusting your eyes.")
        self.combo.currentTextChanged.connect(self._mode)
        lay.addWidget(self.combo)
        lay.addStretch(1)
        self.arr = None

    def _mode(self, m):
        self.mode = m
        self.set_frame(self.arr)

    def set_frame(self, arr):
        self.arr = arr
        if arr is None:
            self.img = None
        else:
            im = scope_image(self.mode, arr)
            self.img = QImage(im.data, im.shape[1], im.shape[0], im.shape[1] * 3,
                              QImage.Format.Format_RGB888).copy()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(8, 38, self.width() - 16, self.height() - 46)
        p.fillRect(r, QColor("#030304"))
        if self.mode == "Vectorscope":
            side = min(r.width(), r.height())
            r = QRectF(r.center().x() - side / 2, r.top(), side, side)
        if self.img is not None:
            p.drawImage(r, self.img)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        if self.mode in ("Waveform", "RGB Parade"):
            for f in (0, 0.25, 0.5, 0.75, 1.0):
                y = r.bottom() - f * r.height()
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
                p.setPen(QPen(QColor(255, 255, 255, 90), 1))
                p.drawText(QPointF(r.left() + 3, y - 2 if f < 1 else y + 11), "%d" % int(f * 100))
                p.setPen(QPen(QColor(255, 255, 255, 34), 1))
            if self.mode == "RGB Parade":
                for k in (1, 2):
                    x = r.left() + r.width() * k / 3
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
        elif self.mode == "Vectorscope":
            c = r.center()
            for f in (0.25, 0.5, 0.75, 0.9):
                p.drawEllipse(c, r.width() / 2 * f, r.height() / 2 * f)
            p.drawLine(QPointF(r.left(), c.y()), QPointF(r.right(), c.y()))
            p.drawLine(QPointF(c.x(), r.top()), QPointF(c.x(), r.bottom()))
            skin = math.radians(123)
            p.setPen(QPen(QColor(255, 190, 120, 130), 1.2))
            p.drawLine(c, QPointF(c.x() + math.cos(skin) * r.width() * 0.45, c.y() - math.sin(skin) * r.height() * 0.45))
            for name, rgb in (("R", (1, 0, 0)), ("Y", (1, 1, 0)), ("G", (0, 1, 0)),
                              ("C", (0, 1, 1)), ("B", (0, 0, 1)), ("M", (1, 0, 1))):
                y = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
                cb, cr = 0.75 * (rgb[2] - y) / 1.8556, 0.75 * (rgb[0] - y) / 1.5748
                x0, y0 = c.x() + cb * 2 * 115 / 256 * r.width(), c.y() - cr * 2 * 115 / 256 * r.height()
                p.setPen(QPen(QColor(255, 255, 255, 110), 1))
                p.drawRect(QRectF(x0 - 5, y0 - 5, 10, 10))
                p.drawText(QPointF(x0 + 7, y0 + 4), name)
        else:
            for k in range(1, 4):
                x = r.left() + r.width() * k / 4
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
