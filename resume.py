"""
Résumé par style de trading (swing, day trading, scalping).

Règles simples et visibles, pas d'IA : on combine la tendance de fond (macro), les annonces de la
semaine et la direction du prix, avec un poids différent selon le style.
"""

import gzip
import threading
import json
import re
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import moteur
from moteur import cf

CACHE_S = 5 * 60
AUTRES = {"VIX": "^VIX", "OVX": "^OVX", "SOX": "^SOX", "COPPER": "HG=F"}     # absents du calendrier d'origine
_cache = {}
heures = {}                 # {symbole: heure du dernier prix, en secondes}
_verrous = defaultdict(threading.Lock)      # un par symbole : deux demandes en même temps = un seul téléchargement
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=6mo&interval=1d"

TX = {
    "ar": {
        "clair": {1: "الصورة واضحة: {p} يميل إلى الصعود.", -1: "الصورة واضحة: {p} يميل إلى الهبوط."},
        "moyen": {1: "{p} يميل إلى الصعود، لكن ليست كل المعطيات متفقة.",
                  -1: "{p} يميل إلى الهبوط، لكن ليست كل المعطيات متفقة."},
        "flou": "لا اتجاه واضح في {p} الآن: المعطيات متعاكسة أو محايدة.",
        "scalp": "الماكرو لا يحدد اتجاه الدقائق في {p}. المهم في السكالبينغ هو مواعيد الإعلانات وحجم الحركة.",
        "devise": {1: "{p} قوية حاليًا من ناحية الاقتصاد والفائدة.", -1: "{p} ضعيفة حاليًا من ناحية الاقتصاد والفائدة.",
                   0: "{p} متوازنة حاليًا: لا قوة ولا ضعف واضح."},
        "compare": "{n}: {b} {vb} مقابل {c} {vc}، في صالح {x}",
        "seul": "{d}: {n} {v} ({s})", "bon": "يدعم العملة", "mauvais": "يُضعف العملة",
        "prix": {1: "السعر {v} فوق متوسط {n} يومًا ({m}): السعر صاعد", -1: "السعر {v} تحت متوسط {n} يومًا ({m}): السعر هابط",
                 0: "السعر {v} قريب من متوسط {n} يومًا ({m}): لا اتجاه في السعر"},
        "accord": "، وهو متفق مع الماكرو", "contre": "، وهو عكس الماكرو",
        "sem": {1: "إعلانات هذا الأسبوع تدفع نحو الصعود", -1: "إعلانات هذا الأسبوع تدفع نحو الهبوط",
                0: "إعلانات هذا الأسبوع لا تعطي اتجاهًا"},
        "annualise": " (بمعدل سنوي)", "amplitude": "الحركة العادية في اليوم: حوالي {pc}% (أي {v})",
        "plus": "{d}: إذا جاء {n} ({x}) أعلى من {v}", "moins": "{d}: إذا جاء {n} ({x}) أقل من {v}",
        "taux_plus": "{d}: إذا كان قرار الفائدة في {x} أعلى من {v}، أو كان الكلام متشددًا",
        "taux_moins": "{d}: إذا كان قرار الفائدة في {x} أقل من {v}، أو كان الكلام ليّنًا",
        "date": "{d}: {n} في {x}"},
    "fr": {
        "clair": {1: "Image claire : {p} penche à la hausse.", -1: "Image claire : {p} penche à la baisse."},
        "moyen": {1: "{p} penche à la hausse, mais tout n'est pas d'accord.",
                  -1: "{p} penche à la baisse, mais tout n'est pas d'accord."},
        "flou": "Pas de direction claire sur {p} : les éléments se contredisent ou sont neutres.",
        "scalp": "Le macro ne donne pas la direction des minutes sur {p}. En scalping, ce qui compte : l'heure des annonces et l'ampleur du mouvement.",
        "devise": {1: "{p} est forte en ce moment, côté économie et taux.", -1: "{p} est faible en ce moment, côté économie et taux.",
                   0: "{p} est équilibrée : ni force ni faiblesse nette."},
        "compare": "{n} : {b} {vb} contre {c} {vc}, à l'avantage de {x}",
        "seul": "{d} : {n} {v} ({s})", "bon": "soutient la devise", "mauvais": "affaiblit la devise",
        "prix": {1: "Le prix ({v}) est au-dessus de sa moyenne {n} jours ({m}) : il monte",
                 -1: "Le prix ({v}) est sous sa moyenne {n} jours ({m}) : il baisse",
                 0: "Le prix ({v}) est proche de sa moyenne {n} jours ({m}) : pas de direction"},
        "accord": ", d'accord avec le macro", "contre": ", à l'inverse du macro",
        "sem": {1: "Les annonces de la semaine poussent à la hausse", -1: "Les annonces de la semaine poussent à la baisse",
                0: "Les annonces de la semaine ne donnent pas de direction"},
        "annualise": " (rythme annuel)", "amplitude": "Mouvement habituel par jour : environ {pc}% (soit {v})",
        "plus": "{d} : si « {n} » ({x}) sort au-dessus de {v}", "moins": "{d} : si « {n} » ({x}) sort en dessous de {v}",
        "taux_plus": "{d} : si la décision de taux du {x} dépasse {v}, ou si le discours est ferme",
        "taux_moins": "{d} : si la décision de taux du {x} est sous {v}, ou si le discours est souple",
        "date": "{d} : {n} le {x}"},
    "en": {
        "clair": {1: "Clear picture: {p} leans up.", -1: "Clear picture: {p} leans down."},
        "moyen": {1: "{p} leans up, but not everything agrees.", -1: "{p} leans down, but not everything agrees."},
        "flou": "No clear direction on {p}: the inputs disagree or are neutral.",
        "scalp": "Macro does not set the direction of the next minutes on {p}. For scalping, what matters is release times and the size of the move.",
        "devise": {1: "{p} is strong right now on the economy and rates.", -1: "{p} is weak right now on the economy and rates.",
                   0: "{p} is balanced: no clear strength or weakness."},
        "compare": "{n}: {b} {vb} vs {c} {vc}, in favour of {x}",
        "seul": "{d}: {n} {v} ({s})", "bon": "supports the currency", "mauvais": "weakens the currency",
        "prix": {1: "Price ({v}) is above its {n}-day average ({m}): rising", -1: "Price ({v}) is below its {n}-day average ({m}): falling",
                 0: "Price ({v}) is close to its {n}-day average ({m}): no direction"},
        "accord": ", in line with macro", "contre": ", against macro",
        "sem": {1: "This week's releases push up", -1: "This week's releases push down",
                0: "This week's releases give no direction"},
        "annualise": " (annual rate)", "amplitude": "Usual daily move: about {pc}% (or {v})",
        "plus": "{d}: if {n} ({x}) comes in above {v}", "moins": "{d}: if {n} ({x}) comes in below {v}",
        "taux_plus": "{d}: if the {x} rate decision is above {v}, or the tone is firm",
        "taux_moins": "{d}: if the {x} rate decision is below {v}, or the tone is soft",
        "date": "{d}: {n} on {x}"},
}


