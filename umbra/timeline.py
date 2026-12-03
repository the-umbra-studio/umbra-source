"""Multi-track timeline: move, trim, snap, zoom, scrub, drag-and-drop."""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QSizePolicy, QWidget

from . import grade as G
from . import project as P
from . import theme as T

GUTTER, RULER = 64, 26
TRACK_H = {"V2": 50, "V1": 58, "A1": 40, "A2": 40}
TRACK_NAMES = {"V2": "V2  Overlay", "V1": "V1  Main", "A1": "A1  Audio", "A2": "A2  Audio"}
EDGE = 7
MIN_DUR = 0.05


def timecode(t, fps=30.0):
    t = max(0.0, t)
    m, s = divmod(t, 60)
    return "%02d:%02d:%02d" % (m, int(s), int((s - int(s)) * fps))


class Timeline(QWidget):
    seek = pyqtSignal(float)
    selected = pyqtSignal(object)
    edited = pyqtSignal(str)
    dropMedia = pyqtSignal(str, str, float)
    dropFiles = pyqtSignal(list, str, float)

    def __init__(self):
        super().__init__()
        self.p = P.new_project()
        self.pps, self.scroll, self.t = 90.0, 0.0, 0.0
        self.sel = None
        self.snap = True
        self.mode, self.drag = None, None
        self._graded = {}
        self.drop_hint = None
        self.setMinimumHeight(RULER + sum(TRACK_H.values()) + 14)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Click the ruler to move the playhead. Drag clips to move, drag clip edges to trim.\n"
                        "Ctrl+wheel zooms, wheel scrolls. S splits at the playhead.")

    # --------------------------------------------------------------- model
    def set_project(self, p):
        self.p = p
        self.refresh()

    def refresh(self):
        self._graded = {c["id"]: not G.grade_is_identity(c["grade"]) for c in self.p["clips"] if c["type"] == "video"}
        self.update()

    def set_playhead(self, t, follow=False):
        self.t = t
        if follow:
            w = (self.width() - GUTTER) / self.pps
            if t < self.scroll or t > self.scroll + w * 0.92:
                self.scroll = max(0.0, t - w * 0.1)
        self.update()

    def select(self, cid):
        self.sel = cid
        self.update()

    def selected_clip(self):
        return next((c for c in self.p["clips"] if c["id"] == self.sel), None)

    def zoom_fit(self):
        d = max(P.project_duration(self.p), 5.0)
        self.pps = max(4.0, (self.width() - GUTTER - 40) / d)
        self.scroll = 0.0
        self.update()

    def zoom(self, f, anchor_t=None):
        a = self.t if anchor_t is None else anchor_t
        x_off = (a - self.scroll) * self.pps
        self.pps = min(1200.0, max(4.0, self.pps * f))
        self.scroll = max(0.0, a - x_off / self.pps)
        self.update()

    # ------------------------------------------------------------ geometry
    def x_of(self, t):
        return GUTTER + (t - self.scroll) * self.pps

    def t_at(self, x):
        return self.scroll + (x - GUTTER) / self.pps

    def track_y(self, tr):
        y = RULER
        for k in P.TRACKS:
            if k == tr:
                return y
            y += TRACK_H[k]
        return y

    def track_at(self, y):
        yy = RULER
        for k in P.TRACKS:
            if yy <= y < yy + TRACK_H[k]:
                return k
            yy += TRACK_H[k]
        return None

    def clip_rect(self, c):
        y = self.track_y(c["track"])
        return QRectF(self.x_of(c["start"]), y + 3, max(2.0, P.clip_dur(c) * self.pps), TRACK_H[c["track"]] - 6)

    def hit(self, pos):
        tr = self.track_at(pos.y())
        if not tr or pos.x() < GUTTER:
            return None, None
        for c in reversed(P.clips_on(self.p, tr)):
            r = self.clip_rect(c)
            if r.left() - 2 <= pos.x() <= r.right() + 2:
                if abs(pos.x() - r.left()) <= EDGE:
                    return c, "trim_l"
                if abs(pos.x() - r.right()) <= EDGE:
                    return c, "trim_r"
                return c, "move"
        return None, None

    def _snap(self, t, ignore_id=None):
        if not self.snap:
            return t
        cands = [0.0, self.t]
        for c in self.p["clips"]:
            if c["id"] != ignore_id:
                cands += [c["start"], P.clip_end(c)]
        best = min(cands, key=lambda v: abs(v - t))
        return best if abs(best - t) * self.pps <= 9 else t

    # -------------------------------------------------------------- paint
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.BG0))
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        p.setFont(f)
        # lanes
        for i, tr in enumerate(P.TRACKS):
            y = self.track_y(tr)
            p.fillRect(QRectF(GUTTER, y, W - GUTTER, TRACK_H[tr]), QColor("#09090b" if i % 2 else "#0c0c0f"))
            p.setPen(QPen(QColor(T.BORDER), 1))
            p.drawLine(QPointF(0, y + TRACK_H[tr]), QPointF(W, y + TRACK_H[tr]))
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(8, y, GUTTER - 10, TRACK_H[tr]), T.align(Qt.AlignmentFlag.AlignVCenter), TRACK_NAMES[tr].split()[0])
        # ruler
        p.fillRect(QRectF(0, 0, W, RULER), QColor(T.BG1))
        steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800]
        step = next((s for s in steps if s * self.pps >= 80), steps[-1])
        t0 = math.floor(self.scroll / step) * step
        t = t0
        while self.x_of(t) < W:
            x = self.x_of(t)
            if x >= GUTTER - 1:
                p.setPen(QPen(QColor(255, 255, 255, 70), 1))
                p.drawLine(QPointF(x, RULER - 9), QPointF(x, RULER))
                p.setPen(QColor(T.MUTED))
                p.drawText(QPointF(x + 4, RULER - 11), timecode(t, self.p["fps"])[3:] if step >= 1 else "%.1fs" % t)
                p.setPen(QPen(QColor(255, 255, 255, 12), 1))
                p.drawLine(QPointF(x, RULER), QPointF(x, H))
            for k in range(1, 5):
                xm = x + self.pps * step * k / 5
                if xm >= GUTTER:
                    p.setPen(QPen(QColor(255, 255, 255, 40), 1))
                    p.drawLine(QPointF(xm, RULER - 4), QPointF(xm, RULER))
            t += step
        p.setPen(QPen(QColor(T.BORDER), 1))
        p.drawLine(QPointF(0, RULER), QPointF(W, RULER))
        # clips
        p.setClipRect(QRectF(GUTTER, RULER, W - GUTTER, H - RULER))
        for c in self.p["clips"]:
            r = self.clip_rect(c)
            if r.right() < GUTTER or r.left() > W:
                continue
            base = {"V1": T.CLIP_V, "V2": T.CLIP_V2, "A1": T.CLIP_A, "A2": T.CLIP_A}[c["track"]]
            if c["type"] == "text":
                base = T.CLIP_T
            col = QColor(base)
            sel = c["id"] == self.sel
            if sel:
                col = col.lighter(135)
            p.setPen(QPen(QColor("#ffffff") if sel else QColor(255, 255, 255, 38), 1.6 if sel else 1))
            p.setBrush(col)
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.TEXT))
            label = c.get("name", "")
            if c.get("speed", 1.0) != 1.0:
                label += "  %gx" % c["speed"]
            if c.get("mute"):
                label += "  (muted)"
            p.drawText(r.adjusted(8, 5, -6, 0), T.align(Qt.AlignmentFlag.AlignTop, Qt.AlignmentFlag.AlignLeft),
                       p.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, int(r.width() - 14)))
            if self._graded.get(c["id"]):
                for i, cc in enumerate(("#ff6b6b", "#6bff95", "#6b9bff")):
                    p.setBrush(QColor(cc))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawRoundedRect(QRectF(r.left() + 8 + i * 8, r.bottom() - 9, 6, 3), 1.5, 1.5)
            fi, fo = c.get("fade_in", 0) * self.pps, c.get("fade_out", 0) * self.pps
            p.setPen(QPen(QColor(255, 255, 255, 110), 1))
            if fi > 2:
                p.drawLine(QPointF(r.left(), r.bottom()), QPointF(r.left() + fi, r.top() + 2))
            if fo > 2:
                p.drawLine(QPointF(r.right(), r.bottom()), QPointF(r.right() - fo, r.top() + 2))
        if self.drop_hint:
            tr, t = self.drop_hint
            p.setPen(QPen(QColor(255, 255, 255, 160), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.x_of(t), self.track_y(tr) + 3, 120, TRACK_H[tr] - 6), 6, 6)
        p.setClipping(False)
        # playhead
        x = self.x_of(self.t)
        if GUTTER <= x <= W:
            p.setPen(QPen(QColor("#ffffff"), 1.4))
            p.drawLine(QPointF(x, 0), QPointF(x, H))
            p.setBrush(QColor("#ffffff"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 10)]))

    # --------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        pos = e.position()
        self.setFocus()
        if e.button() == Qt.MouseButton.MiddleButton:
            self.mode, self.drag = "pan", (pos.x(), self.scroll)
            return
        if pos.y() < RULER and pos.x() >= GUTTER:
            self.mode = "scrub"
            self.seek.emit(max(0.0, self._snap(self.t_at(pos.x()))))
            return
        c, part = self.hit(pos)
        if c is None:
            self.sel = None
            self.selected.emit(None)
            if pos.x() >= GUTTER:
                self.mode = "scrub"
                self.seek.emit(max(0.0, self.t_at(pos.x())))
            self.update()
            return
        self.sel = c["id"]
        self.selected.emit(c)
        self.mode = part
        self.drag = {"c": c, "start": c["start"], "in": c["in"], "out": c["out"], "track": c["track"],
                     "grab": self.t_at(pos.x()) - c["start"], "moved": False}
        self.update()

    def _limits(self, c):
        prev_end, next_start = 0.0, float("inf")
        for o in P.clips_on(self.p, c["track"]):
            if o["id"] == c["id"]:
                continue
            if P.clip_end(o) <= c["start"] + 1e-6:
                prev_end = max(prev_end, P.clip_end(o))
            elif o["start"] >= P.clip_end(c) - 1e-6:
                next_start = min(next_start, o["start"])
        return prev_end, next_start

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.mode == "pan":
            self.scroll = max(0.0, self.drag[1] - (pos.x() - self.drag[0]) / self.pps)
            self.update()
            return
        if self.mode == "scrub":
            self.seek.emit(max(0.0, self._snap(self.t_at(pos.x()))))
            return
        if not self.mode:
            c, part = self.hit(pos)
            self.setCursor(Qt.CursorShape.SizeHorCursor if part in ("trim_l", "trim_r") else
                           Qt.CursorShape.OpenHandCursor if part == "move" else Qt.CursorShape.ArrowCursor)
            return
        d = self.drag
        if not d:
            return
        c = d["c"]
        tm = self.t_at(pos.x())
        sp = c.get("speed", 1.0)
        d["moved"] = True
        if self.mode == "move":
            ns = max(0.0, tm - d["grab"])
            dur = P.clip_dur(c)
            a, b = self._snap(ns, c["id"]), self._snap(ns + dur, c["id"]) - dur
            ns = a if abs(a - ns) <= abs(b - ns) else b
            c["start"] = max(0.0, ns)
            tr = self.track_at(pos.y())
            if tr and (tr.startswith("A") == c["track"].startswith("A")) and \
                    (c["type"] != "audio" or tr.startswith("A")):
                c["track"] = tr
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self.mode == "trim_l":
            end = P.clip_end(c)
            prev_end, _ = self._limits(c)
            ns = max(prev_end, self._snap(tm, c["id"]))
            ns = min(ns, end - MIN_DUR)
            delta = ns - c["start"]
            new_in = c["in"] + delta * sp
            if new_in < 0 and c["type"] != "text":
                ns, new_in = c["start"] - c["in"] / sp, 0.0
                ns = max(ns, prev_end)
                new_in = c["in"] + (ns - c["start"]) * sp
            c["in"], c["start"] = max(0.0, new_in), ns
        elif self.mode == "trim_r":
            _, next_start = self._limits(c)
            ne = min(next_start, max(c["start"] + MIN_DUR, self._snap(tm, c["id"])))
            new_out = c["in"] + (ne - c["start"]) * sp
            m = P.media_by_id(self.p, c.get("media"))
            if m and not m["still"] and c["type"] != "text":
                new_out = min(new_out, m["duration"])
            c["out"] = max(c["in"] + MIN_DUR * sp, new_out)
        self.update()

    def mouseReleaseEvent(self, e):
        mode, d = self.mode, self.drag
        self.mode, self.drag = None, None
        if mode in ("scrub", "pan") or not d:
            return
        c = d["c"]
        if mode == "move":
            clash = any(o["id"] != c["id"] and o["start"] < P.clip_end(c) - 1e-6 and P.clip_end(o) > c["start"] + 1e-6
                        for o in P.clips_on(self.p, c["track"]))
            if clash:  # cancel: put it back
                c["start"], c["track"] = d["start"], d["track"]
                d["moved"] = False
        if d["moved"]:
            self.edited.emit({"move": "Move clip", "trim_l": "Trim start", "trim_r": "Trim end"}[mode])
            self.refresh()
        self.update()

    def wheelEvent(self, e):
        dy, dx = e.angleDelta().y(), e.angleDelta().x()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.18 if dy > 0 else 1 / 1.18, self.t_at(e.position().x()))
        else:
            self.scroll = max(0.0, self.scroll - (dx or dy) / 120.0 * 60.0 / self.pps)
            self.update()

    # ---------------------------------------------------------------- drops
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasUrls() or (md.hasText() and md.text().startswith("umbra-media:")):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        tr = self.track_at(e.position().y())
        self.drop_hint = (tr, max(0.0, self.t_at(e.position().x()))) if tr else None
        self.update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.drop_hint = None
        self.update()

    def dropEvent(self, e):
        self.drop_hint = None
        tr = self.track_at(e.position().y()) or "V1"
        t = max(0.0, self._snap(self.t_at(e.position().x())))
        md = e.mimeData()
        if md.hasText() and md.text().startswith("umbra-media:"):
            self.dropMedia.emit(md.text().split(":", 1)[1], tr, t)
        elif md.hasUrls():
            self.dropFiles.emit([u.toLocalFile() for u in md.urls() if u.isLocalFile()], tr, t)
        e.acceptProposedAction()
        self.update()
