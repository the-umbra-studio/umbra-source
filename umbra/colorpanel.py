"""The colour-grading panel: nodes, primaries, wheels, curves, HSL, qualifier, looks, FX."""
import copy

import numpy as np
from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from . import grade as G
from . import looks
from . import theme as T
from .widgets import ColorWheel, CurveEditor, ParamSlider

HSL_NAMES = [("hue_hue", "Hue vs Hue", True), ("hue_sat", "Hue vs Saturation", True),
             ("hue_lum", "Hue vs Luminance", True), ("lum_sat", "Luminance vs Saturation", False),
             ("sat_sat", "Saturation vs Saturation", False)]
QUICK_KEYS = {"Skin": (0.06, 0.10, 0.06), "Sky": (0.58, 0.14, 0.08), "Foliage": (0.30, 0.20, 0.08),
              "Reds": (0.0, 0.08, 0.05), "Yellows": (0.16, 0.08, 0.05), "Magentas": (0.85, 0.12, 0.06)}


def _scroll(inner):
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QScrollArea.Shape.NoFrame)
    s.setWidget(inner)
    return s


def _page():
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(12, 12, 12, 12)
    lay.setSpacing(9)
    return w, lay


def _btn(text, tip="", name=None):
    b = QPushButton(text)
    b.setToolTip(tip)
    if name:
        b.setObjectName(name)
    return b


