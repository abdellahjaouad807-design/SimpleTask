"""Pages Processus, Performances, À compléter et Journal."""
import time
from collections import deque

from PyQt6.QtCore import QFileInfo, QPointF, QSize, Qt
from PyQt6.QtGui import (QColor, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen,
                         QShortcut)
from PyQt6.QtWidgets import (QCheckBox, QFileDialog, QFileIconProvider, QFrame, QGridLayout,
                             QHBoxLayout, QLineEdit, QMenu, QVBoxLayout, QWidget)

from .. import actions
from ..modele import (CAT_LABEL, CONF_SHORT, SORT_DESC_FIRST, advice, arrange, details, explain,
                      fmt_disk, fmt_duration, fmt_mo, fmt_pct, row_can_close)
from . import theme
from .dialogs import EditDialog
from .table import Table
from .theme import CAT_COLORS, button, label, tint


class Page(QWidget):
    def __init__(self, win, title, subtitle=""):
        super().__init__()
        self.win, self.data = win, win.data
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24, 18, 24, 6)
        self.box.setSpacing(8)
        self.top = QHBoxLayout()
        self.top.setSpacing(8)
        self.top.addWidget(label(title, "title"))
        self.top.addStretch()
        self.box.addLayout(self.top)
        if subtitle:
            self.box.addWidget(label(subtitle, "muted", wrap=True))

    def on_show(self):
        """La page devient visible."""

    def on_refresh(self, created):
        """Nouvelle mesure ; appelé pour toutes les pages, visibles ou non."""

    def apply_theme(self):
        pass


class IconCache:
    """Icônes des .exe ; quelques nouvelles par rafraîchissement, pour éviter les saccades."""

    def __init__(self):
        self.provider, self.cache = QFileIconProvider(), {}

    def get(self, path, budget):
        key = (path or "").lower()
        if key not in self.cache:
            if budget[0] <= 0:
                return None
            budget[0] -= 1
            icon = (self.provider.icon(QFileInfo(path)) if path
                    else self.provider.icon(QFileIconProvider.IconType.File))
            pm = icon.pixmap(QSize(18, 18))
            self.cache[key] = None if pm.isNull() else pm
        return self.cache[key]