# ---------------------------------------------------------------------------
# Prix journaliers (Yahoo Finance)
# ---------------------------------------------------------------------------
def _bougies(paire):
    """[(haut, bas, clôture)] sur 6 mois, ou None."""
    with _verrous[paire]:
        return _lire_bougies(paire)


def _avec_prix_direct(rep):
    """Bougies de Yahoo, la dernière mise au prix direct : celle du jour arrive parfois vide ou incomplète."""
    q, m, ts = rep["indicators"]["quote"][0], rep.get("meta") or {}, rep.get("timestamp") or []
    lignes = [(t, h, b, c) for t, h, b, c in zip(ts, q["high"], q["low"], q["close"]) if h and b and c]
    px, quand, dec = m.get("regularMarketPrice"), m.get("regularMarketTime"), m.get("gmtoffset") or 0
    if lignes and px and quand:
        t, h, b, _ = lignes[-1]
        jour, jour_px = (t + dec) // 86400, (quand + dec) // 86400
        if jour_px == jour:
            lignes[-1] = (t, max(h, px), min(b, px), px)
        elif jour_px > jour:
            lignes.append((quand, max(m.get("regularMarketDayHigh") or px, px), min(m.get("regularMarketDayLow") or px, px), px))
    return [x[1:] for x in lignes], quand


