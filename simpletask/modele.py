"""Ce que l'interface affiche, sans dépendre d'elle : lignes, tri, sections, conseils,
fermeture. Tout ce fichier se teste sans ouvrir de fenêtre."""
import os
import time

import psutil

from . import actions, config, gemini, safety
from .base import KnowledgeBase
from .ia_cache import IACache
from .scanner import Scanner, global_usage
from .signatures import SignatureChecker

CAT_LABEL = {
    "vital": "Vital",
    "peut_etre_ferme": "Peut être fermé",
    "inconnu": "Inconnu",
    "suspect": "Suspect",
}
CAT_ORDER = {"suspect": 0, "inconnu": 1, "peut_etre_ferme": 2, "vital": 3}
RISQUE_LABEL = {"aucun": "Aucun", "faible": "Faible", "eleve": "Élevé", "": "—"}
SIG_LABEL = {"signe": "Signé (éditeur vérifié)", "non_signe": "Non signé",
             "": "Pas encore vérifiée"}
CONF_SHORT = {"high": "élevée", "medium": "moyenne", "low": "faible"}
SECTIONS = (("app", "Applications"), ("bg", "Processus en arrière-plan"),
            ("win", "Processus Windows"))
NO_ACCESS = "inaccessible sans droits administrateur"


def fmt_mo(octets):
    mo = octets / (1024 * 1024)
    if mo >= 1024:
        return f"{mo / 1024:.1f} Go".replace(".", ",")
    return f"{mo:.0f} Mo"


def fmt_pct(v):
    return f"{v:.1f} %".replace(".", ",")


def fmt_disk(bps):
    return f"{bps / 1048576:.1f} Mo/s".replace(".", ",")


def fmt_duration(s):
    s = int(s)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return (f"{d} j " if d else "") + f"{h:02d}:{s // 60:02d}"


class Row:
    """Ce qu'on affiche pour une application (un groupe de processus)."""
    __slots__ = ("impostor", "g", "entry", "display", "category", "shown_cat", "reasons",
                 "gourmand", "is_self", "whitelisted", "signature", "editeur", "ia")


def row_can_close(r):
    return actions.can_close(r.g.name, r.category, r.is_self, r.g.path, r.signature,
                             r.entry.get("editeur", ""))


def ram_candidates(rows, min_ram=20 * 1024 * 1024):
    """Applications proposées par « Libérer de la RAM » : uniquement « Peut être fermé »,
    ni suspectes, ni en liste blanche, ni protégées, ni SimpleTask lui-même.
    (Une suggestion de l'IA ne rend jamais un processus « fermable ».)"""
    cands = [r for r in rows
             if r.shown_cat == "peut_etre_ferme" and r.category == "peut_etre_ferme"
             and not r.whitelisted and not r.is_self
             and actions.can_close(r.g.name, r.category, r.is_self)[0]
             and r.g.ram > min_ram]
    cands.sort(key=lambda r: -r.g.ram)
    return cands


def row_section(r):
    """Comme le Gestionnaire de tâches : applications (fenêtre visible), processus Windows,
    ou processus en arrière-plan."""
    if r.g.is_app and not r.is_self:
        return "app"
    windir = os.environ.get("SystemRoot", r"C:\Windows").lower() + "\\"
    path = (r.g.path or "").lower()
    if (path.startswith(windir) or (not path and safety.is_protected(r.g.name))
            or (r.category == "vital" and (r.entry.get("editeur") or "") == "Microsoft")):
        return "win"
    return "bg"


_SORT = {
    "ram": lambda r: r.g.ram,
    "cpu": lambda r: (r.g.cpu, r.g.ram),
    "disk": lambda r: (r.g.disk, r.g.ram),
    "net": lambda r: (r.g.net, r.g.ram),
    "gpu": lambda r: (r.g.gpu, r.g.ram),
    "statut": lambda r: (CAT_ORDER[r.shown_cat], -r.g.ram),
    "nom": lambda r: r.display.lower(),
}
# colonnes où le premier clic montre les plus gros d'abord
SORT_DESC_FIRST = ("ram", "cpu", "disk", "net", "gpu")