class ProcessPage(Page):
    def __init__(self, win):
        super().__init__(win, "Processus")
        self.sort, self.desc = "ram", True
        self.icons = IconCache()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un processus")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self.render_rows)
        self.top.addWidget(self.search)
        self.b_end = button("✕  Fin de tâche (Suppr)", self.end_task)
        self.top.addWidget(self.b_end)
        self.top.addWidget(button("Libérer de la RAM", win.free_ram, accent=True))

        legend = QHBoxLayout()
        legend.setSpacing(6)
        for cat in ("vital", "peut_etre_ferme", "inconnu", "suspect"):
            dot = QFrame()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {CAT_COLORS[cat]}; border-radius: 5px;")
            legend.addWidget(dot)
            legend.addWidget(label(CAT_LABEL[cat], "muted"))
            legend.addSpacing(12)
        legend.addStretch()
        legend.addWidget(label("Clic droit sur les titres : choisir les colonnes", "faint"))
        legend.addSpacing(12)
        self.group = QCheckBox("Regrouper par type")
        self.group.setChecked(self.data.settings.get("grouper", True))
        self.group.toggled.connect(self._toggle_group)
        legend.addWidget(self.group)
        self.box.addLayout(legend)

        self.table = Table(win, [
            {"key": "nom", "title": "Nom", "width": 215, "kind": "name", "stretch": True},
            {"key": "statut", "title": "Statut", "width": 214, "kind": "pill"},
            {"key": "cpu", "title": "Processeur", "width": 94, "anchor": "e", "kind": "heat"},
            {"key": "ram", "title": "Mémoire", "width": 94, "anchor": "e", "kind": "heat"},
            {"key": "disk", "title": "Disque", "width": 102, "anchor": "e", "kind": "heat"},
            {"key": "net", "title": "Réseau", "width": 94, "anchor": "e", "kind": "heat",
             "menu": "Réseau (connexions actives)"},
            {"key": "gpu", "title": "GPU", "width": 70, "anchor": "e", "kind": "heat",
             "menu": "Processeur graphique (GPU)"},
            {"key": "engine", "title": "Moteur GPU", "width": 112, "sortable": False,
             "menu": "Moteur du processeur graphique"},
            {"key": "desc", "title": "Ce que c'est", "width": 340, "stretch": True,
             "sortable": False},
        ], "processus", "Aucun processus ne correspond à la recherche.")
        self.table.set_sort("ram", True)
        self.table.sort_requested.connect(self._sort)
        self.table.selected.connect(lambda _: self.render_detail())
        self.table.activated_row.connect(lambda _: self.edit())
        self.table.context_requested.connect(self._context)
        self.box.addWidget(self.table, 1)

        self.d_title = label("", "h2", selectable=True)
        self.d_advice = label("", wrap=True)
        self.d_advice.setFont(theme.font(10, bold=True))
        self.d_desc = label("", wrap=True, selectable=True)
        self.d_ia = label("", wrap=True, selectable=True)
        self.d_info = label("", "muted", wrap=True, selectable=True)
        for w in (self.d_title, self.d_advice, self.d_desc, self.d_ia, self.d_info):
            self.box.addWidget(w)
        row = QHBoxLayout()
        self.b_end2 = button("✕  Fin de tâche (Suppr)", self.end_task)
        self.b_white = button("Ajouter à la liste blanche", self.whitelist)
        self.b_edit = button("Modifier l'explication", self.edit)
        self.b_ia = button("✦ Décrire avec l'IA", self.describe)
        self.b_open = button("Ouvrir l'emplacement", self.open_location)
        for b in (self.b_end2, self.b_white, self.b_edit, self.b_ia, self.b_open):
            row.addWidget(b)
        row.addStretch()
        self.box.addLayout(row)
        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        self.render_detail()

    def keyPressEvent(self, e):
        # Suppr n'arrive ici que si le champ de recherche ne l'a pas utilisée pour lui
        if e.key() == Qt.Key.Key_Delete:
            self.end_task()
        else:
            super().keyPressEvent(e)

    def apply_theme(self):
        self.table.apply_theme()
        self.on_show()

    def on_show(self):
        self.render_rows()
        self.render_detail()

    def on_refresh(self, created):
        if not self.win.showing(self):
            return  # autre page ou fenêtre cachée : rien à redessiner
        cpu, ram_pct, _, _ = self.data.usage
        tot = self.data.scanner.totals
        self.table.set_header_extra("cpu", f"{cpu:.0f} %")
        self.table.set_header_extra("ram", f"{ram_pct:.0f} %")
        self.table.set_header_extra("disk", fmt_disk(tot["disk"]))
        self.table.set_header_extra("net", f"{tot['net']} conn.")
        if tot["gpu"] is not None:
            self.table.set_header_extra("gpu", f"{tot['gpu']:.0f} %")
        self.on_show()

    def _toggle_group(self, on):
        self.data.settings["grouper"] = on
        self.win.save_soon()
        self.render_rows()

    def _sort(self, key):
        self.desc = not self.desc if key == self.sort else key in SORT_DESC_FIRST
        self.sort = key
        self.table.set_sort(key, self.desc)
        self.render_rows()

    def render_rows(self, *_):
        pal, budget, out = self.win.pal, [12], []
        colors = {"suspect": CAT_COLORS["suspect"], "ia": pal["ia"], "vide": pal["muted"]}
        gpu_ok = self.data.scanner.gpu is not None
        for r in arrange(self.data.rows.values(), self.search.text(), self.sort, self.desc,
                         self.group.isChecked()):
            if isinstance(r, str):
                out.append({"id": "§" + r.rsplit(" (", 1)[0], "section": r})
                continue
            g, n = r.g, len(r.g.pids)
            desc, kind = explain(r)
            sub = (["▲ Gourmand"] if r.gourmand else []) + (["★"] if r.whitelisted else [])
            out.append({
                "id": g.key,
                "cells": {"nom": f"{r.display}  ({n})" if n > 1 else r.display,
                          "statut": "  ".join(sub), "cpu": fmt_pct(g.cpu), "ram": fmt_mo(g.ram),
                          "disk": fmt_disk(g.disk), "net": f"{g.net} conn.",
                          "gpu": fmt_pct(g.gpu) if gpu_ok else "—",
                          "engine": g.gpu_engine if g.gpu >= 0.05 else "", "desc": desc},
                "dot": CAT_COLORS[r.shown_cat], "icon": self.icons.get(g.path, budget),
                "pill": {"statut": (CAT_LABEL[r.shown_cat], CAT_COLORS[r.shown_cat])},
                "heat": {"cpu": g.cpu / 25, "ram": g.ram / (1500 << 20), "disk": g.disk / (5 << 20),
                         "net": g.net / 20, "gpu": g.gpu / 30},
                "fg": {"desc": colors[kind]} if kind else {},
                "italic": ("desc",) if kind == "ia" else (),
            })
        self.table.set_rows(out)

    def row(self):
        return self.data.rows.get(self.table.current_id)

    def render_detail(self):
        r, pal = self.row(), self.win.pal
        for w in (self.d_title, self.d_desc, self.d_info):
            w.setVisible(r is not None)
        if r is None:
            self.d_ia.hide()
            self.d_advice.setText("Cliquez sur une ligne pour savoir ce qu'est ce processus et "
                                  "quoi en faire.")
            tint(self.d_advice, pal["muted"])
            for b in (self.b_end, self.b_end2, self.b_white, self.b_edit, self.b_ia, self.b_open):
                b.setEnabled(False)
            return
        self.d_title.setText(f"{r.display}   ·   {r.g.name}")
        text, kind = advice(r)
        self.d_advice.setText(text)
        tint(self.d_advice, CAT_COLORS["suspect"] if kind == "suspect" else pal.get(kind, ""))
        self.d_desc.setText(r.entry.get("description") or "Aucune description validée.")
        self.d_ia.setVisible(bool(r.ia and r.category == "inconnu"))
        if r.ia:
            res = r.ia["resultat"]
            self.d_ia.setText(
                f"✦ Suggestion de l'IA, non vérifiée (confiance {CONF_SHORT[res['confidence']]}"
                f", estimation) : {res['description']}  —  Voir la page Assistant IA.")
            tint(self.d_ia, pal["ia"])
        info = details(r)
        if self.d_info.text() != info and not self.d_info.hasSelectedText():
            self.d_info.setText(info)
        ok = row_can_close(r)[0] and not self.win.busy
        self.b_end.setEnabled(ok)
        self.b_end2.setEnabled(ok)
        self.b_white.setText("Retirer de la liste blanche" if r.whitelisted
                             else "Ajouter à la liste blanche")
        # imposteur : ces actions porteraient sur la fiche de l'original
        self.b_white.setEnabled(not r.impostor)
        self.b_edit.setEnabled(not r.impostor)
        self.b_ia.setEnabled(r.category == "inconnu" and not r.impostor)
        self.b_open.setEnabled(bool(r.g.path))

    def end_task(self):
        self.win.close_row(self.row())

    def whitelist(self):
        r = self.row()
        if r and not r.impostor:
            self.data.toggle_whitelist(r.g.name)
            self.on_show()

    def edit(self):
        r = self.row()
        if r and not r.impostor and EditDialog(self.win, r.g.name).exec():
            self.win.refresh()

    def describe(self):
        r = self.row()
        if r and not r.impostor:
            self.win.describe_with_ia([r.g.name])

    def open_location(self):
        r = self.row()
        if r:
            actions.open_file_location(r.g.path)

    def _context(self, _, pos):
        r = self.row()
        if not r:
            return
        m = QMenu(self)
        for text, slot, on in (
                ("Fin de tâche…\tSuppr", self.end_task, row_can_close(r)[0]),
                (self.b_white.text(), self.whitelist, not r.impostor),
                ("Modifier l'explication…", self.edit, not r.impostor),
                ("Décrire avec l'IA…", self.describe, self.b_ia.isEnabled()),
                ("Ouvrir l'emplacement du fichier", self.open_location, bool(r.g.path))):
            m.addAction(text, slot).setEnabled(on)
        m.exec(pos)


