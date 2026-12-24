"""Fenêtre principale : menu latéral, pages, rafraîchissement, icône près de l'horloge."""
import ctypes
import os
import sys
import time
import traceback

from PyQt6.QtCore import QByteArray, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QPainter
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QMainWindow, QMenu, QPushButton,
                             QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import actions, config, instance
from ..modele import Monitor, close_rows, fmt_mo, ram_candidates, record_closed, row_can_close
from . import theme
from .dialogs import FreeRamDialog
from .ia_page import IAPage
from .pages import JournalPage, PerfPage, ProcessPage, TodoPage
from .settings_page import SettingsPage
from .theme import label

HIDDEN_REFRESH_S = 10   # cadence quand la fenêtre est cachée : presque rien à faire
NAV = (("proc", "Processus"), ("perf", "Performances"), ("todo", "À compléter"),
       ("ia", "Assistant IA"), ("log", "Journal"))


def app_icon():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
    return QIcon(os.path.join(base, "assets", "simpletask.ico"))


class NavButton(QPushButton):
    """Entrée du menu : icône, texte, barre d'accent si active, compteur à droite."""

    def __init__(self, win, key, text, slot, checkable=True):
        super().__init__("  " + text)
        self.win, self.key, self.badge = win, key, ""
        self.setObjectName("nav")
        self.setCheckable(checkable)
        self.setAutoExclusive(checkable)
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda _=False: slot())
        self.toggled.connect(lambda _: self.recolor())

    def recolor(self):
        pal = self.win.pal
        self.setIcon(theme.glyph(self.key, pal["accent"] if self.isChecked() else pal["fg"]))

    def set_badge(self, text):
        if text != self.badge:
            self.badge = text
            self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.win.pal["accent"]))
            p.drawRoundedRect(QRect(0, self.height() // 2 - 9, 3, 18), 1.5, 1.5)
        if self.badge:
            p.setFont(theme.font(9))
            p.setPen(QColor(self.win.pal["muted"]))
            p.drawText(self.rect().adjusted(0, 0, -12, 0),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.badge)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.data = Monitor()
        self.pal = theme.PALETTES[self.data.settings["theme"]]
        self.busy = self.quitting = False
        self._said_until = 0.0
        self.setWindowTitle(f"{config.APP_NAME} — gestionnaire de tâches")
        self.setWindowIcon(app_icon())
        self.save_timer = QTimer(self, singleShot=True, interval=500)
        self.save_timer.timeout.connect(self.data.save_settings)

        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._sidebar())
        self.stack = QStackedWidget()
        self.status = label("", "muted")
        self.status.setContentsMargins(24, 0, 24, 8)
        right = QWidget()
        right.setObjectName("page")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self.stack, 1)
        rl.addWidget(self.status)
        lay.addWidget(right, 1)
        self.setCentralWidget(root)
        self.pages = {"proc": ProcessPage(self), "perf": PerfPage(self), "todo": TodoPage(self),
                      "ia": IAPage(self), "log": JournalPage(self), "settings": SettingsPage(self)}
        for page in self.pages.values():
            self.stack.addWidget(page)

        self.setMinimumSize(980, 640)
        area = self.screen().availableGeometry()
        self.resize(min(1500, int(area.width() * 0.92)), min(860, int(area.height() * 0.9)))
        geo = self.data.settings.get("fenetre")
        if geo:
            self.restoreGeometry(QByteArray.fromHex(geo.encode("ascii")))

        self._tray()
        self.apply_theme()
        self.show_page("proc")
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self._tick)
        self.timer.start(20)
        if self.data.kb.recovered is not None:
            QTimer.singleShot(700, self._tell_recovered)

    # ---------- construction ----------
    def _sidebar(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(226)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(8, 16, 8, 12)
        lay.setSpacing(2)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 14)
        logo = label()
        logo.setPixmap(app_icon().pixmap(28, 28))
        brand.addWidget(logo)
        brand.addWidget(label(config.APP_NAME, "h2"))
        brand.addStretch()
        lay.addLayout(brand)
        self.nav = {}
        for key, text in NAV:
            self.nav[key] = NavButton(self, key, text, lambda k=key: self.show_page(k))
            lay.addWidget(self.nav[key])
        lay.addStretch()
        self.b_theme = NavButton(self, "theme", "", self.toggle_theme, checkable=False)
        lay.addWidget(self.b_theme)
        self.nav["settings"] = NavButton(self, "settings", "Réglages",
                                         lambda: self.show_page("settings"))
        lay.addWidget(self.nav["settings"])
        return side

    def _tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(config.APP_NAME)
        self.tray_menu = QMenu(self)
        self.tray_menu.addAction("Ouvrir SimpleTask", self.bring_up)
        self.tray_menu.addAction("Libérer de la RAM…", lambda: (self.bring_up(), self.free_ram()))
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Quitter", self.quit)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(lambda why: self.bring_up() if why in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.show()

    # ---------- thème, pages ----------
    def is_dark(self):
        return self.data.settings["theme"] == "sombre"

    def apply_theme(self):
        self.pal = theme.PALETTES[self.data.settings["theme"]]
        QApplication.instance().setPalette(theme.palette(self.pal))
        QApplication.instance().setStyleSheet(theme.stylesheet(self.pal))
        theme.dark_title_bar(self, self.is_dark())
        self.b_theme.setText("  Thème clair" if self.is_dark() else "  Thème sombre")
        for b in (*self.nav.values(), self.b_theme):
            b.recolor()
        for page in self.pages.values():
            page.apply_theme()

    def toggle_theme(self):
        self.data.settings["theme"] = "clair" if self.is_dark() else "sombre"
        self.data.save_settings()
        self.apply_theme()

    def show_page(self, key):
        self.nav[key].setChecked(True)
        self.stack.setCurrentWidget(self.pages[key])
        self.pages[key].on_show()

    def showing(self, page):
        return (self.stack.currentWidget() is page and self.isVisible()
                and not self.isMinimized())

    def say(self, text, seconds=5):
        """Message de la barre du bas, gardé quelques secondes."""
        self.status.setText(text)
        self._said_until = time.monotonic() + seconds

    def save_soon(self):
        self.save_timer.start()

    # ---------- rafraîchissement ----------
    def _tick(self):
        try:
            self.refresh()
        finally:
            seen = self.isVisible() and not self.isMinimized()
            every = max(1.0, float(self.data.settings["rafraichissement_s"]))
            self.timer.start(int((every if seen else max(every, HIDDEN_REFRESH_S)) * 1000))

    def refresh(self):
        created = self.data.refresh()
        n = len(self.data.kb.unknowns())
        self.nav["todo"].set_badge(str(n) if n else "")
        for page in self.pages.values():
            page.on_refresh(created)
        if not self.busy and time.monotonic() > self._said_until:
            self.status.setText(self.data.summary(created))

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.WindowStateChange and hasattr(self, "timer"):
            if not self.isMinimized():
                self.timer.start(0)  # fenêtre ré-affichée : à jour tout de suite

    def _tell_recovered(self):
        when = self.data.kb.recovered
        theme.warn(self, "Base réparée",
                   "Le fichier de la base de processus était abîmé.\n\n"
                   + (f"La sauvegarde du {when} a été reprise." if when else
                      "Aucune sauvegarde valide n'a été trouvée : la base initiale a été recréée.")
                   + "\n\nLe fichier abîmé est gardé dans le dossier des données (Réglages).")

    # ---------- fermeture de processus ----------
    def close_row(self, r):
        if r is None or self.busy:
            return
        ok, reason = row_can_close(r)
        if not ok:
            theme.info(self, config.APP_NAME, reason)
            return
        extra = ""
        if r.category == "inconnu" and not r.impostor:
            extra = ("\n\nAttention : SimpleTask ne sait pas ce qu'est ce processus. Le fermer "
                     "pourrait faire planter un programme.")
        if theme.ask(self, "Fin de tâche",
                     f"Fermer « {r.display} » ({len(r.g.pids)} processus, {fmt_mo(r.g.ram)}) ?\n\n"
                     "Ce qui n'est pas enregistré dans cette application sera perdu." + extra,
                     "Fermer"):
            self.close_groups([r], "Fermeture manuelle")

    def free_ram(self):
        if self.busy:
            return
        rows = ram_candidates(self.data.rows.values())
        if not rows:
            theme.info(self, "Libérer de la RAM",
                       "Rien à fermer : aucune application « Peut être fermé » n'utilise beaucoup "
                       "de mémoire en ce moment.")
            return
        dlg = FreeRamDialog(self, rows)
        if dlg.exec():
            self.close_groups(dlg.chosen(), "Libérer de la RAM")

    def close_groups(self, rows, origine):
        self.busy = True
        self.status.setText("Fermeture en cours…")
        self.pages["proc"].render_detail()
        pids = self.data.scanner.self_pids
        theme.run_bg(lambda: close_rows(rows, pids),
                     lambda results, err: self._closed(results, err, origine))

    def _closed(self, results, err, origine):
        self.busy = False
        if err:
            theme.warn(self, config.APP_NAME, f"Erreur : {err}")
            return
        freed, denied = record_closed(results, self.data.journal, origine)
        self.say(f"Terminé. Environ {fmt_mo(freed)} de mémoire libérée.")
        self.refresh()
        self.pages["log"].on_show()
        if denied and actions.is_admin():
            theme.warn(self, "Fermeture refusée",
                       "Windows a refusé de fermer : " + ", ".join(denied) + ".\n\nCe processus "
                       "est protégé par Windows ou par son éditeur.")
        elif denied and theme.ask(
                self, "Droits administrateur nécessaires",
                "Windows a refusé de fermer : " + ", ".join(denied) + ".\n\nCe programme a été "
                "lancé avec les droits administrateur : seul un programme qui a aussi ces droits "
                "peut le fermer.\n\nRelancer SimpleTask en administrateur ? (Windows vous "
                "demandera confirmation.)", "Relancer"):
            if actions.relaunch_as_admin():
                self.quit()

    def describe_with_ia(self, names=None, force=False):
        self.show_page("ia")
        self.pages["ia"].start_analysis(names, force)

    # ---------- fenêtre, zone de notification ----------
    def bring_up(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        self.timer.start(0)

    def closeEvent(self, e):
        self._remember()
        hide = self.data.settings.get("croix_cache", True) and self.tray.isVisible()
        if self.quitting or not hide:
            e.accept()
            self.quit()
            return
        e.ignore()
        self.hide()
        if not self.data.settings.get("croix_expliquee"):
            self.data.settings["croix_expliquee"] = True
            self.tray.showMessage(
                "SimpleTask continue ici", "Cliquez sur cette icône pour le rouvrir. Pour l'arrêter "
                ": clic droit puis Quitter.", app_icon(), 6000)
        self.save_soon()

    def _remember(self):
        self.data.settings["fenetre"] = bytes(self.saveGeometry().toHex()).decode("ascii")

    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        self._remember()
        self.save_all()
        self.tray.hide()
        QApplication.instance().quit()

    def save_all(self):
        ia = self.pages["ia"]
        if ia.running:
            ia.job.cancel()
        self.data.save()
        self.data.save_settings()


# ==================================================================== lancement
def _log_error(kind, value, tb):
    """Une erreur imprévue est notée dans erreurs.log ; l'application continue."""
    text = config.mask_user("".join(traceback.format_exception(kind, value, tb)))
    try:
        path = config.DATA_DIR / "erreurs.log"
        old = path.read_text(encoding="utf-8")[-40000:] if path.exists() else ""
        path.write_text(f"{old}{time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n", encoding="utf-8")
    except OSError:
        pass
    if sys.stderr:
        sys.stderr.write(text)


def _ask_existing_to_show(name):
    """Demande à la copie déjà ouverte de s'afficher. Faux si elle ne répond pas."""
    ctypes.windll.user32.AllowSetForegroundWindow(-1)
    s = QLocalSocket()
    s.connectToServer(name)
    if not s.waitForConnected(1500):
        return False
    s.write(b"show")
    s.waitForBytesWritten(1000)
    s.disconnectFromServer()
    return True


def main():
    config.ensure_dirs()
    sys.excepthook = _log_error
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SimpleTask.App")
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    token = instance.acquire(wait=15 if instance.RELAUNCH_ARG in sys.argv else 0)
    if token is None:
        if not _ask_existing_to_show(instance.name()):
            theme.info(None, config.APP_NAME, "SimpleTask est déjà ouvert (regardez aussi les "
                       "icônes cachées, près de l'horloge).")
        return
    win = MainWindow()
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.WorldAccessOption)
    QLocalServer.removeServer(instance.name())
    server.newConnection.connect(lambda: (server.nextPendingConnection(), win.bring_up()))
    server.listen(instance.name())
    app.commitDataRequest.connect(lambda _: win.save_all())  # arrêt de Windows
    win.show()
    app.exec()
    instance.release(token)
