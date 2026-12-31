"""
Croissance du PIB : l'année (chiffres et prévisions du FMI, fichier croissance_fmi.json), puis chaque trimestre (TradingView).
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parent
ANNUALISE = ("USD",)        # le chiffre trimestriel y est donné « en rythme annuel »
QOQ = re.compile(r"gdp growth rate qoq( adv| 2nd est| 3rd est| flash| final| prel)?")
YOY = re.compile(r"gdp growth rate yoy( adv| 2nd est| 3rd est| flash| final| prel)?|gdp yoy")


def fmi():
    """Croissance annuelle du FMI, lue dans croissance_fmi.json (à mettre à jour à chaque nouvelle prévision)."""
    try:
        return json.loads((ICI / "croissance_fmi.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def trimestres(evs):
    """Trimestres de l'année du dernier chiffre publié (4 lignes), estimation la plus récente."""
    maintenant, t = datetime.now(timezone.utc), {}
    for x in sorted(evs, key=lambda x: x["_quand"]):
        m = re.fullmatch(r"Q([1-4]) (\d{4})", (x.get("period") or "").strip())
        genre = "qoq" if QOQ.fullmatch(x["_titre"]) else "yoy" if YOY.fullmatch(x["_titre"]) else None
        if not m or not genre:
            continue
        q = t.setdefault((int(m[2]), int(m[1])), {})
        if x["_quand"] <= maintenant and x.get("actual") is not None:
            q.setdefault(genre, []).append(x)
        elif x["_quand"] > maintenant:
            q.setdefault("futur", x["_quand"])
            if genre == "qoq" and x.get("forecast") is not None:
                q.setdefault("attendu", x["forecast"])
    for q in t.values():        # la source recopie parfois le chiffre du trimestre à la place de celui sur un an
        sur_3_mois = {(x["_quand"], x["actual"]) for x in q.get("qoq", [])}
        propres = q.get("yoy", [])[:1]
        for x in q.get("yoy", [])[1:]:
            if not ((x["_quand"], x["actual"]) in sur_3_mois and abs(x["actual"] - propres[-1]["actual"]) > 0.3):
                propres.append(x)
        q["yoy"] = propres
    publies = [k for k, q in t.items() if q.get("qoq")]
    if not publies:
        return None, []
    an, lignes = max(publies)[0], []
    for n in range(1, 5):
        q = t.get((an, n), {})
        der, yoy = (q.get("qoq") or [None])[-1], (q.get("yoy") or [None])[-1]
        lignes.append({"q": n, "v": der and der["actual"], "prevu": der["forecast"] if der else q.get("attendu"),
                       "yoy": yoy and yoy["actual"], "iso": (der["_quand"] if der else q["futur"]).isoformat()
                       if der or q.get("futur") else None})
    return an, lignes


def bloc(devise, evs):
    """Tout ce que la page affiche sous « croissance économique »."""
    an, lignes = trimestres(evs)
    source = fmi()
    lu, ans = source.get("lu_le", ""), source.get("croissance", {}).get(devise, {})
    cette = datetime.now(timezone.utc).year
    dernier = next((x["yoy"] for x in reversed(lignes) if x["yoy"] is not None), None)
    dernier_q = next((x["q"] for x in reversed(lignes) if x["yoy"] is not None), None)
    return {"annee": cette, "fmi_lu": lu, "avant_prevu": lu[:4] <= str(cette - 1), "avant": ans.get(str(cette - 1)), "attendu": ans.get(str(cette)),
            "apres": ans.get(str(cette + 1)), "sur_un_an": dernier, "sur_un_an_q": dernier_q,
            "an_trimestres": an, "trimestres": lignes, "annualise": devise in ANNUALISE}