def _lire_bougies(paire):
    if paire in _cache and time.time() - _cache[paire][0] < CACHE_S:
        return _cache[paire][1]
    r = None
    sym1 = AUTRES.get(paire) or cf.symbole_yahoo(paire)
    for sym in [sym1, sym1] + cf.YAHOO_SECOURS.get(paire, []):      # deux essais : le réseau rate parfois
        if not sym:
            continue
        try:
            req = urllib.request.Request(YAHOO.format(s=urllib.parse.quote(sym)), headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=9) as rep:
                corps = rep.read()
                if rep.headers.get("Content-Encoding") == "gzip":
                    corps = gzip.decompress(corps)
                r, quand = _avec_prix_direct(json.loads(corps)["chart"]["result"][0])
            break
        except Exception:  # noqa: BLE001
            continue
    r = r if r and len(r) >= 50 else None
    if r:
        _cache[paire], heures[paire] = (time.time(), r), quand
    return r


def _ordre(paire):
    """Ordre habituel du marché (USDEUR -> EURUSD, inversé)."""
    rang = ["EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY", "CNY"]
    b, c = paire[:3], paire[3:]
    if b in rang and c in rang and rang.index(b) > rang.index(c):
        return c + b, True
    return paire, False


def _format(v):
    return f"{v:,.2f}" if v >= 1000 else f"{v:.2f}" if v >= 20 else f"{v:.4f}"


def prix(paire):
    """{dernier, m20, m50, court, long, amplitude (en prix), amplitude_pc} ou None."""
    nom, inverse = _ordre(paire)
    b = _bougies(nom)
    if not b:
        return None
    if inverse:
        b = [(1 / bas, 1 / haut, 1 / c) for haut, bas, c in b]
    cl = [x[2] for x in b]
    ampl = sum(max(h, b[i - 1][2]) - min(l, b[i - 1][2]) for i, (h, l, _) in enumerate(b) if i >= len(b) - 14) / 14
    m20, m50 = sum(cl[-20:]) / 20, sum(cl[-50:]) / 50

    def sens(moyenne):      # trop près de la moyenne (moins d'une demi-journée de mouvement) = pas de direction
        e = cl[-1] - moyenne
        return 0 if abs(e) < 0.5 * ampl else 1 if e > 0 else -1
    return {"dernier": cl[-1], "m20": m20, "m50": m50, "court": sens(m20), "long": sens(m50),
            "amplitude": ampl, "amplitude_pc": 100 * ampl / cl[-1]}


# ---------------------------------------------------------------------------
# Résumé
# ---------------------------------------------------------------------------
def _points(d):
    return {i["cle"]: i for i in d["indicateurs"] if i["points"] is not None}


def _raisons_macro(roles, sens, L):
    """Les 2 écarts qui expliquent le mieux la direction macro. roles : [(devise, +1 ou -1)]."""
    sortie = []
    if len(roles) == 2:
        (b, _), (c, _) = roles
        pb, pc = _points(b), _points(c)
        ecarts = sorted(((pb[k]["points"] - pc[k]["points"], k) for k in pb if k in pc), key=lambda x: -abs(x[0]))
        for e, k in ecarts:
            if e and (not sens or (e > 0) == (sens > 0)):
                def val(i):         # États-Unis : chiffre en rythme annuel, pas comparable tel quel aux autres
                    return i["actuel"] + (L["annualise"] if (i.get("pib") or {}).get("annualise") else "")
                sortie.append(L["compare"].format(n=pb[k]["nom"], b=b["code"], vb=val(pb[k]), c=c["code"],
                                                  vc=val(pc[k]), x=(b if e > 0 else c)["code"]))
    else:
        d, role = roles[0]
        for i in sorted(_points(d).values(), key=lambda i: -abs(i["points"])):
            if i["points"] and (not sens or (i["points"] * role > 0) == (sens > 0)):
                sortie.append(L["seul"].format(d=d["code"], n=i["nom"], v=i["actuel"],
                                               s=L["bon"] if i["points"] > 0 else L["mauvais"]))
    return sortie[:2]


def _raisons_devise(d):
    """Pourquoi la devise est forte ou faible : chaque chiffre qui compte, le plus important d'abord."""
    sortie = []
    for i in sorted(_points(d).values(), key=lambda i: -abs(i["points"])):
        utiles = [re.sub(r"\s*\([+-]\d+\)$", "", x) for x in i["raisons"] if not x.endswith("(+0)")]
        if utiles:
            sortie.append({"t": f"{i['nom']} {i['actuel']}: {'، '.join(utiles) if '؀' <= utiles[0][0] <= 'ۿ' else ', '.join(utiles)}",
                           "p": i["points"]})
    return sortie


