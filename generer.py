"""
Fabrique la version en ligne (pages statiques) dans le dossier « site ».
Lancé toutes les 10 minutes environ par GitHub Actions ; le PC peut rester éteint.
"""

import itertools
import json
import shutil
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import actions
import actus
import marches
import moteur
import resume

SITE = moteur.ICI / "site"
DEVISES = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"]


ECO = {"taux": "INTR", "inflation": "IRYY", "core": "CIR", "pib": "GDPQQ", "chomage": "UR"}


def chiffres_directs():
    """Derniers chiffres officiels du screener : la page les relit en direct pour voir si l'un d'eux vient de changer."""
    syms = [f"ECONOMICS:{moteur.cf.TV_PAYS[d]}{s}" for d in DEVISES for s in ECO.values()]
    req = urllib.request.Request("https://scanner.tradingview.com/global/scan", headers={"User-Agent": "Mozilla/5.0"},
                                 data=json.dumps({"symbols": {"tickers": syms}, "columns": ["close"]}).encode())
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            vus = {x["s"]: x["d"][0] for x in json.loads(r.read())["data"]}
    except (OSError, ValueError, KeyError) as e:
        print("chiffres directs", e)
        return {}
    return {d: {c: [f"ECONOMICS:{moteur.cf.TV_PAYS[d]}{s}", vus[f"ECONOMICS:{moteur.cf.TV_PAYS[d]}{s}"]]
                for c, s in ECO.items() if f"ECONOMICS:{moteur.cf.TV_PAYS[d]}{s}" in vus} for d in DEVISES}


def main():
    SITE.mkdir(exist_ok=True)
    (SITE / "actions.json").write_text(json.dumps(actions.toutes(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    paires = DEVISES + [a + b for a, b in itertools.permutations(DEVISES, 2)] + ["XAUUSD", "XAGUSD"] \
        + [p for p, d in moteur.SPECIAL.items() if d]
    moteur.cf.CACHE_MINUTES = 5
    eco = chiffres_directs()
    for lang in moteur.LANGUES:
        r = resume.ajouter(moteur.analyser(paires, lang, maximum=500))
        if len(r["devises"]) < len(DEVISES) or not any(i["actuel"] != "–" for d in r["devises"] for i in d["indicateurs"]):
            sys.exit("Données incomplètes : on garde la version précédente du site.")
        r["alias"], r["eco"] = moteur.cf.ALIAS, eco

        # Google News limite les demandes : on garde les dernières nouvelles, et on commence par les plus anciennes
        def copie(d):
            return moteur.CACHE_DIR / f"web_actus_{lang}_{d}.json"

        def lire(d):
            try:
                if copie(d).exists() and time.time() - copie(d).stat().st_mtime < 25 * 60:
                    return d, json.loads(copie(d).read_text(encoding="utf-8"))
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
