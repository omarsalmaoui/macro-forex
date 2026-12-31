"""
Macro Forex – petit serveur local (127.0.0.1 seulement, rien n'est ouvert sur le réseau).

    python serveur.py          -> démarre et ouvre le navigateur sur http://127.0.0.1:8765

Le serveur s'arrête tout seul après 24 heures sans aucune visite.
"""

import json
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import actus  # noqa: E402
import actions  # noqa: E402
import marches  # noqa: E402
import moteur  # noqa: E402
import resume  # noqa: E402

HOTE, PORT = "127.0.0.1", 8765
ADRESSE = f"http://{HOTE}:{PORT}/"
ARRET_APRES_S = 24 * 3600         # s'arrête après 24 h sans visite
derniere_visite = time.time()


class Gestionnaire(BaseHTTPRequestHandler):
    def log_message(self, *args):       # pas de journal dans la console
        pass

    def _envoyer(self, code, corps, type_):
        donnees = corps.encode("utf-8") if isinstance(corps, str) else corps
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(donnees)

    def do_GET(self):
        global derniere_visite
        derniere_visite = time.time()
        if self.headers.get("Host") not in (f"{HOTE}:{PORT}", f"localhost:{PORT}"):
            self._envoyer(403, "interdit", "text/plain; charset=utf-8")
            return
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            self._envoyer(200, (ICI / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/ping":
            self._envoyer(200, '{"ok": true, "app": "macro-forex"}', "application/json")
        elif url.path == "/api/analyse":
            paires = " ".join(q.get("paires", ["EURUSD"])).replace(",", " ").split()[:12]
            lang = q.get("lang", ["fr"])[0]
            try:
                r = resume.ajouter(moteur.analyser(paires, lang, forcer=q.get("rafraichir", ["0"])[0] == "1"))
                self._envoyer(200, json.dumps(r, ensure_ascii=False), "application/json; charset=utf-8")
            except BaseException as e:  # noqa: BLE001  (SystemExit du calendrier compris)
                traceback.print_exc()
                self._envoyer(500, json.dumps({"erreur": str(e) or e.__class__.__name__}, ensure_ascii=False),
                              "application/json; charset=utf-8")
        elif url.path == "/api/action":
            try:
                corps = actions.action(q.get("code", [""])[0])
                code = 200 if corps else 404
            except Exception as e:  # noqa: BLE001
                corps, code = {"erreur": str(e) or e.__class__.__name__}, 502
            self._envoyer(code, json.dumps(corps or {"erreur": "inconnue"}, ensure_ascii=False), "application/json; charset=utf-8")
        elif url.path == "/api/marches":
            try:
                corps, code = marches.analyser(q.get("lang", ["fr"])[0]), 200
            except BaseException as e:  # noqa: BLE001
                traceback.print_exc()
                corps, code = {"erreur": str(e) or e.__class__.__name__}, 500
            self._envoyer(code, json.dumps(corps, ensure_ascii=False), "application/json; charset=utf-8")
        elif url.path == "/api/actus":
            d, lang = q.get("devise", [""])[0].upper(), q.get("lang", ["fr"])[0]
            if d not in actus.LIEUX and d not in actus.MOTS_MARCHES or lang not in actus.EDITION:
                self._envoyer(404, '{"erreur": "devise"}', "application/json")
                return
            try:
                corps, code = (actus.actus_marche if d in actus.MOTS_MARCHES else actus.actus)(d, lang), 200
            except Exception as e:  # noqa: BLE001
                corps, code = {"erreur": str(e) or e.__class__.__name__}, 502
            self._envoyer(code, json.dumps(corps, ensure_ascii=False), "application/json; charset=utf-8")
        else:
            self._envoyer(404, "introuvable", "text/plain; charset=utf-8")


def deja_lance():
    try:
        with urllib.request.urlopen(ADRESSE + "api/ping", timeout=2) as r:
            return b"macro-forex" in r.read()
    except Exception:  # noqa: BLE001
        return False


def demarrer(ouvrir=True):
    if deja_lance():
        if ouvrir:
            webbrowser.open(ADRESSE)
        return
    serveur = ThreadingHTTPServer((HOTE, PORT), Gestionnaire)

    def surveiller():
        while True:
            time.sleep(60)
            if time.time() - derniere_visite > ARRET_APRES_S:
                serveur.shutdown()
                return

    def precharger():           # les chiffres sont prêts avant d'être demandés
        while True:
            actif = time.time() - derniere_visite < 3600       # personne ne regarde : on n'use pas la connexion
            for tache in (moteur.prechauffer, marches.analyser) if actif else ():
                try:
                    tache()
                except BaseException as e:  # noqa: BLE001
                    print("préchargement", e)
            time.sleep(15 * 60)

    threading.Thread(target=surveiller, daemon=True).start()
    threading.Thread(target=precharger, daemon=True).start()
    if ouvrir:
        threading.Timer(0.5, lambda: webbrowser.open(ADRESSE)).start()
    serveur.serve_forever()


if __name__ == "__main__":
    print(f"Macro Forex : {ADRESSE}  (Ctrl+C pour arrêter)")
    try:
        demarrer(ouvrir="--sans-navigateur" not in sys.argv)
    except KeyboardInterrupt:
        pass
