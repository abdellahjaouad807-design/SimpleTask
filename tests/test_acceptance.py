"""Tests des critères d'acceptation (section 8 du cahier des charges).

Lancer :  python -m unittest tests.test_acceptance -v
Les données de test vont dans un dossier temporaire (rien n'est touché dans %APPDATA%)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace

_TMP = tempfile.mkdtemp(prefix="simpletask_test_")
os.environ["SIMPLETASK_DATA"] = _TMP
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from simpletask import actions, config, safety  # noqa: E402
from simpletask.base import KnowledgeBase  # noqa: E402
from simpletask.scanner import Scanner  # noqa: E402
from simpletask.signatures import SignatureChecker  # noqa: E402
from simpletask.modele import ram_candidates  # noqa: E402


def wait_for(cond, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r = cond()
        if r:
            return r
        time.sleep(0.5)
    return None


class Acceptance(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_TMP, ignore_errors=True)

    def test_1_liste_avec_categories(self):
        kb = KnowledgeBase()
        self.assertGreaterEqual(len(kb.entries), 200)
        groups, _ = Scanner().scan(30)
        names = {g.name.lower() for g in groups}
        self.assertIn("explorer.exe", names)
        self.assertEqual(kb.get("explorer.exe")["categorie"], "vital")
        self.assertTrue(kb.get("explorer.exe")["description"])

    def test_2_et_3_enregistrement_unique_et_persistant(self):
        kb = KnowledgeBase()
        self.assertTrue(kb.observe("MonOutilInconnu.exe", r"C:\Outils\MonOutilInconnu.exe", True))
        self.assertFalse(kb.observe("monoutilinconnu.exe", None, False))
        self.assertFalse(kb.observe("MonOutilInconnu.exe", None, True))
        n = sum(1 for k in kb.entries if k == "monoutilinconnu.exe")
        self.assertEqual(n, 1)
        e = kb.get("MonOutilInconnu.exe")
        self.assertEqual((e["categorie"], e["source"], e["nb_vues"]), ("inconnu", "auto", 2))
        self.assertEqual(e["chemin"], r"C:\Outils\MonOutilInconnu.exe")
        kb.save(force=True)
        kb2 = KnowledgeBase()  # « réouverture » de l'application
        self.assertEqual(kb2.get("monoutilinconnu.exe")["nb_vues"], 2)

    def test_4_export_import(self):
        kb = KnowledgeBase()
        kb.observe("OutilExport.exe", r"C:\X\OutilExport.exe")
        out = os.path.join(_TMP, "export.txt")
        n = kb.export_unknowns(out)
        self.assertGreaterEqual(n, 1)
        with open(out, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("OutilExport.exe", text)
        # Réponse simulée de Claude, entourée de texte et de ```json
        reply = [{"nom": "OutilExport.exe", "description": "Petit outil de test.",
                  "categorie": "peut_etre_ferme", "risque": "aucun", "editeur": "Moi"},
                 {"nom": "Mauvais.exe", "categorie": "n'importe quoi"}]
        inp = os.path.join(_TMP, "reponse.txt")
        with open(inp, "w", encoding="utf-8") as f:
            f.write("Voici :\n```json\n" + json.dumps(reply, ensure_ascii=False) + "\n```\n")
        ok, ignored = kb.import_file(inp)
        self.assertEqual((ok, ignored), (1, 1))
        e = KnowledgeBase().get("outilexport.exe")
        self.assertEqual((e["categorie"], e["source"], e["description"]),
                         ("peut_etre_ferme", "utilisateur", "Petit outil de test."))
        self.assertTrue(list(config.BACKUP_DIR.glob("base_*_import.json")))

    def test_5_vital_jamais_fermable(self):
        for name in ("csrss.exe", "lsass.exe", "explorer.exe", "System", "svchost.exe"):
            self.assertFalse(actions.can_close(name, "peut_etre_ferme")[0], name)
        self.assertFalse(actions.can_close("RtkAudUService64.exe", "vital")[0])
        with self.assertRaises(actions.Refused):
            actions.close_pids("csrss.exe", "vital", [4242], set())
        with self.assertRaises(actions.Refused):
            actions.close_pids("Truc.exe", "vital", [4242], set())

    def test_6_liberer_ram(self):
        def row(name, cat, shown=None, white=False, me=False, ram=500):
            return SimpleNamespace(g=SimpleNamespace(name=name, ram=ram * 1048576),
                                   category=cat, shown_cat=shown or cat, whitelisted=white,
                                   is_self=me, entry={})
        rows = [row("chrome.exe", "peut_etre_ferme"),
                row("Discord.exe", "peut_etre_ferme", white=True),
                row("explorer.exe", "peut_etre_ferme"),      # protégé en dur
                row("NVDisplay.Container.exe", "vital"),
                row("Inconnu.exe", "inconnu"),
                row("Faux.exe", "peut_etre_ferme", shown="suspect"),
                row("SimpleTask.exe", "peut_etre_ferme", me=True)]
        self.assertEqual([r.g.name for r in ram_candidates(rows)], ["chrome.exe"])

    def test_6b_fermeture_reelle(self):
        p = subprocess.Popen(["ping", "-n", "60", "127.0.0.1"],
                             stdout=subprocess.DEVNULL, creationflags=0x08000000)
        time.sleep(0.5)
        closed, denied = actions.close_pids("PING.EXE", "inconnu", [p.pid], set())
        self.assertEqual((closed, denied), (1, 0))
        self.assertIsNotNone(p.poll())

    def test_6c_processus_administrateur_refuse(self):
        """Cas réel : nvsphelper64.exe (lancé en administrateur) refuse terminate() ET
        l'observation. close_pids doit répondre « refusé », sans lever d'erreur."""
        from unittest import mock

        class AdminProc:
            pid = 3852

            def name(self):
                return "nvsphelper64.exe"

            def terminate(self):
                raise actions.psutil.AccessDenied(self.pid, "nvsphelper64.exe")

            def is_running(self):
                return True

            def status(self):
                raise actions.psutil.AccessDenied(self.pid, "nvsphelper64.exe")

        with mock.patch.object(actions.psutil, "Process", lambda pid: AdminProc()), \
                mock.patch.object(actions, "_post_close_to_windows", lambda pids: False), \
                mock.patch.object(actions.psutil, "pid_exists", lambda pid: True):
            self.assertEqual(actions.close_pids("nvsphelper64.exe", "peut_etre_ferme",
                                                [3852], set()), (0, 1))

    def test_8_imposteurs(self):
        """Un nom Windows ne protège pas un faux fichier ; l'original reste protégé."""
        sys32 = os.path.join(os.environ["SystemRoot"], "System32")
        can = actions.can_close
        self.assertTrue(can("svchost.exe", "vital", path=r"D:\Truc\svchost.exe")[0])
        self.assertTrue(can("MsMpEng.exe", "vital", path=r"D:\Truc\MsMpEng.exe",
                            signature="non_signe")[0])
        # originaux, ou doute (chemin inconnu, signature pas encore vérifiée) : protégés
        for name, path, sig in (("svchost.exe", sys32 + r"\svchost.exe", "signe"),
                                ("svchost.exe", sys32 + r"\svchost.exe", "non_signe"),
                                ("svchost.exe", "", ""),
                                ("svchost.exe", r"C:\Windows\Autre\svchost.exe", ""),
                                ("explorer.exe", r"C:\Windows\SysWOW64\explorer.exe", "signe"),
                                ("MsMpEng.exe", r"C:\ProgramData\X\MsMpEng.exe", "signe"),
                                ("MsMpEng.exe", r"C:\ProgramData\X\MsMpEng.exe", "")):
            self.assertFalse(can(name, "vital", path=path, signature=sig)[0], (name, path, sig))
        # faux Chrome non signé, n'importe où ; pas d'alerte sur les cas légitimes
        why = safety.suspect_reasons
        self.assertTrue(why("chrome.exe", r"D:\Truc\chrome.exe", "non_signe", True, False, "Google"))
        self.assertFalse(why("chrome.exe", r"D:\Truc\chrome.exe", "signe", True, False, "Google"))
        self.assertFalse(why("7zFM.exe", r"C:\Program Files\7-Zip\7zFM.exe", "non_signe", True,
                             False, "Igor Pavlov"))
        store = os.path.join(os.environ["ProgramFiles"], "WindowsApps", "x", "Photos.exe")
        self.assertFalse(why("Photos.exe", store, "non_signe", True, False, "Microsoft"))

    def test_8b_ferme_le_faux_svchost_jamais_un_autre(self):
        d = tempfile.mkdtemp(prefix="faux_", dir=_TMP)
        fake = os.path.join(d, "svchost.exe")
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), fake)
        p = subprocess.Popen([fake, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL,
                             creationflags=0x08000000)
        try:
            time.sleep(0.5)
            # chemin annoncé différent du vrai fichier : on ne touche à rien
            self.assertEqual(actions.close_pids("svchost.exe", "inconnu", [p.pid], set(),
                                                r"D:\Autre\svchost.exe"), (0, 0))
            self.assertIsNone(p.poll())
            self.assertEqual(actions.close_pids("svchost.exe", "inconnu", [p.pid], set(), fake),
                             (1, 0))
            self.assertIsNotNone(p.poll())
        finally:
            p.kill()
            p.wait()

    def test_9_base_abimee_restauree(self):
        kb = KnowledgeBase()
        self.assertIsNone(kb.recovered)
        kb.update_entry("MonAppli.exe", "Ma description", "peut_etre_ferme")
        text = config.BASE_FILE.read_text(encoding="utf-8")
        for damaged in (text[:len(text) // 2], "", '{"version": 1}'):
            config.BASE_FILE.write_text(damaged, encoding="utf-8")
            kb2 = KnowledgeBase()
            self.assertTrue(kb2.recovered)
            self.assertEqual(kb2.get("monappli.exe")["description"], "Ma description")
            self.assertIsNone(KnowledgeBase().recovered)  # réparée sur le disque
        self.assertTrue(list(config.DATA_DIR.glob("base.json.abime-*")))

    def test_9b_demarrages_ne_chassent_pas_les_sauvegardes(self):
        kb = KnowledgeBase()
        kb.backup("modification")
        n = len(list(config.BACKUP_DIR.glob("*_modification.json")))
        for i in range(30):
            (config.BACKUP_DIR / f"base_202001{i + 1:02d}-000000_demarrage.json").write_text("{}")
        kb.backup("demarrage")
        kb.backup("demarrage")
        self.assertEqual(len(list(config.BACKUP_DIR.glob("*_demarrage.json"))), 7)
        self.assertEqual(len(list(config.BACKUP_DIR.glob("*_modification.json"))), n)

    def test_10_une_seule_instance(self):
        from simpletask import instance
        token = instance.acquire()
        self.assertTrue(token)
        code = ("import sys; from simpletask import instance; "
                "sys.exit(0 if instance.acquire(float(sys.argv[1])) else 7)")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        def other(wait):
            return subprocess.Popen([sys.executable, "-c", code, str(wait)], cwd=root,
                                    env=dict(os.environ, PYTHONPATH=root))
        self.assertEqual(other(0).wait(20), 7)      # déjà ouvert : refusé
        waiting = other(15)                          # relance admin : attend la fermeture
        time.sleep(1.5)
        self.assertIsNone(waiting.poll())
        instance.release(token)
        self.assertEqual(waiting.wait(20), 0)

    def test_11_export_sans_nom_utilisateur(self):
        from unittest import mock
        with mock.patch.dict(os.environ, USERNAME="Marcel"):
            kb = KnowledgeBase()
            path = r"C:\Users\Marcel\AppData\Local\X\OutilPerso.exe"
            kb.observe("OutilPerso.exe", path)
            kb.set_identity("OutilPerso.exe", "non_signe", "marcel")
            out = os.path.join(_TMP, "export_perso.txt")
            kb.export_unknowns(out)
            with open(out, encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("marcel", text.lower())
            self.assertIn("AppData", text)           # le reste du chemin aide à identifier
            kb.import_file(out)                      # l'import ne remplace pas les vraies infos
            e = kb.get("outilperso.exe")
            self.assertEqual((e["chemin"], e["editeur"]), (path, "marcel"))

    def test_12_signature_retentee_apres_un_echec(self):
        from unittest import mock
        from simpletask import signatures
        path = os.path.join(os.environ["SystemRoot"], "System32", "notepad.exe")
        ok = {path.lower(): {"p": path, "s": "Valid", "n": "Microsoft", "c": "Microsoft",
                             "d": "Bloc-notes", "pn": "Windows", "v": "1"}}
        answers = [{}, ok]
        with mock.patch.object(SignatureChecker, "_run_powershell",
                               staticmethod(lambda paths: answers.pop(0))), \
                mock.patch.object(signatures, "RETRY_DELAYS_S", (0.6,)):
            sig = SignatureChecker()
            sig._cache.clear()
            first = wait_for(lambda: sig.lookup(path), 10)
            self.assertEqual(first["signature"], "")
            done = wait_for(lambda: (sig.lookup(path) or {}).get("signature"), 10)
            self.assertEqual(done, "signe")
            time.sleep(1.2)
            sig.lookup(path)
            self.assertEqual(answers, [])            # réponse claire : plus de nouvel essai

    def test_7_faux_svchost(self):
        self.assertEqual(safety.impersonated_system_name("svch0st.exe"), "svchost.exe")
        self.assertEqual(safety.impersonated_system_name("scvhost.exe"), "svchost.exe")
        self.assertIsNone(safety.impersonated_system_name("chrome.exe"))
        # Autres signes : non signé dans Temp, CPU élevé et constant sans application connue
        tmp_exe = os.path.join(os.environ["TEMP"], "truc.exe")
        self.assertTrue(safety.suspect_reasons("truc.exe", tmp_exe, "non_signe", False, False))
        self.assertFalse(safety.suspect_reasons("truc.exe", tmp_exe, "signe", False, False))
        self.assertTrue(safety.suspect_reasons("x.exe", r"C:\X\x.exe", "non_signe", False, True))
        self.assertFalse(safety.suspect_reasons("jeu.exe", r"C:\Jeux\jeu.exe", "signe", False, True))
        # Un vrai faux svchost.exe lancé depuis le dossier Temp
        d = tempfile.mkdtemp(prefix="faux_", dir=_TMP)
        fake = os.path.join(d, "svchost.exe")
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), fake)
        p = subprocess.Popen([fake, "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL,
                             creationflags=0x08000000)
        try:
            time.sleep(1)
            groups, _ = Scanner().scan(30)
            g = next(g for g in groups if p.pid in g.pids)
            self.assertEqual(os.path.normcase(g.path), os.path.normcase(fake))
            reasons = safety.suspect_reasons(g.name, g.path, "", True, False)
            self.assertTrue(any("bon endroit" in r for r in reasons), reasons)
            # Le vrai svchost (System32) n'est pas suspect
            real = os.path.join(os.environ["SystemRoot"], "System32", "svchost.exe")
            self.assertEqual(safety.suspect_reasons("svchost.exe", real, "signe", True, False), [])
            # Signature : la copie de PING.EXE n'a pas de signature intégrée
            sig = SignatureChecker()
            info = wait_for(lambda: sig.lookup(fake))
            self.assertIsNotNone(info, "vérification de signature trop lente")
            real_info = wait_for(lambda: sig.lookup(real))
            self.assertEqual(real_info["signature"], "signe")
        finally:
            p.kill()
            p.wait()


if __name__ == "__main__":
    unittest.main(verbosity=2)
