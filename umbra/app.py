"""Umbra Studio main window."""
import copy
import json
import os
import sys

from PyQt6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QFont, QFontMetricsF, QImage, QKeySequence, QPainter, QPalette, QPen, QIcon
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMenu,
                             QMessageBox, QSizePolicy, QSplitter, QTabWidget, QToolBar, QToolButton, QVBoxLayout,
                             QWidget)

from . import APP_NAME, __version__
from . import frames
from . import grade as G
from . import looks
from . import project as P
from . import render as R
from . import theme as T
from .colorpanel import ColorPanel
from .dialogs import About, CommandPalette, HelpDialog, ProjectSettings
from .panels import DeliverPanel, Inspector, MediaBin, RenderWorker
from .timeline import Timeline, timecode
from .widgets import ScopeView

MEDIA_FILTER = ("Media (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.mts *.m2ts *.mxf *.ts *.mp3 *.wav *.flac *.m4a *.aac "
                "*.ogg *.opus *.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All files (*)")


def autosave_path():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    d = os.path.join(base, "umbra-studio")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "autosave.umbra")


# ----------------------------------------------------------------- preview
class PreviewView(QWidget):
    def __init__(self):
        super().__init__()
        self.arr = self.orig = None
        self._buf = self._buf2 = None
        self.texts, self.aspect, self.empty = [], 16 / 9, True
        self.setMinimumSize(320, 180)

    def set_frame(self, arr, texts):
        orig = None
        if isinstance(arr, tuple):
            arr, orig = arr
        self.arr, self.orig, self.texts = arr, orig, texts
        self.update()

    @staticmethod
    def _img(arr):
        h, w = arr.shape[:2]
        buf = arr.tobytes()
        return QImage(buf, w, h, w * 3, QImage.Format.Format_RGB888), buf

    def _rect(self):
        pad = 14
        aw, ah = self.width() - 2 * pad, self.height() - 2 * pad
        ar = self.arr.shape[1] / self.arr.shape[0] if self.arr is not None else self.aspect
        rw, rh = (ah * ar, ah) if aw / max(ah, 1) > ar else (aw, aw / ar)
        return QRectF((self.width() - rw) / 2, (self.height() - rh) / 2, rw, rh)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#030304"))
        r = self._rect()
        p.fillRect(r, QColor("#000"))
        if self.arr is not None:
            img, self._buf = self._img(self.arr)
            if self.orig is not None:
                img2, self._buf2 = self._img(self.orig)
                mid = r.center().x()
                p.save()
                p.setClipRect(QRectF(r.left(), r.top(), mid - r.left(), r.height()))
                p.drawImage(r, img2)
                p.restore()
                p.save()
                p.setClipRect(QRectF(mid, r.top(), r.right() - mid, r.height()))
                p.drawImage(r, img)
                p.restore()
                p.setPen(QPen(QColor("#fff"), 1.5))
                p.drawLine(QPointF(mid, r.top()), QPointF(mid, r.bottom()))
                f = QFont(self.font())
                f.setPointSizeF(8.5)
                p.setFont(f)
                p.setPen(QColor(255, 255, 255, 200))
                p.drawText(r.adjusted(10, 8, 0, 0), T.align(Qt.AlignmentFlag.AlignTop, Qt.AlignmentFlag.AlignLeft), "BEFORE")
                p.drawText(r.adjusted(0, 8, -10, 0), T.align(Qt.AlignmentFlag.AlignTop, Qt.AlignmentFlag.AlignRight), "AFTER")
            else:
                p.drawImage(r, img)
            for text, size, color, fx, fy, alpha in self.texts:
                if alpha <= 0 or not text:
                    continue
                f = QFont(self.font())
                f.setBold(True)
                f.setPixelSize(max(8, int(size * r.height())))
                p.setFont(f)
                fm = QFontMetricsF(f)
                tw, th = fm.horizontalAdvance(text), fm.height()
                x = r.left() + (r.width() - tw) * fx
                y = r.top() + (r.height() - th) * fy + fm.ascent()
                p.setOpacity(alpha)
                p.setPen(QColor(0, 0, 0, 150))
                p.drawText(int(x + 2), int(y + 2), text)
                p.setPen(QColor(color))
                p.drawText(int(x), int(y), text)
                p.setOpacity(1.0)
        if self.empty:
            p.setPen(QColor(T.MUTED))
            f = QFont(self.font())
            f.setPointSizeF(11)
            p.setFont(f)
            p.drawText(r, T.align(Qt.AlignmentFlag.AlignCenter),
                       "Drop video, audio or images here\nor press Ctrl+I to import\n\nF1 opens Help")
        p.setPen(QPen(QColor(T.BORDER2), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 2, 2)


# ------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.p = P.new_project()
        self.path, self.dirty = None, False
        self.t, self.playing, self.compare_on = 0.0, False, False
        self.hist, self.hi = [], -1
        self.grade_buf, self.worker, self._skip = None, None, 0
        self.a = {}
        self.player = frames.PlayerThread()
        self.player.frameReady.connect(self._frame)
        self.player.reachedEnd.connect(self._ended)
        self.help_win = None
        self._push_timer = QTimer(self)
        self._push_timer.setSingleShot(True)
        self._push_timer.timeout.connect(self._do_push)
        self._autosave = QTimer(self)
        self._autosave.timeout.connect(self._do_autosave)
        self._autosave.start(60000)
        self.setAcceptDrops(True)
        self.resize(1480, 900)
        self._actions()
        self._ui()
        self._menus()
        self.cmd_palette = CommandPalette(self, self._commands())
        self.timeline.set_project(self.p)
        self.commit("New project")
        self._set_dirty(False)
        self._sync_all()
        self.player.start()
        self.workspace(0)
        st = QSettings("UmbraStudio", "UmbraStudio")
        g = st.value("geometry")
        if g:
            self.restoreGeometry(g)
        if path and os.path.exists(path):
            self.open_project(path)
        self.statusBar().showMessage("Welcome. Press F1 for help, Ctrl+K for the command palette.", 8000)

    # ------------------------------------------------------------- actions
    def act(self, key, text, icon=None, sc=None, slot=None, tip="", checkable=False):
        a = QAction(text, self)
        if icon:
            a.setIcon(T.icon(icon))
        if sc:
            a.setShortcut(QKeySequence(sc))
        a.setToolTip(text + ("  (%s)" % sc if sc else "") + ("\n" + tip if tip else ""))
        a.setCheckable(checkable)
        if slot and not checkable:
            a.triggered.connect(lambda checked=False, s=slot: s())
        elif slot:
            a.toggled.connect(slot)
        self.addAction(a)
        self.a[key] = a
        return a

    def _actions(self):
        A = self.act
        A("new", "New project", "new", "Ctrl+N", self.new_project)
        A("open", "Open project", "folder", "Ctrl+O", self.open_dialog)
        A("save", "Save", "save", "Ctrl+S", self.save_project)
        A("saveas", "Save as…", None, "Ctrl+Shift+S", self.save_as)
        A("import", "Import media", "import", "Ctrl+I", self.import_dialog, "Add video, audio or image files")
        A("undo", "Undo", "undo", "Ctrl+Z", self.undo)
        A("redo", "Redo", "redo", "Ctrl+Shift+Z", self.redo)
        A("redo2", "Redo", None, "Ctrl+Y", self.redo)
        A("split", "Split at playhead", "split", "S", self.split_at_playhead, "Cut the selected clip in two")
        A("delete", "Delete clip", "delete", "Delete", self.delete_clip)
        A("ripple", "Ripple delete", None, "Shift+Delete", lambda: self.delete_clip(True), "Delete and close the gap")
        A("dup", "Duplicate clip", None, "Ctrl+D", self.duplicate_clip)
        A("title", "Add title", "text", "T", self.add_title, "Add a text title on V2 at the playhead")
        A("snap", "Snapping", "snap", "N", self._snap, "Clips snap to each other and the playhead", True)
        self.a["snap"].setChecked(True)
        A("zin", "Zoom in", "zoom_in", "Ctrl+=", lambda: self.timeline.zoom(1.4))
        A("zout", "Zoom out", "zoom_out", "Ctrl+-", lambda: self.timeline.zoom(1 / 1.4))
        A("zfit", "Fit timeline", "fit", "Shift+Z", self.timeline_fit)
        A("play", "Play / pause", "play", "Space", self.toggle_play)
        A("prev", "Previous frame", "prev", "Left", lambda: self.step(-1))
        A("next", "Next frame", "next", "Right", lambda: self.step(1))
        A("back1", "Back 1 second", None, "Shift+Left", lambda: self.step(-self.p["fps"]))
        A("fwd1", "Forward 1 second", None, "Shift+Right", lambda: self.step(self.p["fps"]))
        A("home", "Go to start", None, "Home", lambda: self.seek(0.0))
        A("end", "Go to end", None, "End", lambda: self.seek(P.project_duration(self.p)))
        A("compare", "Before / after", "compare", "\\", self._compare, "Split view: original vs graded", True)
        A("auto", "Auto balance", "auto", "Ctrl+B", lambda: self.color_action("auto"))
        A("copyg", "Copy grade", None, "Ctrl+Alt+C", lambda: self.color_action("copy"))
        A("pasteg", "Paste grade", None, "Ctrl+Alt+V", lambda: self.color_action("paste"))
        A("resetg", "Reset grade", "reset", None, lambda: self.color_action("reset"))
        A("exportlut", "Export grade as .cube LUT…", "lut", None, lambda: self.color_action("exportlut"))
        A("ws1", "Edit workspace", None, "1", lambda: self.workspace(0))
        A("ws2", "Color workspace", None, "2", lambda: self.workspace(1))
        A("ws3", "Export workspace", None, "3", lambda: self.workspace(2))
        A("export", "Export / render", "render", "Ctrl+E", lambda: self.workspace(2))
        A("settings", "Project settings…", "settings", None, self.project_settings)
        A("help", "Help", "help_", "F1", self.show_help, "Manual, shortcuts and tips")
        A("shortcuts", "Keyboard shortcuts", None, None, lambda: self.show_help("Keyboard"))
        A("palette", "Command palette", "search", "Ctrl+K", self.show_palette, "Type what you want to do")
        A("about", "About Umbra Studio", None, None, lambda: About(self).exec())
        A("recover", "Recover autosave", None, None, self.recover)
        A("quit", "Quit", None, "Ctrl+Q", self.close)

    # ------------------------------------------------------------------ ui
    def _ui(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(tb)
        for k in ("new", "open", "save", None, "import", None, "undo", "redo", None, "split", "delete", "title", None,
                  "auto", "compare"):
            tb.addAction(self.a[k]) if k else tb.addSeparator()
        sp = QWidget()
        sp.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(sp)
        self.ws_btns = []
        for i, (name, key) in enumerate((("Edit", "ws1"), ("Color", "ws2"), ("Export", "ws3"))):
            b = QToolButton()
            b.setText(name)
            b.setCheckable(True)
            b.setToolTip(self.a[key].toolTip())
            b.setMinimumWidth(62)
            b.clicked.connect(lambda _=False, n=i: self.workspace(n))
            self.ws_btns.append(b)
            tb.addWidget(b)
        tb.addSeparator()
        hb = QToolButton()
        hb.setDefaultAction(self.a["help"])
        hb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        hb.setText("Help")
        tb.addWidget(hb)

        # left: media + scopes
        self.bin = MediaBin()
        self.bin.importRequested.connect(self.import_dialog)
        self.bin.filesDropped.connect(lambda fs: self.import_files(fs))
        self.bin.addToTimeline.connect(lambda mid: self.add_media_clip(mid))
        self.scopes = ScopeView()
        self.left = QTabWidget()
        self.left.setDocumentMode(True)
        self.left.addTab(self.bin, "Media")
        self.left.addTab(self.scopes, "Scopes")
        # centre: preview + transport
        self.preview = PreviewView()
        self.tc = QLabel("00:00:00  /  00:00:00")
        self.tc.setObjectName("title")
        self.quality = QComboBox()
        for n, h in (("Preview 360p", 360), ("Preview 540p", 540), ("Preview 720p", 720)):
            self.quality.addItem(n, h)
        self.quality.setCurrentIndex(1)
        self.quality.setToolTip("Lower this if playback is choppy. Rendering is never affected.")
        self.quality.currentIndexChanged.connect(self._quality)
        tr = QHBoxLayout()
        tr.setContentsMargins(12, 4, 12, 8)
        for k in ("prev", "play", "next"):
            b = QToolButton()
            b.setDefaultAction(self.a[k])
            b.setIconSize(QSize(22, 22))
            tr.addWidget(b)
            if k == "play":
                self.play_btn = b
        tr.addSpacing(14)
        tr.addWidget(self.tc)
        tr.addStretch(1)
        cb = QToolButton()
        cb.setDefaultAction(self.a["compare"])
        cb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        cb.setText("Compare")
        tr.addWidget(cb)
        tr.addWidget(self.quality)
        centre = QWidget()
        cl = QVBoxLayout(centre)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.preview, 1)
        cl.addLayout(tr)
        # right: inspector / colour / export
        self.inspector = Inspector()
        self.inspector.changed.connect(self._inspector_live)
        self.inspector.committed.connect(self._inspector_done)
        self.color = ColorPanel()
        self.color.changed.connect(self._color_live)
        self.color.committed.connect(lambda: self.commit("Color grade"))
        self.color.structure.connect(self._color_structure)
        self.color.action.connect(self.color_action)
        self.deliver = DeliverPanel()
        self.deliver.renderRequested.connect(self.start_render)
        self.deliver.cancelRequested.connect(self.cancel_render)
        self.right = QTabWidget()
        self.right.setDocumentMode(True)
        self.right.addTab(self.inspector, "Inspector")
        self.right.addTab(self.color, "Color")
        self.right.addTab(self.deliver, "Export")
        self.top = QSplitter(Qt.Orientation.Horizontal)
        for w in (self.left, centre, self.right):
            self.top.addWidget(w)
        self.top.setStretchFactor(1, 1)
        self.top.setChildrenCollapsible(False)
        # bottom: timeline with its own toolbar
        self.timeline = Timeline()
        self.timeline.seek.connect(self.seek)
        self.timeline.selected.connect(self.on_select)
        self.timeline.edited.connect(self._timeline_edited)
        self.timeline.dropMedia.connect(lambda mid, tr_, t: self.add_media_clip(mid, tr_, t))
        self.timeline.dropFiles.connect(lambda fs, tr_, t: self.import_files(fs, place=(tr_, t)))
        ttb = QToolBar()
        ttb.setIconSize(QSize(18, 18))
        for k in ("split", "delete", "title", "snap"):
            ttb.addAction(self.a[k])
        s2 = QWidget()
        s2.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        ttb.addWidget(s2)
        for k in ("zout", "zin", "zfit"):
            ttb.addAction(self.a[k])
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(ttb)
        bl.addWidget(self.timeline, 1)
        self.vsplit = QSplitter(Qt.Orientation.Vertical)
        self.vsplit.addWidget(self.top)
        self.vsplit.addWidget(bottom)
        self.vsplit.setStretchFactor(0, 1)
        self.vsplit.setSizes([600, 290])
        self.vsplit.setChildrenCollapsible(False)
        self.setCentralWidget(self.vsplit)
        self.statusBar().setSizeGripEnabled(False)

    def _menus(self):
        mb = self.menuBar()
        A = self.a

        def menu(title, keys):
            m = mb.addMenu(title)
            for k in keys:
                m.addSeparator() if k is None else m.addAction(A[k])
            return m
        menu("&File", ["new", "open", "recover", None, "save", "saveas", None, "import", "export", None, "settings",
                       None, "quit"])
        menu("&Edit", ["undo", "redo", None, "split", "delete", "ripple", "dup", "title", None, "snap"])
        cm = menu("&Color", ["auto", "copyg", "pasteg", "resetg", None, "exportlut"])
        lm = cm.addMenu("Apply look")
        for name in looks.LOOKS:
            lm.addAction(name, lambda n=name: self.apply_look(n))
        menu("&View", ["ws1", "ws2", "ws3", None, "compare", None, "zin", "zout", "zfit"])
        menu("&Help", ["help", "shortcuts", "palette", None, "about"])

    def _commands(self):
        cmds = [(a.text().replace("&", ""), (lambda a=a: a.trigger())) for k, a in self.a.items()
                if k not in ("redo2",) and a.text()]
        cmds += [("Apply look: " + n, (lambda n=n: self.apply_look(n))) for n in looks.LOOKS]
        cmds += [("Help: " + t, (lambda t=t: self.show_help(t))) for t in
                 ("Quick start", "Editing", "Color grading", "Scopes", "Rendering", "Tips", "Privacy")]
        cmds.sort(key=lambda c: c[0].lower())
        return cmds

    def workspace(self, n):
        self.left.setCurrentIndex(1 if n == 1 else 0)
        self.right.setCurrentIndex(n)
        for i, b in enumerate(self.ws_btns):
            b.setChecked(i == n)
        w = max(self.width(), 1200)
        right = (460, 360, 380)[n]
        self.top.setSizes([280, w - 280 - right, right])

    # ------------------------------------------------------ state / undo
    def _state(self):
        return json.dumps({k: v for k, v in self.p.items() if k not in ("media", "playhead")}, sort_keys=True)

    def commit(self, label=""):
        s = self._state()
        if self.hi >= 0 and s == self.hist[self.hi][0]:
            return
        self.hist = self.hist[:self.hi + 1]
        self.hist.append((s, label))
        if len(self.hist) > 200:
            self.hist.pop(0)
        self.hi = len(self.hist) - 1
        self._set_dirty(True)
        self._update_undo()
        self.push()

    def _update_undo(self):
        self.a["undo"].setEnabled(self.hi > 0)
        self.a["redo"].setEnabled(self.hi < len(self.hist) - 1)
        self.a["redo2"].setEnabled(self.hi < len(self.hist) - 1)

    def _restore(self, i):
        d = json.loads(self.hist[i][0])
        media = self.p["media"]
        self.p.clear()
        self.p.update(d)
        self.p["media"] = media
        self.hi = i
        self._set_dirty(True)
        self._update_undo()
        self.timeline.refresh()
        self._sync_all()
        self.push()

    def undo(self):
        if self.hi > 0:
            self.statusBar().showMessage("Undo: " + self.hist[self.hi][1], 2500)
            self._restore(self.hi - 1)

    def redo(self):
        if self.hi < len(self.hist) - 1:
            self._restore(self.hi + 1)
            self.statusBar().showMessage("Redo: " + self.hist[self.hi][1], 2500)

    def _set_dirty(self, d):
        self.dirty = d
        self.setWindowTitle("%s%s — %s" % (self.p.get("name", "Untitled"), " •" if d else "", APP_NAME))

    def _sync_all(self):
        clip = self.timeline.selected_clip()
        if clip is None:
            self.timeline.sel = None
        self.inspector.set_clip(clip, self.p)
        self.color.set_clip(clip, keep_node=True)
        self.preview.empty = not self.p["clips"]
        self.preview.aspect = self.p["width"] / self.p["height"]
        self._tc()
        self.preview.update()

    def on_select(self, clip):
        self.inspector.set_clip(clip, self.p)
        self.color.set_clip(clip)

    # ------------------------------------------------------ preview feed
    def push(self):
        self._push_timer.start(25)

    def _do_push(self):
        self.player.h = self.quality.currentData()
        self.player.graded = True
        self.player.compare = self.compare_on
        self.preview.empty = not self.p["clips"]
        self.player.set_project(json.loads(json.dumps(self.p)))
        self.player.request(self.t)

    def _quality(self):
        self.push()

    def _compare(self, on):
        self.compare_on = on
        self.push()

    def _snap(self, on):
        if hasattr(self, "timeline"):
            self.timeline.snap = on

    def _frame(self, arr, texts, t):
        self.preview.set_frame(arr, texts)
        if self.playing:
            self.t = t
            self.timeline.set_playhead(t, follow=True)
            self._tc()
        self._skip += 1
        if not self.playing or self._skip % 3 == 0:
            self.scopes.set_frame(arr[0] if isinstance(arr, tuple) else arr)

    def _tc(self):
        fps = self.p["fps"]
        self.tc.setText("%s  /  %s" % (timecode(self.t, fps), timecode(P.project_duration(self.p), fps)))

    # ---------------------------------------------------------- transport
    def seek(self, t):
        self.t = max(0.0, t)
        self.timeline.set_playhead(self.t)
        self._tc()
        self.player.request(self.t)

    def step(self, frames_):
        self.seek(self.t + frames_ / self.p["fps"])

    def toggle_play(self):
        if self.playing:
            self.playing = False
            self.player.pause()
            self.a["play"].setIcon(T.icon("play"))
            return
        d = P.project_duration(self.p)
        if d <= 0:
            return
        if self.t >= d - 0.05:
            self.t = 0.0
        self.playing = True
        if self.compare_on:
            self.a["compare"].setChecked(False)
        self.a["play"].setIcon(T.icon("pause"))
        self.player.play(self.t)

    def _ended(self):
        self.playing = False
        self.a["play"].setIcon(T.icon("play"))
        self.t = P.project_duration(self.p)
        self.timeline.set_playhead(self.t)
        self._tc()

    def timeline_fit(self):
        self.timeline.zoom_fit()

    # ------------------------------------------------------------- media
    def import_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Import media", "", MEDIA_FILTER)
        if files:
            self.import_files(files)

    def import_files(self, paths, place=None):
        added, bad = [], []
        for f in paths:
            if not os.path.isfile(f):
                continue
            try:
                known = {m["id"] for m in self.p["media"]}
                m = P.add_media(self.p, f)
                if m["id"] not in known:
                    self.bin.add(m)
                added.append(m)
            except ValueError as e:
                bad.append("%s: %s" % (os.path.basename(f), e))
        if bad:
            QMessageBox.warning(self, "Could not import", "\n".join(bad))
        if not added:
            return
        empty = not self.p["clips"]
        if place is not None:
            tr, t = place
            for m in added:
                t = self.add_media_clip(m["id"], tr, t, commit=False) or t
            self.commit("Add media")
        elif empty:
            for m in added:
                self.add_media_clip(m["id"], commit=False)
            self.commit("Add media")
        self.statusBar().showMessage("Imported %d file(s)." % len(added), 4000)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.import_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()],
                          place=("V1", self.t) if self.p["clips"] else None)

    def _free_start(self, track, start, dur):
        start = max(0.0, start)
        moved = True
        while moved:
            moved = False
            for o in P.clips_on(self.p, track):
                if o["start"] < start + dur - 1e-6 and P.clip_end(o) > start + 1e-6:
                    start, moved = P.clip_end(o), True
        return start

    def add_media_clip(self, mid, track=None, t=None, commit=True):
        m = P.media_by_id(self.p, mid)
        if not m:
            return None
        if track is None:
            track = "V1" if m["has_video"] else "A1"
        if not m["has_video"] and not track.startswith("A"):
            track = "A1"
        first_video = not self.p["clips"] and m["has_video"] and not m["still"]
        if first_video:
            self._match_project(m)
        c = P.new_clip(m, track, 0.0)
        if t is None:
            lst = P.clips_on(self.p, track)
            t = self.t if (self.p["clips"] and not P.clip_at(self.p, track, self.t)) else (P.clip_end(lst[-1]) if lst else 0.0)
        c["start"] = self._free_start(track, t, P.clip_dur(c))
        self.p["clips"].append(c)
        self.timeline.sel = c["id"]
        self.timeline.refresh()
        if first_video:
            self.timeline.zoom_fit()
        self.on_select(c)
        if commit:
            self.commit("Add clip")
        self._sync_all()
        return P.clip_end(c)

    def _match_project(self, m):
        w, h = m["width"], m["height"]
        if abs(m.get("rotation", 0)) in (90, 270):
            w, h = h, w
        if w >= 64 and h >= 64:
            self.p["width"], self.p["height"] = w - w % 2, h - h % 2
        if m["fps"] > 1:
            best = min(P.FPS_CHOICES, key=lambda f: abs(f - m["fps"]))
            if abs(best - m["fps"]) < 0.5:
                self.p["fps"] = best

    # ----------------------------------------------------------- editing
    def _timeline_edited(self, label):
        self.commit(label)
        self._sync_all()

    def split_at_playhead(self):
        c = self.timeline.selected_clip()
        if not c or not (c["start"] < self.t < P.clip_end(c)):
            c = next((x for tr in ("V1", "V2", "A1", "A2") for x in [P.clip_at(self.p, tr, self.t)] if x), None)
        if not c:
            self.statusBar().showMessage("Move the playhead over a clip to split it.", 3000)
            return
        right = P.split_clip(self.p, c, self.t)
        if right:
            self.timeline.refresh()
            self.commit("Split")
            self._sync_all()

    def delete_clip(self, ripple=False):
        c = self.timeline.selected_clip()
        if not c:
            return
        self.p["clips"] = [x for x in self.p["clips"] if x["id"] != c["id"]]
        if ripple:
            gap, s = P.clip_dur(c), P.clip_end(c)
            for x in self.p["clips"]:
                if x["track"] == c["track"] and x["start"] >= s - 1e-6:
                    x["start"] = max(0.0, x["start"] - gap)
        self.timeline.sel = None
        self.timeline.refresh()
        self.on_select(None)
        self.commit("Delete clip")
        self._sync_all()

    def duplicate_clip(self):
        c = self.timeline.selected_clip()
        if not c:
            return
        n = copy.deepcopy(c)
        n["id"] = P.uid()
        n["start"] = self._free_start(c["track"], P.clip_end(c), P.clip_dur(c))
        self.p["clips"].append(n)
        self.timeline.sel = n["id"]
        self.timeline.refresh()
        self.on_select(n)
        self.commit("Duplicate clip")
        self._sync_all()

    def add_title(self):
        c = P.new_text_clip("V2", 0.0)
        c["start"] = self._free_start("V2", self.t, P.clip_dur(c))
        c["text"]["y"] = 0.82
        self.p["clips"].append(c)
        self.timeline.sel = c["id"]
        self.timeline.refresh()
        self.on_select(c)
        self.commit("Add title")
        self._sync_all()
        self.workspace(0)

    def project_settings(self):
        d = ProjectSettings(self, self.p)
        if d.exec():
            self.p["width"], self.p["height"], self.p["fps"] = d.values()
            self.commit("Project settings")
            self._sync_all()

    # ----------------------------------------------------------- inspector
    def _inspector_live(self):
        self.timeline.update()
        self.push()

    def _inspector_done(self):
        P.fix_overlaps(self.p)
        self.timeline.refresh()
        self.commit("Edit clip")
        self._tc()

    # --------------------------------------------------------------- colour
    def _color_live(self):
        self.push()
        self.timeline.refresh()

    def _color_structure(self):
        self.timeline.refresh()
        self.commit("Color grade")

    def apply_look(self, name):
        c = self.timeline.selected_clip()
        if not c or c["type"] != "video":
            self.statusBar().showMessage("Select a video clip first, then choose a look.", 3500)
            return
        c["grade"] = looks.make(name)
        self.color.set_clip(c)
        self.timeline.refresh()
        self.commit("Look: " + name)

    def color_action(self, what):
        c = self.timeline.selected_clip()
        if what in ("copy",) and c:
            self.grade_buf = copy.deepcopy(c["grade"])
            self.statusBar().showMessage("Grade copied.", 2500)
            return
        if what == "paste":
            if not self.grade_buf or not c or c["type"] != "video":
                self.statusBar().showMessage("Copy a grade from a clip first, then select another video clip.", 3500)
                return
            c["grade"] = copy.deepcopy(self.grade_buf)
        elif what == "applyall":
            src = c["grade"] if c else self.grade_buf
            if not src:
                self.statusBar().showMessage("Select a graded clip first.", 3000)
                return
            for x in self.p["clips"]:
                if x["type"] == "video":
                    x["grade"] = copy.deepcopy(src)
        elif what == "exportlut":
            if not c or c["type"] != "video":
                self.statusBar().showMessage("Select a video clip to export its grade.", 3000)
                return
            f, _ = QFileDialog.getSaveFileName(self, "Export LUT", "grade.cube", "Cube LUT (*.cube)")
            if f:
                G.write_cube(f, G.bake(c["grade"], 65), 65, "Umbra grade")
                self.statusBar().showMessage("Saved " + f, 4000)
            return
        elif not c or c["type"] != "video":
            self.statusBar().showMessage("Select a video clip first.", 3000)
            return
        elif what == "reset":
            c["grade"] = G.new_grade()
        elif what == "auto":
            m = P.media_by_id(self.p, c["media"])
            fr = None
            if m:
                src_t = c["in"] + max(0.0, min(self.t - c["start"], P.clip_dur(c))) * c.get("speed", 1.0)
                fr = frames.decode_frame(m["path"], 0.0 if m["still"] else src_t, 480, 270)
            if fr is None:
                self.statusBar().showMessage("Could not read a frame to analyse.", 3000)
                return
            adj = G.auto_balance(fr)
            n = c["grade"]["nodes"][0]
            n.update(adj)
            self.statusBar().showMessage("Auto balance applied to node 1. Fine-tune it with the sliders.", 4500)
        self.color.set_clip(c)
        self.timeline.refresh()
        self.commit("Color: " + what)

    # --------------------------------------------------------------- files
    def _confirm_discard(self):
        if not self.dirty or not self.p["clips"]:
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes to this project first?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                                 QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save_project()
        return r == QMessageBox.StandardButton.Discard

    def _load(self, p, path):
        if self.playing:
            self.toggle_play()
        self.p = p
        self.path = path
        self.bin.clear()
        missing = []
        for m in p["media"]:
            if os.path.exists(m["path"]):
                self.bin.add(m)
            else:
                missing.append(m["path"])
        self.timeline.sel = None
        self.timeline.set_project(p)
        self.timeline.zoom_fit()
        self.t = min(float(p.get("playhead", 0.0)), P.project_duration(p))
        self.timeline.set_playhead(self.t)
        self.hist, self.hi = [], -1
        self.commit("Open")
        self._set_dirty(False)
        self.on_select(None)
        self._sync_all()
        self.seek(self.t)
        if missing:
            QMessageBox.warning(self, "Missing media", "These files could not be found:\n\n" + "\n".join(missing[:12]))

    def new_project(self):
        if self._confirm_discard():
            self._load(P.new_project(), None)

    def open_dialog(self):
        if not self._confirm_discard():
            return
        f, _ = QFileDialog.getOpenFileName(self, "Open project", "", "Umbra projects (*.umbra);;All files (*)")
        if f:
            self.open_project(f)

    def open_project(self, f):
        try:
            self._load(P.load(f), f)
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.warning(self, "Could not open", "%s\n\n%s" % (f, e))

    def save_project(self):
        if not self.path:
            return self.save_as()
        try:
            self.p["playhead"] = self.t
            P.save(self.p, self.path)
        except OSError as e:
            QMessageBox.warning(self, "Could not save", str(e))
            return False
        self._set_dirty(False)
        self.statusBar().showMessage("Saved " + self.path, 3000)
        return True

    def save_as(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save project", (self.p.get("name", "Untitled")) + P.FILE_EXT,
                                           "Umbra projects (*.umbra)")
        if not f:
            return False
        if not f.endswith(P.FILE_EXT):
            f += P.FILE_EXT
        self.path = f
        self.p["name"] = os.path.splitext(os.path.basename(f))[0]
        return self.save_project()

    def _do_autosave(self):
        if self.dirty and self.p["clips"]:
            try:
                self.p["playhead"] = self.t
                P.save(self.p, autosave_path())
            except OSError:
                pass

    def recover(self):
        f = autosave_path()
        if os.path.exists(f) and self._confirm_discard():
            self.open_project(f)
            self.path = None
            self._set_dirty(True)
        elif not os.path.exists(f):
            self.statusBar().showMessage("No autosave found.", 3000)

    # -------------------------------------------------------------- render
    def start_render(self, o):
        if self.worker and self.worker.isRunning():
            return
        if not self.p["clips"]:
            QMessageBox.information(self, "Nothing to render", "Add some clips to the timeline first.")
            return
        out = o["out"]
        d = out if R.PRESETS[o["preset"]][1] == "tiff" else (os.path.dirname(out) or ".")
        if not os.path.isdir(d) or not os.access(d, os.W_OK):
            QMessageBox.warning(self, "Cannot save there", "The folder does not exist or is not writable:\n" + d)
            return
        if self.playing:
            self.toggle_play()
        snap = json.loads(json.dumps(self.p))
        self.worker = RenderWorker(lambda: R.build(snap, out, o["preset"], size=o["size"], fps=o["fps"],
                                                   lut_size=o["lut"], normalize_audio=o["norm"]))
        self.worker.progress.connect(self.deliver.set_progress)
        self.worker.finished_ok.connect(self._render_done)
        self.deliver.running(True)
        self.deliver.status.setText("Preparing colour lookup tables…")
        self.worker.start()

    def cancel_render(self):
        if self.worker:
            self.worker.cancel = True

    def _render_done(self, ok, msg):
        self.deliver.done(ok, msg)
        self.statusBar().showMessage("Render finished." if ok else "Render stopped.", 6000)
        if not ok and msg != "Cancelled":
            QMessageBox.warning(self, "Render failed", msg[-900:])

    # ---------------------------------------------------------------- help
    def show_help(self, topic=None):
        if self.help_win is None:
            self.help_win = HelpDialog(self)
        self.help_win.show()
        self.help_win.raise_()
        self.help_win.activateWindow()
        if topic:
            self.help_win.open_topic(topic)

    def show_palette(self):
        self.cmd_palette.popup()

    # ---------------------------------------------------------------- close
    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, "Render in progress", "Stop the render and quit?") != \
                    QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.worker.cancel = True
            self.worker.wait(4000)
        if not self._confirm_discard():
            e.ignore()
            return
        QSettings("UmbraStudio", "UmbraStudio").setValue("geometry", self.saveGeometry())
        self.player.shutdown()
        e.accept()


