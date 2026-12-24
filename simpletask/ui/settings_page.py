"""Page Réglages."""
import os

from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLineEdit,
                             QListWidget, QScrollArea, QVBoxLayout, QWidget)

from .. import actions, cle_api, config, gemini
from . import theme
from .pages import Page
from .theme import Spin, button, label

WATCH_FIELDS = (
    ("rafraichissement_s", "Mise à jour de la liste toutes les (secondes)", 1, 30),
    ("seuil_cpu", "Badge « Gourmand » au-delà de (% du processeur)", 1, 100),
    ("seuil_ram_mo", "… ou au-delà de (Mo de mémoire)", 50, 32000),
    ("suspect_cpu", "Inconnu suspect s'il dépasse (% du processeur)", 5, 100),
    ("suspect_duree_s", "… pendant plus de (secondes)", 10, 3600),
)
IA_FIELDS = (
    ("taille_lot", "Processus par requête (taille des lots)", 1, 25),
    ("delai_attente_s", "Délai d'attente d'une réponse (secondes)", 5, 180),
    ("tentatives_max", "Nombre maximal de tentatives par modèle", 1, 6),
    ("delai_relance_s", "Attente avant un nouvel essai (secondes, puis doublée)", 1, 60),
    ("pause_entre_lots_s", "Pause entre deux lots (secondes)", 0, 120),
)


def _row(*widgets):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        lay.addWidget(x)
    lay.addStretch()
    return w


