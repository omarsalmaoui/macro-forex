"""Actualités politiques et banque centrale de chaque devise (Google News, flux RSS public)."""

import html
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

EDITION = {"fr": "hl=fr&gl=FR&ceid=FR:fr", "ar": "hl=ar&gl=EG&ceid=EG:ar", "en": "hl=en-US&gl=US&ceid=US:en"}
# devise -> langue -> (mots du pays, banque centrale). Le mot doit être dans le titre.
LIEUX = {
    "USD": {"fr": (["États-Unis", "Trump", "Maison-Blanche", "Washington"], ["Fed", "Réserve fédérale"]),
            "ar": (["أمريكا", "الأمريكي", "ترامب", "واشنطن"], ["الاحتياطي الفيدرالي", "مجلس الاحتياطي", "الفيدرالي الأمريكي"]),
            "en": (["US", "Trump", "White House", "Congress"], ["Fed", "Federal Reserve"])},
    "EUR": {"fr": (["zone euro", "UE", "Union européenne", "Bruxelles"], ["BCE", "Lagarde"]),
            "ar": (["الاتحاد الأوروبي", "منطقة اليورو", "أوروبا"], ["المركزي الأوروبي", "لاغارد"]),
            "en": (["EU", "eurozone", "European Union", "Brussels"], ["ECB", "Lagarde"])},
    "GBP": {"fr": (["Royaume-Uni", "britannique", "Londres"], ["Banque d'Angleterre"]),
            "ar": (["بريطانيا", "البريطاني", "البريطانية", "لندن"], ["بنك إنجلترا"]),
            "en": (["UK", "Britain", "British", "Downing Street"], ["Bank of England"])},
    "JPY": {"fr": (["Japon", "japonais", "Tokyo"], ["Banque du Japon", "BoJ"]),
            "ar": (["اليابان", "الياباني", "طوكيو"], ["بنك اليابان"]),
            "en": (["Japan", "Japanese", "Tokyo"], ["Bank of Japan", "BOJ"])},
    "CHF": {"fr": (["Suisse", "Berne"], ["BNS", "Banque nationale suisse"]),
            "ar": (["سويسرا", "السويسري"], ["المركزي السويسري", "البنك الوطني السويسري"]),
            "en": (["Switzerland", "Swiss"], ["SNB", "Swiss National Bank"])},
    "CAD": {"fr": (["Canada", "Ottawa", "canadien"], ["Banque du Canada"]),
            "ar": (["كندا", "الكندي"], ["بنك كندا", "المركزي الكندي"]),
            "en": (["Canada", "Ottawa", "Canadian"], ["Bank of Canada", "BoC"])},
    "AUD": {"fr": (["Australie", "australien"], ["RBA", "Banque de réserve d'Australie"]),
            "ar": (["أستراليا", "الأسترالي"], ["الاحتياطي الأسترالي", "المركزي الأسترالي"]),
            "en": (["Australia", "Canberra", "Australian"], ["RBA", "Reserve Bank of Australia"])},
    "NZD": {"fr": (["Nouvelle-Zélande"], ["RBNZ", "Banque de réserve de Nouvelle-Zélande"]),
            "ar": (["نيوزيلندا", "النيوزيلندي"], ["الاحتياطي النيوزيلندي", "المركزي النيوزيلندي"]),
            "en": (["New Zealand", "Wellington"], ["RBNZ", "Reserve Bank of New Zealand"])},
    "CNY": {"fr": (["Chine", "Pékin", "chinois"], ["PBoC", "Banque populaire de Chine"]),
            "ar": (["الصين", "بكين", "الصيني"], ["بنك الشعب الصيني", "المركزي الصيني"]),
            "en": (["China", "Beijing", "Chinese"], ["PBOC", "People's Bank of China"])},
}
# Thèmes politiques qui touchent les marchés, cherchés dans le titre
THEMES = {
    "commerce": {"fr": ["droits de douane", "accord commercial", "sanctions", "commerce"],
                 "ar": ["رسوم", "الرسوم الجمركية", "عقوبات", "اتفاق تجاري", "التجارة"],
                 "en": ["tariff", "tariffs", "trade deal", "sanctions", "trade"]},
    "conflit": {"fr": ["guerre", "attaque", "missile", "cessez-le-feu", "militaire"],
                "ar": ["حرب", "هجوم", "صاروخ", "وقف إطلاق النار", "عسكري"],
                "en": ["war", "strikes", "missile", "ceasefire", "invasion"]},
    "politique": {"fr": ["élections", "élection", "gouvernement", "budget", "ministre", "parlement", "démission"],
                  "ar": ["انتخابات", "الانتخابات", "حكومة", "الحكومة", "الميزانية", "موازنة", "وزير", "البرلمان", "استقالة"],
                  "en": ["election", "government", "budget", "minister", "parliament", "shutdown", "resigns"]},
}
NOMS_THEMES = {
    "fr": {"marche": "Marché", "banque": "Banque centrale", "commerce": "Commerce", "conflit": "Conflit", "politique": "Politique"},
    "ar": {"marche": "السوق", "banque": "البنك المركزي", "commerce": "تجارة ورسوم", "conflit": "حرب وتوتر", "politique": "سياسة"},
    "en": {"marche": "Market", "banque": "Central bank", "commerce": "Trade", "conflit": "Conflict", "politique": "Politics"},
}
# Sources choisies par l'utilisateur, lues à travers Google News (titre + lien vers le journal)
SOURCES = ["reuters.com", "cnn.com", "nytimes.com", "washingtonpost.com", "usatoday.com", "barrons.com",
           "forexfactory.com"]
