"""Help window, command palette, project settings and About dialog."""
import re

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QPushButton, QSpinBox, QTextBrowser, QVBoxLayout)

from . import __version__
from . import helpdata as H
from . import project as P
from . import theme as T


def _plain(i):
    t, html = H.TOPICS[i]
    h = html if html is not None else H.shortcuts_html()
    return re.sub(r"<[^>]+>", " ", h).lower()


class HelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Umbra Studio Help")
        self.resize(940, 640)
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search help…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.topics = QListWidget()
        self.topics.setFixedWidth(210)
        for t, _ in H.TOPICS:
            self.topics.addItem(re.sub(r"&amp;", "&", t))
        self.topics.currentRowChanged.connect(self._show)
        left.addWidget(self.search)
        left.addWidget(self.topics, 1)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.setStyleSheet("QTextBrowser{padding:18px;}")
        lay.addLayout(left)
        lay.addWidget(self.view, 1)
        self.text = [_plain(i) for i in range(len(H.TOPICS))]
        self.topics.setCurrentRow(0)

    def _show(self, i):
        if i >= 0:
            self.view.setHtml(H.topic_html(i))

    def _filter(self, q):
        q = q.strip().lower()
        first = -1
        for i in range(self.topics.count()):
            hit = not q or q in self.text[i] or q in self.topics.item(i).text().lower()
            self.topics.item(i).setHidden(not hit)
            if hit and first < 0:
                first = i
        if first >= 0 and self.topics.currentItem() and self.topics.currentItem().isHidden():
            self.topics.setCurrentRow(first)

    def open_topic(self, name):
        self.show()
        self.raise_()
        for i, (t, _) in enumerate(H.TOPICS):
            if t.lower().startswith(name.lower()):
                self.search.clear()
                self.topics.setCurrentRow(i)
                break


class CommandPalette(QDialog):
    """Ctrl+K: type what you want to do."""

    def __init__(self, parent, commands):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setMinimumWidth(520)
        self.commands = commands          # list of (label, callable)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Type a command…  (try: help, split, grade, render)")
        self.list = QListWidget()
        self.list.setMinimumHeight(280)
        lay.addWidget(self.edit)
        lay.addWidget(self.list)
        self.edit.textChanged.connect(self._fill)
        self.edit.installEventFilter(self)
        self.list.itemActivated.connect(lambda _: self._run())
        self.list.itemClicked.connect(lambda _: self._run())
        self.setStyleSheet("QDialog{border:1px solid #2a2a30;border-radius:12px;background:#0b0b0d;}")

    def popup(self):
        self.edit.clear()
        self._fill("")
        g = self.parent().geometry()
        self.move(g.center().x() - self.width() // 2, g.top() + 90)
        self.show()
        self.edit.setFocus()

    def _fill(self, q):
        q = q.strip().lower()
        self.list.clear()
        words = q.split()
        shown = 0
        for label, fn in self.commands:
            low = label.lower()
            if all(w in low for w in words):
                self.list.addItem(label)
                self.list.item(self.list.count() - 1).setData(Qt.ItemDataRole.UserRole, fn)
                shown += 1
                if shown >= 60:
                    break
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() == QEvent.Type.KeyPress:
            k = ev.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                r = self.list.currentRow() + (1 if k == Qt.Key.Key_Down else -1)
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._run()
                return True
            if k == Qt.Key.Key_Escape:
                self.close()
                return True
        return super().eventFilter(obj, ev)

    def _run(self):
        it = self.list.currentItem()
        if it:
            fn = it.data(Qt.ItemDataRole.UserRole)
            self.close()
            fn()


class ProjectSettings(QDialog):
    def __init__(self, parent, p):
        super().__init__(parent)
        self.setWindowTitle("Project settings")
        self.p = p
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.preset = QComboBox()
        for name, wh in (("Custom", None), ("1080p  1920×1080", (1920, 1080)), ("4K UHD  3840×2160", (3840, 2160)),
                         ("1440p  2560×1440", (2560, 1440)), ("720p  1280×720", (1280, 720)),
                         ("Vertical 1080×1920", (1080, 1920)), ("Square 1080×1080", (1080, 1080)),
                         ("Cinema 2K scope  2048×858", (2048, 858))):
            self.preset.addItem(name, wh)
        self.w, self.h = QSpinBox(), QSpinBox()
        for s, v in ((self.w, p["width"]), (self.h, p["height"])):
            s.setRange(64, 8192)
            s.setSingleStep(2)
            s.setValue(v)
        self.fps = QComboBox()
        for f in P.FPS_CHOICES:
            self.fps.addItem("%g fps" % f, f)
        self.fps.setCurrentIndex(min(range(len(P.FPS_CHOICES)), key=lambda i: abs(P.FPS_CHOICES[i] - p["fps"])))
        self.preset.currentIndexChanged.connect(self._preset)
        form.addRow("Preset", self.preset)
        form.addRow("Width", self.w)
        form.addRow("Height", self.h)
        form.addRow("Frame rate", self.fps)
        lay.addLayout(form)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel, ok = QPushButton("Cancel"), QPushButton("Apply")
        ok.setObjectName("primary")
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)

    def _preset(self, i):
        wh = self.preset.itemData(i)
        if wh:
            self.w.setValue(wh[0])
            self.h.setValue(wh[1])

    def values(self):
        return self.w.value() - self.w.value() % 2, self.h.value() - self.h.value() % 2, float(self.fps.currentData())


class About(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Umbra Studio")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(30, 26, 30, 22)
        lay.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(QPixmap(T.ICON_DIR + "/umbra-studio.png").scaled(
            96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name = QLabel("Umbra Studio")
        name.setObjectName("title")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        txt = QLabel("Version %s\nA private, offline video editor with a deep colour engine.\n"
                     "No accounts. No telemetry. Nothing ever leaves this computer.\n\n"
                     "Powered by FFmpeg, Qt, NumPy and Pillow." % __version__)
        txt.setObjectName("muted")
        txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ok = QPushButton("Close")
        ok.clicked.connect(self.accept)
        for w in (ic, name, txt, ok):
            lay.addWidget(w)
