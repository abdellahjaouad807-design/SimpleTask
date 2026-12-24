"""Liste façon Gestionnaire de tâches : sections, icônes, étiquettes, cases colorées.

Colonnes : [{"key", "title", "width", "anchor" ("w"/"e"), "stretch", "kind", "menu", "sortable"}]
  kind : "name" (icône ou pastille + texte), "pill" (étiquette colorée), "heat" (fond coloré
  selon la valeur), "text".
Lignes : [{"id", "cells": {clé: texte}, "icon": QPixmap, "dot": couleur, "tip": texte,
           "pill": {clé: (texte, couleur)}, "heat": {clé: 0..1}, "fg": {clé: couleur},
           "italic": {clés}}] ou {"id", "section": titre}."""
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView, QMenu, QStyle,
                             QStyledItemDelegate, QTableView)

from . import theme

PAD = 10
ROW_H = 36
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class _Model(QAbstractTableModel):
    def __init__(self, columns):
        super().__init__()
        self.columns, self.rows = columns, []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def flags(self, index):
        if not index.isValid() or self.rows[index.row()].get("section"):
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        r, c = self.rows[index.row()], self.columns[index.column()]
        if r.get("section"):
            return r["section"] if index.column() == 0 else None
        text = str(r["cells"].get(c["key"], ""))
        if role == Qt.ItemDataRole.ToolTipRole:
            return None  # géré par la vue, seulement si le texte est coupé
        pill = r.get("pill", {}).get(c["key"])
        return f"{pill[0]} {text}".strip() if pill else text

    def headerData(self, i, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[i]["title"]
        return None


class _Header(QHeaderView):
    """En-tête à deux étages : total en gras (« 23 % ») au-dessus du titre."""

    def __init__(self, table):
        super().__init__(Qt.Orientation.Horizontal, table)
        self.table = table
        self.setSectionsClickable(True)
        self.setMinimumSectionSize(46)
        self.setHighlightSections(False)

    def sizeHint(self):
        return QSize(super().sizeHint().width(), 54)

    def paintSection(self, p, rect, i):
        t, pal = self.table, self.table.pal
        c = t.columns[i]
        p.save()
        p.fillRect(rect, QColor(pal["header"]))
        align = RIGHT if c.get("anchor") == "e" else LEFT
        inner = rect.adjusted(PAD, 0, -PAD, 0)
        extra = t.header_extra.get(c["key"])
        if extra:
            fits = t.m_head.horizontalAdvance(extra) <= inner.width()
            p.setFont(t.f_head if fits else t.f_small_bold)
            p.setPen(QColor(pal["fg"]))
            p.drawText(QRect(inner.x(), rect.y() + 6, inner.width(), 22), align, extra)
        title = c["title"]
        if t.sort_key == c["key"]:
            title += "  ↓" if t.sort_desc else "  ↑"
        p.setFont(t.f_small)
        p.setPen(QColor(pal["muted"]))
        p.drawText(QRect(inner.x(), rect.y() + 28, inner.width(), 20), align,
                   t.m_small.elidedText(title, Qt.TextElideMode.ElideRight, inner.width()))
        p.setPen(QColor(pal["border"]))
        p.drawLine(rect.right(), rect.y() + 14, rect.right(), rect.bottom())
        p.drawLine(rect.x(), rect.bottom(), rect.right(), rect.bottom())
        p.restore()


class _Delegate(QStyledItemDelegate):
    def __init__(self, table):
        super().__init__(table)
        self.t = table

    def paint(self, p, opt, index):
        t, pal, rect = self.t, self.t.pal, opt.rect
        r, c = t.model_.rows[index.row()], t.columns[index.column()]
        key, kind = c["key"], c.get("kind", "text")
        if r.get("section"):
            p.fillRect(rect, QColor(pal["surface"]))
            p.setFont(t.f_head)
            p.setPen(QColor(pal["accent"]))
            p.drawText(rect.adjusted(PAD, 6, -PAD, 0), LEFT, r["section"])
            return
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        base = pal["sel"] if selected else (pal["hover"] if index.row() == t.hover
                                            else pal["surface"])
        if kind == "heat" and not selected:
            bg = theme.blend(base, pal["heat"], theme.heat_step(r.get("heat", {}).get(key, 0)))
        else:
            bg = QColor(base)
        p.fillRect(rect, bg)
        p.setPen(QColor(pal["line"]))
        p.drawLine(rect.bottomLeft(), rect.bottomRight())
        x, right = rect.x() + PAD, rect.right() - PAD
        text = str(r["cells"].get(key, ""))
        if kind == "name":
            icon, dot = r.get("icon"), r.get("dot")
            if icon is not None:
                w = round(icon.width() / icon.devicePixelRatio())
                h = round(icon.height() / icon.devicePixelRatio())
                p.drawPixmap(x, rect.center().y() - h // 2, icon)
                x += w + PAD
            elif dot:
                self._dot(p, x, rect, dot)
                x += 10 + PAD
        elif kind == "pill" and key in r.get("pill", {}):
            name, color = r["pill"][key]
            name = t.m_small.elidedText(name, Qt.TextElideMode.ElideRight, right - x - 2 * PAD)
            w = t.m_small.horizontalAdvance(name) + 2 * PAD
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.blend(base, color, 9))
            p.drawRoundedRect(QRectF(x, rect.center().y() - 10.5, w, 22), 5, 5)
            p.restore()
            p.setFont(t.f_small)
            p.setPen(QColor(color))
            p.drawText(QRect(x + PAD, rect.y(), w, rect.height()), LEFT, name)
            x += w + 8
            if text:
                p.setPen(QColor(pal["warn"]))
                p.drawText(QRect(x, rect.y(), right - x, rect.height()), LEFT,
                           t.m_small.elidedText(text, Qt.TextElideMode.ElideRight, right - x))
            return
        italic = key in r.get("italic", ())
        p.setFont(t.f_italic if italic else t.f_normal)
        p.setPen(QColor(r.get("fg", {}).get(key, pal["fg"])))
        m = t.m_italic if italic else t.m_normal
        p.drawText(QRect(x, rect.y(), max(right - x, 0), rect.height()),
                   RIGHT if c.get("anchor") == "e" else LEFT,
                   m.elidedText(text, Qt.TextElideMode.ElideRight, max(right - x, 0)))

    @staticmethod
    def _dot(p, x, rect, color):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(x, rect.center().y() - 4.5, 10, 10))
        p.restore()


