"""
Macro Forex – moteur d'analyse
------------------------------
Pour chaque paire : taux directeur, inflation, PIB et chômage de chaque devise
(dernier chiffre publié, prévision, chiffre précédent), un score macro par devise,
le score des annonces de la semaine, et une explication.

Réutilise calendrier_forex.py (dossier « Calendrier Forex » à côté, ou la copie installée)
sans le modifier. Bibliothèque standard de Python uniquement.
"""

import gzip
import json
import os
import re
import sys
import time
import urllib.parse
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parent
for _dossier in (ICI, ICI.parent / "Calendrier Forex",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Calendrier Forex"):
    if (_dossier / "calendrier_forex.py").exists():
        sys.path.insert(0, str(_dossier))
        break
import pib  # noqa: E402
import calendrier_forex as cf  # noqa: E402

LANGUES = {"fr": "Français", "ar": "العربية", "en": "English"}
CACHE_DIR = cf.CACHE_DIR
TV_URL = "https://economic-calendar.tradingview.com/events"

# Pétrole et taux US : pas dans le calendrier d'origine, ils suivent le dollar
SPECIAL = dict(cf.SPECIAL, USOIL=["USD"], UKOIL=["USD"], US10Y=["USD"])
SUIT_LE_DOLLAR = ("DXY", "US10Y")      # montent quand le dollar est fort
# Les autres (or, argent, pétrole, indices) baissent en général quand le dollar et les taux montent

MACRO_JOURS_PASSES = 340    # pour l'historique (les 4 trimestres de PIB d'une année)
MACRO_JOURS_FUTURS = 60     # pour la prochaine publication et sa prévision
MACRO_CACHE_HEURES = 1
_verrou = threading.Lock()          # fichiers du cache et listes ci-dessous (jamais gardé pendant un téléchargement)
_en_cours, _retard = {}, {}         # {(pays, mois): téléchargement} ; {(pays, mois): heure du dernier échec ou retard}
_ouvriers = ThreadPoolExecutor(6)
ATTENTE_MAX_S = 20                  # au-delà, on montre la dernière copie connue ; la mise à jour finit en arrière-plan
RETARD_TXT = {"ar": "المصدر بطيء الآن: بعض الأرقام من آخر نسخة محفوظة، وقد ينقصها إعلان جديد. حدّث الصفحة بعد دقيقة.",
              "fr": "La source est lente en ce moment : certains chiffres viennent de la dernière copie enregistrée, une annonce récente peut manquer. Actualise dans une minute.",
              "en": "The source is slow right now: some figures come from the last saved copy, so a recent release may be missing. Refresh in a minute."}
MACRO_REGLES = [            # (clé, titre TradingView en minuscules, expression complète)
    ("taux", r"interest rate|(ecb|rba|rbnz|snb|boc|boe|boj) interest rate decision|deposit facility rate|loan prime rate 1y"),
    ("inflation", r"inflation rate yoy( flash| final)?"),
    ("core", r"core inflation rate yoy( flash| final)?"),
    ("pib", r"gdp growth rate qoq( adv| 2nd est| 3rd est| flash| final| prel)?"),
    ("chomage", r"unemployment rate"),
]
MACRO_PREF = {("EU", "taux"): "deposit facility rate"}   # le vrai taux de la BCE
# Explication longue de chaque indicateur (reprise du calendrier)
MACRO_EXPL = {"taux": "Interest Rate Decision", "inflation": "CPI (Consumer Price Index)",
              "core": "CPI (Consumer Price Index)", "pib": "GDP (Gross Domestic Product)",
              "chomage": "Unemployment Rate"}
# Lignes de la semaine qui ne sont pas le vrai indicateur (faux PCE, moyennes…)
EXCLURE_SEMAINE = ["dallas fed", "trimmed mean", "4-week average", "continuing jobless", "rate projection"]

NOMS_PAYS = {
    "fr": {"USD": "États-Unis", "EUR": "Zone euro", "GBP": "Royaume-Uni", "JPY": "Japon", "CHF": "Suisse",
           "CAD": "Canada", "AUD": "Australie", "NZD": "Nouvelle-Zélande", "CNY": "Chine"},
    "en": {"USD": "United States", "EUR": "Euro area", "GBP": "United Kingdom", "JPY": "Japan",
           "CHF": "Switzerland", "CAD": "Canada", "AUD": "Australia", "NZD": "New Zealand", "CNY": "China"},
    "ar": {"USD": "الولايات المتحدة", "EUR": "منطقة اليورو", "GBP": "المملكة المتحدة", "JPY": "اليابان",
           "CHF": "سويسرا", "CAD": "كندا", "AUD": "أستراليا", "NZD": "نيوزيلندا", "CNY": "الصين"},
}

TM = {
    "fr": {
        "noms": {"taux": "Taux directeur", "inflation": "Inflation sur 1 an (CPI)",
                 "core": "Inflation de base", "pib": "Croissance économique, PIB (sur 3 mois)",
                 "chomage": "Taux de chômage"},
        "taux": {1: "Hausse des taux : la devise rapporte plus", -1: "Baisse des taux : la devise rapporte moins",
                 0: "Taux inchangé"},
        "attente": {1: "Le marché attend une hausse à la prochaine décision",
                    -1: "Le marché attend une baisse à la prochaine décision", 0: "Statu quo attendu"},
        "surprise": {1: "Plus haut que prévu", -1: "Plus bas que prévu", 0: "Conforme aux prévisions"},
        "tendance": {1: "En hausse par rapport à avant", -1: "En baisse par rapport à avant",
                     0: "Stable par rapport à avant"},
        "info_core": "Pour information (sans énergie ni alimentation, la banque centrale la suit de près)",
        "force": {"fort": "plutôt FORTE", "faible": "plutôt FAIBLE", "neutre": "NEUTRE"},
        "carry": "Écart de taux : {b} {tb} contre {c} {tc} → l'argent rapporte plus en {x} ({pts:+d}).",
        "carry_egal": "Écart de taux : {b} {tb} contre {c} {tc} → pas de grosse différence (0).",
        "paire": {1: "Biais macro HAUSSIER : l'économie et les taux favorisent le {b} face au {c}.",
                  -1: "Biais macro BAISSIER : l'économie et les taux favorisent le {c} face au {b}.",
                  0: "Biais macro NEUTRE : pas de différence nette entre {b} et {c}."},
        "calcul": "Score {b} {sb:+d} − score {c} {sc:+d} + écart de taux {cp:+d} = {t:+d}",
        "suit": {1: "Biais macro HAUSSIER : {p} suit le {d}, qui est fort (score {s:+d}).",
                 -1: "Biais macro BAISSIER : {p} suit le {d}, qui est faible (score {s:+d}).",
                 0: "Biais macro NEUTRE : le {d} n'a pas de direction claire (score {s:+d})."},
        "inverse": {1: "Biais macro HAUSSIER : le {d} est faible (score {s:+d}) ; une devise faible "
                       "soutient en général {p}.",
                    -1: "Biais macro BAISSIER : le {d} est fort (score {s:+d}) ; des taux élevés et une "
                        "devise forte pèsent sur {p}.",
                    0: "Biais macro NEUTRE : pas de signal clair du {d} (score {s:+d})."},
        "semaine": {1: "Cette semaine, les annonces poussent {p} à la HAUSSE (score {t:+d}).",
                    -1: "Cette semaine, les annonces poussent {p} à la BAISSE (score {t:+d}).",
                    0: "Cette semaine, pas de direction nette venant des annonces (score {t:+d})."},
        "accord": {"meme": "Le fond (macro) et les annonces de la semaine vont dans le même sens : le signal est plus clair.",
                   "contre": "Le fond (macro) et les annonces de la semaine se contredisent : prudence, le court "
                             "terme peut aller contre la tendance de fond.",
                   "neutre": "L'un des deux est neutre : la direction est moins nette."},
        "detail_prevu": "{s} {t} : prévu {f} contre {p} avant",
        "detail_res": "{s} {t} : publié {a} contre {f} prévu",
        "inconnue": "Paire ou devise non reconnue (exemples : GBP, EURUSD, XAUUSD, NAS100, DXY, OIL).",
        "methode": [
            "Taux directeur : hausse = +2, baisse = −2 ; décision plus haute ou plus basse que prévu = ±1 ; "
            "hausse ou baisse attendue à la prochaine décision = ±1.",
            "Inflation et PIB : plus haut que prévu = +1, en hausse par rapport à avant = +1 (et l'inverse). "
            "Chômage : l'inverse (plus bas = +).",
            "Paire : score de la 1re devise − score de la 2e, ±1 pour la devise qui paie le taux le plus haut "
            "(écart d'au moins 0,5 point). Score ≥ 2 = haussier, ≤ −2 = baissier.",
            "Annonces de la semaine : déjà publiée = résultat contre prévision ; à venir = prévision contre "
            "chiffre précédent ; pondérées par la priorité (★★★ = 3). Un indicateur ne compte qu'une fois.",
            "Or, argent, pétrole et indices : en général à l'inverse du dollar et des taux US. DXY et taux US 10 ans : "
            "comme le dollar.",
            "C'est une aide à l'analyse, pas un signal d'achat ou de vente. Une surprise le jour J peut tout changer."],
    },
    "en": {
        "noms": {"taux": "Policy rate", "inflation": "Inflation year on year (CPI)",
                 "core": "Core inflation", "pib": "Economic growth, GDP (3 months)", "chomage": "Unemployment rate"},
        "taux": {1: "Rate hike: the currency pays more", -1: "Rate cut: the currency pays less",
                 0: "Rate unchanged"},
        "attente": {1: "The market expects a hike at the next meeting",
                    -1: "The market expects a cut at the next meeting", 0: "No change expected"},
        "surprise": {1: "Higher than expected", -1: "Lower than expected", 0: "In line with forecast"},
        "tendance": {1: "Up from before", -1: "Down from before", 0: "Unchanged from before"},
        "info_core": "For information (excl. food & energy, the central bank watches it closely)",
        "force": {"fort": "rather STRONG", "faible": "rather WEAK", "neutre": "NEUTRAL"},
        "carry": "Rate gap: {b} {tb} vs {c} {tc} → money earns more in {x} ({pts:+d}).",
        "carry_egal": "Rate gap: {b} {tb} vs {c} {tc} → no big difference (0).",
        "paire": {1: "BULLISH macro bias: the economy and rates favour {b} over {c}.",
                  -1: "BEARISH macro bias: the economy and rates favour {c} over {b}.",
                  0: "NEUTRAL macro bias: no clear difference between {b} and {c}."},
        "calcul": "Score {b} {sb:+d} − score {c} {sc:+d} + rate gap {cp:+d} = {t:+d}",
        "suit": {1: "BULLISH macro bias: {p} follows {d}, which is strong (score {s:+d}).",
                 -1: "BEARISH macro bias: {p} follows {d}, which is weak (score {s:+d}).",
                 0: "NEUTRAL macro bias: {d} has no clear direction (score {s:+d})."},
        "inverse": {1: "BULLISH macro bias: {d} is weak (score {s:+d}); a weak currency "
                       "usually supports {p}.",
                    -1: "BEARISH macro bias: {d} is strong (score {s:+d}); high rates and a strong currency "
                        "weigh on {p}.",
                    0: "NEUTRAL macro bias: no clear signal from {d} (score {s:+d})."},
        "semaine": {1: "This week, the releases push {p} UP (score {t:+d}).",
                    -1: "This week, the releases push {p} DOWN (score {t:+d}).",
                    0: "This week, no clear direction from the releases (score {t:+d})."},
        "accord": {"meme": "The macro trend and this week's releases point the same way: a clearer signal.",
                   "contre": "The macro trend and this week's releases disagree: be careful, the short term "
                             "can go against the underlying trend.",
                   "neutre": "One of the two is neutral: the direction is less clear."},
        "detail_prevu": "{s} {t}: forecast {f} vs {p} before",
        "detail_res": "{s} {t}: released {a} vs {f} forecast",
        "inconnue": "Unknown pair or currency (examples: GBP, EURUSD, XAUUSD, NAS100, DXY, OIL).",
        "methode": [
            "Policy rate: hike = +2, cut = −2; decision above or below forecast = ±1; hike or cut expected at "
            "the next meeting = ±1.",
            "Inflation and GDP: higher than expected = +1, up from before = +1 (and the opposite). "
            "Unemployment: the opposite (lower = +).",
            "Pair: score of the 1st currency − score of the 2nd, ±1 for the currency paying the higher rate "
            "(gap of at least 0.5 points). Score ≥ 2 = bullish, ≤ −2 = bearish.",
            "This week's releases: already out = actual vs forecast; upcoming = forecast vs previous; weighted "
            "by priority (★★★ = 3). Each indicator counts once.",
            "Gold, silver, oil and indices: usually the opposite of the dollar and US rates. DXY and US 10Y "
            "yield: like the dollar.",
            "An analysis aid, not a buy or sell signal. A surprise on the day can change everything."],
    },
    "ar": {
        "noms": {"taux": "سعر الفائدة", "inflation": "التضخم السنوي (CPI)",
                 "core": "التضخم الأساسي", "pib": "النمو الاقتصادي GDP (في 3 أشهر)", "chomage": "معدل البطالة"},
        "taux": {1: "رفع الفائدة: العملة تربح أكثر", -1: "خفض الفائدة: العملة تربح أقل", 0: "الفائدة بدون تغيير"},
        "attente": {1: "السوق يتوقع رفعًا في الاجتماع القادم", -1: "السوق يتوقع خفضًا في الاجتماع القادم",
                    0: "لا يُتوقع تغيير"},
        "surprise": {1: "أعلى من المتوقع", -1: "أقل من المتوقع", 0: "مطابق للتوقعات"},
        "tendance": {1: "ارتفع مقارنة بالسابق", -1: "انخفض مقارنة بالسابق", 0: "مستقر مقارنة بالسابق"},
        "info_core": "للمعلومة (بدون الطاقة والغذاء، والبنك المركزي يراقبه عن قرب)",
        "force": {"fort": "قوية نسبيًا", "faible": "ضعيفة نسبيًا", "neutre": "محايدة"},
        "carry": "فرق الفائدة: {b} {tb} مقابل {c} {tc} ← المال يربح أكثر في {x} ({pts:+d}).",
        "carry_egal": "فرق الفائدة: {b} {tb} مقابل {c} {tc} ← لا فرق كبير (0).",
        "paire": {1: "اتجاه ماكرو صاعد: الاقتصاد والفائدة في صالح {b} أمام {c}.",
                  -1: "اتجاه ماكرو هابط: الاقتصاد والفائدة في صالح {c} أمام {b}.",
                  0: "اتجاه ماكرو محايد: لا فرق واضح بين {b} و{c}."},
        "calcul": "نتيجة {b} {sb:+d} − نتيجة {c} {sc:+d} + فرق الفائدة {cp:+d} = {t:+d}",
        "suit": {1: "اتجاه ماكرو صاعد: {p} يتبع {d}، وهو قوي (النتيجة {s:+d}).",
                 -1: "اتجاه ماكرو هابط: {p} يتبع {d}، وهو ضعيف (النتيجة {s:+d}).",
                 0: "اتجاه ماكرو محايد: لا اتجاه واضح لعملة {d} (النتيجة {s:+d})."},
        "inverse": {1: "اتجاه ماكرو صاعد: {d} ضعيف (النتيجة {s:+d})، وضعف العملة يدعم {p} عادةً.",
                    -1: "اتجاه ماكرو هابط: {d} قوي (النتيجة {s:+d})، والفائدة المرتفعة والعملة القوية يضغطان على {p}.",
                    0: "اتجاه ماكرو محايد: لا إشارة واضحة من {d} (النتيجة {s:+d})."},
        "semaine": {1: "هذا الأسبوع، الإعلانات تدفع {p} إلى الصعود (النتيجة {t:+d}).",
                    -1: "هذا الأسبوع، الإعلانات تدفع {p} إلى الهبوط (النتيجة {t:+d}).",
                    0: "هذا الأسبوع، لا اتجاه واضح من الإعلانات (النتيجة {t:+d})."},
        "accord": {"meme": "الاتجاه العام (الماكرو) وإعلانات الأسبوع في نفس الاتجاه: الإشارة أوضح.",
                   "contre": "الاتجاه العام (الماكرو) وإعلانات الأسبوع متعاكسان: احذر، المدى القصير قد يسير عكس الاتجاه العام.",
                   "neutre": "أحدهما محايد: الاتجاه أقل وضوحًا."},
        "detail_prevu": "{s} {t}: المتوقع {f} مقابل {p} سابقًا",
        "detail_res": "{s} {t}: الفعلي {a} مقابل المتوقع {f}",
        "inconnue": "زوج أو عملة غير معروفة (أمثلة: GBP، EURUSD، XAUUSD، NAS100، DXY، OIL).",
        "methode": [
            "سعر الفائدة: الرفع = +2، الخفض = −2؛ قرار أعلى أو أقل من المتوقع = ±1؛ رفع أو خفض متوقع في الاجتماع القادم = ±1.",
            "التضخم والنمو: أعلى من المتوقع = +1، ارتفع مقارنة بالسابق = +1 (والعكس). البطالة: العكس (الأقل = +).",
            "الزوج: نتيجة العملة الأولى − نتيجة الثانية، و±1 للعملة ذات الفائدة الأعلى (فرق 0.5 نقطة أو أكثر). "
            "النتيجة ≥ 2 = صاعد، ≤ −2 = هابط.",
            "إعلانات الأسبوع: المنشور = الفعلي مقابل المتوقع؛ القادم = المتوقع مقابل السابق؛ مع وزن حسب الأولوية "
            "(★★★ = 3). كل مؤشر يُحسب مرة واحدة.",
            "الذهب والفضة والنفط والمؤشرات: عادةً عكس الدولار والفائدة الأمريكية. DXY وعائد السندات 10 سنوات: مثل الدولار.",
            "هذه أداة مساعدة للتحليل، وليست إشارة شراء أو بيع. مفاجأة يوم الإعلان قد تغيّر كل شيء."],
    },
}


# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------
def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _sg(a, b):
    if a is None or b is None or a == b:
        return 0
    return 1 if a > b else -1


def _sens(total):
    return 1 if total >= 2 else -1 if total <= -2 else 0


def _force(score):
    return "fort" if score >= 3 else "faible" if score <= -3 else "neutre"


def fuseau():
    return datetime.now().astimezone().tzinfo


def lire_paire(texte):
    """('fx', [b, c]) ; ('special', [devise]) ; (None, []) si inconnue. Renvoie aussi le nom normalisé."""
    p = texte.upper().replace("/", "").replace("_", "").strip()
    p = cf.ALIAS.get(p, p)
    if p in cf.CONNUES:
        return p, "devise", [p]
    if p in SPECIAL and SPECIAL[p]:
        return p, "special", SPECIAL[p]
    if len(p) == 6 and p[:3] in ("XAU", "XAG") and p[3:] in cf.CONNUES:
        return p, "special", [p[3:]]
    if len(p) == 6 and p[:3] in cf.CONNUES and p[3:] in cf.CONNUES and p[:3] != p[3:]:
        return p, "fx", [p[:3], p[3:]]
    return p, None, []


def requete_tv(debut, fin, pays):
    params = urllib.parse.urlencode({
        "from": debut.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "to": fin.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "countries": ",".join(pays)})
    req = urllib.request.Request(f"{TV_URL}?{params}", headers={
        "User-Agent": "Mozilla/5.0", "Accept": "application/json", "Accept-Encoding": "gzip",
        "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
    with urllib.request.urlopen(req, timeout=22) as r:
        corps = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            corps = gzip.decompress(corps)
    brut = json.loads(corps.decode("utf-8"))
    if not isinstance(brut, dict) or brut.get("status") != "ok":
        raise ValueError("réponse TradingView inattendue")
    return brut.get("result") or []      # pas de « result » : aucune annonce sur la période


# ---------------------------------------------------------------------------
# Données macro (TradingView, dernières publications)
# ---------------------------------------------------------------------------
def _est_macro(titre):
    return any(re.fullmatch(m, titre.strip().lower()) for _, m in MACRO_REGLES)


def _quand(x):
    try:
        return datetime.fromisoformat(str(x.get("date")).replace("Z", "+00:00"))
    except ValueError:
        return None


def _cache_perime(brut, date_cache, age_max=MACRO_CACHE_HEURES * 3600):
    """Vrai si le cache est vieux, ou si un chiffre attendu a dû sortir depuis."""
    age = time.time() - date_cache
    if age > age_max:
        return True
    maintenant = datetime.now(timezone.utc)
    for x in brut:
        q = _quand(x)
        if (q and x.get("actual") is None and _est_macro(x.get("title") or "")
                and maintenant - timedelta(hours=6) < q <= maintenant and age > 120):
            return True
    return False


def _tranche(debut, fin, pays):
    """Une requête renvoie au plus 2000 annonces : si c'est plein, on coupe la période en deux."""
    r = requete_tv(debut, fin, pays)
    if len(r) < 2000:
        return r
    milieu = debut + (fin - debut) / 2
    return _tranche(debut, milieu, pays) + _tranche(milieu, fin, pays)


def _mois():
    """Mois civils couvrant la période utile : [(nom, début, fin)]."""
    maintenant = datetime.now(timezone.utc)
    t = (maintenant - timedelta(days=MACRO_JOURS_PASSES)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    sortie = []
    while t < maintenant + timedelta(days=MACRO_JOURS_FUTURS):
        suivant = (t + timedelta(days=32)).replace(day=1)
        sortie.append((f"{t:%Y-%m}", t, suivant))
        t = suivant
    return sortie


def _telecharger(nom, debut, fin, pays):
    """Télécharge un mois pour plusieurs pays et l'enregistre. Renvoie {pays: annonces}."""
    cles = [(p, nom) for p in pays]
    try:
        for essai in (1, 2):
            try:
                r = _tranche(debut, fin, pays)
                break
            except Exception:  # noqa: BLE001
                if essai == 2:
                    raise
        lots = {p: list({f"{x.get('id')}|{x.get('date')}": x for x in r if x.get("country") == p}.values()) for p in pays}
        with _verrou:
            for p in pays:
                (CACHE_DIR / f"web_macro_{p}_{nom}.json").write_text(json.dumps(lots[p]), encoding="utf-8")
                _retard.pop((p, nom), None)
        return lots
    except Exception:
        with _verrou:
            _retard.update((c, time.time()) for c in cles)
        raise
    finally:
        with _verrou:
            for c in cles:
                _en_cours.pop(c, None)


def _charger_brut(pays, forcer=False, mois=None, age_max=MACRO_CACHE_HEURES * 3600):
    """Annonces de chaque pays, un fichier par pays et par mois : un mois terminé n'est lu qu'une fois."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    limite = time.time() + ATTENTE_MAX_S
    brut, attendus, secours = [], [], {}
    with _verrou:
        for nom, debut, fin in mois or _mois():
            manquants = []
            for p in pays:
                cache = CACHE_DIR / f"web_macro_{p}_{nom}.json"
                try:
                    contenu = json.loads(cache.read_text(encoding="utf-8"))
                    ecrit = cache.stat().st_mtime
                    definitif = ecrit > fin.timestamp() + 10 * 86400
                    # copie périmée, mais la source vient d'échouer : inutile d'attendre encore
                    patiente = time.time() - _retard.get((p, nom), 0) < 60
                    if definitif or patiente or not (forcer or _cache_perime(contenu, ecrit, age_max)):
                        brut += contenu
                        continue
                    secours[(p, nom)] = contenu
                except (OSError, ValueError):
                    pass
                if (p, nom) in _en_cours:           # déjà demandé (préchargement) : on attend le même
                    attendus.append((p, nom, _en_cours[(p, nom)]))
                else:
                    manquants.append(p)
            if manquants:
                f = _ouvriers.submit(_telecharger, nom, debut, fin, manquants)
                for p in manquants:
                    _en_cours[(p, nom)] = f
                    attendus.append((p, nom, f))
    for p, nom, f in attendus:
        copie = secours.get((p, nom))
        try:
            brut += f.result(None if copie is None else max(0.0, limite - time.time()))[p]
        except Exception:  # noqa: BLE001 - réseau lent ou en panne : dernière copie connue, sinon erreur
            if copie is None:
                raise
            with _verrou:
                if (p, nom) in _en_cours:
                    _retard[(p, nom)] = time.time()
            brut += copie
    return list({f"{x.get('id')}|{x.get('date')}": x for x in brut}.values())


def en_retard(devises):
    """Vrai si des chiffres de ces devises viennent d'une copie que la source n'a pas pu mettre à jour."""
    pays = {cf.TV_PAYS.get(d) for d in devises}
    with _verrou:
        return any(p in pays and time.time() - t < 60 for (p, _), t in _retard.items())


def prechauffer():
    """Prépare les chiffres de toutes les devises avant qu'on les demande (mois par mois, le plus récent d'abord).

    Un seul mois à la fois : les demandes de l'utilisateur gardent les autres téléchargements libres."""
    pays = sorted(set(cf.TV_PAYS.values()))
    auj = f"{datetime.now(timezone.utc):%Y-%m}"
    for m in sorted(_mois(), key=lambda m: (m[0] < auj, m[0])):
        try:
            _charger_brut(pays, mois=[m], age_max=MACRO_CACHE_HEURES * 1800)
        except Exception as e:  # noqa: BLE001
            print("préchargement", m[0], e)


def _dates_banques():
    try:
        return json.loads((ICI / "dates_banques.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def donnees_macro(devises, forcer=False):
    """{devise: {clé: {"dernier": annonce publiée ou None, "prochain": annonce à venir ou None}}}"""
    pays = sorted({cf.TV_PAYS[d] for d in devises if d in cf.TV_PAYS})
    if not pays:
        return {}
    brut = _charger_brut(pays, forcer)
    maintenant = datetime.now(timezone.utc)
    resultat = {}
    for d in devises:
        pa = cf.TV_PAYS.get(d)
        if not pa:
            continue
        evs = []
        for x in brut:
            if x.get("country") != pa or not x.get("title") or not x.get("date"):
                continue
            try:
                quand = datetime.fromisoformat(str(x["date"]).replace("Z", "+00:00"))
            except ValueError:
                continue
            evs.append(dict(x, _quand=quand, _titre=x["title"].strip().lower()))
        resultat[d] = {"pib_detail": pib.bloc(d, evs)}
        for cle, motif in MACRO_REGLES:
            choix = [x for x in evs if re.fullmatch(motif, x["_titre"])]
            pref = MACRO_PREF.get((pa, cle))
            if pref and any(x["_titre"] == pref for x in choix):
                choix = [x for x in choix if x["_titre"] == pref]
            passes = sorted((x for x in choix if x["_quand"] <= maintenant and _num(x.get("actual")) is not None),
                            key=lambda x: x["_quand"])
            futurs = sorted((x for x in choix if x["_quand"] > maintenant), key=lambda x: x["_quand"])
            # historique : une seule valeur par période (l'estimation la plus récente)
            hist = {}
            for x in passes:
                k = x.get("referenceDate") or x.get("period") or x["date"]
                hist.pop(k, None)
                hist[k] = x
            resultat[d][cle] = {"dernier": passes[-1] if passes else None,
                                "prochain": futurs[0] if futurs else None,
                                "historique": list(hist.values())[-6:]}
    return resultat


def _fmt(x, champ):
    return cf.valeur_tv(x.get(champ), x.get("unit") or "", x.get("scale") or "") or "–"


def analyse_devise(m, lang, tz, date_taux=""):
    """Score macro d'une devise + le détail de chaque indicateur (pour le tableau du site)."""
    L = TM[lang]
    score, lignes, taux = 0, [], None
    for cle in ("taux", "inflation", "core", "pib", "chomage"):
        x = m.get(cle, {}).get("dernier")
        n = m.get(cle, {}).get("prochain")
        expl = next(i[3][lang] for i in cf.INDICATEURS if i[1] == MACRO_EXPL[cle])
        ligne = {"cle": cle, "nom": L["noms"][cle], "explication": expl, "points": None, "raisons": [],
                 "actuel": "–", "prevu": "–", "precedent": "–", "periode": "", "date": "", "prochain": None,
                 "historique": [{"v": _num(h.get("actual")), "txt": _fmt(h, "actual"),
                                 "date": f"{h['_quand'].astimezone(tz):%d.%m.%Y}"}
                                for h in m.get(cle, {}).get("historique", [])]}
        if cle == "taux" and not n and date_taux:     # date officielle de la banque centrale
            ligne["prochain"] = {"date": date_taux, "prevu": ""}
        if n:
            ligne["prochain"] = {"date": f"{n['_quand'].astimezone(tz):%d.%m.%Y}",
                                 "prevu": _fmt(n, "forecast") if _num(n.get("forecast")) is not None else ""}
        if not x:
            if cle != "core":
                lignes.append(ligne)
            continue
        if cle == "pib":
            ligne["pib"] = m.get("pib_detail")
        a, f, p = _num(x.get("actual")), _num(x.get("forecast")), _num(x.get("previous"))
        ligne.update(actuel=_fmt(x, "actual"), prevu=_fmt(x, "forecast"), precedent=_fmt(x, "previous"),
                     periode=x.get("period") or "", date=f"{x['_quand'].astimezone(tz):%d.%m.%Y}")
        pts = 0
        if cle == "taux":
            taux = a
            s = _sg(a, p)
            pts += 2 * s
            ligne["raisons"].append(f"{L['taux'][s]} ({2 * s:+d})")
            s1 = _sg(a, f)                    # décision différente de ce que le marché attendait
            if s1:
                pts += s1
                ligne["raisons"].append(f"{L['surprise'][s1]} ({s1:+d})")
            fn = _num(n.get("forecast")) if n else None
            if fn is not None:
                s2 = _sg(fn, a)
                pts += s2
                ligne["raisons"].append(f"{L['attente'][s2]} ({s2:+d})")
        elif cle == "core":
            ligne["raisons"].append(L["info_core"])
            ligne["points"] = None
            lignes.append(ligne)
            continue
        else:
            inv = -1 if cle == "chomage" else 1
            s1, s2 = _sg(a, f), _sg(a, p)
            if f is not None:
                ligne["raisons"].append(f"{L['surprise'][s1]} ({inv * s1:+d})")
                pts += inv * s1
            ligne["raisons"].append(f"{L['tendance'][s2]} ({inv * s2:+d})")
            pts += inv * s2
        ligne["points"] = pts
        score += pts
        lignes.append(ligne)
    return score, lignes, taux


# ---------------------------------------------------------------------------
# Annonces de la semaine (comme la conclusion du calendrier, sans doublons)
# ---------------------------------------------------------------------------
def semaine(devises, lang, tz):
    L = TM[lang]
    donnees, source, avert = cf.charger("cette_semaine", devises, tz, lang)
    maintenant = datetime.now(tz)
    rang_imp = {"High": 3, "Medium": 2, "Low": 1, "Holiday": 0}
    choisis, calendrier = {}, []
    for e in donnees:
        d = e.get("country")
        if d not in devises:
            continue
        titre = e.get("title", "")
        t = titre.lower()
        ind = cf.indicateur(titre) or cf.AUTRE
        if any(x in t for x in EXCLURE_SEMAINE):
            ind = cf.AUTRE
        if ind[1] == "Central Bank Speeches" and e.get("impact") not in ("High", "Medium"):
            ind = cf.AUTRE
        try:
            quand = datetime.fromisoformat(e["date"]).astimezone(tz)
        except (KeyError, ValueError):
            continue
        imp = e.get("impact", "Low")
        if ind[0] < 99 or imp == "High":
            calendrier.append({
                "_quand": quand, "iso": quand.astimezone(timezone.utc).isoformat(), "jour": f"{cf.T[lang]['jours'][quand.weekday()]} {quand:%d.%m}",
                "heure": f"{quand:%H:%M}", "devise": d, "titre": titre,
                "sens": cf.bedeutung(titre, ind[1], lang), "impact": imp,
                "impact_txt": cf.T[lang]["impact"].get(imp, imp), "etoiles": cf.etoiles(ind[0]).strip(),
                "actuel": e.get("actual") or "–", "prevu": e.get("forecast") or "–",
                "precedent": e.get("previous") or "–", "passe": quand < maintenant})
        if ind[0] == 99 or cf._nebenzahl(titre, ind[1]) or cf.nombre(e.get("forecast")) is None:
            continue
        k = (d, ind[1])
        if k not in choisis or rang_imp.get(imp, 0) > rang_imp.get(choisis[k]["e"].get("impact"), 0):
            choisis[k] = {"e": e, "ind": ind, "quand": quand}

    scores = {d: 0 for d in devises}
    details = {d: [] for d in devises}
    for ev in sorted(choisis.values(), key=lambda v: v["quand"]):
        e, ind = ev["e"], ev["ind"]
        prevu, prec = cf.nombre(e.get("forecast")), cf.nombre(e.get("previous"))
        passe = ev["quand"] < maintenant
        if passe:
            reel = cf.nombre(e.get("actual"))
            if reel is None or prevu is None or reel == prevu:
                continue
            s = 1 if reel > prevu else -1
        else:
            if prevu is None or prec is None or prevu == prec:
                continue
            s = 1 if prevu > prec else -1
        if ind[1] in cf.INVERSES:
            s = -s
        poids = cf.POIDS.get(cf.etoiles(ind[0]), 1)
        d = e["country"]
        scores[d] += s * poids
        modele = L["detail_res"] if passe else L["detail_prevu"]
        details[d].append(modele.format(s=f"{s * poids:+d}", t=e["title"], a=e.get("actual"),
                                        f=e.get("forecast"), p=e.get("previous")))
    calendrier.sort(key=lambda c: c["_quand"])
    for c in calendrier:
        del c["_quand"]
    return scores, details, calendrier, source, avert


POLITIQUE = r"election|referendum|summit|g7|g20|opec|budget|parliament|president|minister|eurogroup|tariff|autumn statement"


def evenements_a_venir(devises, lang, tz, jours=30, maximum=25):
    """Gros rendez-vous des prochains jours : impact fort, discours importants, événements politiques."""
    pays = sorted({cf.TV_PAYS[d] for d in devises if d in cf.TV_PAYS})
    maintenant = datetime.now(timezone.utc)
    sortie, vus = [], set()
    for x in sorted((x for x in _charger_brut(pays) if _quand(x)), key=_quand):
        q, titre = _quand(x), x.get("title") or ""
        politique = bool(re.search(r"(?<![a-z])(" + POLITIQUE + r")", titre.lower())) and x.get("actual") is None \
            and x.get("forecast") is None and x.get("previous") is None
        if not maintenant < q <= maintenant + timedelta(days=jours) or not (x.get("importance") == 1 or politique):
            continue
        d = cf.TV_DEVISE.get(x.get("country"))
        if d not in devises or (d, titre, q) in vus:
            continue
        vus.add((d, titre, q))
        ql, ind = q.astimezone(tz), cf.indicateur(titre) or cf.AUTRE
        sortie.append({"iso": q.isoformat(), "jour": f"{cf.T[lang]['jours'][ql.weekday()]} {ql:%d.%m}", "heure": f"{ql:%H:%M}", "devise": d,
                       "titre": titre, "sens": cf.bedeutung(titre, ind[1], lang), "politique": politique,
                       "prevu": _fmt(x, "forecast"), "precedent": _fmt(x, "previous")})
    return sortie[:maximum]


# ---------------------------------------------------------------------------
# Analyse complète pour le site
# ---------------------------------------------------------------------------
def analyser(textes_paires, lang="fr", forcer=False, maximum=25):
    lang = lang if lang in TM else "fr"
    L = TM[lang]
    tz = fuseau()
    paires = []
    for t in textes_paires:
        nom, typ, devs = lire_paire(t)
        if nom and nom not in [p["paire"] for p in paires]:
            paires.append({"paire": nom, "type": typ, "devises": devs})
    devises = sorted({d for p in paires for d in p["devises"]})

    def nom_dev(code):
        return cf.NOMS_AR.get(code, code) if lang == "ar" else code

    data = donnees_macro(devises, forcer) if devises else {}
    sem_scores, sem_details, calendrier, source, avert = semaine(devises, lang, tz) if devises else ({}, {}, [], "", "")

    if en_retard(devises):
        avert = " ".join(x for x in (avert, RETARD_TXT[lang]) if x)
    dates = _dates_banques()
    sortie_devises, scores, taux = [], {}, {}
    for d in devises:
        if d not in data:
            continue
        futures = [x for x in dates.get(d, []) if x >= f"{datetime.now(tz):%Y-%m-%d}"]
        dt = f"{datetime.strptime(futures[0], '%Y-%m-%d'):%d.%m.%Y}" if futures else ""
        s, lignes, tx = analyse_devise(data[d], lang, tz, dt)
        scores[d], taux[d] = s, tx
        sortie_devises.append({"code": d, "nom": nom_dev(d), "pays": NOMS_PAYS[lang].get(d, d),
                               "score": s, "force": _force(s), "force_txt": L["force"][_force(s)],
                               "indicateurs": lignes, "semaine_score": sem_scores.get(d, 0),
                               "semaine_details": sem_details.get(d, [])})

    sortie_paires = []
    for p in paires:
        nom = p["paire"]
        if p["type"] == "devise":           # une devise seule : pas de comparaison, juste ses chiffres
            continue
        if not p["type"] or any(d not in scores for d in p["devises"]):
            sortie_paires.append({"paire": nom, "erreur": L["inconnue"]})
            continue
        res = {"paire": nom, "details": []}
        if p["type"] == "fx":
            b, c = p["devises"]
            cp = 0
            if taux[b] is not None and taux[c] is not None:
                ecart = taux[b] - taux[c]
                cp = 1 if ecart >= 0.5 else -1 if ecart <= -0.5 else 0
                modele = L["carry"] if cp else L["carry_egal"]
                res["details"].append(modele.format(b=nom_dev(b), tb=f"{taux[b]:g}%", c=nom_dev(c),
                                                    tc=f"{taux[c]:g}%", x=nom_dev(b if cp > 0 else c), pts=cp))
            total = scores[b] - scores[c] + cp
            sens = _sens(total)
            res["details"].insert(0, L["calcul"].format(b=nom_dev(b), c=nom_dev(c), sb=scores[b],
                                                        sc=scores[c], cp=cp, t=total))
            res["macro_texte"] = L["paire"][sens].format(b=nom_dev(b), c=nom_dev(c))
            sem_total = sem_scores.get(b, 0) - sem_scores.get(c, 0)
        else:
            d = p["devises"][0]
            s = scores[d]
            if nom in SUIT_LE_DOLLAR:
                total, sem_total = s, sem_scores.get(d, 0)
                sens = _sens(total)
                res["macro_texte"] = L["suit"][sens].format(p=nom, s=s, d=nom_dev(d))
            else:                               # or, pétrole, indices : à l'inverse du dollar
                total, sem_total = -s, -sem_scores.get(d, 0)
                sens = _sens(total)
                res["macro_texte"] = L["inverse"][sens].format(p=nom, s=s, d=nom_dev(d))
        sem_sens = _sens(sem_total)
        res.update(macro_score=total, macro_sens=sens, semaine_score=sem_total, semaine_sens=sem_sens,
                   semaine_texte=L["semaine"][sem_sens].format(p=nom, t=sem_total),
                   accord=L["accord"]["neutre" if not sens or not sem_sens else
                                      "meme" if sens == sem_sens else "contre"],
                   devises=p["devises"])
        sortie_paires.append(res)

    return {"lang": lang, "inconnue": L["inconnue"], "iso": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "devises_seules": [p["paire"] for p in paires if p["type"] == "devise"], "maj": f"{datetime.now(tz):%d.%m.%Y %H:%M}", "source": source, "avert": avert,
            "a_venir": evenements_a_venir(devises, lang, tz, maximum=maximum) if devises else [], "paires": sortie_paires, "devises": sortie_devises, "calendrier": calendrier,
            "methode": L["methode"]}


if __name__ == "__main__":
    # Essai rapide : python moteur.py EURUSD XAUUSD --ar
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")] or ["EURUSD"]
    lg = next((a[2:] for a in sys.argv[1:] if a[2:] in TM), "fr")
    print(json.dumps(analyser(args, lg), ensure_ascii=False, indent=1))
