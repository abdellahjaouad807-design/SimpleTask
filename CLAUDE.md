# SimpleTask
But : gestionnaire de tâches Windows simplifié et guidé (façon Gestionnaire de tâches Win 11), assistant IA Gemini facultatif pour décrire les processus inconnus.
Stack : Python, **tkinter + sv-ttk** (thème Sun Valley, pas PyQt6), psutil, Pillow (icône au build).
Lancer : `python SimpleTask.pyw`
Builder : `python build.py` → `dist\SimpleTask.exe` (onefile).
Fichiers : `simpletask/` (code), `SimpleTask.pyw` (lanceur), `build.py`, `tests/`, `README.md` (doc complète des pages).
Config : clé Gemini dans la variable `GEMINI_API_KEY` ou le Gestionnaire d'identification Windows (aucun `.env` n'est lu) ; modèles dans `config/gemini.json`.
Pièges : sans droits admin, pas de débit réseau par processus (colonne Réseau = nb de connexions).
Perf : ne redessiner que le nécessaire (survol = 2 lignes, rien quand la fenêtre est réduite).
Sécurité : un nom ne prouve rien ; toute décision de fermeture passe par `safety.impostor_reason` (emplacement + signature), revérifiée dans `actions.close_pids`. Dans le doute, on protège.
Données : `base.json` illisible = mis de côté (`.abime-*`) puis dernière sauvegarde valide reprise ; sauvegardes limitées par type.
Instance unique : `instance.py` (mutex par dossier de données) ; la relance admin passe `--relance` et attend la fermeture de l'ancienne copie. Tout texte partagé ou envoyé passe par `config.mask_user`.