class Chart(QWidget):
    """Courbe des 60 dernières mesures, remplie, avec une grille légère."""

    def __init__(self, win, color_key):
        super().__init__()
        self.win, self.color_key = win, color_key
        self.values = deque(maxlen=60)
        self.setMinimumHeight(160)

    def paintEvent(self, _):
        p, pal = QPainter(self), self.win.pal
        w, h = self.width() - 1, self.height() - 1
        p.setPen(QColor(pal["border"]))
        for i in range(1, 4):
            p.drawLine(0, h * i // 4, w, h * i // 4)
        for i in range(1, 6):
            p.drawLine(w * i // 6, 0, w * i // 6, h)
        color = QColor(pal[self.color_key])
        p.drawRect(0, 0, w, h)
        if len(self.values) < 2:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        step = w / (self.values.maxlen - 1)
        x0 = w - step * (len(self.values) - 1)
        pts = [QPointF(x0 + i * step, 2 + (h - 4) * (1 - min(max(v, 0), 100) / 100))
               for i, v in enumerate(self.values)]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), h)
        area.lineTo(pts[0].x(), h)
        fill = QLinearGradient(0, 0, 0, h)
        for pos, alpha in ((0, 120), (1, 25)):
            c = QColor(color)
            c.setAlpha(alpha)
            fill.setColorAt(pos, c)
        p.fillPath(area, fill)
        p.setPen(QPen(color, 2))
        p.drawPath(line)


