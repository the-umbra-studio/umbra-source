"""Dark, minimal, monochrome theme (black canvas, hairline borders, white accent)."""
import os

from PyQt6.QtGui import QColor, QFont, QIcon, QPixmap

BG0, BG1, BG2 = "#050506", "#0b0b0d", "#121215"
BORDER, BORDER2 = "#1d1d21", "#2a2a30"
TEXT, MUTED, DIM = "#ececee", "#8d8d95", "#55555c"
ACCENT, SEL, HOVER = "#ffffff", "#25252a", "#17171b"
CLIP_V, CLIP_V2, CLIP_A, CLIP_T = "#34343b", "#2c3340", "#27403b", "#43392c"
FONTS = ["Inter", "Geist", "SF Pro Text", "Noto Sans", "Cantarell", "DejaVu Sans"]

ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
_cache = {}


def icon(name):
    """Muted icon that turns white when hovered/active/checked."""
    if name in _cache:
        return _cache[name]
    ic = QIcon()
    off, on = os.path.join(ICON_DIR, name + ".png"), os.path.join(ICON_DIR, name + "_on.png")
    if os.path.exists(off):
        ic.addPixmap(QPixmap(off), QIcon.Mode.Normal, QIcon.State.Off)
        ic.addPixmap(QPixmap(on), QIcon.Mode.Active, QIcon.State.Off)
        ic.addPixmap(QPixmap(on), QIcon.Mode.Normal, QIcon.State.On)
        ic.addPixmap(QPixmap(on), QIcon.Mode.Active, QIcon.State.On)
    _cache[name] = ic
    return ic


def app_font():
    f = QFont()
    f.setFamilies(FONTS)
    f.setPointSizeF(9.5)
    return f


def qcolor(h, a=255):
    c = QColor(h)
    c.setAlpha(a)
    return c


