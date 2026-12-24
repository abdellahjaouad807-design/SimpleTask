"""Fenêtres de dialogue : modifier une fiche, libérer de la mémoire."""
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFormLayout,
                             QHBoxLayout, QLineEdit, QPlainTextEdit, QRadioButton, QScrollArea,
                             QVBoxLayout, QWidget)

from ..modele import RISQUE_LABEL, fmt_mo
from . import theme
from .theme import button, label

SAFETY_CHOICES = (("vital", "Vital : ne jamais fermer"), ("peut_etre_ferme", "Peut être fermé"),
                  ("inconnu", "Inconnu : je ne sais pas encore"))


class Dialog(QDialog):
    def __init__(self, win, title, heading, width=620):
        super().__init__(win)
        self.win = win
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24, 20, 24, 20)
        self.box.setSpacing(10)
        self.box.addWidget(label(heading, "h2", wrap=True))
        theme.dark_title_bar(self, win.is_dark())

    def buttons(self, text, slot, cancel="Annuler"):
        """Boutons du bas : l'action principale, puis Annuler. Retourne le bouton principal."""
        row = QHBoxLayout()
        row.addStretch()
        ok = button(text, slot, accent=True)
        row.addWidget(ok)
        row.addWidget(button(cancel, self.reject))
        self.box.addSpacing(6)
        self.box.addLayout(row)
        return ok


def text_area(value, height=84):
    t = QPlainTextEdit(value)
    t.setFixedHeight(height)
    t.setTabChangesFocus(True)
    return t


def safety_radios(current):
    """Choix Vital / Peut être fermé / Inconnu. Retourne (widget, fonction qui lit le choix)."""
    w, group = QWidget(), None
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    group = QButtonGroup(w)
    radios = {}
    for value, text in SAFETY_CHOICES:
        r = radios[value] = QRadioButton(text)
        r.setChecked(value == current)
        group.addButton(r)
        lay.addWidget(r)
    return w, lambda: next((v for v, r in radios.items() if r.isChecked()), "inconnu")


class EditDialog(Dialog):
    def __init__(self, win, name):
        super().__init__(win, "Modifier l'explication", name)
        self.name = name
        e = win.data.kb.get(name) or {}
        self.box.addWidget(label("Ce que c'est (une phrase simple) :"))
        self.desc = text_area(e.get("description", ""))
        self.box.addWidget(self.desc)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        radios, self.category = safety_radios(e.get("categorie", "inconnu"))
        form.addRow("Catégorie :", radios)
        self.risque = QComboBox()
        for key in ("", "aucun", "faible", "eleve"):
            self.risque.addItem(RISQUE_LABEL[key], key)
        self.risque.setCurrentIndex(max(self.risque.findData(e.get("risque", "")), 0))
        form.addRow("Risque si on le ferme :", self.risque)
        self.editeur = QLineEdit(e.get("editeur", ""))
        form.addRow("Éditeur :", self.editeur)
        self.box.addLayout(form)
        if e.get("chemin"):
            self.box.addWidget(label(f"Emplacement : {e['chemin']}", "muted", wrap=True))
        self.buttons("Enregistrer", self.save)

    def save(self):
        self.win.data.kb.update_entry(self.name, self.desc.toPlainText(), self.category(),
                                      self.risque.currentData() or None, self.editeur.text())
        self.accept()


class FreeRamDialog(Dialog):
    """Liste des applications à fermer ; les boutons restent visibles même si elle est longue."""

    def __init__(self, win, rows):
        super().__init__(win, "Libérer de la RAM", "Libérer de la mémoire")
        self.rows = rows
        self.box.addWidget(label(
            "Ces applications peuvent être fermées. Décochez celles que vous utilisez : ce qui "
            "n'y est pas enregistré sera perdu. Les processus vitaux, inconnus, suspects et ceux "
            "de la liste blanche ne sont jamais proposés.", "muted", wrap=True))
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 8, 0)
        self.checks = []
        for r in rows:
            weak = r.entry.get("risque") == "faible"
            c = QCheckBox(f"{r.display}  —  {fmt_mo(r.g.ram)}".replace("&", "&&")
                          + ("   (une fonction s'arrêtera)" if weak else ""))
            c.setChecked(not weak)  # risque « faible » : à cocher soi-même
            c.toggled.connect(self._update)
            lay.addWidget(c)
            self.checks.append(c)
        lay.addStretch()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(inner)
        limit = round(win.screen().availableGeometry().height() * 0.5)
        self.scroll.setMinimumHeight(min(inner.sizeHint().height() + 4, limit))
        self.box.addWidget(self.scroll, 1)
        self.total = label("")
        self.total.setFont(theme.font(10, bold=True))
        self.box.addWidget(self.total)
        self.ok = self.buttons("Fermer la sélection", self.accept)
        self._update()

    def chosen(self):
        return [r for r, c in zip(self.rows, self.checks) if c.isChecked()]

    def _update(self, *_):
        ch = self.chosen()
        self.total.setText(f"{len(ch)} application(s) choisie(s) · environ "
                           f"{fmt_mo(sum(r.g.ram for r in ch))} libérés")
        self.ok.setEnabled(bool(ch))