def arrange(rows, query="", sort="ram", desc=True, grouped=True):
    """Lignes filtrées et triées. Avec grouped, des titres de section (str) s'intercalent."""
    q = query.strip().lower()
    rows = [r for r in rows if not q or any(q in (t or "").lower() for t in (
        r.display, r.g.name, r.entry.get("description"), r.editeur))]
    rows.sort(key=_SORT[sort], reverse=desc)
    if not grouped:
        return rows
    by = {k: [] for k, _ in SECTIONS}
    for r in rows:
        by[row_section(r)].append(r)
    out = []
    for k, title in SECTIONS:
        if by[k]:
            out.append(f"{title} ({len(by[k])})")
            out.extend(by[k])
    return out


def explain(r):
    """(texte de la colonne « Ce que c'est », genre : "suspect", "ia", "vide" ou "")."""
    if r.reasons:
        return "⚠ " + r.reasons[0], "suspect"
    if r.entry.get("description"):
        return r.entry["description"], ""
    if r.ia:
        res = r.ia["resultat"]
        return (f"✦ Suggestion IA (confiance {CONF_SHORT[res['confidence']]}) : "
                f"{res['description']}"), "ia"
    return "Pas encore dans la base. Dans le doute, laissez-le tranquille.", "vide"


def advice(r):
    """(conseil affiché sous la liste, genre : "suspect", "danger", "ok" ou "")."""
    if r.reasons:
        return ("Attention : ce processus présente des signes inhabituels.\n• "
                + "\n• ".join(r.reasons)
                + "\nConseil : lancez une analyse avec votre antivirus. "
                  "SimpleTask ne supprime jamais rien."), "suspect"
    if r.is_self:
        return "C'est SimpleTask lui-même.", "ok"
    if safety.is_protected(r.g.name) or r.category == "vital":
        return ("Ne fermez pas ce processus : Windows ou un pilote en a besoin. "
                "SimpleTask bloque sa fermeture."), "danger"
    if r.category == "peut_etre_ferme":
        if r.entry.get("risque") == "faible":
            return ("Vous pouvez le fermer. La fonction qu'il assure s'arrêtera jusqu'au "
                    "prochain démarrage."), "ok"
        return "Vous pouvez le fermer sans risque si vous ne l'utilisez pas.", "ok"
    return ("SimpleTask ne connaît pas encore ce processus. Dans le doute, laissez-le "
            "tranquille. Décrivez-le vous-même ou demandez une suggestion à l'IA."), ""


def details(r):
    """Deux lignes d'informations techniques, en mots simples."""
    one = [f"Catégorie : {CAT_LABEL[r.shown_cat]}",
           f"Risque si on le ferme : {RISQUE_LABEL.get(r.entry.get('risque', ''), '—')}",
           f"Éditeur : {r.editeur or 'inconnu'}",
           "Signature : " + (SIG_LABEL.get(r.signature, "—") if r.g.path else NO_ACCESS)]
    two = [f"{len(r.g.pids)} processus · {fmt_pct(r.g.cpu)} du processeur · "
           f"{fmt_mo(r.g.ram)} de mémoire"]
    if r.gourmand:
        two.append("▲ Gourmand en ce moment")
    if r.whitelisted:
        two.append("★ Liste blanche")
    two.append(f"Emplacement : {r.g.path or NO_ACCESS}")
    return "   ·   ".join(one) + "\n" + "   ·   ".join(two)


def close_rows(rows, self_pids):
    """Ferme des applications (bloquant : à appeler hors de l'interface).
    Retourne [(ligne, fermés, refusés par Windows, raison du refus ou None)]."""
    results = []
    for r in rows:
        try:
            closed, denied = actions.close_pids(
                r.g.name, r.category, list(r.g.pids), self_pids, r.g.path, r.signature,
                r.entry.get("editeur", ""))
            results.append((r, closed, denied, None))
        except actions.Refused as ex:
            results.append((r, 0, 0, str(ex)))
        except psutil.AccessDenied:
            results.append((r, 0, len(r.g.pids), None))  # lancé en administrateur
        except Exception as ex:  # une application ne doit jamais bloquer les autres
            results.append((r, 0, 0, f"erreur inattendue ({type(ex).__name__})"))
    return results


def record_closed(results, journal, origine):
    """Note les fermetures au journal. Retourne (octets libérés, noms refusés par Windows)."""
    freed, denied_names = 0, []
    for r, closed, denied, refused in results:
        if refused:
            res = f"Refusé : {refused}"
        elif denied:
            res = (f"{closed} fermé(s), {denied} refusé(s) par Windows (droits "
                   "administrateur nécessaires)")
            denied_names.append(r.display)
        else:
            res = "Fermé"
        if closed and not denied:
            freed += r.g.ram
        journal.add(r.g.name, len(r.g.pids), r.g.ram / 1048576 if closed else 0, res, origine)
    return freed, denied_names


