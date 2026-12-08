"""Look: Photo Lite Fast globally, 3D Lite Fast right panel, light-blue accent."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# 3D Lite Fast palette (from 3D Camera Pin) with the light-blue accent
C = {
    "bg": "#161616", "appbar": "#202020", "viewer": "#181818",
    "plf_line": "#3a3a3a", "plf_fg": "#f2f2f2", "plf_hover": "#2b2b2e", "plf_active": "#1f3941",
    "panel": "#161616", "card": "#1d1d1d", "btn": "#2a2a2a", "btn_hi": "#3a3a3a",
    "field": "#181818", "line": "#303030", "line_soft": "#242424",
    "fg": "#d0d0d0", "text": "#b2b2b2", "muted": "#8f8f8f", "faint": "#6a6a6a",
    "accent": "#177e92", "accent_hi": "#24c7e6", "accent_soft": "#1f3941",
    "accent_soft_hi": "#27505f", "accent_text": "#7fdff0",
    "bad": "#e0605a", "ok": "#5f9e77",
}

MONO = "Consolas"


def resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else Path(__file__).resolve().parent.parent


def load_fonts() -> str:
    fam = "Segoe UI"
    for f in ("Inter-Regular.ttf", "Inter-Medium.ttf"):
        p = resource_dir() / "assets" / "fonts" / f
        if p.is_file():
            i = QFontDatabase.addApplicationFont(str(p))
            if i >= 0:
                fams = QFontDatabase.applicationFontFamilies(i)
                if fams:
                    fam = fams[0]
    return fam


def app_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        p = resource_dir() / "assets" / f"icon{s}.png"
        if p.is_file():
            ic.addFile(str(p), QSize(s, s))
    return ic


# --- thin-stroke icons (Photo Lite Fast style, 24x24, stroke 1.65) ----------
_ICONS = {
    "folder": '<path d="M3 7.5V18a1.5 1.5 0 0 0 1.5 1.5h15A1.5 1.5 0 0 0 21 18V9a1.5 1.5 0 0 0-1.5-1.5h-8L9.5 5h-5A1.5 1.5 0 0 0 3 6.5z"/>',
    "files": '<path d="M14 3H7.5A1.5 1.5 0 0 0 6 4.5v15A1.5 1.5 0 0 0 7.5 21h9a1.5 1.5 0 0 0 1.5-1.5V7z"/><path d="M14 3v4h4"/><path d="M12 11v6M9 14h6"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "panel": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    "fullscreen": '<path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4"/>',
    "sparkle": '<path d="M12 3c.6 4.6 3.4 7.4 8 8-4.6.6-7.4 3.4-8 8-.6-4.6-3.4-7.4-8-8 4.6-.6 7.4-3.4 8-8z"/>',
    "prev": '<path d="M15 5l-7 7 7 7"/>',
    "next": '<path d="M9 5l7 7-7 7"/>',
    "minus": '<path d="M6 12h12"/>',
    "plus": '<path d="M12 6v12M6 12h12"/>',
    "update": '<path d="M12 4v11M7 10l5 5 5-5"/><path d="M5 20h14"/>',
    "reset": '<path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.7"/><path d="M4 4v4.7h4.7"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "link": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
}


def icon(name: str, color: str = C["plf_fg"], size: int = 22, dot: str | None = None) -> QIcon:
    body = _ICONS[name]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}" '
           f'fill="none" stroke="{color}" stroke-width="1.65" stroke-linecap="round" '
           f'stroke-linejoin="round">{body}'
           + (f'<circle cx="19.5" cy="4.5" r="3.6" fill="{dot}" stroke="{C["appbar"]}" stroke-width="1.6"/>'
              if dot else "") + '</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    ic = QIcon()
    for scale in (1, 2):
        img = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r.render(p)
        p.end()
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(scale)
        ic.addPixmap(pm)
    return ic


def _arrows_dir() -> str:
    d = Path(tempfile.gettempdir()) / "neurallitefast_ui"
    d.mkdir(exist_ok=True)
    files = {
        "down.svg": f'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="5"><path d="M0 0l4 5 4-5z" fill="{C["muted"]}"/></svg>',
        "down_dd.svg": f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6"><path d="M1 1l4 4 4-4" fill="none" stroke="{C["plf_fg"]}" stroke-width="1.4"/></svg>',
        "check.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><path d="M1.5 5.2l2.4 2.4 4.6-5" fill="none" stroke="#0e2a31" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    }
    for n, s in files.items():
        (d / n).write_text(s, encoding="utf-8")
    return d.as_posix()


def stylesheet(font: str) -> str:
    a = _arrows_dir()
    c = C
    return f"""
