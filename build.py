"""Construit le dossier dist/SimpleTask, prêt à lancer.  Usage : build.bat (ou python build.py)"""
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(ROOT, "assets", "simpletask.ico")


def make_icon():
    """Icône : quatre pastilles aux couleurs des catégories."""
    os.makedirs(os.path.dirname(ICON), exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, size - 8, size - 8), radius=48, fill="#1e1f22")
    colors = ("#d93636", "#2fa84f", "#8a8f98", "#d2691e")
    for i, c in enumerate(colors):
        x, y = 40 + (i % 2) * 96, 40 + (i // 2) * 96
        d.ellipse((x, y, x + 80, y + 80), fill=c)
    img.save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])


# Fichiers de Qt inutiles ici (rendu 3D logiciel, lecteur PDF, traductions) : ~30 Mo de moins
USELESS = ("bin/opengl32sw.dll", "bin/Qt6Pdf.dll", "plugins/imageformats/qpdf.dll", "translations")


def build():
    make_icon()
    subprocess.check_call([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
        "--noconsole", "--name", "SimpleTask", "--icon", ICON,
        "--add-data", f"{ICON}{os.pathsep}assets",
        "--add-data", f"{os.path.join(ROOT, 'config', 'gemini.json')}{os.pathsep}config",
        "--exclude-module", "PIL", "--exclude-module", "unittest", "--exclude-module", "tkinter",
        "--exclude-module", "pydoc", "--exclude-module", "numpy",
        os.path.join(ROOT, "SimpleTask.pyw"),
    ], cwd=ROOT)
    qt = os.path.join(ROOT, "dist", "SimpleTask", "_internal", "PyQt6", "Qt6")
    for name in USELESS:
        path = os.path.join(qt, *name.split("/"))
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    print("\nPrêt :", os.path.join(ROOT, "dist", "SimpleTask", "SimpleTask.exe"))


if __name__ == "__main__":
    build()
