"""Couleurs, feuille de style et petits composants partagés par toutes les pages."""
import ctypes
from functools import lru_cache

from PyQt6.QtCore import QObject, QRect, Qt, QThreadPool, QRunnable, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import QDoubleSpinBox, QLabel, QMessageBox, QPushButton

PALETTES = {
    "sombre": dict(
        bg="#1c1c1c", side="#202020", surface="#2b2b2b", surface2="#353535",
        fg="#ffffff", muted="#a6a6a6", faint="#7d7d7d", border="#3a3a3a", line="#323232",
        accent="#4cc2ff", accent_hover="#47b1e8", accent_fg="#000000", sel="#1f3a4f",
        hover="#333333", heat="#8a6a12", header="#202020",
        danger="#ff6b6b", ok="#4fd18b", warn="#ffa94d", ia="#c9a6ff",
        chart_cpu="#4cc2ff", chart_ram="#c9a6ff"),
    "clair": dict(
        bg="#fafafa", side="#f0f0f0", surface="#ffffff", surface2="#f1f1f1",
        fg="#1b1b1b", muted="#5f5f5f", faint="#8a8a8a", border="#dcdcdc", line="#f0f0f0",
        accent="#005fb8", accent_hover="#1a6fc0", accent_fg="#ffffff", sel="#d6e9fa",
        hover="#f2f6fa", heat="#ffd04a", header="#fafafa",
        danger="#c4314b", ok="#107c41", warn="#c75000", ia="#7a3fc2",
        chart_cpu="#0f6cbd", chart_ram="#8a3fd1"),
}
CAT_COLORS = {
    "vital": "#e5484d", "peut_etre_ferme": "#30a46c", "inconnu": "#8b8d98", "suspect": "#f76b15",
}

# Icônes de la police Segoe MDL2 Assets / Segoe Fluent Icons (fournies avec Windows)
GLYPHS = {"proc": "\uE7C4", "perf": "\uE9D9", "todo": "\uE897", "ia": "\uE945",
          "log": "\uE81C", "settings": "\uE713", "theme": "\uE706"}


@lru_cache(maxsize=2048)
def blend(c1, c2, step):
    """Mélange de deux couleurs, step de 0 (c1) à 40 (c2)."""
    a, b, t = QColor(c1), QColor(c2), step / 40
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def heat_step(ratio):
    return round(min(max(ratio, 0.0), 1.0) * 40)


def font(size=10, bold=False, italic=False):
    f = QFont("Segoe UI", size)
    f.setBold(bold)
    f.setItalic(italic)
    return f


@lru_cache(maxsize=1)
def _icon_family():
    have = set(QFontDatabase.families())
    return next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in have), "Segoe UI")


def glyph(name, color, size=18):
    ratio = 2
    pm = QPixmap(size * ratio, size * ratio)
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    f = QFont(_icon_family())
    f.setPixelSize(size - 1)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, GLYPHS[name])
    p.end()
    return QIcon(pm)


def palette(p):
    """Couleurs des éléments dessinés par Qt (cases à cocher, listes déroulantes, flèches)."""
    q, R = QPalette(), QPalette.ColorRole
    for role, key in ((R.Window, "bg"), (R.WindowText, "fg"), (R.Base, "surface2"),
                      (R.AlternateBase, "surface"), (R.Text, "fg"), (R.Button, "surface2"),
                      (R.ButtonText, "fg"), (R.Highlight, "accent"),
                      (R.HighlightedText, "accent_fg"), (R.PlaceholderText, "faint"),
                      (R.ToolTipBase, "surface"), (R.ToolTipText, "fg"), (R.Link, "accent"),
                      (R.Accent, "accent")):
        q.setColor(role, QColor(p[key]))
    for role in (R.Text, R.WindowText, R.ButtonText):
        q.setColor(QPalette.ColorGroup.Disabled, role, QColor(p["faint"]))
    return q


