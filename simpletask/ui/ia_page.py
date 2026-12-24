"""Page « Assistant IA » : description des processus inconnus par Gemini.

L'IA PROPOSE, l'utilisateur DÉCIDE : aucune réponse ne modifie la base sans validation,
et aucune action (fermeture, suppression...) n'est jamais déclenchée par l'IA."""
import json
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLineEdit,
                             QPlainTextEdit, QProgressBar)

from .. import cle_api, gemini
from ..ia_cache import prepare_items
from . import theme
from .dialogs import Dialog, safety_radios, text_area
from .pages import Page
from .table import Table
from .theme import button, label, tint

CONF = {
    "high": ("Confiance élevée", "ok",
             "Identification probable. Vous pouvez la vérifier avant de la confirmer."),
    "medium": ("Confiance moyenne", "warn", "Identification à confirmer."),
    "low": ("Confiance faible", "danger", "Résultat incertain : vérifiez-le vous-même."),
}
UNKNOWN = ("Non identifié", "muted", "Aucune identification fiable n'a été possible.")
VALIDATION = {
    "proposee": ("Suggestion IA", "ia"),
    "confirmee": ("Confirmée", "ok"),
    "corrigee": ("Corrigée", "accent"),
    "rejetee": ("Rejetée", "muted"),
}


def conf_info(res):
    if res.get("identification_status") == "unknown":
        return UNKNOWN
    return CONF[res["confidence"]]


