"""
Actions : les 30 plus grandes sociétés du Nasdaq 100, ou n'importe quelle action américaine.

Prix, bénéfices, ventes et prochains résultats viennent du « screener » public de TradingView (une seule
requête, prix retardés d'environ 15 minutes). Textes dans index.html : ici, seulement des chiffres.
"""

import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timezone

URL = "https://scanner.tradingview.com/america/scan"
CHAMPS = ["name", "description", "close", "change", "Perf.W", "Perf.1M", "market_cap_basic", "SMA20", "SMA50", "ATR",
          "earnings_per_share_diluted_yoy_growth_ttm", "total_revenue_yoy_growth_fq", "earnings_per_share_fq",
          "earnings_per_share_forecast_fq", "eps_surprise_percent_fq", "earnings_per_share_forecast_next_fq",
          "earnings_release_date", "earnings_release_next_date"]
DOUBLONS = {"GOOG"}         # même société que GOOGL
CACHE_S = 5 * 60
_cache, _verrou = {}, threading.Lock()


def _scan(corps):
    cle = json.dumps(corps, sort_keys=True)
    if cle in _cache and time.time() - _cache[cle][0] < CACHE_S:
        return _cache[cle][1]
    req = urllib.request.Request(URL, data=json.dumps(dict(corps, columns=CHAMPS)).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    for essai in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=14) as r:
                lignes = [dict(zip(CHAMPS, x["d"])) for x in json.loads(r.read()).get("data") or []]
            break
        except OSError:
            if essai == 2:
                if cle in _cache and time.time() - _cache[cle][0] < 3600:      # copie de moins d'une heure
                    return _cache[cle][1]
                raise
    _cache[cle] = (time.time(), lignes)
    return lignes


def _sens(x, haut, bas):
    return None if x is None else 1 if x >= haut else -1 if x <= bas else 0


def _societe(x):
    def tendance(m):
        e = x["close"] - m if m else 0
        return 0 if abs(e) < 0.5 * (x["ATR"] or 0) else 1 if e > 0 else -1

    def date(v):
        return datetime.fromtimestamp(v, timezone.utc).isoformat() if v else None

    def r(v, n=1):
        return None if v is None else round(v, n)
    court, long_ = tendance(x["SMA20"]), tendance(x["SMA50"])
    # +1 / -1 : surprise sur le bénéfice, croissance du bénéfice, croissance des ventes
    facteurs = {"surprise": _sens(x["eps_surprise_percent_fq"], 1, -1),
                "benefice": _sens(x["earnings_per_share_diluted_yoy_growth_ttm"], 10, 0),
                "ventes": _sens(x["total_revenue_yoy_growth_fq"], 10, 0)}
    return {"code": x["name"], "nom": re.sub(r",? (Inc\.?|Incorporated|Corp(oration|\.)?|PBC|Ltd\.?|plc|Company|Holdings?)\b.*$", "", x["description"] or x["name"]),
            "prix": r(x["close"], 2), "jour": r(x["change"]), "semaine": r(x["Perf.W"]), "mois": r(x["Perf.1M"]),
            "m20": r(x["SMA20"], 2), "m50": r(x["SMA50"], 2), "etat": court or long_, "court": court, "long": long_,
            "taille": x["market_cap_basic"], "benefice": r(x["earnings_per_share_diluted_yoy_growth_ttm"]),
            "ventes": r(x["total_revenue_yoy_growth_fq"]), "bpa": r(x["earnings_per_share_fq"], 2),
            "bpa_prevu": r(x["earnings_per_share_forecast_fq"], 2), "surprise": r(x["eps_surprise_percent_fq"]),
            "bpa_suivant": r(x["earnings_per_share_forecast_next_fq"], 2), "publie": date(x["earnings_release_date"]),
            "prochain": date(x["earnings_release_next_date"]), "facteurs": facteurs}


def principales(n=30):
    """Les n plus grandes sociétés du Nasdaq 100 (par valeur en Bourse), et leur bilan d'ensemble."""
    with _verrou:
        lignes = _scan({"symbols": {"symbolset": ["SYML:NASDAQ;NDX"]}, "range": [0, n + 5],
                        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}})
    s = [_societe(x) for x in lignes if x["name"] not in DOUBLONS and x["close"]][:n]
    connus = [x for x in s if x["surprise"] is not None]
    return {"liste": s, "hausse": sum(x["etat"] > 0 for x in s), "baisse": sum(x["etat"] < 0 for x in s), "total": len(s),
            "mieux": sum(x["surprise"] > 0 for x in connus), "connus": len(connus),
            "croissance": sum((x["benefice"] or 0) > 0 for x in s)}


def toutes():
    """Version en ligne : toutes les actions du S&P 500 et du Nasdaq 100, préparées d'avance. {symbole: société}"""
    with _verrou:
        lignes = _scan({"symbols": {"symbolset": ["SYML:SP;SPX", "SYML:NASDAQ;NDX"]}, "range": [0, 700],
                        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}})
    return {x["name"]: _societe(x) for x in lignes if x["close"]}


def action(code):
    """Une action américaine par son symbole, ou None."""
    code = code.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", code):
        return None
    with _verrou:
        lignes = _scan({"symbols": {"tickers": [f"{b}:{code}" for b in ("NASDAQ", "NYSE", "AMEX")]}, "range": [0, 3]})
    lignes = [x for x in lignes if x["close"]]
    return _societe(lignes[0]) if lignes else None