CACHE_S = 10 * 60
_cache = {}


def _contient(titre, mots):
    """Sigles et noms très courts (US, EU, Fed, UE) : majuscules exactes, pour ne pas confondre avec un mot."""
    for m in mots:
        exact = len(m) <= 3 or m.isupper()
        suite = r"(?! the| by| up| into| off)" if m == "Fed" else ""
        if re.search(r"(?<!\w)" + re.escape(m) + r"(?!\w)" + suite, titre, 0 if exact else re.I):
            return True
    return False


_pause = [0]
_flux_lus = {}      # la même recherche sert aux trois langues du site


def _flux(requete, lang):
    cle = (requete, lang)
    if cle not in _flux_lus or time.time() - _flux_lus[cle][0] > CACHE_S:
        if time.time() < _pause[0]:
            if cle in _flux_lus:
                return _flux_lus[cle][1]
            raise RuntimeError("429")
        try:
            _flux_lus[cle] = (time.time(), _telecharger(requete, lang))
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            _pause[0] = time.time() + 300       # Google demande de ralentir : on attend 5 minutes
            return _flux(requete, lang)
    return _flux_lus[cle][1]


def _telecharger(requete, lang):
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(requete)}&{EDITION[lang]}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        racine = ET.fromstring(r.read())
    sortie = []
    for it in racine.iter("item"):
        lien = it.findtext("link") or ""
        source = it.findtext("source") or ""
        titre = html.unescape(it.findtext("title") or "")
        if source and titre.endswith(" - " + source):
            titre = titre[:-len(source) - 3]
        try:
            quand = parsedate_to_datetime(it.findtext("pubDate"))
        except (TypeError, ValueError):
            continue
        if lien.startswith("https://"):
            sortie.append({"titre": titre.strip(), "source": source, "lien": lien, "quand": quand})
    return sortie


def _ou(mots):
    return "(" + " OR ".join(f'"{m}"' for m in mots) + ")"


def _trier(bruts, pays, banque, lang, lang_noms, maximum):
    maintenant = datetime.now(timezone.utc)
    vus, groupes = [], {"banque": [], "politique": []}
    for x in sorted(bruts, key=lambda v: v["quand"], reverse=True):
        t = x["titre"]
        if (maintenant - x["quand"]).days >= 3 or t.lower().startswith("opinion"):
            continue
        if _contient(t, banque):
            theme = "banque"
        elif _contient(t, pays):
            theme = next((k for k, m in THEMES.items() if _contient(t, m[lang])), None)
        else:
            theme = None
        if not theme:
            continue
        mots = set(re.findall(r"\w{4,}", t.lower()))
        if any(len(mots & v) >= 0.5 * max(1, min(len(mots), len(v))) for v in vus):
            continue                        # même nouvelle, autre journal
        vus.append(mots)
        groupes["banque" if theme == "banque" else "politique"].append({
            "titre": t, "source": x["source"], "lien": x["lien"], "theme": theme,
            "theme_txt": NOMS_THEMES[lang_noms][theme], "quand": x["quand"].astimezone().strftime("%d.%m %H:%M"),
            "iso": x["quand"].astimezone(timezone.utc).isoformat(),
            "_t": x["quand"]})
    # la banque centrale prend au plus la moitié des places
    nb = min(maximum // 2, len(groupes["banque"]))
    choix = groupes["politique"][:maximum - nb] + groupes["banque"][:nb]
    choix.sort(key=lambda v: v["_t"], reverse=True)
    for c in choix:
        del c["_t"]
    return choix


def actus(devise, lang="fr"):
    """{"sources": titres des journaux choisis (anglais), "locales": titres dans la langue du site}, 3 jours."""
    cle = (devise, lang)
    if cle in _cache and time.time() - _cache[cle][0] < CACHE_S:
        return _cache[cle][1]

    def themes(lg):
        return [m for t in THEMES.values() for m in t[lg]]
    pays_en, banque_en = LIEUX[devise]["en"]
    sites = "(" + " OR ".join("site:" + s for s in SOURCES) + ")"
    requetes = [(f"{sites} {_ou(pays_en)} {_ou(themes('en'))} when:3d", "en"),
                (f"{sites} {_ou(banque_en)} when:3d", "en")]
    pays, banque = LIEUX[devise][lang]
    if lang != "en":
        requetes += [(f"{_ou(pays)} {_ou(themes(lang))} when:3d", lang), (f"{_ou(banque)} when:3d", lang)]

    def lire(r):
        for _ in range(2):                  # une deuxième chance si le réseau a eu un raté
            try:
                return _flux(*r)
            except Exception as e:  # noqa: BLE001
                erreur = e
        return erreur
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lire, requetes))
    if all(isinstance(r, Exception) for r in res):
        raise res[0]
    res = [[] if isinstance(r, Exception) else r for r in res]
    sortie = {"sources": _trier(res[0] + res[1], pays_en, banque_en, "en", lang, 7),
              "locales": _trier(res[2] + res[3], pays, banque, lang, lang, 5) if lang != "en" else []}
    _cache[cle] = (time.time(), sortie)
    return sortie