class IAPage(Page):
    def __init__(self, win):
        super().__init__(win, "Assistant IA",
                         "Gemini propose une description des processus inconnus. Ce sont des "
                         "suggestions : c'est vous qui les confirmez ou les corrigez.")
        self.job, self.preparing = None, False
        self.b_cancel = button("Annuler", self.cancel)
        self.b_run = button("✦ Décrire les inconnus", self.start_analysis, accent=True)
        self.top.addWidget(self.b_cancel)
        self.top.addWidget(self.b_run)
        row = QHBoxLayout()
        self.state = label("", "muted")
        self.b_config = button("Configurer…", lambda: win.show_page("settings"))
        row.addWidget(self.state)
        row.addWidget(self.b_config)
        row.addStretch()
        self.box.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress_text = label("", wrap=True)
        self.box.addWidget(self.progress)
        self.box.addWidget(self.progress_text)
        self.progress.hide()
        self.progress_text.hide()

        self.table = Table(win, [
            {"key": "nom", "title": "Processus", "width": 210, "kind": "name", "sortable": False},
            {"key": "produit", "title": "Logiciel", "width": 170, "sortable": False},
            {"key": "desc", "title": "Description proposée", "width": 420, "stretch": True,
             "sortable": False},
            {"key": "cat", "title": "Catégorie", "width": 150, "sortable": False},
            {"key": "conf", "title": "Confiance (estimation)", "width": 160, "kind": "pill",
             "sortable": False},
            {"key": "valid", "title": "Statut", "width": 130, "kind": "pill", "sortable": False},
        ], "ia", "Aucune identification pour l'instant.\nCliquez sur « Décrire les inconnus » "
                 "pour demander à Gemini de décrire les processus inconnus.")
        self.table.selected.connect(lambda _: self.render_detail())
        self.table.activated_row.connect(lambda _: self.confirm())
        self.box.addWidget(self.table, 1)

        self.d_title = label("", "h2", selectable=True)
        self.d_conf = label("", wrap=True)
        self.d_conf.setFont(theme.font(10, bold=True))
        self.d_desc = label("", wrap=True, selectable=True)
        self.d_info = label("", "muted", wrap=True, selectable=True)
        for w in (self.d_title, self.d_conf, self.d_desc, self.d_info):
            self.box.addWidget(w)
        row = QHBoxLayout()
        self.b_confirm = button("Confirmer…", self.confirm, accent=True)
        self.b_fix = button("Corriger…", lambda: self.confirm(True))
        self.b_reject = button("Rejeter", self.reject)
        self.b_again = button("Réanalyser", self.reanalyze)
        for b in (self.b_confirm, self.b_fix, self.b_reject, self.b_again):
            row.addWidget(b)
        row.addStretch()
        self.box.addLayout(row)
        self.box.addWidget(label(
            "Les niveaux de confiance sont une estimation donnée par l'IA, pas une probabilité "
            "vérifiée. Une suggestion de l'IA ne rend jamais un processus « sûr » ou "
            "« dangereux » : la détection des processus suspects de SimpleTask reste séparée, et "
            "l'IA ne déclenche jamais aucune action.", "faint", wrap=True))
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._poll)
        self._sync_buttons()

    # ---------- affichage ----------
    @property
    def running(self):
        return self.job is not None and not self.job.finished

    def apply_theme(self):
        self.table.apply_theme()
        self.on_show()

    def on_show(self):
        self.render_state()
        self.render()

    def _sync_buttons(self):
        self.b_run.setEnabled(not self.running and not self.preparing)
        self.b_cancel.setVisible(self.running)

    def _progress(self, text):
        self.progress_text.setText(text)
        self.progress_text.setVisible(bool(text))

    def render_state(self):
        cfg = self.data.ia_cfg
        key, src = cle_api.get_key()
        ok = False
        if not cfg["active"]:
            text = "L'assistant IA est désactivé (Réglages)."
        elif not key and not cfg.get("proxy_sans_cle"):
            text = ("Aucune clé API Gemini : l'assistant est indisponible. Le reste de SimpleTask "
                    "fonctionne normalement.")
        elif not cfg["modele"]:
            text = "Aucun modèle Gemini n'est configuré (Réglages)."
        else:
            where = {"environnement": "variable GEMINI_API_KEY",
                     "windows": "Gestionnaire d'identification Windows"}.get(src, "serveur relais")
            text, ok = f"Prêt · modèle {cfg['modele']} · clé : {where}", True
        self.state.setText(text)
        tint(self.state, "" if ok else self.win.pal["warn"])
        self.b_config.setVisible(not ok)

    def render(self):
        pal, rows = self.win.pal, []
        for rec in self.data.ia_cache.all():
            res = rec["resultat"]
            conf, color, _ = conf_info(res)
            valid, vcolor = VALIDATION.get(rec.get("validation"), VALIDATION["proposee"])
            shown = rec.get("correction") or res
            rows.append({
                "id": rec["empreinte"], "dot": pal[color],
                "cells": {"nom": rec["process_name"], "produit": shown.get("product_name", ""),
                          "desc": shown.get("description", ""), "cat": shown.get("category", "")},
                "pill": {"conf": (conf, pal[color]), "valid": (valid, pal[vcolor])},
                "fg": {"desc": pal["muted"]} if rec.get("validation") == "rejetee" else {}})
        self.table.set_rows(rows)
        self.render_detail()

    def current(self):
        return self.data.ia_cache.get(self.table.current_id) if self.table.current_id else None

    def render_detail(self):
        rec = self.current()
        for w in (self.d_title, self.d_conf, self.d_desc, self.d_info):
            w.setVisible(rec is not None)
        for b in (self.b_confirm, self.b_fix, self.b_reject):
            b.setEnabled(rec is not None)
        self.b_again.setEnabled(rec is not None and not self.running and not self.preparing)
        if not rec:
            return
        res = rec["resultat"]
        conf, color, sentence = conf_info(res)
        self.d_title.setText(rec["process_name"] + (
            f"   ·   {res['product_name']}" if res.get("product_name") else ""))
        self.d_conf.setText(f"{conf} — {sentence} " + (
            "Vérification recommandée." if res["verification_needed"]
            else "Aucune vérification particulière signalée."))
        tint(self.d_conf, self.win.pal[color])
        desc = f"Proposition de l'IA : {res['description']}"
        if rec.get("correction"):
            desc += f"\nVotre version : {rec['correction'].get('description', '')}"
        self.d_desc.setText(desc)
        sent = ", ".join(f"{k} = {v}" for k, v in rec.get("infos_techniques", {}).items())
        valid, _ = VALIDATION.get(rec.get("validation"), VALIDATION["proposee"])
        self.d_info.setText(
            f"Catégorie proposée : {res['category']}   ·   Éditeur : {res.get('publisher') or '—'}"
            f"   ·   Statut : {valid}\n"
            f"Indices utilisés par l'IA : {' ; '.join(res.get('evidence') or []) or 'aucun'}\n"
            f"Informations envoyées : {sent or '—'}\n"
            f"Analysé le {rec['date_analyse']} avec le modèle {rec['modele']}   ·   "
            f"empreinte {rec['empreinte'][:19]}…")

    # ---------- analyse ----------
    def start_analysis(self, names=None, force=False):
        if self.running or self.preparing:
            theme.info(self.win, "Assistant IA", "Une analyse est déjà en cours.")
            return
        cfg = self.data.ia_cfg = gemini.load_config()
        key, _ = cle_api.get_key()
        self.render_state()
        try:
            gemini.GeminiClient(cfg, key)  # vérifie clé, modèle et activation
        except gemini.GeminiError as e:
            theme.info(self.win, "Assistant IA indisponible", e.user_message()
                       + "\n\nLes processus inconnus restent consultables et pourront être "
                         "analysés plus tard.")
            return
        if not self.data.settings.get("ia_consentement"):
            if not ConsentDialog(self.win).exec():
                return
            self.data.settings["ia_consentement"] = time.strftime("%Y-%m-%d %H:%M")
            self.data.save_settings()
        kb = self.data.kb
        found = kb.unknowns() if names is None else [e for e in map(kb.get, names) if e]
        entries = [(e["nom"], e.get("chemin", "")) for e in found]
        if not entries:
            theme.info(self.win, "Décrire les inconnus",
                       "Aucun processus inconnu : tous les processus rencontrés sont déjà décrits "
                       "dans la base.")
            return
        self.preparing = True
        self._sync_buttons()
        self._progress("Préparation : calcul des empreintes des fichiers (sur ce PC)…")
        lookup, cache = self.data.sig.lookup, self.data.ia_cache
        theme.run_bg(lambda: prepare_items(entries, lookup, cache, force),
                     lambda result, err: self._prepared(result, err, cfg, key))

    def _prepared(self, result, err, cfg, key):
        self.preparing = False
        self._sync_buttons()
        self._progress("")
        if err:
            theme.warn(self.win, "Assistant IA", f"Préparation impossible : {err}")
            return
        to_send, cached = result
        if not to_send:
            theme.info(self.win, "Décrire les inconnus",
                       f"Déjà analysé(s) : {len(cached)} processus, les résultats sont dans la "
                       "liste. Utilisez « Réanalyser » pour en refaire un.")
        elif RunDialog(self.win, to_send, cached, cfg).exec():
            self.job = gemini.AnalysisJob(cfg, key, to_send, on_result=self.data.ia_cache.put)
            self.progress.setRange(0, len(to_send))
            self.progress.setValue(0)
            self.progress.show()
            self.job.start()
            self.timer.start()
            self._sync_buttons()
            self._poll()

    def _poll(self):
        job = self.job
        with job.lock:
            done, ok, status = job.done, job.succeeded, job.status
            finished, fatal = job.finished, job.fatal
        self.progress.setValue(done)
        self._progress(f"{done} / {job.total} traités · {job.total - done} restants · "
                       f"{ok} décrits   —   {status}")
        self.render()
        if not finished:
            return
        self.timer.stop()
        self.progress.hide()
        self._sync_buttons()
        text = f"Analyse terminée : {ok} processus décrits sur {job.total}."
        if fatal and fatal.kind == "cancelled":
            text = f"Analyse annulée : {ok} processus décrits (résultats conservés)."
        notes = list(getattr(job, "notes", []))
        if notes:
            text += f"  ·  {notes[-1]}"
        if fatal and fatal.kind != "cancelled":
            self._progress(text)
            extra = ("\n\nVous pourrez relancer « Décrire les inconnus » plus tard : seuls les "
                     "processus restants seront envoyés."
                     if fatal.kind in ("quota", "overloaded") else "")
            theme.warn(self.win, "Assistant IA", f"{fatal.user_message()}\n\n{text}{extra}")
        elif job.failed:
            self._progress(f"{text}  ({job.failed} sans réponse exploitable : "
                           f"{job.errors[0] if job.errors else 'erreur'} ; ils pourront être "
                           "réanalysés)")
        else:
            self._progress(text)

    def cancel(self):
        if self.running:
            self.job.cancel()
            self.b_cancel.hide()

    # ---------- validation par l'utilisateur ----------
    def confirm(self, correct=False):
        rec = self.current()
        if rec and ConfirmDialog(self.win, rec, correct).exec():
            self.win.refresh()
            self.render()

    def reject(self):
        rec = self.current()
        if rec:
            self.data.ia_cache.set_validation(rec["empreinte"], "rejetee")
            self.render()

    def reanalyze(self):
        rec = self.current()
        if rec:
            self.start_analysis([rec["process_name"]], force=True)


