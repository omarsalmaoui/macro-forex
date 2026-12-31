"""
Fabrique la version en ligne (pages statiques) dans le dossier « site ».
Lancé toutes les 30 minutes par GitHub Actions ; le PC peut rester éteint.
"""

import itertools
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import actions
import actus
import marches
import moteur
import resume

SITE = moteur.ICI / "site"
DEVISES = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"]


def main():
    SITE.mkdir(exist_ok=True)
    (SITE / "actions.json").write_text(json.dumps(actions.toutes(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    paires = DEVISES + [a + b for a, b in itertools.permutations(DEVISES, 2)] + ["XAUUSD", "XAGUSD"] \
        + [p for p, d in moteur.SPECIAL.items() if d]
    for lang in moteur.LANGUES:
        r = resume.ajouter(moteur.analyser(paires, lang, maximum=500))
        if len(r["devises"]) < len(DEVISES) or not any(i["actuel"] != "–" for d in r["devises"] for i in d["indicateurs"]):
            sys.exit("Données incomplètes : on garde la version précédente du site.")
        r["alias"] = moteur.cf.ALIAS

        # Google News limite les demandes : on garde les dernières nouvelles, et on commence par les plus anciennes
        def copie(d):
            return moteur.CACHE_DIR / f"web_actus_{lang}_{d}.json"

        def lire(d):
            try:
                n = (actus.actus_marche if d in actus.MOTS_MARCHES else actus.actus)(d, lang)
                if n.get("sources") or n.get("locales"):
                    copie(d).write_text(json.dumps(n), encoding="utf-8")
                    return d, n
            except Exception as e:  # noqa: BLE001
                print("actus", lang, d, e)
            try:
                if time.time() - copie(d).stat().st_mtime < 2 * 86400:
                    return d, json.loads(copie(d).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            return d, {"sources": [], "locales": [], "erreur": True}
        ordre = sorted(DEVISES + list(marches.MARCHES), key=lambda d: copie(d).stat().st_mtime if copie(d).exists() else 0)
        with ThreadPoolExecutor(3) as ex:
            nouvelles = dict(ex.map(lire, ordre))
        for nom, contenu in ((f"data-{lang}.json", r), (f"actus-{lang}.json", nouvelles),
                             (f"marches-{lang}.json", marches.analyser(lang))):
            (SITE / nom).write_text(json.dumps(contenu, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(lang, len(r["paires"]), "paires", (SITE / f"data-{lang}.json").stat().st_size // 1024, "Ko")
    shutil.copy(moteur.ICI / "index.html", SITE / "index.html")


if __name__ == "__main__":
    main()