class SettingsPage(Page):
    def __init__(self, win):
        super().__init__(win, "Réglages")
        inner = QWidget()
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, 12, 12)
        self.body.setSpacing(16)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        self.box.addWidget(scroll, 1)
        s, cfg = self.data.settings, self.data.ia_cfg

        card = self._card("Fenêtre")
        self.tray = QCheckBox("La croix cache SimpleTask près de l'horloge au lieu de le quitter")
        self.tray.setChecked(bool(s.get("croix_cache", True)))
        self.tray.toggled.connect(self._save_tray)
        card.addWidget(self.tray)

        card = self._card("Surveillance")
        form = self._form(card)
        self.fields = {}
        for key, text, lo, hi in WATCH_FIELDS:
            self.fields[key] = Spin(s[key], lo, hi)
            form.addRow(text, self.fields[key])
        card.addWidget(label("Liste blanche : ces processus ne sont jamais proposés à la "
                             "fermeture.", "muted", wrap=True))
        self.white = QListWidget()
        self.white.setFixedHeight(110)
        self.white.setMaximumWidth(460)
        card.addWidget(self.white)
        card.addWidget(_row(button("Enregistrer", self.save, accent=True),
                            button("Retirer de la liste blanche", self._remove_white)))

        card = self._card(
            "Assistant IA (Google Gemini)",
            "Fonction facultative : elle décrit les processus inconnus. La clé n'est jamais écrite "
            "dans un fichier : elle vient de la variable GEMINI_API_KEY ou du Gestionnaire "
            "d'identification Windows. Chacun utilise sa propre clé (gratuite sur "
            "aistudio.google.com).")
        self.ia_active = QCheckBox("Activer l'assistant IA")
        self.ia_active.setChecked(cfg["active"])
        card.addWidget(self.ia_active)
        form = self._form(card)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Collez votre clé ici")
        self.key.setFixedWidth(330)
        form.addRow("Clé API", _row(self.key, button("Enregistrer la clé", self._save_key),
                                    button("Supprimer", self._delete_key)))
        self.key_status = label("", "muted")
        form.addRow("", self.key_status)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setFixedSize(330, 32)
        self.model.setCurrentText(cfg["modele"])
        form.addRow("Modèle", _row(self.model,
                                   button("Lister les modèles disponibles", self._list_models),
                                   button("Tester la connexion", self._test)))
        self.backup = QLineEdit(", ".join(cfg["modeles_secours"]))
        self.backup.setFixedWidth(330)
        form.addRow("Modèles de secours", _row(self.backup, label(
            "séparés par des virgules", "muted")))
        self.ia_fields = {}
        for key, text, lo, hi in IA_FIELDS:
            self.ia_fields[key] = Spin(cfg[key], lo, hi)
            form.addRow(text, self.ia_fields[key])
        self.consent = label("", "muted")
        self.b_revoke = button("Retirer mon accord d'envoi", self._revoke)
        card.addWidget(_row(self.consent, self.b_revoke))
        card.addWidget(_row(button("Enregistrer les réglages de l'IA", self.save_ia, accent=True)))

        admin = actions.is_admin()
        card = self._card("Système et données", (
            "SimpleTask fonctionne en administrateur." if admin else
            "SimpleTask fonctionne sans droits administrateur (suffisant pour lire). Certains "
            "processus ne peuvent être fermés qu'en administrateur."))
        b_admin = button("Relancer en administrateur", self._admin)
        b_admin.setVisible(not admin)
        card.addWidget(_row(b_admin, button("Ouvrir le dossier des données",
                                            lambda: os.startfile(config.DATA_DIR))))
        card.addWidget(label(f"Version {config.VERSION}. Sans l'assistant IA, rien ne quitte ce "
                             "PC.", "muted"))
        self.body.addStretch()

    def _card(self, title, text=""):
        frame = QFrame()
        frame.setObjectName("card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(label(title, "h2"))
        if text:
            lay.addWidget(label(text, "muted", wrap=True))
        self.body.addWidget(frame)
        return lay

    @staticmethod
    def _form(card):
        form = QFormLayout()
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(8)
        card.addLayout(form)
        return form

    def on_show(self):
        s = self.data.settings
        self.white.clear()
        self.white.addItems(s["liste_blanche"])
        self._key_status()
        since = s.get("ia_consentement")
        self.consent.setText(f"Accord d'envoi à Google donné le {since}." if since else
                             "Vous n'avez pas encore donné votre accord d'envoi.")
        self.b_revoke.setVisible(bool(since))

    # ---------- fenêtre et surveillance ----------
    def _save_tray(self, on):
        self.data.settings["croix_cache"] = on
        self.data.save_settings()

    def _remove_white(self):
        for item in self.white.selectedItems():
            self.white.takeItem(self.white.row(item))

    def save(self):
        s = self.data.settings
        for key, spin in self.fields.items():
            whole = key in ("rafraichissement_s", "seuil_ram_mo", "suspect_duree_s")
            s[key] = int(spin.value()) if whole else spin.value()
        s["liste_blanche"] = [self.white.item(i).text() for i in range(self.white.count())]
        self.data.save_settings()
        self.win.say("Réglages enregistrés.")
        self.win.refresh()

    def _admin(self):
        if actions.relaunch_as_admin():
            self.win.quit()

    # ---------- assistant IA ----------
    def _key_status(self):
        key, src = cle_api.get_key()
        self.key_status.setText({
            "environnement": f"Clé trouvée dans la variable GEMINI_API_KEY ({cle_api.mask(key)}).",
            "windows": f"Clé enregistrée dans Windows ({cle_api.mask(key)}).",
        }.get(src, "Aucune clé configurée : l'assistant IA est indisponible."))

    def _save_key(self):
        text = self.key.text().strip()
        if not text:
            return
        try:
            cle_api.store(text)
        except (OSError, ValueError) as ex:
            theme.warn(self.win, "Clé API", str(ex))
            return
        self.key.clear()
        self._key_status()
        self.win.say("Clé enregistrée.")

    def _delete_key(self):
        if theme.ask(self.win, "Clé API", "Supprimer la clé enregistrée dans le Gestionnaire "
                     "d'identification Windows ?", "Supprimer"):
            cle_api.delete()
            self._key_status()

    def _revoke(self):
        self.data.settings.pop("ia_consentement", None)
        self.data.save_settings()
        self.on_show()

    def _cfg(self):
        cfg = dict(self.data.ia_cfg, active=self.ia_active.isChecked(),
                   modele=self.model.currentText().strip().replace("models/", ""),
                   modeles_secours=[m.strip().replace("models/", "")
                                    for m in self.backup.text().split(",") if m.strip()])
        for key, spin in self.ia_fields.items():
            whole = key in ("taille_lot", "tentatives_max")
            cfg[key] = int(spin.value()) if whole else spin.value()
        return cfg

    def save_ia(self):
        gemini.save_config(self._cfg())
        self.data.ia_cfg = gemini.load_config()
        self.win.say("Réglages de l'assistant IA enregistrés.")

    def _ask_google(self, done):
        """Demande la liste des modèles (ne consomme pas de quota), puis done(modèles)."""
        key, _ = cle_api.get_key()
        cfg = self._cfg()
        cfg.update(active=True, modele=cfg["modele"] or "-")
        try:
            client = gemini.GeminiClient(cfg, key)
        except gemini.GeminiError as e:
            theme.info(self.win, "Assistant IA", e.user_message())
            return
        self.key_status.setText("Interrogation de Google…")

        def finish(models, err):
            self._key_status()
            if err:
                text = err.user_message() if isinstance(err, gemini.GeminiError) else str(err)
                theme.warn(self.win, "Assistant IA", gemini.scrub(text, key))
            else:
                done(models)
        theme.run_bg(client.list_models, finish)

    def _list_models(self):
        def done(models):
            current = self.model.currentText()
            self.model.clear()
            self.model.addItems(models)
            self.model.setCurrentText(current)
            theme.info(self.win, "Assistant IA",
                       f"{len(models)} modèles disponibles pour votre clé. Choisissez-en un dans "
                       "la liste « Modèle » (les modèles « flash » ou « flash-lite » conviennent).")
        self._ask_google(done)

    def _test(self):
        model = self._cfg()["modele"]

        def done(models):
            if model in models:
                theme.info(self.win, "Assistant IA", f"Connexion réussie. Le modèle « {model} » "
                           "est disponible pour votre clé.")
            else:
                theme.warn(self.win, "Assistant IA", f"La clé fonctionne, mais le modèle "
                           f"« {model} » n'est pas disponible. Choisissez-en un autre.")
        self._ask_google(done)