class ConsentDialog(Dialog):
    """Explication obligatoire avant le tout premier envoi."""

    def __init__(self, win):
        super().__init__(win, "Avant d'utiliser l'assistant IA", "Ce qui sera envoyé à Google")
        self.box.addWidget(label(
            "Pour décrire un processus inconnu, SimpleTask envoie au service Google Gemini, "
            "uniquement quand vous le demandez :\n"
            "  • le nom du processus (ex. RtkAudUService64.exe) ;\n"
            "  • le nom du produit, l'éditeur, la description et la version du fichier ;\n"
            "  • le nom de l'entreprise qui a signé le fichier, s'il existe.\n\n"
            "Ne sont JAMAIS envoyés : votre nom d'utilisateur, les chemins de vos dossiers, vos "
            "documents, le contenu des fichiers, les lignes de commande, vos mots de passe ou "
            "clés.\n\n"
            "Avec l'offre gratuite de Gemini, Google peut utiliser les données envoyées pour "
            "améliorer ses services. C'est à vous de décider.\n\n"
            "Les réponses sont des suggestions : elles ne ferment, ne suppriment et ne modifient "
            "jamais rien. Vous pourrez retirer votre accord dans les Réglages.", wrap=True))
        check = QCheckBox("J'ai compris et j'accepte ces envois")
        self.box.addWidget(check)
        ok = self.buttons("Accepter", self.accept, cancel="Refuser")
        ok.setEnabled(False)
        check.toggled.connect(ok.setEnabled)