# Or, pétrole, indices : langue -> (noms du marché, mots qui montrent qu'on parle bien du marché)
_BOURSE = {"en": ["price", "prices", "falls", "rises", "slips", "gains", "drops", "rally", "record", "stocks", "yields", "Fed", "traders", "futures", "ounce", "barrel", "shares", "climbs", "tumbles"],
           "fr": ["cours", "prix", "baisse", "hausse", "recule", "grimpe", "bondit", "chute", "once", "baril", "Bourse", "record", "taux", "marchés"],
           "ar": ["سعر", "أسعار", "الأسعار", "يرتفع", "ترتفع", "ارتفاع", "يتراجع", "تراجع", "تتراجع", "انخفاض", "ينخفض", "يهبط", "هبوط", "صعود", "أونصة", "الأونصة", "برميل", "البورصة", "الأسهم", "الفائدة"]}
MOTS_MARCHES = {
    "XAUUSD": {"en": ["gold", "bullion"], "fr": ["or", "l'or"], "ar": ["الذهب"]},
    "XAGUSD": {"en": ["silver"], "fr": ["l'argent métal", "argent métal", "once d'argent"], "ar": ["الفضة"]},
    "USOIL": {"en": ["oil", "crude", "Brent", "OPEC", "OPEC+"], "fr": ["pétrole", "Brent", "Opep", "OPEP+"], "ar": ["النفط", "برنت", "أوبك"]},
    "NAS100": {"en": ["Nasdaq", "tech stocks", "Nvidia"], "fr": ["Nasdaq", "Nvidia"], "ar": ["ناسداك", "إنفيديا"]},
    "SPX500": {"en": ["S&P 500", "Wall Street"], "fr": ["S&P 500", "Wall Street"], "ar": ["وول ستريت", "الأسهم الأمريكية"]},
    "US30": {"en": ["Dow Jones", "Dow", "Wall Street"], "fr": ["Dow Jones", "Wall Street"], "ar": ["داو جونز", "وول ستريت"]},
    "GER40": {"en": ["DAX", "German stocks", "European shares"], "fr": ["DAX", "Bourse de Francfort"], "ar": ["داكس", "الأسهم الأوروبية"]},
    "UK100": {"en": ["FTSE", "FTSE 100", "UK stocks"], "fr": ["FTSE", "Bourse de Londres"], "ar": ["فوتسي", "الأسهم البريطانية"]},
}


def actus_marche(code, lang="fr"):
    """Même forme que actus() : journaux choisis (anglais) et presse dans la langue du site, 3 jours."""
    cle = ("marche", code, lang)
    if cle in _cache and time.time() - _cache[cle][0] < CACHE_S:
        return _cache[cle][1]
    sites = "(" + " OR ".join("site:" + s for s in SOURCES) + ")"
    mots = MOTS_MARCHES[code]
    requetes = [(f"{sites} {_ou(mots['en'])} when:3d", "en")]
    if lang != "en":
        requetes.append((f"{_ou(mots[lang])} {_ou(_BOURSE[lang])} when:3d", lang))
    maintenant, listes, erreurs = datetime.now(timezone.utc), [], []
    for req, lg in requetes:
        bruts = []
        for _ in range(2):
            try:
                bruts = _flux(req, lg)
                break
            except Exception as e:  # noqa: BLE001
                erreurs.append(e)
        vus, choix = [], []
        for x in sorted(bruts, key=lambda v: v["quand"], reverse=True):
            t = x["titre"]
            conflit = _contient(t, THEMES["conflit"][lg])
            if (maintenant - x["quand"]).days >= 3 or not _contient(t, mots[lg]) or not (conflit or _contient(t, _BOURSE[lg])):
                continue
            m = set(re.findall(r"\w{4,}", t.lower()))
            if any(len(m & v) >= 0.5 * max(1, min(len(m), len(v))) for v in vus):
                continue
            vus.append(m)
            theme = "conflit" if conflit else "marche"
            choix.append({"titre": t, "source": x["source"], "lien": x["lien"], "theme": theme,
                          "theme_txt": NOMS_THEMES[lang][theme], "iso": x["quand"].astimezone(timezone.utc).isoformat()})
        listes.append(choix[:6 if lg == "en" else 5])
    if not any(listes) and erreurs:
        raise erreurs[0]
    sortie = {"sources": listes[0], "locales": listes[1] if len(listes) > 1 else []}
    _cache[cle] = (time.time(), sortie)
    return sortie