STYLE = """
* { font-size: 9.5pt; outline: 0; }
QMainWindow, QDialog, QWidget { background: %(BG1)s; color: %(TEXT)s; }
QMainWindow::separator { background: %(BORDER)s; width: 1px; height: 1px; }
QToolTip { background: #000; color: %(TEXT)s; border: 1px solid %(BORDER2)s; padding: 5px 8px; }
QMenuBar { background: %(BG0)s; border-bottom: 1px solid %(BORDER)s; padding: 2px 6px; }
QMenuBar::item { padding: 5px 10px; border-radius: 6px; background: transparent; }
QMenuBar::item:selected { background: %(HOVER)s; }
QMenu { background: %(BG0)s; border: 1px solid %(BORDER2)s; padding: 6px; border-radius: 8px; }
QMenu::item { padding: 6px 28px 6px 14px; border-radius: 5px; }
QMenu::item:selected { background: %(SEL)s; }
QMenu::separator { height: 1px; background: %(BORDER)s; margin: 5px 8px; }
QToolBar { background: %(BG0)s; border: none; border-bottom: 1px solid %(BORDER)s; spacing: 2px; padding: 4px 8px; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 5px; color: %(MUTED)s; }
QToolButton:hover { background: %(HOVER)s; color: %(TEXT)s; }
QToolButton:checked, QToolButton:pressed { background: %(SEL)s; color: %(ACCENT)s; border-color: %(BORDER2)s; }
QToolButton:disabled { color: %(DIM)s; }
QPushButton { background: %(BG2)s; border: 1px solid %(BORDER2)s; border-radius: 8px; padding: 6px 14px; }
QPushButton:hover { background: %(SEL)s; border-color: #3a3a42; }
QPushButton:pressed { background: #31313a; }
QPushButton:disabled { color: %(DIM)s; border-color: %(BORDER)s; }
QPushButton#primary { background: %(ACCENT)s; color: #000; border: none; font-weight: 600; padding: 7px 18px; }
QPushButton#primary:hover { background: #dcdce0; }
QPushButton#primary:disabled { background: #3a3a40; color: #777; }
QPushButton#flat { background: transparent; border: none; color: %(MUTED)s; padding: 6px 10px; }
QPushButton#flat:hover { color: %(TEXT)s; background: %(HOVER)s; }
QPushButton#tab { background: transparent; border: none; border-radius: 0; color: %(MUTED)s; padding: 7px 14px; border-bottom: 2px solid transparent; }
QPushButton#tab:checked { color: %(ACCENT)s; border-bottom: 2px solid %(ACCENT)s; }
QPushButton#tab:hover { color: %(TEXT)s; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
  background: %(BG2)s; border: 1px solid %(BORDER2)s; border-radius: 7px; padding: 5px 8px; selection-background-color: #3b3b44; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: #5a5a66; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: %(BG0)s; border: 1px solid %(BORDER2)s; selection-background-color: %(SEL)s; padding: 4px; }
QTabWidget::pane { border: none; border-top: 1px solid %(BORDER)s; top: -1px; }
QTabBar::tab { background: transparent; color: %(MUTED)s; padding: 8px 12px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: %(ACCENT)s; border-bottom: 2px solid %(ACCENT)s; }
QTabBar::tab:hover { color: %(TEXT)s; }
QDockWidget { titlebar-close-icon: none; color: %(MUTED)s; }
QDockWidget::title { background: %(BG0)s; padding: 8px 12px; border-bottom: 1px solid %(BORDER)s; text-transform: uppercase; }
QSlider::groove:horizontal { height: 3px; background: #26262c; border-radius: 1px; }
QSlider::sub-page:horizontal { background: #cfcfd6; border-radius: 1px; }
QSlider::handle:horizontal { background: %(ACCENT)s; width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; }
QSlider::handle:horizontal:hover { background: #fff; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; }
QSlider::groove:vertical { width: 3px; background: #26262c; border-radius: 1px; }
QSlider::handle:vertical { background: %(ACCENT)s; height: 12px; width: 12px; margin: 0 -5px; border-radius: 6px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #2c2c33; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #3c3c45; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: #2c2c33; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QListWidget, QTextBrowser, QTreeWidget { background: %(BG0)s; border: 1px solid %(BORDER)s; border-radius: 8px; padding: 4px; }
QListWidget::item { padding: 6px 8px; border-radius: 6px; }
QListWidget::item:selected { background: %(SEL)s; color: %(ACCENT)s; }
QListWidget::item:hover { background: %(HOVER)s; }
QProgressBar { background: %(BG2)s; border: 1px solid %(BORDER2)s; border-radius: 6px; text-align: center; height: 14px; }
QProgressBar::chunk { background: %(ACCENT)s; border-radius: 5px; }
QCheckBox::indicator { width: 15px; height: 15px; border-radius: 4px; border: 1px solid #44444d; background: %(BG2)s; }
QCheckBox::indicator:checked { background: %(ACCENT)s; border-color: %(ACCENT)s; }
QStatusBar { background: %(BG0)s; border-top: 1px solid %(BORDER)s; color: %(MUTED)s; }
QLabel#muted { color: %(MUTED)s; }
QLabel#title { font-size: 11.5pt; font-weight: 600; }
QSplitter::handle { background: %(BORDER)s; }
QGroupBox { border: 1px solid %(BORDER)s; border-radius: 8px; margin-top: 10px; padding-top: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; color: %(MUTED)s; }
""" % dict(BG0=BG0, BG1=BG1, BG2=BG2, BORDER=BORDER, BORDER2=BORDER2, TEXT=TEXT, MUTED=MUTED,
           DIM=DIM, ACCENT=ACCENT, SEL=SEL, HOVER=HOVER)


def align(*flags):
    """Qt alignment flags as a plain int (QPainter.drawText wants an int)."""
    v = 0
    for f in flags:
        v |= int(getattr(f, "value", f))
    return v
