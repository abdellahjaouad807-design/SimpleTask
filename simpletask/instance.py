"""Une seule fenêtre SimpleTask à la fois : deux copies écraseraient leurs données."""
import ctypes
import hashlib
import time
from ctypes import wintypes

from . import config

RELAUNCH_ARG = "--relance"   # relancé en administrateur : attend que l'ancien se ferme
_ERROR_ACCESS_DENIED, _ERROR_ALREADY_EXISTS = 5, 183

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_user32 = ctypes.WinDLL("user32")
_user32.FindWindowW.restype = wintypes.HWND
_user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
_user32.IsIconic.argtypes = _user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
_user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)


def acquire(wait=0.0):
    """Réserve l'instance unique (une par dossier de données). Retourne un jeton à garder
    jusqu'à la fin du programme, ou None si SimpleTask est déjà ouvert."""
    name = "Local\\SimpleTask-" + hashlib.sha256(
        str(config.DATA_DIR).lower().encode("utf-8")).hexdigest()[:16]
    end = time.monotonic() + wait
    while True:
        handle = _kernel32.CreateMutexW(None, False, name)
        err = ctypes.get_last_error()
        if handle and err != _ERROR_ALREADY_EXISTS:
            return handle
        if handle:
            _kernel32.CloseHandle(handle)
        elif err != _ERROR_ACCESS_DENIED:  # refusé = déjà ouvert en administrateur
            return True  # Windows ne peut pas répondre : on n'empêche pas de démarrer
        if time.monotonic() >= end:
            return None
        time.sleep(0.2)


def release(token):
    if token and token is not True:
        _kernel32.CloseHandle(token)


def show_existing(title):
    """Ramène la fenêtre déjà ouverte au premier plan. Faux si elle est introuvable."""
    hwnd = _user32.FindWindowW(None, title)
    if not hwnd:
        return False
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)
    _user32.SetForegroundWindow(hwnd)
    return True