class PerfPage(Page):
    def __init__(self, win):
        super().__init__(win, "Performances", "Les 60 dernières mesures, en direct.")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.cards = {}
        for key, title, color, stats in (
                ("cpu", "Processeur (CPU)", "chart_cpu",
                 ("Utilisation", "Applications", "Processus", "Allumé depuis")),
                ("ram", "Mémoire (RAM)", "chart_ram", ("Utilisée", "Disponible", "Total"))):
            card = QFrame()
            card.setObjectName("card")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(18, 16, 18, 16)
            big, chart, grid = label("—", "big"), Chart(win, color), QGridLayout()
            lay.addWidget(label(title, "muted"))
            lay.addWidget(big)
            lay.addWidget(chart, 1)
            values = []
            for i, name in enumerate(stats):
                grid.addWidget(label(name, "muted"), 0, i)
                values.append(label("—"))
                values[-1].setFont(theme.font(10, bold=True))
                grid.addWidget(values[-1], 1, i)
            lay.addLayout(grid)
            row.addWidget(card, 1)
            self.cards[key] = (big, chart, values)
        self.box.addLayout(row, 1)

    def on_show(self):
        cpu, pct, used, total = self.data.usage
        rows = self.data.rows.values()
        texts = {
            "cpu": (f"{cpu:.0f} %", f"{cpu:.0f} %", str(len(rows)),
                    str(sum(len(r.g.pids) for r in rows)),
                    fmt_duration(time.time() - self.data.boot_time)),
            "ram": (f"{fmt_mo(used)} / {fmt_mo(total)}", f"{pct:.0f} %", fmt_mo(total - used),
                    fmt_mo(total)),
        }
        for key, (big, chart, values) in self.cards.items():
            big.setText(texts[key][0])
            for lbl, text in zip(values, texts[key][1:]):
                lbl.setText(text)
            chart.update()

    def on_refresh(self, created):
        self.cards["cpu"][1].values.append(self.data.usage[0])
        self.cards["ram"][1].values.append(self.data.usage[1])
        if self.win.showing(self):
            self.on_show()