class Table(QTableView):
    selected = pyqtSignal(object)            # id de la ligne, ou None
    activated_row = pyqtSignal(object)       # double-clic ou Entrée
    context_requested = pyqtSignal(object, object)   # id, position à l'écran
    sort_requested = pyqtSignal(str)

    def __init__(self, win, columns, name, empty_text="Rien à afficher."):
        super().__init__()
        self.win, self.name, self.columns, self.empty_text = win, name, columns, empty_text
        self.pal = win.pal
        self.f_normal, self.f_small = theme.font(10), theme.font(9)
        self.f_italic, self.f_head = theme.font(10, italic=True), theme.font(11, bold=True)
        self.m_normal, self.m_small, self.m_italic = (
            QFontMetrics(f) for f in (self.f_normal, self.f_small, self.f_italic))
        self.f_small_bold, self.m_head = theme.font(8, bold=True), QFontMetrics(self.f_head)
        self.sort_key, self.sort_desc, self.header_extra = None, True, {}
        self.hover, self.current_id, self._restoring, self._auto = -1, None, False, False
        self.model_ = _Model(columns)
        self.head = _Header(self)
        self.setHorizontalHeader(self.head)
        self.setModel(self.model_)
        self.setItemDelegate(_Delegate(self))
        self.setShowGrid(False)
        self.setMouseTracking(True)
        self.setWordWrap(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(ROW_H)
        self.verticalHeader().hide()
        self.verticalHeader().setMinimumSectionSize(ROW_H)
        self.verticalHeader().setDefaultSectionSize(ROW_H)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context)
        self.doubleClicked.connect(lambda i: self._activate(i.row()))
        self.selectionModel().selectionChanged.connect(self._selection)
        h = self.head
        h.sectionClicked.connect(self._head_click)
        h.sectionResized.connect(self._resized)
        h.sectionHandleDoubleClicked.connect(lambda _: self.reset_widths())
        h.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        h.customContextMenuRequested.connect(lambda pos: self._head_menu(h.mapToGlobal(pos)))
        hidden = win.data.settings.get("colonnes_masquees", {}).get(name, [])
        for i, c in enumerate(columns[1:], 1):  # la 1re colonne reste toujours visible
            self.setColumnHidden(i, c["key"] in hidden)
        self.custom = bool(self._saved_widths())
        self._layout_columns()

    # ---------- données ----------
    def set_rows(self, rows):
        old = [r["id"] for r in self.model_.rows]
        new = [r["id"] for r in rows]
        if old == new:
            self.model_.rows = rows
            self.viewport().update()
            return
        pos = self.verticalScrollBar().value()
        self._restoring = True
        self.model_.beginResetModel()
        self.model_.rows = rows
        self.model_.endResetModel()
        self.clearSpans()
        for i, r in enumerate(rows):
            if r.get("section"):
                self.setSpan(i, 0, 1, len(self.columns))
        if self.current_id in new:
            self.selectRow(new.index(self.current_id))
        self.verticalScrollBar().setValue(pos)
        self._restoring = False
        if self.current_id is not None and self.current_id not in new:
            self.current_id = None
            self.selected.emit(None)

    def select(self, rid):
        for i, r in enumerate(self.model_.rows):
            if r["id"] == rid:
                self.selectRow(i)
                return

    def set_sort(self, key, desc):
        self.sort_key, self.sort_desc = key, desc
        self.head.viewport().update()

    def set_header_extra(self, key, text):
        if self.header_extra.get(key) != text:
            self.header_extra[key] = text
            self.head.viewport().update()

    def apply_theme(self):
        self.pal = self.win.pal
        self.viewport().update()
        self.head.viewport().update()

    # ---------- souris, clavier ----------
    def _id_at(self, row):
        if 0 <= row < len(self.model_.rows) and not self.model_.rows[row].get("section"):
            return self.model_.rows[row]["id"]
        return None

    def _selection(self, *_):
        if self._restoring:
            return
        idx = self.selectionModel().selectedRows()
        rid = self._id_at(idx[0].row()) if idx else None
        if rid != self.current_id:
            self.current_id = rid
            self.selected.emit(rid)

    def _activate(self, row):
        rid = self._id_at(row)
        if rid is not None:
            self.activated_row.emit(rid)

    def _context(self, pos):
        rid = self._id_at(self.rowAt(pos.y()))
        if rid is not None:
            self.select(rid)
            self.context_requested.emit(rid, self.viewport().mapToGlobal(pos))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.current_id is not None:
            self.activated_row.emit(self.current_id)
        else:
            super().keyPressEvent(e)

    def _set_hover(self, row):
        if row == self.hover:
            return
        old, self.hover = self.hover, row
        for r in (old, row):  # seules les deux lignes concernées sont redessinées
            if r >= 0:
                self.viewport().update(0, self.rowViewportPosition(r), self.viewport().width(),
                                       ROW_H)

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        row = self.rowAt(int(e.position().y()))
        self._set_hover(row)
        idx = self.indexAt(e.position().toPoint())
        tip = ""
        if idx.isValid() and self._id_at(row) is not None:
            text = str(self.model_.rows[row]["cells"].get(self.columns[idx.column()]["key"], ""))
            if self.m_normal.horizontalAdvance(text) > self.columnWidth(idx.column()) - 2 * PAD:
                tip = text  # texte coupé : la bulle le montre en entier
        if tip != self.viewport().property("tip"):
            self.viewport().setProperty("tip", tip)
            # texte brut garanti : une bulle interprète sinon le HTML
            self.viewport().setToolTip(
                "<p>" + tip.replace("&", "&amp;").replace("<", "&lt;") + "</p>" if tip else "")

    def leaveEvent(self, e):
        self._set_hover(-1)
        super().leaveEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.model_.rows:
            p = QPainter(self.viewport())
            p.setPen(QPen(QColor(self.pal["muted"])))
            p.drawText(self.viewport().rect().adjusted(40, 0, -40, 0),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.empty_text)

    # ---------- colonnes ----------
    def _saved_widths(self):
        return self.win.data.settings.get("colonnes", {}).get(self.name) or {}

    def _layout_columns(self):
        """Largeurs automatiques : tout tient dans la fenêtre. Dès que l'utilisateur règle une
        colonne, ses largeurs sont gardées et la dernière prend la place restante."""
        self._auto = True
        self.head.setStretchLastSection(self.custom)
        shown = [i for i in range(len(self.columns)) if not self.isColumnHidden(i)]
        saved = self._saved_widths() if self.custom else {}
        width = {i: float(saved.get(self.columns[i]["key"], self.columns[i]["width"]))
                 for i in shown}
        if not self.custom:
            avail = self.viewport().width()
            total = sum(width.values())
            grow = [i for i in shown if self.columns[i].get("stretch")] or shown[-1:]
            if avail > total:
                base = sum(width[i] for i in grow)
                for i in grow:
                    width[i] += (avail - total) * width[i] / base
            elif avail > 100:
                # pas assez de place : les colonnes de texte cèdent d'abord (jusqu'à 45 %)
                base = sum(width[i] for i in grow)
                cut = min(total - avail, base * 0.45)
                for i in grow:
                    width[i] -= cut * width[i] / base
                total -= cut
                width = {i: w * min(avail / total, 1) for i, w in width.items()}
        for i, w in width.items():
            self.setColumnWidth(i, int(w))
        self._auto = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.custom:
            self._layout_columns()

    def _resized(self, *_):
        if self._auto or not QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            return
        if not self.custom:
            self.custom = True
            self.head.setStretchLastSection(True)
        self.win.data.settings.setdefault("colonnes", {}).setdefault(self.name, {}).update(
            {c["key"]: self.columnWidth(i) for i, c in enumerate(self.columns)
             if not self.isColumnHidden(i)})
        self.win.save_soon()

    def _head_click(self, i):
        if self.columns[i].get("sortable", True):
            self.sort_requested.emit(self.columns[i]["key"])

    def set_hidden(self, key, hidden):
        for i, c in enumerate(self.columns):
            if i and c["key"] == key:
                self.setColumnHidden(i, hidden)
        self.win.data.settings.setdefault("colonnes_masquees", {})[self.name] = [
            c["key"] for i, c in enumerate(self.columns) if self.isColumnHidden(i)]
        self.win.save_soon()
        self._layout_columns()

    def reset_widths(self):
        self.win.data.settings.get("colonnes", {}).pop(self.name, None)
        self.win.save_soon()
        self.custom = False
        self._layout_columns()

    def _head_menu(self, pos):
        m = QMenu(self)
        for i, c in enumerate(self.columns[1:], 1):
            a = m.addAction(c.get("menu", c["title"]))
            a.setCheckable(True)
            a.setChecked(not self.isColumnHidden(i))
            a.toggled.connect(lambda on, k=c["key"]: self.set_hidden(k, not on))
        m.addSeparator()
        m.addAction("Largeurs d'origine", self.reset_widths)
        m.exec(pos)