def stylesheet(p):
    return f"""
    QWidget {{ color: {p['fg']}; font-family: "Segoe UI"; font-size: 10pt; }}
    QMainWindow, QDialog, QMessageBox, #page {{ background: {p['bg']}; }}
    #side {{ background: {p['side']}; }}
    QLabel {{ background: transparent; }}
    #title {{ font-size: 18pt; font-weight: 600; }}
    #h2 {{ font-size: 13pt; font-weight: 600; }}
    #big {{ font-size: 22pt; font-weight: 600; }}
    #muted {{ color: {p['muted']}; font-size: 9pt; }}
    #faint {{ color: {p['faint']}; font-size: 9pt; }}
    #card {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px; }}
    QPushButton {{ background: {p['surface']}; border: 1px solid {p['border']};
        border-radius: 5px; padding: 6px 13px; }}
    QPushButton:hover {{ background: {p['surface2']}; }}
    QPushButton:pressed {{ background: {p['border']}; }}
    QPushButton:focus {{ border-color: {p['accent']}; }}
    QPushButton:disabled {{ color: {p['faint']}; background: {p['bg']}; }}
    QPushButton[accent="true"] {{ background: {p['accent']}; color: {p['accent_fg']};
        border-color: {p['accent']}; }}
    QPushButton[accent="true"]:hover {{ background: {p['accent_hover']}; }}
    QPushButton[accent="true"]:disabled {{ background: {p['surface2']}; color: {p['faint']};
        border-color: {p['surface2']}; }}
    #nav {{ background: transparent; border: none; border-radius: 6px; text-align: left;
        padding: 10px 12px; }}
    #nav:hover {{ background: {p['surface2']}; }}
    #nav:checked {{ background: {p['surface2']}; font-weight: 600; }}
    QLineEdit, QPlainTextEdit, QListWidget {{
        background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 5px;
        padding: 5px 8px; selection-background-color: {p['accent']};
        selection-color: {p['accent_fg']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QListWidget:focus {{ border-color: {p['accent']}; }}
    QComboBox QLineEdit {{ border: none; padding: 0 4px; }}
    QTableView {{ background: {p['surface']}; border: 1px solid {p['border']};
        border-radius: 6px; outline: none; }}
    QHeaderView {{ background: {p['header']}; border: none; }}
    QTableCornerButton::section {{ background: {p['header']}; border: none; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle {{ background: {p['faint']}; border-radius: 4px; }}
    QScrollBar::handle:vertical {{ min-height: 32px; }}
    QScrollBar::handle:horizontal {{ min-width: 32px; }}
    QScrollBar::handle:hover {{ background: {p['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QProgressBar {{ background: {p['surface2']}; border: none; border-radius: 3px;
        max-height: 6px; min-height: 6px; }}
    QProgressBar::chunk {{ background: {p['accent']}; border-radius: 3px; }}
    QMenu {{ background: {p['surface']}; border: 1px solid {p['border']}; padding: 5px; }}
    QMenu::item {{ padding: 6px 26px 6px 22px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {p['sel']}; }}
    QMenu::item:disabled {{ color: {p['faint']}; }}
    QMenu::separator {{ height: 1px; background: {p['border']}; margin: 5px 8px; }}
    QToolTip {{ background: {p['surface']}; color: {p['fg']}; border: 1px solid {p['border']};
        padding: 5px; }}
    """


def dark_title_bar(window, dark):
    """Barre de titre sombre sous Windows 10 (20H1+) et 11."""
    val = ctypes.c_int(1 if dark else 0)
    try:
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(int(window.winId())), attr, ctypes.byref(val), 4) == 0:
                break
    except (AttributeError, OSError):
        pass


# ---------------------------------------------------------------- petits composants
def label(text="", name="", wrap=False, selectable=False):
    """Texte toujours affiché tel quel : un nom de processus ou une réponse de l'IA ne peut
    pas injecter de mise en forme."""
    lbl = QLabel(text)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lbl


def tint(lbl, color):
    """Couleur propre à un texte (feuille de style locale, changée seulement si besoin)."""
    css = f"color: {color};" if color else ""
    if lbl.styleSheet() != css:
        lbl.setStyleSheet(css)


def button(text, slot=None, accent=False):
    b = QPushButton(text)
    b.setProperty("accent", accent)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    if slot:
        b.clicked.connect(lambda _=False: slot())
    return b


class Spin(QDoubleSpinBox):
    """Champ numérique que la molette ne modifie pas par accident en faisant défiler."""

    def __init__(self, value, lo, hi):
        super().__init__()
        self.setRange(lo, hi)
        self.setDecimals(0 if float(value).is_integer() else 1)
        self.setValue(float(value))
        self.setFixedSize(110, 30)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()


def _box(parent, icon, title, text):
    m = QMessageBox(parent)
    m.setIcon(icon)
    m.setWindowTitle(title)
    m.setTextFormat(Qt.TextFormat.PlainText)
    m.setText(text)
    dark_title_bar(m, getattr(parent, "is_dark", lambda: True)())
    return m


def info(parent, title, text):
    m = _box(parent, QMessageBox.Icon.Information, title, text)
    m.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
    m.exec()


def warn(parent, title, text):
    m = _box(parent, QMessageBox.Icon.Warning, title, text)
    m.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
    m.exec()


def ask(parent, title, text, yes="Oui", no="Annuler"):
    m = _box(parent, QMessageBox.Icon.Question, title, text)
    b = m.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    m.setEscapeButton(m.addButton(no, QMessageBox.ButtonRole.RejectRole))
    m.setDefaultButton(b)
    m.exec()
    return m.clickedButton() is b


class _Task(QObject):
    done = pyqtSignal(object, object)


class _Job(QRunnable):
    def __init__(self, func, task):
        super().__init__()
        self.func, self.task = func, task

    def run(self):
        try:
            result, err = self.func(), None
        except Exception as ex:  # transmis à l'interface
            result, err = None, ex
        try:
            self.task.done.emit(result, err)
        except RuntimeError:
            pass  # application fermée entre-temps


_running = set()


def run_bg(func, done):
    """Lance func hors de l'interface, puis done(résultat, erreur) dans l'interface."""
    task = _Task()
    _running.add(task)

    def finish(result, err):
        _running.discard(task)
        done(result, err)
    task.done.connect(finish, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(_Job(func, task))