def _bascule(roles, sens, L):
    """Prochains chiffres qui affaibliraient le scénario (ou qui peuvent donner une direction)."""
    cand = []
    for d, role in roles:
        for i in d["indicateurs"]:
            p = i["prochain"]
            if i["cle"] == "core" or not p or i["actuel"] == "–":
                continue
            j, m, a = p["date"].split(".")
            if not sens:
                texte = L["date"].format(d=d["code"], n=i["nom"], x=p["date"])
            else:
                besoin = -sens * role * (-1 if i["cle"] == "chomage" else 1)
                cle = ("taux_" if i["cle"] == "taux" else "") + ("plus" if besoin > 0 else "moins")
                texte = L[cle].format(d=d["code"], n=i["nom"], x=p["date"], v=p["prevu"] or i["actuel"])
            cand.append((a + m + j, texte))
    return [t for _, t in sorted(cand)[:3]]


def _bloc(total, nom, raisons, bascule, L):
    s = 1 if total >= 2 else -1 if total <= -2 else 0
    clarte = "flou" if not s else "clair" if abs(total) >= 4 else "moyen"
    texte = L["flou"].format(p=nom) if not s else L[clarte][s].format(p=nom)
    return {"sens": s, "clarte": clarte, "texte": texte, "raisons": raisons, "bascule": bascule}


def ajouter(r):
    """Ajoute « resume » à chaque paire et à chaque devise du résultat de moteur.analyser()."""
    L = TX[r["lang"]]
    devs = {d["code"]: d for d in r["devises"]}
    paires = [p for p in r["paires"] if "erreur" not in p]
    with ThreadPoolExecutor(8) as ex:         # précharge les prix, sans doublon
        list(ex.map(_bougies, sorted({_ordre(p["paire"])[0] for p in paires})))
    for p in paires:
        nom, ds = p["paire"], [devs[c] for c in p["devises"]]
        if len(ds) == 2:
            roles = [(ds[0], 1), (ds[1], -1)]
        else:
            roles = [(ds[0], 1 if nom in moteur.SUIT_LE_DOLLAR else -1)]
        px, macro, sem = prix(nom), p["macro_sens"], p["semaine_sens"]

        def ligne_prix(n, m, s):
            if not px:
                return []
            t = L["prix"][s].format(v=_format(px["dernier"]), n=n, m=_format(px[m]))
            return [t + (L["accord"] if s == macro else L["contre"] if s and macro else "" ) if s else t]
        ampl = [L["amplitude"].format(pc=f"{px['amplitude_pc']:.1f}", v=_format(px["amplitude"]))] if px else []
        pm, l_sem = _raisons_macro(roles, macro, L), [L["sem"][sem]]
        sw = 2 * macro + (px["long"] if px else 0) + sem
        dy = macro + 2 * (px["court"] if px else 0) + sem
        s_sw = moteur._sens(sw)
        p["resume"] = {
            "prix": (ligne_prix(50, "m50", px["long"] if px else 0) or [""])[0],
            "swing": _bloc(sw, nom, pm + ligne_prix(50, "m50", px["long"] if px else 0) + l_sem,
                           _bascule(roles, s_sw, L), L),
            "day": _bloc(dy, nom, ligne_prix(20, "m20", px["court"] if px else 0) + l_sem + pm[:1] + ampl, [], L),
            "scalp": {"sens": 0, "clarte": "scalp", "texte": L["scalp"].format(p=nom), "raisons": ampl, "bascule": []}}
        # de quoi refaire ce résumé dans la page avec le prix en direct (voir « direct » dans index.html)
        p["direct"] = {"pm": pm, "bascule": {s: _bascule(roles, s, L) for s in (-1, 0, 1)},
                       "px": px and {k: px[k] for k in ("m20", "m50", "amplitude")}}
    r["textes"] = {k: L[k] for k in ("clair", "moyen", "flou", "prix", "accord", "contre", "sem", "amplitude")}
    for d in r["devises"]:
        s = moteur._sens(d["score"]) if d["force"] != "neutre" else 0
        d["resume"] = {"sens": s, "texte": L["devise"][s].format(p=d["code"]),
                       "raisons": _raisons_devise(d), "bascule": _bascule([(d, 1)], s, L)}
    return r
