"""Double-clic : démarre le site Macro Forex et l'ouvre dans le navigateur (sans fenêtre noire)."""
import sys
import traceback
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
if sys.stdout is None or sys.stderr is None:       # pythonw n'a pas de console
    sys.stdout = sys.stderr = open(ICI / "journal.log", "w", encoding="utf-8", buffering=1)
try:
    import serveur
    serveur.demarrer()
except Exception:  # noqa: BLE001
    traceback.print_exc()
    import tkinter as tk
    from tkinter import messagebox
    r = tk.Tk()
    r.withdraw()
    messagebox.showerror("Macro Forex", traceback.format_exc()[-1200:])