def _install_crash_log():
    """Log errors instead of letting PyQt6 abort the whole program on them."""
    import faulthandler
    import traceback
    logf = open(os.path.join(os.path.dirname(autosave_path()), "umbra.log"), "a", buffering=1)
    faulthandler.enable(file=logf)

    def hook(et, ev, tb):
        msg = "".join(traceback.format_exception(et, ev, tb))
        logf.write(msg + "\n")
        sys.stderr.write(msg)
    sys.excepthook = hook
    return logf.name


def run_gui(argv):
    _install_crash_log()
    app = QApplication([APP_NAME] + argv)
    app.setApplicationName("umbra-studio")
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("umbra-studio")
    app.setStyle("Fusion")
    app.setFont(T.app_font())
    pal = QPalette()
    for role, col in ((QPalette.ColorRole.Window, T.BG1), (QPalette.ColorRole.WindowText, T.TEXT),
                      (QPalette.ColorRole.Base, T.BG0), (QPalette.ColorRole.AlternateBase, T.BG2),
                      (QPalette.ColorRole.Text, T.TEXT), (QPalette.ColorRole.Button, T.BG2),
                      (QPalette.ColorRole.ButtonText, T.TEXT), (QPalette.ColorRole.ToolTipBase, "#000000"),
                      (QPalette.ColorRole.ToolTipText, T.TEXT), (QPalette.ColorRole.Highlight, "#3b3b44"),
                      (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.PlaceholderText, T.DIM)):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(T.STYLE)
    ic = os.path.join(T.ICON_DIR, "umbra-studio.png")
    if os.path.exists(ic):
        app.setWindowIcon(QIcon(ic))
    path = next((a for a in argv if a.endswith(P.FILE_EXT)), None)
    w = MainWindow(path)
    w.show()
    return app.exec()