* {{ font-family: '{font}', 'Segoe UI', sans-serif; font-size: 9pt; color: {c['text']}; outline: 0; }}
QMainWindow, QWidget#root {{ background: {c['bg']}; }}
QTabWidget::pane {{ background: {c['panel']}; border-top: 1px solid {c['line']}; top: -1px; }}
QTabWidget::tab-bar {{ left: 12px; }}
QTabBar {{ background: {c['appbar']}; }}
QTabBar::tab {{ background: transparent; color: {c['muted']}; font-weight: 600;
    min-height: 16px; padding: 6px 16px; margin-top: 6px; margin-right: 2px;
    border: 1px solid transparent; border-bottom: 0; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QTabBar::tab:hover {{ color: {c['fg']}; background: {c['card']}; }}
QTabBar::tab:selected {{ color: {c['fg']}; background: {c['panel']}; border: 1px solid {c['line']};
    border-top: 2px solid {c['accent_hi']}; border-bottom: 0; }}
QTabBar::tab:disabled {{ color: {c['faint']}; }}
QToolTip {{ background: #262626; color: {c['plf_fg']}; border: 1px solid {c['plf_line']}; padding: 4px 6px; }}

/* ---- top / bottom bars (Photo Lite Fast) ---- */
QFrame#appbar {{ background: {c['appbar']}; border-bottom: 1px solid #2a2a2a; }}
QFrame#vline {{ background: {c['line']}; }}
QFrame#expbar {{ background: {c['viewer']}; border-bottom: 1px solid #242424; }}
QLabel#expLabel {{ color: {c['muted']}; }}
QSlider#exp::sub-page:horizontal {{ background: #303030; }}
QSlider#exp::add-page:horizontal {{ background: #303030; }}
QFrame#statusbar {{ background: {c['appbar']}; border-top: 1px solid #2a2a2a; }}
QToolButton#ib {{ background: transparent; border: 1px solid transparent; border-radius: 5px; padding: 4px; }}
QToolButton#ib:hover {{ background: {c['plf_hover']}; }}
QToolButton#ib:checked {{ background: {c['plf_active']}; border-color: {c['accent_hi']}; }}
QToolButton#ib::menu-indicator {{ image: none; width: 0; }}
QFrame#dd {{ background: #262626; border: 1px solid {c['plf_line']}; border-radius: 4px; }}
QFrame#dd:hover {{ border-color: #555555; }}
QFrame#dd QLabel {{ color: {c['plf_fg']}; background: transparent; }}
QFrame#dd QComboBox {{ background: transparent; border: 0; color: {c['plf_fg']}; padding: 0 16px 0 0; min-height: 26px; }}
QFrame#dd QComboBox::drop-down {{ border: 0; width: 14px; }}
QFrame#dd QComboBox::down-arrow {{ image: url({a}/down_dd.svg); width: 10px; height: 6px; }}
QFrame#dd QDoubleSpinBox {{ background: transparent; border: 0; color: {c['plf_fg']}; font-family: {MONO}; }}
QLabel#info {{ color: {c['muted']}; font-family: {MONO}; font-size: 8.5pt; }}
QLabel#nav {{ color: {c['muted']}; font-family: {MONO}; }}
QLabel#title {{ color: {c['plf_fg']}; font-weight: 600; }}
QLabel#status {{ color: {c['muted']}; }}
QLabel#status[kind="ok"] {{ color: {c['accent_text']}; }}
QLabel#status[kind="bad"] {{ color: {c['bad']}; }}

/* ---- buttons ---- */
QPushButton {{ background: {c['btn']}; border: 1px solid transparent; border-radius: 5px; padding: 5px 10px; color: {c['text']}; }}
QPushButton:hover {{ background: {c['btn_hi']}; color: {c['fg']}; }}
QPushButton:disabled {{ color: #5a5a5a; }}
QPushButton#primary {{ background: {c['accent']}; color: #e6f6fd; font-weight: 600; padding: 5px 14px; }}
QPushButton#primary:hover {{ background: {c['accent_hi']}; color: #ffffff; }}
QPushButton#primary:disabled {{ background: #1c3a41; color: #6f8a90; }}
QPushButton#danger {{ background: #3a2423; color: #f0b3ae; padding: 5px 14px; }}
QPushButton#danger:hover {{ background: #4a2b2a; }}
QPushButton#sm {{ padding: 2px 8px; font-size: 8.5pt; }}
QPushButton#pill {{ background: #262626; border: 0; border-radius: 10px; padding: 4px 11px; color: {c['muted']}; }}
QPushButton#pill:hover {{ background: #333333; color: {c['fg']}; }}
QPushButton#pill:checked {{ background: {c['accent_soft']}; color: {c['fg']}; border: 1px solid {c['accent_hi']}; padding: 3px 10px; }}
QPushButton#pill:checked:hover {{ background: {c['accent_soft_hi']}; }}

/* segmented */
QFrame#seg {{ background: {c['field']}; border: 1px solid {c['line']}; border-radius: 6px; }}
QFrame#seg QPushButton {{ background: transparent; border: 0; border-radius: 4px; padding: 3px 8px; color: {c['muted']}; }}
QFrame#seg QPushButton:hover {{ background: #242424; color: {c['fg']}; }}
QFrame#seg QPushButton:checked {{ background: {c['accent_soft']}; color: {c['fg']}; }}

/* ---- right panel (3D Lite Fast) ---- */
QScrollArea#side {{ background: {c['panel']}; border: 0; border-left: 1px solid {c['line_soft']}; }}
QWidget#sideInner {{ background: {c['panel']}; }}
QFrame#sec {{ background: {c['card']}; border-radius: 7px; }}
QWidget#secBody {{ background: transparent; }}
QPushButton#secHead {{ background: transparent; border: 0; color: {c['fg']}; font-weight: 600;
  font-size: 8.5pt; text-align: left; padding: 8px 4px 8px 10px; letter-spacing: 0.4px; }}
QPushButton#secHead:hover {{ color: #ffffff; }}
QLabel#secSt {{ color: {c['muted']}; font-size: 8.5pt; padding-right: 10px; }}
QLabel#rowLabel {{ color: {c['muted']}; }}
QLabel#kvVal {{ color: {c['fg']}; font-family: {MONO}; font-size: 8.5pt; }}
QLabel#note {{ color: {c['muted']}; font-size: 8.5pt; }}
QLabel#note[kind="ok"] {{ color: {c['accent_text']}; }}
QLabel#note[kind="bad"] {{ color: {c['bad']}; }}

/* fields */
QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit {{ background: {c['field']}; border: 1px solid {c['line']};
  border-radius: 5px; padding: 3px 5px; color: {c['text']}; selection-background-color: {c['accent_soft_hi']}; }}
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover {{ border-color: #4b4b4b; }}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{ border-color: {c['accent_hi']}; }}
QAbstractSpinBox#num {{ font-family: {MONO}; color: {c['accent_text']}; padding-right: 6px; }}
QAbstractSpinBox#num:disabled {{ color: {c['faint']}; }}
QComboBox {{ padding-right: 18px; }}
QComboBox::drop-down {{ border: 0; width: 16px; }}
QComboBox::down-arrow {{ image: url({a}/down.svg); width: 8px; height: 5px; }}
QComboBox QAbstractItemView {{ background: #262626; border: 1px solid {c['plf_line']}; color: {c['plf_fg']};
  selection-background-color: {c['accent_soft']}; outline: 0; padding: 2px; }}
QPlainTextEdit {{ font-family: {MONO}; font-size: 8pt; color: {c['muted']}; }}
QCheckBox {{ color: {c['text']}; spacing: 6px; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid #4a4a4a; border-radius: 3px; background: {c['field']}; }}
QCheckBox::indicator:checked {{ background: {c['accent_hi']}; border-color: {c['accent_hi']}; image: url({a}/check.svg); }}

/* sliders / progress */
QSlider::groove:horizontal {{ height: 4px; background: #303030; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; background: {c['accent_hi']}; border-radius: 6px; }}
QSlider::handle:horizontal:hover {{ background: #5fd8ef; }}
QSlider::handle:horizontal:disabled {{ background: #3a3a3a; }}
QProgressBar {{ background: #262626; border: 0; border-radius: 2px; max-height: 4px; min-height: 4px; }}
QProgressBar::chunk {{ background: {c['accent_hi']}; border-radius: 2px; }}

/* menus */
QMenu {{ background: #262626; border: 1px solid {c['plf_line']}; border-radius: 6px; padding: 6px; }}
QMenu::item {{ padding: 6px 22px 6px 10px; border-radius: 4px; color: {c['plf_fg']}; }}
QMenu::item:selected {{ background: {c['plf_hover']}; }}
QMenu::item:disabled {{ color: {c['faint']}; }}
QMenu::separator {{ height: 1px; background: {c['plf_line']}; margin: 4px 2px; }}
QMenu::icon {{ padding-left: 6px; }}
QMenu::indicator {{ width: 13px; height: 13px; left: 6px; border: 1px solid #4a4a4a; border-radius: 3px; background: {c['field']}; }}
QMenu::indicator:checked {{ background: {c['accent_hi']}; border-color: {c['accent_hi']}; image: url({a}/check.svg); }}

/* message boxes */
QMessageBox {{ background: {c['card']}; }}
QMessageBox QLabel {{ color: {c['fg']}; }}

/* scrollbars */
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #414141; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #414141; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {c['line_soft']}; }}
"""


def dark_titlebar(widget) -> None:
    """Windows 10/11: dark native title bar (like Photo Lite Fast)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new / old)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                break
        cap = ctypes.c_int(0x00202020)  # DWMWA_CAPTION_COLOR (BGR) — Win11
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), 4)
    except Exception:  # noqa: BLE001
        pass


def qcolor(key: str) -> QColor:
    return QColor(C[key])
