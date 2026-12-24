# SimpleTask
But : gestionnaire de tâches Windows simplifié et guidé (façon Gestionnaire de tâches Win 11), assistant IA Gemini facultatif pour décrire les processus inconnus.
Stack : Python 3.13, PyQt6 (`.venv`, versions épinglées), psutil, Pillow (icône au build). Aucun tkinter depuis la 2.0.0.
Lancer : `.venv\Scripts\pythonw SimpleTask.pyw` ; tests : `tests/test_{ui,acceptance,gemini}.py` (à lancer en parallèle, rien ne s'affiche).
Builder : `build.bat` → dossier `dist\SimpleTask\` (les anciens .exe de `dist` sont gardés).
Fichiers : `simpletask/modele.py` (logique d'affichage, sans Qt), `simpletask/ui/` (Qt), le reste = moteur. Doc : `README.md`.
Config : clé Gemini dans la variable `GEMINI_API_KEY` ou le Gestionnaire d'identification Windows (aucun `.env` n'est lu) ; modèles dans `config/gemini.json`.
Pièges : sans droits admin, pas de débit réseau par processus (colonne Réseau = nb de connexions).
Perf : liste dessinée par délégué, rien n'est redessiné si la page est cachée (`win.showing`) ; fenêtre cachée = mesure toutes les 10 s.
Interface : textes dynamiques via `theme.label` (texte brut, jamais de HTML) ; rendu de contrôle sans fenêtre avec `WA_DontShowOnScreen` + `grab()`.
Sécurité : un nom ne prouve rien ; toute décision de fermeture passe par `safety.impostor_reason` (emplacement + signature), revérifiée dans `actions.close_pids`. Dans le doute, on protège.
Données : `base.json` illisible = mis de côté (`.abime-*`) puis dernière sauvegarde valide reprise ; sauvegardes limitées par type.
Instance unique : `instance.py` (mutex par dossier de données) ; la relance admin passe `--relance` et attend la fermeture de l'ancienne copie. Tout texte partagé ou envoyé passe par `config.mask_user`.
