"""Inspector, media bin and deliver (export) panels."""
import os
import time

from PyQt6.QtCore import QMimeData, QSize, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QVBoxLayout,
                             QWidget)

from . import frames
from . import project as P
from . import render as R
from . import theme as T
from .widgets import ParamSlider


# ---------------------------------------------------------------- inspector
class Inspector(QWidget):
    changed = pyqtSignal()
    committed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 12)
        self.lay.setSpacing(9)
        self.set_clip(None, None)

    def _clear(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _s(self, label, lo, hi, d, key, dec=2, tip=""):
        c = self.clip
        s = ParamSlider(label, lo, hi, lambda: c[key], lambda v: c.__setitem__(key, v), d, dec, tip)
        s.changed.connect(self.changed.emit)
        s.released.connect(self.committed.emit)
        self.lay.addWidget(s)

    def set_clip(self, clip, project):
        self.clip = clip
        self._clear()
        if clip is None:
            t = QLabel("Select a clip on the timeline to edit its properties.\n\nTip: press F1 any time for help.")
            t.setObjectName("muted")
            t.setWordWrap(True)
            self.lay.addWidget(t)
            self.lay.addStretch(1)
            return
        name = QLabel(clip.get("name", "Clip"))
        name.setObjectName("title")
        self.lay.addWidget(name)
        if clip["type"] == "text":
            self._text(clip)
        else:
            sp = QComboBox()
            sp.setEditable(True)
            sp.addItems(["0.25", "0.5", "0.75", "1", "1.5", "2", "4", "8"])
            sp.setCurrentText("%g" % clip["speed"])
            sp.setToolTip("Playback speed (0.1 - 8). Audio is pitch-corrected.")
            sp.lineEdit().editingFinished.connect(lambda: self._speed(sp))
            sp.activated.connect(lambda _: self._speed(sp))
            row = QHBoxLayout()
            lab = QLabel("Speed")
            lab.setObjectName("muted")
            lab.setFixedWidth(88)
            row.addWidget(lab)
            row.addWidget(sp, 1)
            self.lay.addLayout(row)
            m = P.media_by_id(project, clip["media"]) if project else None
            if not m or m["has_audio"]:
                self._s("Volume", 0, 2, 1.0, "volume", 2, "1.0 = original level")
                mute = QCheckBox("Mute this clip's audio")
                mute.setChecked(clip.get("mute", False))
                mute.toggled.connect(lambda v: (clip.__setitem__("mute", v), self.changed.emit(), self.committed.emit()))
                self.lay.addWidget(mute)
            if clip["track"] == "V2":
                self._s("Opacity", 0, 1, 1.0, "opacity", 2, "How much this overlay covers the picture below")
            if clip["type"] == "video":
                fit = QComboBox()
                fit.addItems(["Fit (letterbox)", "Fill (crop)"])
                fit.setCurrentIndex(1 if clip.get("fit") == "fill" else 0)
                fit.currentIndexChanged.connect(lambda i: (clip.__setitem__("fit", "fill" if i else "fit"),
                                                           self.changed.emit(), self.committed.emit()))
                row = QHBoxLayout()
                lab = QLabel("Frame")
                lab.setObjectName("muted")
                lab.setFixedWidth(88)
                row.addWidget(lab)
                row.addWidget(fit, 1)
                self.lay.addLayout(row)
        self._s("Fade in", 0, 5, 0.0, "fade_in", 2, "Seconds (to black on V1, to silence on audio)")
        self._s("Fade out", 0, 5, 0.0, "fade_out", 2, "Seconds")
        self.lay.addStretch(1)

    def _speed(self, combo):
        try:
            v = min(8.0, max(0.1, float(combo.currentText())))
        except ValueError:
            return
        if abs(v - self.clip["speed"]) > 1e-6:
            self.clip["speed"] = v
            self.changed.emit()
            self.committed.emit()

    def _text(self, clip):
        t = clip["text"]
        e = QLineEdit(t["text"])
        e.setPlaceholderText("Title text")
        e.textChanged.connect(lambda s: (t.__setitem__("text", s), self.changed.emit()))
        e.editingFinished.connect(self.committed.emit)
        self.lay.addWidget(e)
        for label, key, lo, hi, d in (("Size", "size", 0.02, 0.4, 0.09), ("Position X", "x", 0, 1, 0.5),
                                       ("Position Y", "y", 0, 1, 0.5)):
            s = ParamSlider(label, lo, hi, lambda k=key: t[k], lambda v, k=key: t.__setitem__(k, v), d, 2)
            s.changed.connect(self.changed.emit)
            s.released.connect(self.committed.emit)
            self.lay.addWidget(s)
        b = QPushButton("Text colour…")
        b.clicked.connect(lambda: self._pick_color(t))
        self.lay.addWidget(b)
        self.lay.addSpacing(4)
        sl = ParamSlider("Duration", 0.5, 30, lambda: clip["out"], lambda v: clip.__setitem__("out", v), 4.0, 1)
        sl.changed.connect(self.changed.emit)
        sl.released.connect(self.committed.emit)
        self.lay.addWidget(sl)

    def _pick_color(self, t):
        c = QColorDialog.getColor(QColor(t["color"]), self, "Text colour")
        if c.isValid():
            t["color"] = c.name()
            self.changed.emit()
            self.committed.emit()


# ---------------------------------------------------------------- media bin
class _Bin(QListWidget):
    filesDropped = pyqtSignal(list)

    def mimeData(self, items):
        md = QMimeData()
        if items:
            md.setText("umbra-media:" + items[0].data(Qt.ItemDataRole.UserRole))
        return md

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.filesDropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class MediaBin(QWidget):
    importRequested = pyqtSignal()
    filesDropped = pyqtSignal(list)
    addToTimeline = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        btn = QPushButton("Import media…")
        btn.setObjectName("primary")
        btn.setToolTip("Add video, audio or image files (Ctrl+I). You can also drag files in from your file manager.")
        btn.clicked.connect(self.importRequested.emit)
        self.list = _Bin()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(QSize(128, 72))
        self.list.setGridSize(QSize(144, 108))
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setWordWrap(True)
        self.list.setDragEnabled(True)
        self.list.setAcceptDrops(True)
        self.list.setToolTip("Double-click a clip to add it at the playhead, or drag it onto the timeline.")
        self.list.itemDoubleClicked.connect(lambda it: self.addToTimeline.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.list.filesDropped.connect(self.filesDropped.emit)
        hint = QLabel("Drop files here or press Ctrl+I")
        hint.setObjectName("muted")
        lay.addWidget(btn)
        lay.addWidget(self.list, 1)
        lay.addWidget(hint)

    def clear(self):
        self.list.clear()

    def add(self, m):
        pm = QPixmap(128, 72)
        pm.fill(QColor(T.BG2))
        if m["has_video"]:
            fr = frames.decode_frame(m["path"], min(1.0, m["duration"] / 3), 128, 72)
            if fr is not None:
                pm = QPixmap.fromImage(QImage(fr.tobytes(), 128, 72, 128 * 3, QImage.Format.Format_RGB888).copy())
        else:
            pm = T.icon("audio").pixmap(40, 40)
        d = m["duration"]
        it = QListWidgetItem(QIcon(pm), "%s\n%d:%02d" % (m["name"], d // 60, d % 60) if not m["still"] else m["name"])
        it.setData(Qt.ItemDataRole.UserRole, m["id"])
        it.setToolTip(m["path"])
        self.list.addItem(it)


# ----------------------------------------------------------------- deliver
class RenderWorker(QThread):
    progress = pyqtSignal(float)
    finished_ok = pyqtSignal(bool, str)

    def __init__(self, make_job):
        super().__init__()
        self.make_job, self.job, self.cancel = make_job, None, False

    def run(self):
        try:
            self.job = self.make_job()
        except (ValueError, OSError, KeyError) as e:
            self.finished_ok.emit(False, str(e))
            return
        ok, msg = R.run(self.job, self.progress.emit, lambda: self.cancel)
        if not ok:
            self.job.cleanup()
        self.finished_ok.emit(ok, msg)


SIZES = [("Same as project", None), ("4K UHD  3840×2160", (3840, 2160)), ("1440p  2560×1440", (2560, 1440)),
         ("1080p  1920×1080", (1920, 1080)), ("720p  1280×720", (1280, 720))]


class DeliverPanel(QWidget):
    renderRequested = pyqtSignal(dict)
    cancelRequested = pyqtSignal()

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)
        t = QLabel("Render")
        t.setObjectName("title")
        lay.addWidget(t)
        form = QFormLayout()
        form.setSpacing(9)
        self.preset = QComboBox()
        for k in R.available_presets():
            self.preset.addItem(R.PRESETS[k][0], k)
        self.preset.setToolTip("Highest quality options first. HEVC 10-bit is the best choice for sharing.")
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        self.preset.currentIndexChanged.connect(self._note)
        self.size = QComboBox()
        for n, v in SIZES:
            self.size.addItem(n, v)
        self.fps = QComboBox()
        self.fps.addItem("Same as project", None)
        for f in (24, 25, 30, 50, 60):
            self.fps.addItem("%d fps" % f, float(f))
        self.lutq = QComboBox()
        self.lutq.addItem("Maximum  (129³ LUT)", 129)
        self.lutq.addItem("High  (65³ LUT)", 65)
        self.lutq.setToolTip("Accuracy of the baked colour lookup. 'Maximum' is slower to prepare but is the most exact.")
        self.norm = QCheckBox("Normalise loudness (-16 LUFS)")
        self.path = QLineEdit()
        self.path.setPlaceholderText("Choose where to save…")
        br = QPushButton("Browse…")
        br.clicked.connect(self._browse)
        prow = QHBoxLayout()
        prow.addWidget(self.path, 1)
        prow.addWidget(br)
        form.addRow("Format", self.preset)
        form.addRow("", self.note)
        form.addRow("Resolution", self.size)
        form.addRow("Frame rate", self.fps)
        form.addRow("Colour accuracy", self.lutq)
        form.addRow("", self.norm)
        form.addRow("Save to", prow)
        lay.addLayout(form)
        self.go = QPushButton("Render")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self._go)
        self.stop = QPushButton("Cancel")
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self.cancelRequested.emit)
        row = QHBoxLayout()
        row.addWidget(self.go, 1)
        row.addWidget(self.stop)
        lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.status = QLabel("Everything is graded and composited in 16-bit, then converted once at the end.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        lay.addWidget(self.bar)
        lay.addWidget(self.status)
        lay.addStretch(1)
        self._t0 = 0.0
        self._note()

    def _note(self):
        k = self.preset.currentData()
        if k:
            self.note.setText(R.PRESETS[k][6])

    def _browse(self):
        k = self.preset.currentData()
        if not k:
            return
        cont = R.PRESETS[k][1]
        if cont == "tiff":
            d = QFileDialog.getExistingDirectory(self, "Choose a folder for the TIFF sequence")
            if d:
                self.path.setText(d)
            return
        f, _ = QFileDialog.getSaveFileName(self, "Render to", "", "%s (*.%s)" % (cont.upper(), cont))
        if f:
            self.path.setText(f if f.lower().endswith("." + cont) else f + "." + cont)

    def _go(self):
        k = self.preset.currentData()
        if not k:
            self.status.setText("No supported encoder found. Install ffmpeg.")
            return
        if not self.path.text().strip():
            self._browse()
            if not self.path.text().strip():
                return
        self.renderRequested.emit({"preset": k, "out": self.path.text().strip(), "size": self.size.currentData(),
                                   "fps": self.fps.currentData(), "lut": self.lutq.currentData(),
                                   "norm": self.norm.isChecked()})

    def running(self, on):
        self.go.setEnabled(not on)
        self.stop.setEnabled(on)
        if on:
            self._t0 = time.time()
            self.bar.setValue(0)

    def set_progress(self, f):
        self.bar.setValue(int(f * 1000))
        el = time.time() - self._t0
        if f > 0.02:
            rem = el / f * (1 - f)
            self.status.setText("Rendering… %d%%   about %d:%02d left" % (f * 100, rem // 60, rem % 60))

    def done(self, ok, msg):
        self.running(False)
        self.status.setText("Finished. " + msg if ok else "Stopped: " + msg)
        if ok:
            self.bar.setValue(1000)