class Monitor:
    """Données de l'application : base, journal, réglages, et l'état des processus."""

    def __init__(self):
        self.settings = config.load_settings()
        self.kb = KnowledgeBase()
        self.kb.backup("demarrage")
        self.journal = actions.Journal()
        self.scanner = Scanner()
        self.sig = SignatureChecker()
        self.ia_cache = IACache()
        self.ia_cfg = gemini.load_config()
        self.rows = {}
        self.usage = (0.0, 0.0, 0, 1)   # processeur %, mémoire %, utilisée, totale
        self.boot_time = psutil.boot_time()
        self._last_sig_save = time.time()

    def save_settings(self):
        config.save_settings(self.settings)

    def save(self):
        self.kb.save(force=True)
        self.sig.save()

    def refresh(self):
        """Relit les processus. Retourne le nombre de nouveaux enregistrés dans la base."""
        groups, launched = self.scanner.scan(float(self.settings["suspect_cpu"]))
        now = time.time()
        white = set(self.settings["liste_blanche"])
        ia_by_name = self.ia_cache.latest_by_name()
        rows, created = {}, 0
        for g in groups:
            r, new = self._row(g, now, launched, white, ia_by_name)
            rows[g.key] = r
            created += new
        self.rows = rows
        self.kb.save()
        if now - self._last_sig_save > 30:
            self.sig.save()
            self._last_sig_save = now
        self.usage = global_usage()
        return created

    def _row(self, g, now, launched, white, ia_by_name):
        st, lname = self.settings, g.name.lower()
        info = (self.sig.lookup(g.path) if g.path else None) or {}
        signature = info.get("signature", "")
        editeur = info.get("editeur") or info.get("signataire") or ""
        expected = (self.kb.get(g.name) or {}).get("editeur", "")
        impostor = safety.impostor_reason(g.name, g.path, signature, expected)
        created = self.kb.observe(g.name, "" if impostor else g.path,
                                  new_launch=lname in launched)
        if info and not impostor:
            self.kb.set_identity(g.name, signature, editeur)
        entry = self.kb.get(g.name)
        if impostor:  # il usurpe un nom connu : la fiche de l'original ne vaut pas pour lui
            entry = {"nom": g.name, "categorie": "inconnu", "description": "",
                     "editeur": expected}
        r = Row()
        r.g, r.entry, r.impostor, r.signature = g, entry, impostor, signature
        r.category = entry.get("categorie", "inconnu")
        sustained = bool(g.high_cpu_since) and now - g.high_cpu_since >= float(
            st["suspect_duree_s"])
        # La détection des suspects reste indépendante de l'IA.
        r.reasons = safety.suspect_reasons(g.name, g.path, signature, r.category != "inconnu",
                                           sustained, expected)
        r.shown_cat = "suspect" if r.reasons else r.category
        r.gourmand = (g.cpu >= float(st["seuil_cpu"])
                      or g.ram >= float(st["seuil_ram_mo"]) * 1024 * 1024)
        r.is_self = any(p in self.scanner.self_pids for p in g.pids)
        r.whitelisted = lname in white and not impostor
        r.editeur = editeur if impostor else entry.get("editeur") or editeur
        ia = ia_by_name.get(lname)
        r.ia = ia if ia and ia.get("validation") != "rejetee" and not impostor else None
        nice = info.get("nom_lisible", "")
        stem = g.name[:-4] if lname.endswith(".exe") else g.name
        r.display = nice if nice and len(nice) <= 40 else stem
        return r, created

    def toggle_whitelist(self, name):
        wl, n = self.settings["liste_blanche"], name.lower()
        if n in wl:
            wl.remove(n)
        else:
            wl.append(n)
        self.save_settings()
        for r in self.rows.values():
            if r.g.name.lower() == n:
                r.whitelisted = n in wl and not r.impostor

    def summary(self, created=0):
        n = sum(len(r.g.pids) for r in self.rows.values())
        msg = f"{len(self.rows)} applications · {n} processus"
        if created:
            msg += f" · {created} nouveau(x) enregistré(s) dans la base"
        susp = sum(r.shown_cat == "suspect" for r in self.rows.values())
        return msg + (f" · ⚠ {susp} suspect(s)" if susp else "")