class ColorPanel(QWidget):
    changed = pyqtSignal()        # live while dragging
    committed = pyqtSignal()      # on release (undo point)
    action = pyqtSignal(str)      # auto / reset / copy / paste / applyall / exportlut
    structure = pyqtSignal()      # nodes added/removed (needs undo + timeline refresh)

    def __init__(self):
        super().__init__()
        self.clip = None
        self.ni = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.info = QLabel("Select a clip on the timeline to grade it.")
        self.info.setObjectName("muted")
        self.info.setContentsMargins(14, 12, 14, 6)
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        # node bar
        bar = QWidget()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 4, 12, 8)
        self.node_combo = QComboBox()
        self.node_combo.setToolTip("Nodes are corrections applied one after another. Use a second node for a "
                                   "secondary grade (e.g. skin tones with the Qualifier).")
        self.node_combo.currentIndexChanged.connect(self._node_pick)
        self.node_on = QCheckBox("On")
        self.node_on.setToolTip("Enable / bypass this node")
        self.node_on.toggled.connect(self._node_enable)
        add = _btn("+ Node", "Add a new correction node after this one")
        add.clicked.connect(self._add_node)
        rem = _btn("Delete", "Delete this node")
        rem.clicked.connect(self._del_node)
        bl.addWidget(self.node_combo, 1)
        bl.addWidget(self.node_on)
        bl.addWidget(add)
        bl.addWidget(rem)
        lay.addWidget(bar)
        self.mix_host = QVBoxLayout()
        self.mix_host.setContentsMargins(14, 0, 14, 6)
        lay.addLayout(self.mix_host)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)
        self.sliders = []
        self.set_clip(None)

    # ----------------------------------------------------------- plumbing
    @property
    def g(self):
        return self.clip["grade"]

    @property
    def n(self):
        return self.g["nodes"][self.ni]

    def _emit(self):
        self.changed.emit()

    def _done(self):
        self.committed.emit()

    def _slider(self, lay, label, lo, hi, d, key, dec=2, tip="", store=None):
        store = store if store is not None else self.n
        if isinstance(key, tuple):
            get = lambda: store[key[0]][key[1]]
            def set_(v): store[key[0]][key[1]] = v
        else:
            get = lambda: store[key]
            def set_(v): store[key] = v
        s = ParamSlider(label, lo, hi, get, set_, d, dec, tip)
        s.changed.connect(self._emit)
        s.released.connect(self._done)
        lay.addWidget(s)
        self.sliders.append(s)
        return s

    def set_clip(self, clip, keep_node=False):
        self.clip = clip if clip is not None and clip.get("type") == "video" else None
        if not keep_node:
            self.ni = 0
        self.sliders = []
        self.node_combo.blockSignals(True)
        self.node_combo.clear()
        enabled = self.clip is not None
        for w in (self.node_combo, self.node_on, self.tabs):
            w.setEnabled(enabled)
        if not enabled:
            self.info.setText("Select a video clip on the timeline to grade it." if clip is None else
                              "Only video clips can be colour graded.")
            self.node_combo.blockSignals(False)
            self._clear_tabs()
            return
        self.info.setText("Grading: " + self.clip.get("name", "clip"))
        for i, n in enumerate(self.g["nodes"]):
            self.node_combo.addItem("%d  %s" % (i + 1, n["name"]))
        self.ni = min(self.ni, len(self.g["nodes"]) - 1)
        self.node_combo.setCurrentIndex(self.ni)
        self.node_combo.blockSignals(False)
        self._build()

    def _clear_tabs(self):
        cur = self.tabs.currentIndex()
        self.tabs.clear()
        return cur

    def _node_pick(self, i):
        if i >= 0 and self.clip:
            self.ni = i
            self._build()

    def _node_enable(self, on):
        if self.clip:
            self.n["enabled"] = on
            self._emit()
            self._done()

    def _add_node(self):
        if self.clip:
            self.g["nodes"].insert(self.ni + 1, G.new_node("Node %d" % (len(self.g["nodes"]) + 1)))
            self.ni += 1
            self.set_clip(self.clip, keep_node=True)
            self.structure.emit()

    def _del_node(self):
        if self.clip and len(self.g["nodes"]) > 1:
            self.g["nodes"].pop(self.ni)
            self.ni = max(0, self.ni - 1)
            self.set_clip(self.clip, keep_node=True)
            self.structure.emit()

    def _build(self):
        cur = self._clear_tabs()
        self.sliders = []
        while self.mix_host.count():
            w = self.mix_host.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.node_on.blockSignals(True)
        self.node_on.setChecked(self.n.get("enabled", True))
        self.node_on.blockSignals(False)
        mix = ParamSlider("Node mix", 0, 1, lambda: self.n["mix"], lambda v: self.n.__setitem__("mix", v), 1.0, 2,
                          "How strongly this node is applied (1 = fully).")
        mix.changed.connect(self._emit)
        mix.released.connect(self._done)
        self.mix_host.addWidget(mix)
        self.tabs.addTab(self._primary(), "Primary")
        self.tabs.addTab(self._wheels(), "Wheels")
        self.tabs.addTab(self._curves(), "Curves")
        self.tabs.addTab(self._hsl(), "HSL")
        self.tabs.addTab(self._qualifier(), "Qualifier")
        self.tabs.addTab(self._looks(), "Looks & FX")
        if cur >= 0:
            self.tabs.setCurrentIndex(cur)

    # -------------------------------------------------------------- pages
    def _primary(self):
        w, lay = _page()
        for args in (("Exposure", -4, 4, 0, "exposure", 2, "Brightness in stops, applied in linear light."),
                     ("Contrast", -1, 1, 0, "contrast", 2, "Expands or flattens tones around the pivot."),
                     ("Pivot", 0, 1, 0.435, "pivot", 3, "The tone that contrast leaves untouched."),
                     ("Saturation", 0, 2, 1.0, "saturation", 2, "Overall colour intensity (1 = original)."),
                     ("Vibrance", -1, 1, 0, "vibrance", 2, "Boosts weak colours more than strong ones."),
                     ("Temperature", -100, 100, 0, "temperature", 0, "Cooler (blue) to warmer (orange)."),
                     ("Tint", -100, 100, 0, "tint", 0, "Green to magenta balance."),
                     ("Hue shift", -180, 180, 0, "hue", 0, "Rotates every colour around the wheel (degrees)."),
                     ("Highlights", -1, 1, 0, "highlights", 2, "Recover (-) or lift (+) the brightest tones."),
                     ("Shadows", -1, 1, 0, "shadows", 2, "Open up (+) or deepen (-) the darkest tones.")):
            self._slider(lay, *args[:4], args[4], args[5], args[6])
        lay.addStretch(1)
        return _scroll(w)

    def _wheel(self, title, key, tip):
        cw = ColorWheel(title, self.n[key], tip)
        cw.changed.connect(self._emit)
        cw.released.connect(self._done)
        return cw

    def _wheels(self):
        w, lay = _page()
        g = QGridLayout()
        g.setSpacing(10)
        for i, (t, k, tip) in enumerate((("Lift", "lift", "Tints and brightens the shadows."),
                                         ("Gamma", "gamma", "Tints and brightens the midtones."),
                                         ("Gain", "gain", "Tints and brightens the highlights."),
                                         ("Offset", "offset", "Shifts the whole image (all tones equally)."))):
            g.addWidget(self._wheel(t, k, tip), i // 2, i % 2)
        lay.addLayout(g)
        lab = QLabel("Tonal range wheels")
        lab.setObjectName("title")
        lay.addWidget(lab)
        row = QHBoxLayout()
        for t, k in (("Shadows", "log_shadow"), ("Midtones", "log_mid"), ("Highlights", "log_high")):
            row.addWidget(self._wheel(t, k, "Colour only the " + t.lower() + " with soft falloff."))
        lay.addLayout(row)
        self._slider(lay, "Shadow range", 0.05, 0.9, 0.4, ("log_range", 0), 2, "Where shadows end.")
        self._slider(lay, "Highlight range", 0.1, 0.95, 0.6, ("log_range", 1), 2, "Where highlights begin.")
        lay.addStretch(1)
        self.wheel_widgets = w.findChildren(ColorWheel)
        return _scroll(w)

    def _curves(self):
        w, lay = _page()
        row = QHBoxLayout()
        self.curve = CurveEditor()
        self.curve_key = "master"
        names = (("Luma", "master", "#ffffff"), ("Red", "r", "#ff6b6b"), ("Green", "g", "#6bff95"),
                 ("Blue", "b", "#6b9bff"))
        group = []
        for text, key, col in names:
            b = _btn(text, "Edit the %s curve" % text.lower(), "tab")
            b.setCheckable(True)
            b.setChecked(key == "master")
            b.clicked.connect(lambda _, k=key, c=col, bb=b: self._curve_pick(k, c, bb, group))
            group.append(b)
            row.addWidget(b)
        lay.addLayout(row)
        lay.addWidget(self.curve, 1)
        reset = _btn("Reset this curve")
        reset.clicked.connect(self._curve_reset)
        lay.addWidget(reset)
        self.curve.changed.connect(self._emit)
        self.curve.released.connect(self._done)
        self._curve_pick("master", "#ffffff", group[0], group)
        return w

    def _curve_pick(self, key, col, btn, group):
        for b in group:
            b.setChecked(b is btn)
        self.curve_key = key
        self.curve.set_curve(self.n["curves"][key], False, None, col)

    def _curve_reset(self):
        self.n["curves"][self.curve_key][:] = [[0, 0], [1, 1]]
        self.curve.update()
        self._emit()
        self._done()

    def _hsl(self):
        w, lay = _page()
        self.hsl_combo = QComboBox()
        for key, label, _ in HSL_NAMES:
            self.hsl_combo.addItem(label, key)
        self.hsl_combo.setToolTip("Pick which colour property the curve controls, and which property it is keyed on.")
        lay.addWidget(self.hsl_combo)
        self.hsl_curve = CurveEditor()
        lay.addWidget(self.hsl_curve, 1)
        hint = QLabel("Centre line = no change. Drag a point up or down: e.g. Hue vs Sat lets you desaturate only "
                      "the greens.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        reset = _btn("Reset this curve")
        reset.clicked.connect(self._hsl_reset)
        lay.addWidget(reset)
        self.hsl_combo.currentIndexChanged.connect(self._hsl_pick)
        self.hsl_curve.changed.connect(self._emit)
        self.hsl_curve.released.connect(self._done)
        self._hsl_pick(0)
        return w

    def _hsl_pick(self, i):
        key, _, periodic = HSL_NAMES[i]
        self.hsl_curve.set_curve(self.n["hsl"][key], periodic, lambda x: 0.5, "#ffffff", periodic)

    def _hsl_reset(self):
        key = self.hsl_combo.currentData()
        self.n["hsl"][key][:] = [[x, 0.5] for x in G.HUE_ANCHORS]
        self.hsl_curve.update()
        self._emit()
        self._done()

    def _qualifier(self):
        w, lay = _page()
        q = self.n["qual"]
        on = QCheckBox("Limit this node to a colour range (secondary)")
        on.setChecked(q["on"])
        on.toggled.connect(lambda v: (q.__setitem__("on", v), self._emit(), self._done()))
        inv = QCheckBox("Invert selection")
        inv.setChecked(q["invert"])
        inv.toggled.connect(lambda v: (q.__setitem__("invert", v), self._emit(), self._done()))
        lay.addWidget(on)
        lay.addWidget(inv)
        row = QHBoxLayout()
        self.q_sliders = []
        for name, (h, wd, sf) in QUICK_KEYS.items():
            b = _btn(name, "Select %s" % name.lower())
            b.clicked.connect(lambda _, v=(h, wd, sf): self._quick(v, on))
            row.addWidget(b)
        lay.addLayout(row)
        for label, key, lo, hi, d in (("Hue centre", ("hue", 0), 0, 1, 0.05), ("Hue width", ("hue", 1), 0, 1, 0.1),
                                       ("Hue softness", ("hue", 2), 0, 0.5, 0.05), ("Sat low", ("sat", 0), 0, 1, 0.15),
                                       ("Sat high", ("sat", 1), 0, 1, 1.0), ("Sat softness", ("sat", 2), 0, 0.5, 0.1),
                                       ("Lum low", ("lum", 0), 0, 1, 0.0), ("Lum high", ("lum", 1), 0, 1, 1.0),
                                       ("Lum softness", ("lum", 2), 0, 0.5, 0.1)):
            self.q_sliders.append(self._slider(lay, label, lo, hi, d, key, 2, store=q))
        note = QLabel("Tip: add a second node, enable the qualifier, then grade only the selected colours.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return _scroll(w)

    def _quick(self, v, on):
        q = self.n["qual"]
        q["hue"] = list(v)
        q["on"] = True
        on.setChecked(True)
        for s in self.q_sliders:
            s.refresh()
        self._emit()
        self._done()

    def _looks(self):
        w, lay = _page()
        self.look_list = QListWidget()
        self.look_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.look_list.setIconSize(QSize(96, 54))
        self.look_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.look_list.setMovement(QListWidget.Movement.Static)
        self.look_list.setSpacing(6)
        self.look_list.setMinimumHeight(190)
        self.look_list.setToolTip("Click a look to apply it to the selected clip (replaces its current grade).")
        sample = G.sample_image(192, 108)
        pg = G.PreviewGrader(17)
        for name in looks.LOOKS:
            im = pg.apply(sample, looks.make(name))
            qi = QImage(np.ascontiguousarray(im).tobytes(), 192, 108, 192 * 3, QImage.Format.Format_RGB888).copy()
            it = QListWidgetItem(QIcon(QPixmap.fromImage(qi)), name)
            self.look_list.addItem(it)
        self.look_list.itemClicked.connect(self._pick_look)
        lay.addWidget(self.look_list)
        # LUT
        lut = self.g["lut"]
        row = QHBoxLayout()
        self.lut_label = QLabel(lut["path"].split("/")[-1] if lut["path"] else "No LUT loaded")
        self.lut_label.setObjectName("muted")
        load = _btn("Load LUT…", "Load a .cube 3D or 1D LUT (e.g. a camera or film LUT)")
        load.clicked.connect(self._load_lut)
        clear = _btn("Clear")
        clear.clicked.connect(self._clear_lut)
        row.addWidget(self.lut_label, 1)
        row.addWidget(load)
        row.addWidget(clear)
        lay.addLayout(row)
        self._slider(lay, "LUT strength", 0, 1, 1.0, "strength", 2, "Blend the LUT in or out.", store=lut)
        lab = QLabel("Finishing effects")
        lab.setObjectName("title")
        lay.addWidget(lab)
        fx = self.g["fx"]
        for label, key, tip in (("Vignette", "vignette", "Darken the edges."), ("Film grain", "grain", "Organic noise."),
                                ("Sharpen", "sharpen", "Render-time sharpening."), ("Bloom", "bloom", "Soft glow on highlights.")):
            self._slider(lay, label, 0, 1, 0.0, key, 2, tip + " (applied at full quality on export)", store=fx)
        lay.addSpacing(6)
        grid = QGridLayout()
        for i, (txt, act, tip) in enumerate((("Auto balance", "auto", "Analyse the frame and neutralise colour cast / exposure"),
                                             ("Reset grade", "reset", "Remove all corrections from this clip"),
                                             ("Copy grade", "copy", "Copy this clip's whole grade"),
                                             ("Paste grade", "paste", "Paste the copied grade onto this clip"),
                                             ("Apply to all clips", "applyall", "Give every video clip this grade"),
                                             ("Export .cube LUT", "exportlut", "Save this grade as a 65³ LUT for other software"))):
            b = _btn(txt, tip)
            b.clicked.connect(lambda _, a=act: self.action.emit(a))
            grid.addWidget(b, i // 2, i % 2)
        lay.addLayout(grid)
        lay.addStretch(1)
        return _scroll(w)

    def _pick_look(self, item):
        if self.clip:
            self.clip["grade"] = looks.make(item.text())
            self.set_clip(self.clip)
            self.structure.emit()

    def _load_lut(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load LUT", "", "LUT files (*.cube);;All files (*)")
        if path:
            try:
                G.load_cube(path)
            except (OSError, ValueError) as e:
                self.info.setText("Could not read that LUT: %s" % e)
                return
            self.g["lut"]["path"] = path
            self.lut_label.setText(path.split("/")[-1])
            self._emit()
            self._done()

    def _clear_lut(self):
        self.g["lut"]["path"] = ""
        self.lut_label.setText("No LUT loaded")
        self._emit()
        self._done()

    def refresh_values(self):
        for s in self.sliders:
            s.refresh()
        for cw in getattr(self, "wheel_widgets", []):
            try:
                cw.refresh()
            except RuntimeError:
                pass