class TodoPage(Page):
    def __init__(self, win):
        super().__init__(win, "À compléter",
                         "Processus rencontrés sur votre PC que SimpleTask ne connaît pas encore. "
                         "Ils restent « Inconnu » tant que vous ne les avez pas validés.")
        self.top.addWidget(button("Compléter", self.edit))
        self.top.addWidget(button("Exporter pour Claude…", self.export_unknowns))
        self.top.addWidget(button("Importer…", self.import_entries))
        self.top.addWidget(button("✦ Décrire les inconnus", win.describe_with_ia, accent=True))
        self.table = Table(win, [
            {"key": "nom", "title": "Nom du fichier", "width": 230, "kind": "name"},
            {"key": "vues", "title": "Lancé", "width": 60, "anchor": "e"},
            {"key": "derniere", "title": "Dernière fois", "width": 150},
            {"key": "editeur", "title": "Éditeur", "width": 160},
            {"key": "ia", "title": "Suggestion de l'IA (à vérifier)", "width": 380,
             "stretch": True},
            {"key": "chemin", "title": "Emplacement", "width": 260, "stretch": True},
        ], "a_completer", "Rien à compléter : tous les processus rencontrés sont connus.")
        self.table.activated_row.connect(lambda _: self.edit())
        self.box.addWidget(self.table, 1)

    def apply_theme(self):
        self.table.apply_theme()
        self.on_show()

    def on_refresh(self, created):
        if created and self.win.showing(self):
            self.on_show()

    def on_show(self):
        latest, rows = self.data.ia_cache.latest_by_name(), []
        for e in self.data.kb.unknowns():
            ia, text = latest.get(e["nom"].lower()), ""
            if ia and ia.get("validation") != "rejetee":
                res = ia["resultat"]
                text = f"✦ {res['description']} (confiance {CONF_SHORT[res['confidence']]})"
            rows.append({"id": e["nom"].lower(), "dot": CAT_COLORS["inconnu"],
                         "fg": {"ia": self.win.pal["ia"]}, "italic": ("ia",),
                         "cells": {"nom": e["nom"], "vues": e.get("nb_vues", 0),
                                   "derniere": e.get("derniere_vue", "")[:16],
                                   "editeur": e.get("editeur", ""), "ia": text,
                                   "chemin": e.get("chemin", "")}})
        self.table.set_rows(rows)

    def edit(self):
        e = self.data.kb.get(self.table.current_id)
        if not e:
            theme.info(self.win, "À compléter", "Choisissez d'abord une ligne.")
        elif EditDialog(self.win, e["nom"]).exec():
            self.win.refresh()
            self.on_show()

    def export_unknowns(self):
        if not self.data.kb.unknowns():
            theme.info(self.win, "Exporter", "Aucun processus inconnu à exporter.")
            return
        path, _ = QFileDialog.getSaveFileName(self.win, "Exporter les inconnus",
                                              "processus_inconnus.txt", "Fichier texte (*.txt)")
        if not path:
            return
        try:
            n = self.data.kb.export_unknowns(path)
        except OSError as ex:
            theme.warn(self.win, "Export impossible", f"Le fichier n'a pas pu être écrit.\n\n{ex}")
            return
        theme.info(self.win, "Export terminé",
                   f"{n} processus exportés dans :\n{path}\n\n"
                   "1. Ouvrez ce fichier et copiez tout son contenu.\n"
                   "2. Collez-le dans une conversation avec Claude.\n"
                   "3. Enregistrez la réponse de Claude dans un fichier texte.\n"
                   "4. Revenez ici et cliquez sur « Importer… ».")

    def import_entries(self):
        path, _ = QFileDialog.getOpenFileName(self.win, "Importer les entrées complétées", "",
                                              "Texte ou JSON (*.txt *.json);;Tous (*.*)")
        if not path:
            return
        try:
            ok, ignored = self.data.kb.import_file(path)
        except (OSError, ValueError) as ex:
            theme.warn(self.win, "Import impossible", f"Le fichier n'a pas pu être lu.\n\n{ex}")
            return
        self.win.refresh()
        self.on_show()
        theme.info(self.win, "Import terminé",
                   f"{ok} entrée(s) importée(s)."
                   + (f"\n{ignored} entrée(s) ignorée(s) (incomplètes ou invalides)."
                      if ignored else "")
                   + "\nUne sauvegarde de la base a été faite avant l'import.")


class JournalPage(Page):
    def __init__(self, win):
        super().__init__(win, "Journal", "Historique de ce que SimpleTask a fermé.")
        self.table = Table(win, [
            {"key": "date", "title": "Date", "width": 160, "sortable": False},
            {"key": "nom", "title": "Application", "width": 220, "stretch": True,
             "sortable": False},
            {"key": "nb", "title": "Processus", "width": 90, "anchor": "e", "sortable": False},
            {"key": "ram", "title": "Mémoire libérée", "width": 130, "anchor": "e",
             "sortable": False},
            {"key": "resultat", "title": "Résultat", "width": 300, "stretch": True,
             "sortable": False},
            {"key": "origine", "title": "Comment", "width": 160, "sortable": False},
        ], "journal", "Rien n'a encore été fermé avec SimpleTask.")
        self.box.addWidget(self.table, 1)

    def apply_theme(self):
        self.table.apply_theme()

    def on_show(self):
        n = len(self.data.journal.items)
        self.table.set_rows([{"id": n - i, "cells": {
            "date": it["date"], "nom": it["nom"], "nb": it["nb_processus"],
            "ram": f"{it['ram_mo']} Mo", "resultat": it["resultat"], "origine": it["origine"]}}
            for i, it in enumerate(reversed(self.data.journal.items))])