class RunDialog(Dialog):
    """Confirmation avant chaque envoi, avec le contenu exact qui partira."""

    def __init__(self, win, items, cached, cfg):
        super().__init__(win, "Décrire les inconnus", f"{len(items)} processus à décrire")
        size = cfg["taille_lot"]
        text = (f"Ils seront envoyés à Google Gemini (modèle {cfg['modele']}) en "
                f"{(len(items) + size - 1) // size} requête(s) de {size} processus au maximum.")
        if cached:
            text += f"\n{len(cached)} processus déjà analysés ne seront pas renvoyés."
        self.box.addWidget(label(text + "\nVous pourrez annuler à tout moment ; les résultats "
                                 "obtenus seront conservés.", wrap=True))
        self.preview = QPlainTextEdit(json.dumps(
            [{k: v for k, v in it.items() if not k.startswith("_")} for it in items],
            ensure_ascii=False, indent=1))
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(260)
        self.preview.hide()
        show = button("Voir exactement ce qui sera envoyé", self._toggle)
        row = QHBoxLayout()
        row.addWidget(show)
        row.addStretch()
        self.box.addLayout(row)
        self.box.addWidget(self.preview)
        self.buttons("Envoyer à Gemini", self.accept)

    def _toggle(self):
        self.preview.setVisible(self.preview.isHidden())
        self.adjustSize()


class ConfirmDialog(Dialog):
    """Confirmer ou corriger une suggestion. La catégorie de SÉCURITÉ (Vital / Peut être
    fermé) est toujours choisie par l'utilisateur : l'IA ne la décide jamais."""

    def __init__(self, win, rec, correct):
        super().__init__(win, ("Corriger" if correct else "Confirmer") + " l'identification",
                         rec["process_name"])
        self.rec, self.orig = rec, rec["resultat"]
        res = rec.get("correction") or self.orig
        conf, _, sentence = conf_info(self.orig)
        self.box.addWidget(label(f"{conf} (estimation de l'IA). {sentence}", "muted", wrap=True))
        self.box.addWidget(label("Description :"))
        desc = res.get("description", "")
        self.desc = text_area("" if desc.startswith("Identification impossible") else desc)
        self.box.addWidget(self.desc)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.type = QComboBox()
        self.type.addItems(gemini.CATEGORIES)
        self.type.setCurrentText(res.get("category", "Inconnu"))
        form.addRow("Type de logiciel :", self.type)
        self.publisher = QLineEdit(res.get("publisher") or "")
        form.addRow("Éditeur :", self.publisher)
        current = (win.data.kb.get(rec["process_name"]) or {}).get("categorie", "inconnu")
        radios, self.category = safety_radios(current)
        form.addRow("Peut-on le fermer ?", radios)
        self.box.addLayout(form)
        self.box.addWidget(label("L'IA ne décide pas si un processus peut être fermé : ce choix "
                                 "reste le vôtre.", "muted", wrap=True))
        self.ok = self.buttons("Enregistrer dans la base", self.save)
        self.desc.textChanged.connect(self._sync)
        self._sync()

    def _text(self):
        return " ".join(self.desc.toPlainText().split())

    def _sync(self):
        self.ok.setEnabled(bool(self._text()))

    def save(self):
        rec, desc = self.rec, self._text()
        kind, pub = self.type.currentText(), self.publisher.text().strip()
        changed = (desc != self.orig["description"] or kind != self.orig["category"]
                   or pub != (self.orig.get("publisher") or ""))
        validation = "corrigee" if changed else "confirmee"
        correction = {"description": desc, "category": kind, "publisher": pub,
                      "product_name": self.orig.get("product_name", "")} if changed else None
        self.win.data.ia_cache.set_validation(rec["empreinte"], validation, correction)
        self.win.data.kb.update_entry(
            rec["process_name"], desc, self.category(), editeur=pub or None,
            extra={"type": kind, "ia": {
                "empreinte": rec["empreinte"], "validation": validation, "modele": rec["modele"],
                "confiance": self.orig["confidence"], "date_analyse": rec["date_analyse"]}})
        self.accept()
