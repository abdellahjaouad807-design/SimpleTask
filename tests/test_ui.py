"""Tests de l'interface PyQt6, sans rien afficher à l'écran et sans appeler Google.

Lancer :  .venv\\Scripts\\python tests\\test_ui.py"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

_TMP = tempfile.mkdtemp(prefix="simpletask_ui_test_")
os.environ["SIMPLETASK_DATA"] = _TMP
os.environ["GEMINI_API_KEY"] = "cle-factice-pour-les-tests"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QLabel  # noqa: E402

from simpletask import config, gemini, modele  # noqa: E402
from simpletask.ui import dialogs, ia_page, theme, window  # noqa: E402

app = QApplication([])
app.setStyle("Fusion")
errors = []
sys.excepthook = lambda *a: (errors.append(a[1]), sys.__excepthook__(*a))


def pump(cond=lambda: False, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not cond():
        app.processEvents()
        time.sleep(0.01)
    return cond()


class UI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = window.MainWindow()
        cls.w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        cls.w.tray.hide()
        cls.w.show()
        cls.w.timer.stop()
        cls.w.refresh()
        cls.w.timer.stop()

    @classmethod
    def tearDownClass(cls):
        cls.w.quit()
        shutil.rmtree(_TMP, ignore_errors=True)

    def setUp(self):
        self.p = self.w.pages["proc"]
        self.w.show_page("proc")
        self.p.search.clear()

    def tearDown(self):
        self.assertEqual(errors, [])

    def key_of(self, name):
        return next(k for k, r in self.w.data.rows.items() if r.g.name.lower() == name)

    def test_liste_sections_et_pages(self):
        rows = self.p.table.model_.rows
        self.assertIn("section", rows[0])
        self.assertGreater(len(rows), 30)
        self.p.table.selectRow(0)                      # un titre ne se sélectionne pas
        self.assertIsNone(self.p.table.current_id)
        for key in self.w.pages:
            self.w.show_page(key)
            self.w.refresh()
            app.processEvents()
        self.w.toggle_theme()
        self.w.toggle_theme()

    def test_vital_non_fermable(self):
        self.p.table.select(self.key_of("csrss.exe"))
        self.assertFalse(self.p.b_end.isEnabled())
        with mock.patch.object(theme, "info") as said, \
                mock.patch.object(self.w, "close_groups") as closed:
            QTest.keyClick(self.p.table, Qt.Key.Key_Delete)
        self.assertTrue(said.called)
        self.assertFalse(closed.called)

    def test_suppr_ferme_apres_confirmation_sauf_dans_la_recherche(self):
        k = self.key_of("python.exe")                  # ce test lui-même : on ne ferme rien
        self.p.table.select(k)
        row = self.w.data.rows[k]
        row.is_self, row.category = False, "peut_etre_ferme"
        with mock.patch.object(self.w, "close_groups") as closed:
            with mock.patch.object(theme, "ask", return_value=False):
                QTest.keyClick(self.p.table, Qt.Key.Key_Delete)
            self.assertFalse(closed.called)
            with mock.patch.object(theme, "ask", return_value=True) as ask:
                self.p.search.setText("py")
                self.p.search.setCursorPosition(0)
                QTest.keyClick(self.p.search, Qt.Key.Key_Delete)
                self.assertEqual(self.p.search.text(), "y")
                self.assertFalse(ask.called)
                self.p.search.clear()
                self.p.table.select(k)
                QTest.keyClick(self.p.table, Qt.Key.Key_Delete)
            closed.assert_called_once()

    def test_selection_gardee_apres_tri_et_filtre(self):
        k = self.key_of("explorer.exe")
        self.p.table.select(k)
        for sort in ("nom", "cpu", "statut", "gpu", "ram"):
            self.p._sort(sort)
            self.assertEqual(self.p.table.current_id, k)
            idx = self.p.table.selectionModel().selectedRows()
            self.assertEqual(self.p.table.model_.rows[idx[0].row()]["id"], k)
        self.p.search.setText("zzz-introuvable")
        self.assertIsNone(self.p.table.current_id)
        self.assertFalse(self.p.b_edit.isEnabled())

    def test_colonnes_masquees_et_largeurs_memorisees(self):
        t = self.p.table
        t.set_hidden("engine", True)
        pump(lambda: not self.w.save_timer.isActive(), 2)
        saved = config.load_settings()
        self.assertEqual(saved["colonnes_masquees"]["processus"], ["engine"])
        t.set_hidden("engine", False)
        self.assertLessEqual(sum(t.columnWidth(i) for i in range(len(t.columns))),
                             t.viewport().width() + 2)    # tout tient dans la fenêtre

    def test_texte_jamais_interprete(self):
        evil = "<b>gras</b><img src=x>"
        self.assertEqual(theme.label(evil).textFormat(), Qt.TextFormat.PlainText)
        for key in ("proc", "ia", "todo", "log"):      # pages qui montrent des noms reçus
            for lbl in self.w.pages[key].findChildren(QLabel):
                self.assertEqual(lbl.textFormat(), Qt.TextFormat.PlainText, lbl.text())

    def test_modifier_une_fiche(self):
        self.w.data.kb.observe("TestFiche.exe", r"C:\X\TestFiche.exe")
        d = dialogs.EditDialog(self.w, "TestFiche.exe")
        d.desc.setPlainText("Un essai")
        d.editeur.setText("Moi")
        d.save()
        e = self.w.data.kb.get("testfiche.exe")
        self.assertEqual((e["description"], e["editeur"], e["categorie"], e["source"]),
                         ("Un essai", "Moi", "inconnu", "utilisateur"))

    def test_liberer_la_ram(self):
        def row(name, risk):
            r = modele.Row()
            r.g = mock.Mock(ram=500 << 20)
            r.display, r.entry = name, {"risque": risk}
            return r
        rows = [row(f"App {i}", "faible" if i % 2 else "aucun") for i in range(60)]
        d = dialogs.FreeRamDialog(self.w, rows)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        d.show()
        app.processEvents()
        self.assertEqual(len(d.chosen()), 30)          # risque « faible » décoché
        self.assertLess(d.height(), self.w.screen().availableGeometry().height())
        self.assertTrue(d.rect().contains(d.ok.mapTo(d, QPoint(5, 5))))
        for c in d.checks:
            c.setChecked(False)
        self.assertFalse(d.ok.isEnabled())
        d.close()

    def test_fermeture_reelle_et_journal(self):
        import subprocess
        p = subprocess.Popen(["ping", "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL,
                             creationflags=0x08000000)
        try:
            self.assertTrue(pump(lambda: (self.w.refresh(), any(
                p.pid in r.g.pids for r in self.w.data.rows.values()))[1], 5))
            r = next(r for r in self.w.data.rows.values() if p.pid in r.g.pids)
            self.w.close_groups([r], "Test")
            self.assertTrue(pump(lambda: not self.w.busy, 10))
            self.assertIsNotNone(p.poll())
            self.assertEqual(self.w.data.journal.items[-1]["resultat"], "Fermé")
        finally:
            p.kill()
            p.wait()

    def test_croix_cache_puis_quitter(self):
        with mock.patch.object(self.w.tray, "isVisible", return_value=True), \
                mock.patch.object(self.w.tray, "showMessage") as said, \
                mock.patch.object(self.w, "quit") as quit_:
            self.w.close()
            self.w.timer.stop()
            self.assertFalse(self.w.isVisible())
            self.assertFalse(quit_.called)
            self.assertTrue(said.called)               # expliqué la première fois seulement
            self.w.show()
            self.w.close()
            said.assert_called_once()
            self.w.data.settings["croix_cache"] = False
            self.w.show()
            self.w.close()
            quit_.assert_called_once()
        self.w.data.settings["croix_cache"] = True
        self.w.show()

    def test_assistant_ia_du_debut_a_la_fin(self):
        calls = []

        def fake(method, url, headers, body, timeout):
            text = json.loads(body)["contents"][0]["parts"][0]["text"]
            names = [i["process_name"] for i in json.loads(text[text.index("\n[") + 1:])]
            calls.append(names)
            res = [{"process_name": n, "product_name": "P", "publisher": "ACME",
                    "description": f"Description de {n}.", "category": "Utilitaire",
                    "confidence": "medium", "evidence": ["test"], "verification_needed": True,
                    "identification_status": "identified"} for n in names]
            return 200, json.dumps({"candidates": [{"finishReason": "STOP", "content": {
                "parts": [{"text": json.dumps({"results": res})}]}}]}).encode()
        self.w.data.kb.observe("InconnuA.exe", "")
        self.w.data.kb.observe("InconnuB.exe", "")
        page = self.w.pages["ia"]
        yes = QDialog.DialogCode.Accepted
        gemini.save_config(dict(gemini.load_config(), pause_entre_lots_s=0))
        names = ["InconnuA.exe", "InconnuB.exe"]
        with mock.patch.object(gemini, "_default_transport", fake), \
                mock.patch.object(ia_page.RunDialog, "exec", return_value=yes), \
                mock.patch.object(theme, "info") as said:
            with mock.patch.object(ia_page.ConsentDialog, "exec", return_value=0):
                self.w.describe_with_ia(names)         # refus : rien ne part
                pump(timeout=0.3)
                self.assertEqual(calls, [])
            with mock.patch.object(ia_page.ConsentDialog, "exec", return_value=yes):
                self.w.describe_with_ia(names)
                self.assertTrue(pump(lambda: page.job is not None and not page.timer.isActive()))
            self.assertEqual(sum(map(len, calls)), 2)
            calls.clear()
            self.w.describe_with_ia(names)             # 2e fois : tout est en cache
            self.assertTrue(pump(lambda: said.called))
            self.assertEqual(calls, [])
        self.assertEqual(self.w.data.kb.get("InconnuA.exe")["description"], "")  # non validé
        page.render()
        page.table.select("nom:inconnua.exe")
        d = ia_page.ConfirmDialog(self.w, page.current(), False)
        self.assertEqual(d.category(), "inconnu")      # l'IA ne choisit pas « fermable »
        d.save()
        e = self.w.data.kb.get("InconnuA.exe")
        self.assertEqual((e["description"], e["categorie"], e["ia"]["validation"]),
                         ("Description de InconnuA.exe.", "inconnu", "confirmee"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
