#!/usr/bin/env python3
"""
Calendrier économique Forex / Forex-Wirtschaftskalender / Forex economic calendar
--------------------------------------------------------------------------------
Lit le calendrier de TradingView (avec les résultats réels) ou, en secours, celui de
Forex Factory (prévisions seulement), et affiche les annonces
qui concernent les devises de tes paires, avec une note de priorité,
une explication de chaque indicateur et une conclusion de la semaine.

Langues : fr (français), de (Deutsch), en (English). Le navigateur ajoute l'arabe.

Exemples :
    python calendrier_forex.py EURUSD GBPJPY
    python calendrier_forex.py EURUSD --cles --tri priorite --langue de
    python calendrier_forex.py EURUSD --cles --navigateur

Uniquement la bibliothèque standard de Python (3.9 ou plus récent).
"""

import argparse
import difflib
import html
import json
import re
import sys
import time
import urllib.request
import webbrowser
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

# Source principale : TradingView (avec les RÉSULTATS réels, colonne "Actual").
# Ce n'est pas une API officielle : si elle change ou est bloquée, le programme
# passe automatiquement sur Forex Factory (prévisions seulement, sans résultats).
TV_URL = "https://economic-calendar.tradingview.com/events"
TV_PAGE = "https://www.tradingview.com/economic-calendar/"
TV_PAYS = {"USD": "US", "EUR": "EU", "GBP": "GB", "JPY": "JP", "CHF": "CH", "CAD": "CA",
           "AUD": "AU", "NZD": "NZ", "CNY": "CN"}
TV_DEVISE = {v: k for k, v in TV_PAYS.items()}
TV_IMPACT = {1: "High", 0: "Medium", -1: "Low"}
TV_CACHE_MINUTES = 10   # les résultats arrivent vite : copie locale courte

URLS = {
    "cette_semaine": "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "semaine_prochaine": "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
}

# Le flux est mis à jour environ toutes les heures et le serveur bloque
# les requêtes trop fréquentes : on garde une copie locale 30 minutes.
CACHE_DIR = Path.home() / ".cache" / "calendrier_forex"
CACHE_MINUTES = 30

IMPACTS = ["Holiday", "Low", "Medium", "High"]
CONNUES = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"]
# Métaux et indices -> devise qui fait bouger le prix
SPECIAL = {"XAU": [], "XAG": [], "DXY": ["USD"], "US30": ["USD"], "NAS100": ["USD"],
           "SPX500": ["USD"], "GER40": ["EUR"], "UK100": ["GBP"]}

# Autres noms possibles (Capital.com, MetaTrader...) -> nom utilisé par le programme
ALIAS = {"USDX": "DXY", "DX": "DXY", "USDOLLAR": "DXY", "GOLD": "XAUUSD", "XAU": "XAUUSD", "SILVER": "XAGUSD", "XAG": "XAGUSD",
         "OIL": "USOIL", "WTI": "USOIL", "PETROL": "USOIL", "CRUDE": "USOIL", "XTIUSD": "USOIL", "BRENT": "UKOIL", "XBRUSD": "UKOIL", "NASDAQ": "NAS100", "NASDAQ100": "NAS100", "US100": "NAS100", "USTEC": "NAS100", "NDX": "NAS100", "NAS": "NAS100",
         "DOW": "US30", "DJ30": "US30", "DJI": "US30", "WS30": "US30",
         "SP500": "SPX500", "US500": "SPX500", "SPX": "SPX500", "S&P500": "SPX500",
         "DAX": "GER40", "DE40": "GER40", "GER30": "GER40", "FTSE": "UK100"}

LANGUES = {"fr": "Français", "de": "Deutsch", "en": "English", "it": "Italiano", "ar": "العربية"}

# ---------------------------------------------------------------------------
# Textes traduits
# ---------------------------------------------------------------------------
T = {
    "fr": {
        "jours": ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"],
        "impact": {"High": "FORT", "Medium": "Moyen", "Low": "Faible", "Holiday": "Férié"},
        "periode": {"semaine": "cette semaine", "aujourdhui": "aujourd'hui", "prochaine": "semaine prochaine"},
        "filtre_cles": "indicateurs clés + fort impact",
        "filtre_impact": "impact min. {x}",
        "paires": "Paires",
        "devises": "devises",
        "rien_aujourdhui": "Aucune annonce aujourd'hui pour ces devises. Voici les prochaines :",
        "rien": "Aucune annonce trouvée avec ces filtres.",
        "rien_astuce": " Essaie la période « Semaine prochaine » ou le mode « Toutes les annonces ».",
        "faute": "Attention : « {d} » n'existe pas, j'utilise {p} à la place.",
        "inconnue": "Attention : la devise « {d} » est inconnue du calendrier, elle est ignorée.",
        "paire_invalide": "Paire non reconnue : {p} (format attendu : EURUSD)",
        "telech_err": "Téléchargement impossible : {e}",
        "telech_cache": "(Téléchargement impossible : {e} — j'utilise la copie locale)",
        "prevu": "prévu", "prec": "préc.",
        "force": {"fort": "plutôt FORTE", "faible": "plutôt FAIBLE", "neutre": "NEUTRE"},
        "score_ligne": "{d} : score {s:+d} -> {f}",
        "detail": "{signe}{poids}  {t} : prévu {f} contre {p} avant",
        "detail_res": "{signe}{poids}  {t} : publié {a} contre {f} prévu",
        "secours": "Attention : TradingView indisponible ({e}). Données Forex Factory : "
                   "prévisions seulement, SANS les résultats réels.",
        "sans_donnees": "(aucune prévision chiffrée cette semaine)",
        "haussier": "{p} : le {b} paraît plus fort que le {c} (écart {e:+d}) -> biais HAUSSIER sur {p}.",
        "baissier": "{p} : le {c} paraît plus fort que le {b} (écart {e:+d}) -> biais BAISSIER sur {p}.",
        "neutre_paire": "{p} : pas de différence nette entre {b} et {c} (écart {e:+d}) -> biais NEUTRE.",
        "metal_bas": "{p} : le {d} est soutenu par les prévisions (score {s:+d}) -> pression à la BAISSE sur {p}.",
        "metal_haut": "{p} : le {d} est affaibli par les prévisions (score {s:+d}) -> soutien à la HAUSSE de {p}.",
        "indice_haut": "{p} : le {d} est soutenu par les prévisions (score {s:+d}) -> biais HAUSSIER sur {p}.",
        "indice_bas": "{p} : le {d} est affaibli par les prévisions (score {s:+d}) -> biais BAISSIER sur {p}.",
        "neutre_seul": "{p} : pas de biais clair venant du {d} (score {s:+d}) -> biais NEUTRE.",
        "methode": [
            "Méthode : annonce déjà publiée = résultat réel comparé à la prévision ;",
            "annonce à venir = prévision comparée au chiffre précédent",
            "(hausse des taux, de l'inflation, de l'emploi ou de la croissance = +, chômage en hausse = −),",
            "pondérée par la priorité (★★★ = 3, ★★ = 2, ★ = 1). Une annonce passée sans résultat est ignorée.",
            "Une surprise le jour J peut tout changer. C'est une aide à l'analyse, pas un signal d'achat ou de vente."],
        "guide_titre": "Guide des indicateurs (★★★ = le plus important)",
        "concl_titre": "Conclusion de la semaine",
        "classement": "Classement de la semaine, de la plus forte à la plus faible :",
        "passe": "✓ = annonce déjà passée.",
        "regle": "Règle de base : un chiffre meilleur que prévu fait en général monter la devise "
                 "(pour le chômage, c'est l'inverse).",
        "source": "Source : {s}.",
        "cols": ["Jour", "Heure", "Devise", "Priorité", "Impact", "Annonce", "Résultat", "Prévu", "Précédent"],
        "indicateur": "Indicateur", "explication": "Explication",
        "page_titre": "Calendrier économique Forex", "maj": "mis à jour le {d}",
        "page_ouverte": "Page ouverte dans le navigateur : {c}",
        "periode_lbl": "Période", "filtre_lbl": "Filtre", "fuseau_lbl": "Fuseau",
        "heure_locale": "heure locale du PC",
    },
    "de": {
        "jours": ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
        "impact": {"High": "HOCH", "Medium": "Mittel", "Low": "Niedrig", "Holiday": "Feiertag"},
        "periode": {"semaine": "diese Woche", "aujourdhui": "heute", "prochaine": "nächste Woche"},
        "filtre_cles": "Schlüsselindikatoren + hohe Wirkung",
        "filtre_impact": "Wirkung mind. {x}",
        "paires": "Paare",
        "devises": "Währungen",
        "rien_aujourdhui": "Heute keine Meldungen für diese Währungen. Hier die nächsten:",
        "rien": "Keine Meldungen mit diesen Filtern gefunden.",
        "rien_astuce": " Versuche den Zeitraum „Nächste Woche“ oder den Modus „Alle Meldungen“.",
        "faute": "Achtung: „{d}“ gibt es nicht, ich nehme stattdessen {p}.",
        "inconnue": "Achtung: Die Währung „{d}“ ist im Kalender unbekannt und wird ignoriert.",
        "paire_invalide": "Paar nicht erkannt: {p} (erwartetes Format: EURUSD)",
        "telech_err": "Download nicht möglich: {e}",
        "telech_cache": "(Download nicht möglich: {e} — ich nutze die lokale Kopie)",
        "prevu": "Prognose", "prec": "vorher",
        "force": {"fort": "eher STARK", "faible": "eher SCHWACH", "neutre": "NEUTRAL"},
        "score_ligne": "{d}: Score {s:+d} -> {f}",
        "detail": "{signe}{poids}  {t}: Prognose {f} gegenüber {p} zuvor",
        "detail_res": "{signe}{poids}  {t}: veröffentlicht {a} gegenüber Prognose {f}",
        "secours": "Achtung: TradingView nicht erreichbar ({e}). Daten von Forex Factory: "
                   "nur Prognosen, OHNE die tatsächlichen Ergebnisse.",
        "sans_donnees": "(keine bezifferte Prognose diese Woche)",
        "haussier": "{p}: {b} wirkt stärker als {c} (Differenz {e:+d}) -> AUFWÄRTS-Tendenz für {p}.",
        "baissier": "{p}: {c} wirkt stärker als {b} (Differenz {e:+d}) -> ABWÄRTS-Tendenz für {p}.",
        "neutre_paire": "{p}: kein klarer Unterschied zwischen {b} und {c} (Differenz {e:+d}) -> NEUTRALE Tendenz.",
        "metal_bas": "{p}: {d} wird von den Prognosen gestützt (Score {s:+d}) -> Druck NACH UNTEN auf {p}.",
        "metal_haut": "{p}: {d} wird von den Prognosen geschwächt (Score {s:+d}) -> Unterstützung NACH OBEN für {p}.",
        "indice_haut": "{p}: {d} wird von den Prognosen gestützt (Score {s:+d}) -> AUFWÄRTS-Tendenz für {p}.",
        "indice_bas": "{p}: {d} wird von den Prognosen geschwächt (Score {s:+d}) -> ABWÄRTS-Tendenz für {p}.",
        "neutre_seul": "{p}: keine klare Richtung vom {d} (Score {s:+d}) -> NEUTRALE Tendenz.",
        "methode": [
            "Methode: bereits veröffentlicht = tatsächliches Ergebnis gegenüber der Prognose;",
            "noch kommend = Prognose gegenüber dem vorherigen Wert",
            "(steigende Zinsen, Inflation, Beschäftigung oder Wachstum = +, steigende Arbeitslosigkeit = −),",
            "gewichtet nach Priorität (★★★ = 3, ★★ = 2, ★ = 1). Vergangene Meldungen ohne Ergebnis zählen nicht.",
            "Eine Überraschung am Tag selbst kann alles ändern. Eine Analysehilfe, kein Kauf- oder Verkaufssignal."],
        "guide_titre": "Erklärung der Indikatoren (★★★ = am wichtigsten)",
        "concl_titre": "Fazit der Woche",
        "classement": "Rangliste der Woche, von stark nach schwach:",
        "passe": "✓ = Meldung bereits vorbei.",
        "regle": "Grundregel: Ein besserer Wert als erwartet lässt die Währung meist steigen "
                 "(bei der Arbeitslosigkeit ist es umgekehrt).",
        "source": "Quelle: {s}.",
        "cols": ["Tag", "Uhrzeit", "Währung", "Priorität", "Wirkung", "Meldung", "Ergebnis", "Prognose", "Vorher"],
        "indicateur": "Indikator", "explication": "Erklärung",
        "page_titre": "Forex-Wirtschaftskalender", "maj": "aktualisiert am {d}",
        "page_ouverte": "Seite im Browser geöffnet: {c}",
        "periode_lbl": "Zeitraum", "filtre_lbl": "Filter", "fuseau_lbl": "Zeitzone",
        "heure_locale": "Ortszeit des PCs",
    },
    "en": {
        "jours": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "impact": {"High": "HIGH", "Medium": "Medium", "Low": "Low", "Holiday": "Holiday"},
        "periode": {"semaine": "this week", "aujourdhui": "today", "prochaine": "next week"},
        "filtre_cles": "key indicators + high impact",
        "filtre_impact": "min. impact {x}",
        "paires": "Pairs",
        "devises": "currencies",
        "rien_aujourdhui": "No releases today for these currencies. Here are the next ones:",
        "rien": "No releases found with these filters.",
        "rien_astuce": " Try the period “Next week” or the mode “All releases”.",
        "faute": "Warning: “{d}” does not exist, using {p} instead.",
        "inconnue": "Warning: the currency “{d}” is not in the calendar and is ignored.",
        "paire_invalide": "Unknown pair: {p} (expected format: EURUSD)",
        "telech_err": "Download failed: {e}",
        "telech_cache": "(Download failed: {e} — using the local copy)",
        "prevu": "forecast", "prec": "prev.",
        "force": {"fort": "rather STRONG", "faible": "rather WEAK", "neutre": "NEUTRAL"},
        "score_ligne": "{d}: score {s:+d} -> {f}",
        "detail": "{signe}{poids}  {t}: forecast {f} vs {p} before",
        "detail_res": "{signe}{poids}  {t}: released {a} vs {f} forecast",
        "secours": "Warning: TradingView unavailable ({e}). Forex Factory data: "
                   "forecasts only, WITHOUT the actual results.",
        "sans_donnees": "(no numeric forecast this week)",
        "haussier": "{p}: {b} looks stronger than {c} (gap {e:+d}) -> BULLISH bias on {p}.",
        "baissier": "{p}: {c} looks stronger than {b} (gap {e:+d}) -> BEARISH bias on {p}.",
        "neutre_paire": "{p}: no clear difference between {b} and {c} (gap {e:+d}) -> NEUTRAL bias.",
        "metal_bas": "{p}: {d} is supported by the forecasts (score {s:+d}) -> DOWNWARD pressure on {p}.",
        "metal_haut": "{p}: {d} is weakened by the forecasts (score {s:+d}) -> UPWARD support for {p}.",
        "indice_haut": "{p}: {d} is supported by the forecasts (score {s:+d}) -> BULLISH bias on {p}.",
        "indice_bas": "{p}: {d} is weakened by the forecasts (score {s:+d}) -> BEARISH bias on {p}.",
        "neutre_seul": "{p}: no clear bias from {d} (score {s:+d}) -> NEUTRAL bias.",
        "methode": [
            "Method: already released = actual result compared with the forecast;",
            "upcoming = forecast compared with the previous figure",
            "(higher rates, inflation, employment or growth = +, rising unemployment = −),",
            "weighted by priority (★★★ = 3, ★★ = 2, ★ = 1). Past releases without a result are ignored.",
            "A surprise on the day can change everything. An analysis aid, not a buy or sell signal."],
        "guide_titre": "Indicator guide (★★★ = most important)",
        "concl_titre": "Weekly conclusion",
        "classement": "Ranking of the week, strongest to weakest:",
        "passe": "✓ = release already past.",
        "regle": "Basic rule: a figure better than expected usually lifts the currency "
                 "(for unemployment it's the opposite).",
        "source": "Source: {s}.",
        "cols": ["Day", "Time", "Currency", "Priority", "Impact", "Release", "Actual", "Forecast", "Previous"],
        "indicateur": "Indicator", "explication": "Explanation",
        "page_titre": "Forex economic calendar", "maj": "updated {d}",
        "page_ouverte": "Page opened in the browser: {c}",
        "periode_lbl": "Period", "filtre_lbl": "Filter", "fuseau_lbl": "Time zone",
        "heure_locale": "PC local time",
    },
    "it": {
        "jours": ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"],
        "impact": {"High": "ALTO", "Medium": "Medio", "Low": "Basso", "Holiday": "Festivo"},
        "periode": {"semaine": "questa settimana", "aujourdhui": "oggi", "prochaine": "prossima settimana"},
        "filtre_cles": "indicatori chiave + impatto alto",
        "filtre_impact": "impatto min. {x}",
        "paires": "Coppie",
        "devises": "valute",
        "rien_aujourdhui": "Nessun dato oggi per queste valute. Ecco i prossimi:",
        "rien": "Nessun dato trovato con questi filtri.",
        "rien_astuce": " Prova il periodo “Prossima settimana” o la modalità “Tutti i dati”.",
        "faute": "Attenzione: “{d}” non esiste, uso {p} al suo posto.",
        "inconnue": "Attenzione: la valuta “{d}” non è nel calendario e viene ignorata.",
        "paire_invalide": "Coppia sconosciuta: {p} (formato atteso: EURUSD)",
        "telech_err": "Download non riuscito: {e}",
        "telech_cache": "(Download non riuscito: {e} — uso la copia locale)",
        "prevu": "previsto", "prec": "prec.",
        "force": {"fort": "piuttosto FORTE", "faible": "piuttosto DEBOLE", "neutre": "NEUTRALE"},
        "score_ligne": "{d}: punteggio {s:+d} -> {f}",
        "detail": "{signe}{poids}  {t}: previsione {f} contro {p} prima",
        "detail_res": "{signe}{poids}  {t}: pubblicato {a} contro {f} previsto",
        "secours": "Attenzione: TradingView non disponibile ({e}). Dati Forex Factory: "
                   "solo previsioni, SENZA i risultati effettivi.",
        "sans_donnees": "(nessuna previsione numerica questa settimana)",
        "haussier": "{p}: {b} sembra più forte di {c} (scarto {e:+d}) -> tendenza RIALZISTA su {p}.",
        "baissier": "{p}: {c} sembra più forte di {b} (scarto {e:+d}) -> tendenza RIBASSISTA su {p}.",
        "neutre_paire": "{p}: nessuna differenza chiara tra {b} e {c} (scarto {e:+d}) -> tendenza NEUTRALE.",
        "metal_bas": "{p}: {d} è sostenuto dalle previsioni (punteggio {s:+d}) -> pressione AL RIBASSO su {p}.",
        "metal_haut": "{p}: {d} è indebolito dalle previsioni (punteggio {s:+d}) -> sostegno AL RIALZO per {p}.",
        "indice_haut": "{p}: {d} è sostenuto dalle previsioni (punteggio {s:+d}) -> tendenza RIALZISTA su {p}.",
        "indice_bas": "{p}: {d} è indebolito dalle previsioni (punteggio {s:+d}) -> tendenza RIBASSISTA su {p}.",
        "neutre_seul": "{p}: nessuna tendenza chiara da {d} (punteggio {s:+d}) -> tendenza NEUTRALE.",
        "methode": [
            "Metodo: già pubblicato = risultato effettivo confrontato con la previsione;",
            "in arrivo = previsione confrontata con il dato precedente",
            "(tassi, inflazione, occupazione o crescita in aumento = +, disoccupazione in aumento = −),",
            "ponderato per priorità (★★★ = 3, ★★ = 2, ★ = 1). I dati passati senza risultato sono ignorati.",
            "Una sorpresa il giorno stesso può cambiare tutto. Un aiuto all'analisi, non un segnale di acquisto o vendita."],
        "guide_titre": "Guida agli indicatori (★★★ = i più importanti)",
        "concl_titre": "Conclusione della settimana",
        "classement": "Classifica della settimana, dalla più forte alla più debole:",
        "passe": "✓ = dato già passato.",
        "regle": "Regola di base: un dato migliore del previsto di solito fa salire la valuta "
                 "(per la disoccupazione è il contrario).",
        "source": "Fonte: {s}.",
        "cols": ["Giorno", "Ora", "Valuta", "Priorità", "Impatto", "Dato", "Effettivo", "Previsto", "Precedente"],
        "indicateur": "Indicatore", "explication": "Spiegazione",
        "page_titre": "Calendario economico Forex", "maj": "aggiornato il {d}",
        "page_ouverte": "Pagina aperta nel browser: {c}",
        "periode_lbl": "Periodo", "filtre_lbl": "Filtro", "fuseau_lbl": "Fuso orario",
        "heure_locale": "Ora locale del PC",
    },
    "ar": {
        "jours": ["الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
        "impact": {"High": "مرتفع", "Medium": "متوسط", "Low": "منخفض", "Holiday": "عطلة"},
        "periode": {"semaine": "هذا الأسبوع", "aujourdhui": "اليوم", "prochaine": "الأسبوع القادم"},
        "filtre_cles": "المؤشرات الرئيسية + التأثير المرتفع",
        "filtre_impact": "الحد الأدنى للتأثير: {x}",
        "paires": "الأزواج",
        "devises": "العملات",
        "rien_aujourdhui": "لا توجد إعلانات اليوم لهذه العملات. هذه هي الإعلانات القادمة:",
        "rien": "لم يتم العثور على إعلانات بهذه الإعدادات.",
        "rien_astuce": " جرّب فترة «الأسبوع القادم» أو وضع «كل الإعلانات».",
        "faute": "تنبيه: «{d}» غير موجودة، سأستخدم {p} بدلًا منها.",
        "inconnue": "تنبيه: العملة «{d}» غير معروفة في التقويم، وسيتم تجاهلها.",
        "paire_invalide": "زوج غير معروف: {p} (الصيغة المطلوبة: EURUSD)",
        "telech_err": "تعذّر التحميل: {e}",
        "telech_cache": "(تعذّر التحميل: {e} — أستخدم النسخة المحفوظة)",
        "prevu": "المتوقع", "prec": "السابق",
        "force": {"fort": "قوية نسبيًا", "faible": "ضعيفة نسبيًا", "neutre": "محايدة"},
        "score_ligne": "{d}: النتيجة {s:+d} ← {f}",
        "detail": "{signe}{poids}  {t}: المتوقع {f} مقابل {p} سابقًا",
        "detail_res": "{signe}{poids}  {t}: الفعلي {a} مقابل المتوقع {f}",
        "secours": "تنبيه: تعذّر الوصول إلى TradingView ({e}). البيانات من Forex Factory: "
                   "توقعات فقط، بدون النتائج الفعلية.",
        "sans_donnees": "(لا توجد توقعات رقمية هذا الأسبوع)",
        "haussier": "{p}: يبدو {b} أقوى من {c}، الفرق {e:+d} ← اتجاه صاعد",
        "baissier": "{p}: يبدو {c} أقوى من {b}، الفرق {e:+d} ← اتجاه هابط",
        "neutre_paire": "{p}: لا فرق واضح بين {b} و{c}، الفرق {e:+d} ← اتجاه محايد",
        "metal_bas": "{p}: التوقعات تدعم {d}، النتيجة {s:+d} ← ضغط هبوطي",
        "metal_haut": "{p}: التوقعات تُضعف {d}، النتيجة {s:+d} ← دعم صعودي",
        "indice_haut": "{p}: التوقعات تدعم {d}، النتيجة {s:+d} ← اتجاه صاعد",
        "indice_bas": "{p}: التوقعات تُضعف {d}، النتيجة {s:+d} ← اتجاه هابط",
        "neutre_seul": "{p}: لا اتجاه واضح من {d}، النتيجة {s:+d} ← اتجاه محايد",
        "methode": [
            "الطريقة: الإعلان المنشور = نقارن الرقم الفعلي بالمتوقع؛",
            "الإعلان القادم = نقارن المتوقع بالقيمة السابقة",
            "(ارتفاع الفائدة أو التضخم أو التوظيف أو النمو = +، وارتفاع البطالة = −)،",
            "مع وزن حسب الأولوية (★★★ = 3، ★★ = 2، ★ = 1). الإعلان الماضي بدون نتيجة لا يُحسب.",
            "مفاجأة يوم الإعلان قد تغيّر كل شيء. هذه أداة مساعدة للتحليل، وليست إشارة شراء أو بيع."],
        "guide_titre": "دليل المؤشرات (★★★ = الأهم)",
        "concl_titre": "خلاصة الأسبوع",
        "classement": "ترتيب الأسبوع من الأقوى إلى الأضعف:",
        "passe": "✓ = إعلان مضى وقته.",
        "regle": "القاعدة الأساسية: إذا جاء الرقم أفضل من المتوقع ترتفع العملة عادةً، أما البطالة فالعكس.",
        "source": "المصدر: {s}.",
        "cols": ["اليوم", "الساعة", "العملة", "الأولوية", "التأثير", "الإعلان", "الفعلي", "المتوقع", "السابق"],
        "indicateur": "المؤشر", "explication": "الشرح",
        "page_titre": "التقويم الاقتصادي للفوركس", "maj": "آخر تحديث {d}",
        "page_ouverte": "تم فتح الصفحة في المتصفح: {c}",
        "periode_lbl": "الفترة", "filtre_lbl": "الفلتر", "fuseau_lbl": "المنطقة الزمنية",
        "heure_locale": "التوقيت المحلي للحاسوب",
    },
}

# ---------------------------------------------------------------------------
# Indicateurs clés, classés par priorité pour l'analyse fondamentale.
# L'ordre de la liste compte : le premier qui correspond au titre gagne.
# (rang, nom anglais, mots cherchés dans le titre, {langue: explication})
# ---------------------------------------------------------------------------
INDICATEURS = [
    (10, "Unemployment Claims", ["unemployment claims", "claimant count", "jobless claims"], {
        "fr": "Nouvelles inscriptions au chômage. Tendance rapide de l'emploi, rarement de gros mouvements. Plus bas = bon pour la devise.",
        "de": "Neue Anträge auf Arbeitslosenhilfe. Schneller Trend am Arbeitsmarkt, selten große Bewegungen. Niedriger = gut für die Währung.",
        "en": "New jobless claims. Quick read on the job market, rarely big moves. Lower = good for the currency.", "it": "Nuove richieste di sussidi di disoccupazione. Lettura rapida del mercato del lavoro, raramente grandi movimenti. Più basso = bene per la valuta.",
        "ar": "طلبات إعانة البطالة. صورة سريعة عن سوق العمل. الرقم الأقل خبر جيد للعملة."}),
    (3, "Unemployment Rate", ["unemployment rate"], {
        "fr": "Taux de chômage. Plus bas = économie solide = bon pour la devise.",
        "de": "Arbeitslosenquote. Niedriger = starke Wirtschaft = gut für die Währung.",
        "en": "Unemployment rate. Lower = solid economy = good for the currency.", "it": "Tasso di disoccupazione. Più basso = economia solida = bene per la valuta.",
        "ar": "معدل البطالة. الرقم الأقل يعني اقتصادًا قويًا، وهذا جيد للعملة."}),
    (3, "Average Hourly Earnings", ["average hourly earnings", "average earnings"], {
        "fr": "Salaires horaires. En hausse = plus d'inflation à venir = taux qui restent élevés.",
        "de": "Stundenlöhne. Steigend = mehr Inflation in Zukunft = Zinsen bleiben hoch.",
        "en": "Hourly wages. Rising = more inflation ahead = rates stay high.", "it": "Salari orari. In aumento = più inflazione in arrivo = tassi che restano alti.",
        "ar": "متوسط الأجور. ارتفاعها يعني تضخمًا أكبر وفائدة مرتفعة لمدة أطول."}),
    (3, "NFP (Non-Farm Payrolls)", ["non-farm employment", "nonfarm payrolls", "non-farm payrolls",
                                     "non farm payrolls"], {
        "fr": "Emplois créés aux USA hors agriculture. L'annonce qui fait le plus bouger le marché.",
        "de": "Neue Stellen in den USA außerhalb der Landwirtschaft. Die Meldung, die den Markt am stärksten bewegt.",
        "en": "US jobs created outside farming. The release that moves the market the most.", "it": "Posti di lavoro creati negli USA escluso il settore agricolo. Il dato che muove di più il mercato.",
        "ar": "عدد الوظائف الجديدة في أمريكا خارج الزراعة. من أكثر الإعلانات تأثيرًا على السوق."}),
    (1, "Interest Rate Decision", ["cash rate", "funds rate", "overnight rate", "policy rate",
                                   "bank rate", "refinancing rate", "rate statement",
                                   "monetary policy", "fomc statement", "fomc economic projections",
                                   "press conference", "policy assessment",
                                   "interest rate decision", "interest rate", "rate decision",
                                   "fed funds", "fomc minutes", "fomc projections", "dot plot",
                                   "deposit facility", "deposit rate", "main refinancing"], {
        "fr": "Taux directeur de la banque centrale et ses explications. Cause directe des mouvements : taux plus élevés = devise plus forte.",
        "de": "Leitzins der Zentralbank und ihre Erklärungen. Direkter Auslöser der Kursbewegungen: höhere Zinsen = stärkere Währung.",
        "en": "Central bank policy rate and its explanations. The direct driver: higher rates = stronger currency.", "it": "Tasso della banca centrale e relative spiegazioni. Il motore diretto: tassi più alti = valuta più forte.",
        "ar": "سعر الفائدة من البنك المركزي وتصريحاته. المحرك المباشر للعملات: فائدة أعلى تعني عملة أقوى."}),
    (2, "CPI (Consumer Price Index)", ["cpi", "inflation rate"], {
        "fr": "Inflation pour les consommateurs. Forte = la banque centrale garde des taux élevés = devise soutenue.",
        "de": "Verbraucherpreise (Inflation). Hoch = Zentralbank hält die Zinsen hoch = Währung gestützt.",
        "en": "Consumer inflation. High = central bank keeps rates high = currency supported.", "it": "Inflazione dei consumatori. Alta = la banca centrale mantiene i tassi alti = valuta sostenuta.",
        "ar": "مؤشر أسعار المستهلك (التضخم). التضخم المرتفع يُبقي الفائدة مرتفعة ويدعم العملة."}),
    (5, "PCE (Personal Consumption Expenditures)", ["pce"], {
        "fr": "Inflation mesurée par les dépenses des ménages. L'indice préféré de la Fed.",
        "de": "Inflation, gemessen an den Konsumausgaben der Haushalte. Der Lieblingsindikator der Fed.",
        "en": "Inflation measured by household spending. The Fed's preferred gauge.", "it": "Inflazione misurata sulla spesa delle famiglie. L'indicatore preferito dalla Fed.",
        "ar": "مؤشر نفقات الاستهلاك الشخصي. مقياس التضخم المفضل لدى الفيدرالي الأمريكي."}),
    (6, "PMI / ISM", ["pmi", "ism "], {
        "fr": "Enquête auprès des entreprises. Au-dessus de 50 = l'activité progresse, en dessous = elle recule.",
        "de": "Umfrage unter Unternehmen. Über 50 = Wachstum, unter 50 = Schrumpfung.",
        "en": "Business survey. Above 50 = activity expanding, below 50 = contracting.", "it": "Sondaggio tra le imprese. Sopra 50 = attività in crescita, sotto 50 = in contrazione.",
        "ar": "مؤشر مديري المشتريات. فوق 50 يعني نموًا، وتحت 50 يعني انكماشًا."}),
    (7, "Retail Sales", ["retail sales"], {
        "fr": "Ventes en magasin et en ligne. Montre si les ménages dépensent.",
        "de": "Einzelhandelsumsätze, im Geschäft und online. Zeigt, ob die Verbraucher Geld ausgeben.",
        "en": "Store and online sales. Shows whether households are spending.", "it": "Vendite nei negozi e online. Mostra se le famiglie spendono.",
        "ar": "مبيعات التجزئة. تبيّن هل المستهلكون ينفقون أم لا."}),
    (8, "GDP (Gross Domestic Product)", ["gdp"], {
        "fr": "PIB : toute la richesse produite. Le bulletin de santé de l'économie, souvent déjà anticipé.",
        "de": "BIP: alles, was das Land produziert. Das Gesundheitszeugnis der Wirtschaft, oft schon erwartet.",
        "en": "Everything the country produces. The economy's health check, often already expected.", "it": "Tutto ciò che il paese produce. Lo stato di salute dell'economia, spesso già atteso.",
        "ar": "الناتج المحلي الإجمالي. مقياس صحة الاقتصاد ككل."}),
    (9, "PPI (Producer Price Index)", ["ppi"], {
        "fr": "Prix payés par les entreprises. Annonce souvent le CPI.",
        "de": "Erzeugerpreise der Unternehmen. Kündigt oft den CPI an.",
        "en": "Prices paid by producers. Often leads the CPI.", "it": "Prezzi incassati dai produttori. Spesso anticipa il CPI.",
        "ar": "مؤشر أسعار المنتجين. غالبًا ما يسبق مؤشر أسعار المستهلك."}),
    (4, "Central Bank Speeches", ["speaks", "testifies", "speech", "testimony"], {
        "fr": "Discours des banquiers centraux. Une seule phrase sur les taux peut faire bouger le marché.",
        "de": "Reden von Zentralbankern. Ein einziger Satz über die Zinsen kann den Markt bewegen.",
        "en": "Central bankers' speeches. A single sentence on rates can move the market.", "it": "Discorsi dei banchieri centrali. Una sola frase sui tassi può muovere il mercato.",
        "ar": "خطابات مسؤولي البنوك المركزية. جملة واحدة عن الفائدة قد تحرّك السوق."}),
]
EXCLURE = ["productivity", "brc ", "gdp price index"]
AUTRE = (99, "", {})


def etoiles(rang):
    if rang <= 3:
        return "★★★"
    if rang <= 7:
        return "★★ "
    if rang <= 10:
        return "★  "
    return "   "


def indicateur(titre):
    """Renvoie (rang, nom, {langue: explication}) ou None"""
    t = titre.lower()
    if any(x in t for x in EXCLURE):
        return None
    for rang, nom, mots, expl in INDICATEURS:
        if any(m in t for m in mots):
            return (rang, nom, expl)
    return None


# ---------------------------------------------------------------------------
# Colonne « Bedeutung » : ce que mesure l'indicateur + ce que veut dire le suffixe
# (MoM, YoY, Core, Flash...). Texte court pour une ligne du tableau.
# ---------------------------------------------------------------------------
COL_BEDEUTUNG = {"fr": "Signification", "de": "Bedeutung", "en": "Meaning", "it": "Significato", "ar": "المعنى"}

BEDEUTUNG_BASIS = {
    "Unemployment Claims": {
        "fr": "Nouvelles demandes d'allocations chômage (plus bas = mieux)",
        "de": "Neue Anträge auf Arbeitslosenhilfe (niedriger = besser)",
        "en": "New jobless claims (lower = better)", "it": "Nuove richieste di disoccupazione (più basso = meglio)",
        "ar": "طلبات إعانة البطالة الجديدة (الأقل أفضل)"},
    "Unemployment Rate": {
        "fr": "Part de chômeurs (plus bas = mieux)",
        "de": "Anteil der Arbeitslosen (niedriger = besser)",
        "en": "Share of people out of work (lower = better)", "it": "Quota di persone senza lavoro (più basso = meglio)",
        "ar": "نسبة العاطلين عن العمل (الأقل أفضل)"},
    "Average Hourly Earnings": {
        "fr": "Salaires horaires – hausse = pression sur l'inflation",
        "de": "Stundenlöhne – steigend = Inflationsdruck",
        "en": "Hourly wages – rising = inflation pressure", "it": "Salari orari – in aumento = pressione inflazionistica",
        "ar": "الأجور بالساعة – ارتفاعها يزيد ضغط التضخم"},
    "NFP (Non-Farm Payrolls)": {
        "fr": "Emplois créés aux USA hors agriculture",
        "de": "Neu geschaffene Stellen in den USA (ohne Landwirtschaft)",
        "en": "New US jobs outside farming", "it": "Nuovi posti di lavoro USA escluso il settore agricolo",
        "ar": "الوظائف الجديدة في أمريكا خارج الزراعة"},
    "Interest Rate Decision": {
        "fr": "Taux directeur / banque centrale – plus haut = devise plus forte",
        "de": "Leitzins / Notenbank – höher = stärkere Währung",
        "en": "Policy rate / central bank – higher = stronger currency", "it": "Tasso ufficiale / banca centrale – più alto = valuta più forte",
        "ar": "سعر الفائدة / البنك المركزي – أعلى يعني عملة أقوى"},
    "CPI (Consumer Price Index)": {
        "fr": "Inflation : prix pour les consommateurs",
        "de": "Inflation: Preise für Verbraucher",
        "en": "Inflation: consumer prices", "it": "Inflazione: prezzi al consumo",
        "ar": "التضخم: أسعار المستهلك"},
    "PCE (Personal Consumption Expenditures)": {
        "fr": "Inflation des dépenses des ménages (indice préféré de la Fed)",
        "de": "Inflation der Konsumausgaben (Lieblingsindex der Fed)",
        "en": "Inflation of household spending (Fed's favourite)", "it": "Inflazione della spesa delle famiglie (la preferita dalla Fed)",
        "ar": "تضخم إنفاق الأسر (المؤشر المفضل للفيدرالي)"},
    "PMI / ISM": {
        "fr": "Moral des acheteurs d'entreprises : >50 croissance, <50 recul",
        "de": "Einkaufsmanager-Umfrage: >50 Wachstum, <50 Schrumpfung",
        "en": "Purchasing managers survey: >50 growth, <50 contraction", "it": "Sondaggio sui responsabili acquisti: >50 crescita, <50 contrazione",
        "ar": "استطلاع مديري المشتريات: فوق 50 نمو، تحت 50 انكماش"},
    "Retail Sales": {
        "fr": "Ventes au détail : les ménages dépensent-ils ?",
        "de": "Einzelhandelsumsätze: Geben die Verbraucher Geld aus?",
        "en": "Retail sales: are households spending?", "it": "Vendite al dettaglio: le famiglie spendono?",
        "ar": "مبيعات التجزئة: هل ينفق المستهلكون؟"},
    "GDP (Gross Domestic Product)": {
        "fr": "Croissance de toute l'économie",
        "de": "Wachstum der gesamten Wirtschaft",
        "en": "Growth of the whole economy", "it": "Crescita dell'intera economia",
        "ar": "نمو الاقتصاد ككل"},
    "PPI (Producer Price Index)": {
        "fr": "Inflation : prix des producteurs (annonce souvent le CPI)",
        "de": "Inflation: Erzeugerpreise (Vorbote für den CPI)",
        "en": "Inflation: producer prices (often leads CPI)", "it": "Inflazione: prezzi alla produzione (spesso anticipa il CPI)",
        "ar": "التضخم: أسعار المنتجين (غالبًا تسبق CPI)"},
    "Central Bank Speeches": {
        "fr": "Discours d'un banquier central – indices sur les taux",
        "de": "Rede eines Notenbankers – Hinweise auf die Zinsen",
        "en": "Central banker speech – hints on rates", "it": "Discorso di un banchiere centrale – indizi sui tassi",
        "ar": "خطاب مسؤول في البنك المركزي – تلميحات عن الفائدة"},
}

# Version très courte pour le tableau (l'explication longue reste en bas et au clic)
BEDEUTUNG_KURZ = {
    "Unemployment Claims": {"fr": "Demandes de chômage (bas = bien)", "de": "Arbeitslosenanträge (niedrig = gut)",
                            "en": "Jobless claims (low = good)", "it": "Richieste di disoccupazione (basso = bene)", "ar": "طلبات البطالة (الأقل أفضل)"},
    "Unemployment Rate": {"fr": "Taux de chômage", "de": "Arbeitslosenquote",
                          "en": "Unemployment rate", "it": "Tasso di disoccupazione", "ar": "معدل البطالة"},
    "Average Hourly Earnings": {"fr": "Salaires", "de": "Löhne", "en": "Wages", "it": "Salari", "ar": "الأجور"},
    "NFP (Non-Farm Payrolls)": {"fr": "Nouveaux emplois", "de": "Neue Stellen",
                                "en": "New jobs", "it": "Nuovi posti di lavoro", "ar": "وظائف جديدة"},
    "Interest Rate Decision": {"fr": "Taux directeur", "de": "Leitzins", "en": "Policy rate", "it": "Tasso ufficiale", "ar": "سعر الفائدة"},
    "CPI (Consumer Price Index)": {"fr": "Inflation consommateurs", "de": "Verbraucherpreise",
                                   "en": "Consumer prices", "it": "Prezzi al consumo", "ar": "أسعار المستهلك"},
    "PCE (Personal Consumption Expenditures)": {"fr": "Inflation PCE (Fed)", "de": "Konsumpreise (Fed)",
                                                "en": "PCE inflation (Fed)", "it": "Inflazione PCE (Fed)", "ar": "تضخم PCE"},
    "PMI / ISM": {"fr": "Activité (>50 = croissance)", "de": "Stimmung (>50 = Wachstum)",
                  "en": "Activity (>50 = growth)", "it": "Attività (>50 = crescita)", "ar": "النشاط (فوق 50 = نمو)"},
    "Retail Sales": {"fr": "Consommation", "de": "Konsum", "en": "Consumer spending", "it": "Consumi", "ar": "الاستهلاك"},
    "GDP (Gross Domestic Product)": {"fr": "Croissance", "de": "Wirtschaftswachstum",
                                     "en": "Economic growth", "it": "Crescita economica", "ar": "النمو الاقتصادي"},
    "PPI (Producer Price Index)": {"fr": "Prix producteurs", "de": "Erzeugerpreise",
                                   "en": "Producer prices", "it": "Prezzi alla produzione", "ar": "أسعار المنتجين"},
    "Central Bank Speeches": {"fr": "Discours", "de": "Rede", "en": "Speech", "it": "Discorso", "ar": "خطاب"},
}

# (mots cherchés dans le titre, {langue: texte}) – l'ordre compte, un seul par groupe
ZUSATZ_GRUPPEN = [
    [   # quoi exactement
        (["control group"], {"fr": "groupe de contrôle (entre dans le PIB)",
                             "de": "Kerngruppe, fließt ins BIP",
                             "en": "control group (feeds into GDP)", "it": "gruppo di controllo (entra nel PIL)",
                             "ar": "المجموعة الأساسية (تدخل في الناتج المحلي)"}),
        (["ex gas/autos", "ex gas & autos", "ex autos & gas", "ex gas and autos"],
         {"fr": "sans autos ni essence", "de": "ohne Autos und Benzin",
          "en": "excluding autos and gas", "it": "senza auto e carburante", "ar": "بدون السيارات والوقود"}),
        (["ex autos", "ex auto"], {"fr": "sans les autos", "de": "ohne Autos",
                                   "en": "excluding autos", "it": "senza auto", "ar": "بدون السيارات"}),
        (["core"], {"fr": "sans énergie ni alimentation", "de": "ohne Energie & Lebensmittel",
                    "en": "excl. food & energy", "it": "senza energia e alimentari", "ar": "بدون الطاقة والغذاء"}),
        (["composite"], {"fr": "industrie + services", "de": "Industrie + Dienstleistungen",
                         "en": "manufacturing + services", "it": "industria + servizi", "ar": "الصناعة + الخدمات"}),
        (["services", "non-manufacturing"], {"fr": "secteur des services", "de": "Dienstleistungen",
                                             "en": "services sector", "it": "settore dei servizi", "ar": "قطاع الخدمات"}),
        (["manufacturing"], {"fr": "industrie", "de": "Industrie",
                             "en": "manufacturing", "it": "industria", "ar": "الصناعة"}),
    ],
    [   # par rapport à quoi
        (["mom", "m/m"], {"fr": "vs mois précédent", "de": "zum Vormonat",
                          "en": "vs last month", "it": "rispetto al mese precedente", "ar": "مقارنة بالشهر السابق"}),
        (["yoy", "y/y"], {"fr": "vs il y a un an", "de": "zum Vorjahr",
                          "en": "vs a year ago", "it": "rispetto a un anno fa", "ar": "مقارنة بالعام السابق"}),
        (["qoq", "q/q"], {"fr": "vs trimestre précédent", "de": "zum Vorquartal",
                          "en": "vs last quarter", "it": "rispetto al trimestre precedente", "ar": "مقارنة بالربع السابق"}),
    ],
    [   # quelle version
        (["flash", "prelim"], {"fr": "première estimation", "de": "erste Schätzung",
                               "en": "first estimate", "it": "prima stima", "ar": "تقدير أولي"}),
        (["final"], {"fr": "chiffre définitif", "de": "endgültiger Wert",
                     "en": "final figure", "it": "dato definitivo", "ar": "الرقم النهائي"}),
    ],
]


def bedeutung(titre, nom, lang="fr"):
    """Texte court pour la colonne « Bedeutung » : base de l'indicateur + suffixes du titre."""
    base = BEDEUTUNG_KURZ.get(nom, {}).get(lang, "")
    t = " " + titre.lower().replace("(", " ").replace(")", " ") + " "
    zusatz = []
    for gruppe in ZUSATZ_GRUPPEN:
        for mots, txt in gruppe:
            if any(re.search(r"(?<![a-z])" + re.escape(m) + r"(?![a-z])", t) for m in mots):
                zusatz.append(txt[lang])
                break
    if not base and not zusatz:
        return "–"
    if not zusatz:
        return base
    return (base + ": " if base else "") + ", ".join(zusatz)


# ---------------------------------------------------------------------------
# Profils de trader : quelles annonces comptent pour quel style de trading
# ---------------------------------------------------------------------------
def _nebenzahl(titre, nom):
    """Sous-chiffre peu suivi (le marché réagit surtout au chiffre principal)."""
    t = " " + titre.lower() + " "
    if "ex gas" in t:
        return True
    if nom in ("Retail Sales", "PPI (Producer Price Index)") and re.search(r"(?<![a-z])(yoy|y/y)(?![a-z])", t):
        return True
    if nom == "PMI / ISM" and " final" in t:
        return True
    return False


def profil_garder(ev, profil):
    """profil : 'alle', 'scalper', 'day' ou 'swing'."""
    if profil == "alle":
        return True
    e = ev["e"]
    imp = e.get("impact", "Low")
    rang, nom = ev["ind"][0], ev["ind"][1]
    if imp == "Holiday":                      # jour férié = peu de liquidité, mouvements bizarres
        return profil in ("scalper", "day")
    if profil == "scalper":
        return imp in ("High", "Medium")
    neben = _nebenzahl(e["title"], nom)
    if profil == "day":
        return imp == "High" or (rang <= 7 and imp == "Medium" and not neben)
    if profil == "swing":
        if rang == 4:                         # discours : seulement les très importants
            return imp == "High"
        return rang <= 9 and not neben
    return True


def verifier(devise, lang="fr"):
    """Signale une faute de frappe, ex. JPG -> JPY"""
    if devise in CONNUES:
        return devise
    proche = difflib.get_close_matches(devise, CONNUES, n=1, cutoff=0.5)
    if proche:
        print(T[lang]["faute"].format(d=devise, p=proche[0]))
        return proche[0]
    print(T[lang]["inconnue"].format(d=devise))
    return None


MAJEURES = ["USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"]
TOUTES = ("ALLE", "ALL", "TOUTES", "TOUT", "الكل")


def devises_de_la_paire(paire, lang="fr"):
    """EURUSD -> ['EUR', 'USD'], XAUUSD -> ['USD'], EUR -> ['EUR'], ALLE -> les 8 majeures"""
    p = paire.upper().replace("/", "").replace("_", "")
    if p in TOUTES:
        return MAJEURES
    if p in CONNUES:
        return [p]
    if p in SPECIAL:
        return SPECIAL[p]
    if len(p) != 6:
        sys.exit(T[lang]["paire_invalide"].format(p=paire))
    return [v for d in (p[:3], p[3:]) if d not in SPECIAL and (v := verifier(d, lang))]


def bornes_semaine(semaine, tz):
    """Du dimanche 00:00 au dimanche suivant (comme Forex Factory), en heure locale."""
    aujourd = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    debut = aujourd - timedelta(days=(aujourd.weekday() + 1) % 7)
    if semaine == "semaine_prochaine":
        debut += timedelta(days=7)
    return debut, debut + timedelta(days=7)


def valeur_tv(v, unite, echelle):
    """3.7, '%', '' -> '3.7%' ; -6, '', 'K' -> '-6K' ; None -> ''"""
    if v is None or v == "":
        return ""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    txt = f"{x:.3f}".rstrip("0").rstrip(".")
    if txt in ("-0", ""):
        txt = "0"
    return f"{txt}{echelle or ''}{unite or ''}"


def telecharger_tv(semaine, devises, tz):
    """Calendrier TradingView, converti au format du programme (avec 'actual')."""
    debut, fin = bornes_semaine(semaine, tz)
    pays = sorted({TV_PAYS[d] for d in devises if d in TV_PAYS})
    if not pays:
        return []
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"tv_{semaine}_{'-'.join(pays)}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < TV_CACHE_MINUTES * 60:
        brut = json.loads(cache.read_text(encoding="utf-8"))
    else:
        utc = timezone.utc
        params = urllib.parse.urlencode({
            "from": debut.astimezone(utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "to": fin.astimezone(utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "countries": ",".join(pays)})
        req = urllib.request.Request(f"{TV_URL}?{params}", headers={
            "User-Agent": "Mozilla/5.0", "Accept": "application/json",
            "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
        with urllib.request.urlopen(req, timeout=15) as r:
            brut = json.loads(r.read().decode("utf-8"))
        if not isinstance(brut, dict) or brut.get("status") != "ok" or "result" not in brut:
            raise ValueError("réponse TradingView inattendue")
        cache.write_text(json.dumps(brut), encoding="utf-8")

    evenements = []
    for x in brut["result"]:
        devise = x.get("currency") if x.get("currency") in CONNUES else TV_DEVISE.get(x.get("country"))
        if not devise or not x.get("date") or not x.get("title"):
            continue
        unite, echelle = x.get("unit") or "", x.get("scale") or ""
        evenements.append({
            "title": x["title"],
            "country": devise,
            "date": str(x["date"]).replace("Z", "+00:00"),
            "impact": TV_IMPACT.get(x.get("importance"), "Low"),
            "actual": valeur_tv(x.get("actual"), unite, echelle),
            "forecast": valeur_tv(x.get("forecast"), unite, echelle),
            "previous": valeur_tv(x.get("previous"), unite, echelle),
        })
    return evenements


def charger(semaine, devises, tz, lang="fr"):
    """Essaie TradingView ; en cas d'échec, Forex Factory. Renvoie (annonces, source, avertissement)."""
    try:
        return telecharger_tv(semaine, devises, tz), "TradingView", ""
    except Exception as e:  # noqa: BLE001
        avert = T[lang]["secours"].format(e=str(e)[:80])
        return telecharger(semaine, lang), "Forex Factory", avert


def telecharger(semaine, lang="fr"):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = CACHE_DIR / f"{semaine}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_MINUTES * 60:
        return json.loads(cache.read_text(encoding="utf-8"))

    req = urllib.request.Request(URLS[semaine], headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read().decode("utf-8")
    except Exception as e:
        if cache.exists():
            print(T[lang]["telech_cache"].format(e=e) + "\n")
            return json.loads(cache.read_text(encoding="utf-8"))
        sys.exit(T[lang]["telech_err"].format(e=e))
    cache.write_text(data, encoding="utf-8")
    return json.loads(data)


# ---------------------------------------------------------------------------
# Conclusion : quelle devise les prévisions de la semaine favorisent-elles ?
# Chaque ligne est un couple (type, texte). Types : devise_fort, devise_faible,
# devise_neutre, detail, hausse, baisse, neutre, note, vide.
# ---------------------------------------------------------------------------
# En arabe, on écrit le nom des devises en toutes lettres (plus clair qu'un code latin
# au milieu d'une phrase écrite de droite à gauche)
NOMS_AR = {"USD": "الدولار الأمريكي", "EUR": "اليورو", "GBP": "الجنيه الإسترليني",
           "JPY": "الين الياباني", "CHF": "الفرنك السويسري", "CAD": "الدولار الكندي",
           "AUD": "الدولار الأسترالي", "NZD": "الدولار النيوزيلندي", "CNY": "اليوان الصيني"}

POIDS = {"★★★": 3, "★★ ": 2, "★  ": 1}
INVERSES = ["Unemployment Rate", "Unemployment Claims"]   # plus bas = bon pour la devise


def nombre(texte):
    m = re.search(r"-?\d+(?:\.\d+)?", (texte or "").replace(",", "."))
    return float(m.group()) if m else None


def conclusion(toutes, paires, devises, lang="fr", maintenant=None):
    L = T[lang]

    def nom(code):
        return NOMS_AR.get(code, code) if lang == "ar" else code
    sc = {d: {"score": 0, "details": []} for d in devises}
    for ev in toutes:
        e, ind = ev["e"], ev["ind"]
        d = e.get("country")
        if d not in sc or ind[0] == 99:
            continue
        passe = maintenant is not None and ev.get("quand") is not None and ev["quand"] < maintenant
        prevu, prec = nombre(e.get("forecast")), nombre(e.get("previous"))
        if passe:
            # Annonce publiée : seul le résultat réel compte (surprise par rapport à la prévision)
            reel = nombre(e.get("actual"))
            if reel is None or prevu is None or reel == prevu:
                continue
            sens = 1 if reel > prevu else -1
        else:
            if prevu is None or prec is None or prevu == prec:
                continue
            sens = 1 if prevu > prec else -1
        if ind[1] in INVERSES:
            sens = -sens
        poids = POIDS.get(etoiles(ind[0]), 1)
        sc[d]["score"] += sens * poids
        cle = "detail_res" if passe else "detail"
        sc[d]["details"].append(L[cle].format(
            signe="+" if sens > 0 else "−", poids=poids, t=e["title"],
            a=e.get("actual"), f=e.get("forecast"), p=e.get("previous")))

    lignes = []
    for d in devises:
        s = sc[d]["score"]
        cle = "fort" if s >= 3 else "faible" if s <= -3 else "neutre"
        lignes.append(("devise_" + cle, L["score_ligne"].format(d=nom(d), s=s, f=L["force"][cle])))
        for det in sc[d]["details"] or [L["sans_donnees"]]:
            lignes.append(("detail", det))
    lignes.append(("vide", ""))

    if len(devises) >= 3:
        lignes.append(("neutre", L["classement"]))
        rang = sorted(devises, key=lambda d: -sc[d]["score"])
        for i, d in enumerate(rang, 1):
            s = sc[d]["score"]
            cle = "fort" if s >= 3 else "faible" if s <= -3 else "neutre"
            lignes.append(("devise_" + cle, f"{i}. {nom(d)}  {s:+d}  ({L['force'][cle]})"
                           if lang != "ar" else f"{i}. {nom(d)}  {s:+d}  {L['force'][cle]}"))
        lignes.append(("vide", ""))

    for p in paires:
        p = p.upper()
        if p in TOUTES or p in CONNUES:
            continue           # devise seule : son score est déjà affiché plus haut
        if p in SPECIAL or p[:3] in SPECIAL:
            # métal ou indice : seule la devise qui le fait bouger compte
            d = SPECIAL[p][0] if SPECIAL.get(p) else p[3:]
            if d not in sc:
                continue
            s = sc[d]["score"]
            if p == "DXY":
                # Le DXY suit le dollar : dollar soutenu = DXY en hausse
                if s >= 2:
                    lignes.append(("hausse", L["indice_haut"].format(p=p, d=nom(d), s=s)))
                elif s <= -2:
                    lignes.append(("baisse", L["indice_bas"].format(p=p, d=nom(d), s=s)))
                else:
                    lignes.append(("neutre", L["neutre_seul"].format(p=p, d=nom(d), s=s)))
                continue
            # Or et indices boursiers : des taux/une inflation en hausse (score +) pèsent
            # en général sur leur prix, et l'inverse les soutient.
            if s >= 2:
                lignes.append(("baisse", L["metal_bas"].format(p=p, d=nom(d), s=s)))
            elif s <= -2:
                lignes.append(("hausse", L["metal_haut"].format(p=p, d=nom(d), s=s)))
            else:
                lignes.append(("neutre", L["neutre_seul"].format(p=p, d=nom(d), s=s)))
            continue
        b, c = p[:3], p[3:]
        if b not in sc or c not in sc:
            continue
        e = sc[b]["score"] - sc[c]["score"]
        if e >= 2:
            lignes.append(("hausse", L["haussier"].format(p=p, b=nom(b), c=nom(c), e=e)))
        elif e <= -2:
            lignes.append(("baisse", L["baissier"].format(p=p, b=nom(b), c=nom(c), e=e)))
        else:
            lignes.append(("neutre", L["neutre_paire"].format(p=p, b=nom(b), c=nom(c), e=e)))
    lignes.append(("vide", ""))
    lignes += [("note", l) for l in L["methode"]]
    return lignes


# ---------------------------------------------------------------------------
# Affichage dans la console
# ---------------------------------------------------------------------------
def afficher_console(evenements, tri, maintenant, concl, lang="fr", source="Forex Factory"):
    L = T[lang]
    jour_courant = None
    for ev in evenements:
        quand, e, ind = ev["quand"], ev["e"], ev["ind"]
        if tri == "date" and quand.date() != jour_courant:
            jour_courant = quand.date()
            print(f"--- {L['jours'][quand.weekday()]} {quand:%d.%m.%Y} " + "-" * 60)
        passe = "✓ " if quand < maintenant else "  "
        jour = f"{L['jours'][quand.weekday()]} {quand:%d.%m} " if tri == "priorite" else ""
        impact = L["impact"].get(e.get("impact"), e.get("impact"))
        print(f"{passe}{jour}{quand:%H:%M}  {e['country']}  {etoiles(ind[0])}  {impact:<8}  "
              f"{e['title'][:44]:<44}  {L['cols'][6]}: {(e.get('actual') or '-'):<8} "
              f"{L['prevu']}: {(e.get('forecast') or '-'):<8} "
              f"{L['prec']}: {e.get('previous') or '-'}")

    vus = sorted({(ev["ind"][0], ev["ind"][1]) for ev in evenements if ev["ind"][0] < 99})
    if vus:
        print(f"\n=== {L['guide_titre']} " + "=" * 40)
        for rang, nom in vus:
            expl = next(i[3] for i in INDICATEURS if i[1] == nom)
            print(f" {etoiles(rang)}  {nom}")
            print(f"       {expl[lang]}")
    print(f"\n=== {L['concl_titre']} " + "=" * 60)
    for typ, texte in concl:
        print(("      " if typ == "detail" else " ") + texte)
    print(f"\n{L['passe']} {L['regle']}\n{L['source'].format(s=source)}")


# ---------------------------------------------------------------------------
# Page pour le navigateur (explications dans la langue choisie + arabe)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Aperçu du marché : prix + petite courbe sur 5 jours (données Yahoo Finance)
# ---------------------------------------------------------------------------
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=5d&interval=60m"
# nom affiché -> symbole Yahoo
YAHOO_SPECIAUX = {"DXY": "DX-Y.NYB", "XAUUSD": "GC=F", "XAGUSD": "SI=F", "US30": "^DJI",
                  "NAS100": "^NDX", "SPX500": "^GSPC", "GER40": "^GDAXI", "UK100": "^FTSE",
                  "US10Y": "^TNX", "USOIL": "CL=F", "UKOIL": "BZ=F"}
MARCHE_DEFAUT = ["XAUUSD", "DXY", "SPX500", "NAS100", "USOIL"]
# Si le premier symbole ne répond pas, on essaie les suivants
YAHOO_SECOURS = {"USOIL": ["MCL=F"], "XAUUSD": ["XAUUSD=X", "MGC=F"], "XAGUSD": ["XAGUSD=X"], "DXY": ["DX=F"]}
MARCHE_NOMS = {"DXY": "Dollar-Index", "XAUUSD": "Gold", "XAGUSD": "Silber", "US30": "Dow Jones",
               "NAS100": "Nasdaq 100", "SPX500": "S&P 500", "GER40": "DAX", "UK100": "FTSE 100",
               "US10Y": "US 10J-Rendite", "USOIL": "Öl (WTI)", "UKOIL": "Öl (Brent)"}


MARCHE_NOMS_LANG = {
    "fr": {"DXY": "Indice dollar", "XAUUSD": "Or", "XAGUSD": "Argent", "US10Y": "Taux US 10 ans",
           "USOIL": "Pétrole (WTI)", "UKOIL": "Pétrole (Brent)"},
    "en": {"DXY": "Dollar Index", "XAUUSD": "Gold", "XAGUSD": "Silver", "US10Y": "US 10Y yield",
           "USOIL": "Oil (WTI)", "UKOIL": "Oil (Brent)"},
    "it": {"DXY": "Indice del dollaro", "XAUUSD": "Oro", "XAGUSD": "Argento", "US10Y": "Rendimento USA 10A",
           "USOIL": "Petrolio (WTI)", "UKOIL": "Petrolio (Brent)"},
    "ar": {"DXY": "مؤشر الدولار", "XAUUSD": "الذهب", "XAGUSD": "الفضة", "US10Y": "عائد السندات الأمريكية 10 سنوات",
           "USOIL": "النفط (WTI)", "UKOIL": "النفط (برنت)"},
}


def nom_marche(nom, lang="de"):
    return MARCHE_NOMS_LANG.get(lang, {}).get(nom) or MARCHE_NOMS.get(nom, nom)


def symbole_yahoo(nom):
    nom = nom.upper()
    if nom in YAHOO_SPECIAUX:
        return YAHOO_SPECIAUX[nom]
    if len(nom) == 6 and nom.isalpha():
        return nom + "=X"
    return None


def liste_marche(paires, maximum=6):
    """Les paires de l'utilisateur d'abord, puis DXY, S&P 500 et taux US 10 ans."""
    noms = []
    for p in list(paires) + MARCHE_DEFAUT:
        p = ALIAS.get(p.upper().replace("/", ""), p.upper())
        if symbole_yahoo(p) and p not in noms:
            noms.append(p)
    return noms[:maximum]


def tendance(cours):
    """'bull', 'bear' ou 'seit' : variation sur la période + position par rapport à la moyenne."""
    if len(cours) < 5:
        return "seit"
    moy = sum(cours[-20:]) / len(cours[-20:])
    var = cours[-1] / cours[0] - 1 if cours[0] else 0
    if var > 0.001 and cours[-1] >= moy:
        return "bull"
    if var < -0.001 and cours[-1] <= moy:
        return "bear"
    return "seit"


def lire_yahoo(donnees):
    """Extrait (dernier prix, liste des clôtures) de la réponse JSON de Yahoo."""
    res = donnees["chart"]["result"][0]
    cours = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
    if not cours:
        raise ValueError("keine Kurse")
    prix = res.get("meta", {}).get("regularMarketPrice") or cours[-1]
    cours[-1] = prix
    return prix, cours


def apercu_marche(noms):
    """[{nom, titre, prix, var, cours, tendance}] ; une valeur sans données est ignorée."""
    sortie = []
    for nom in noms:
        prix = cours = None
        for sym in [symbole_yahoo(nom)] + YAHOO_SECOURS.get(nom, []):
            try:
                req = urllib.request.Request(YAHOO_URL.format(s=urllib.parse.quote(sym)),
                                             headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    prix, cours = lire_yahoo(json.loads(r.read().decode("utf-8")))
                break
            except Exception:
                continue
        if cours is None:
            continue
        sortie.append({"nom": nom, "titre": MARCHE_NOMS.get(nom, nom), "prix": prix,
                       "var": (cours[-1] / cours[0] - 1) * 100 if cours[0] else 0.0,
                       "cours": cours, "tendance": tendance(cours)})
    return sortie


# ---------------------------------------------------------------------------
# Graphique TradingView (page du navigateur + bouton « Chart »)
# ---------------------------------------------------------------------------
TV_LOCALE = {"fr": "fr", "de": "de_DE", "en": "en", "it": "it", "ar": "ar_AE"}
CHART_TITRE = {"fr": "Graphique", "de": "Chart", "en": "Chart", "it": "Grafico", "ar": "الرسم البياني"}
# Les graphiques montrent les cours de Capital.com (le broker de l'utilisateur).
# Mettre BROKER_TV = "" pour revenir aux cours OANDA / TVC.
BROKER_TV = "CAPITALCOM"
TV_CAPITALCOM = {"XAUUSD": "CAPITALCOM:GOLD", "XAGUSD": "CAPITALCOM:SILVER", "DXY": "CAPITALCOM:DXY",
                 "SPX500": "CAPITALCOM:US500", "NAS100": "CAPITALCOM:US100", "US30": "CAPITALCOM:US30",
                 "GER40": "CAPITALCOM:DE40", "UK100": "CAPITALCOM:UK100",
                 "USOIL": "CAPITALCOM:OIL_CRUDE", "UKOIL": "CAPITALCOM:OIL_BRENT",
                 "US10Y": "TVC:US10Y"}
TV_SPECIAUX = {"DXY": "TVC:DXY", "XAUUSD": "OANDA:XAUUSD", "XAGUSD": "OANDA:XAGUSD",
               "US10Y": "TVC:US10Y", "USOIL": "TVC:USOIL", "UKOIL": "TVC:UKOIL",
               "SPX500": "OANDA:SPX500USD", "NAS100": "OANDA:NAS100USD",
               "US30": "OANDA:US30USD", "GER40": "XETR:DAX", "UK100": "OANDA:UK100GBP"}


def symbole_tv(paire):
    """XAUUSD -> CAPITALCOM:GOLD ; paires de devises -> CAPITALCOM:EURUSD, etc."""
    p = paire.upper()
    if BROKER_TV == "CAPITALCOM":
        if p in TV_CAPITALCOM:
            return TV_CAPITALCOM[p]
        if len(p) == 6 and p.isalpha():
            return "CAPITALCOM:" + p
    if p in TV_SPECIAUX:
        return TV_SPECIAUX[p]
    if len(p) == 6 and p.isalpha():
        return "OANDA:" + p
    return p


def url_chart_tv(paire):
    return "https://www.tradingview.com/chart/?symbol=" + urllib.parse.quote(symbole_tv(paire))


def html_charts(paires, lang):
    """Bloc HTML avec un graphique TradingView en direct par paire (3 au maximum)."""
    if not paires:
        return ""
    blocs = []
    for i, paire in enumerate(paires[:3]):
        config = json.dumps({
            "autosize": True, "symbol": symbole_tv(paire), "interval": "15",
            "timezone": "Europe/Berlin", "theme": "light", "style": "1",
            "locale": TV_LOCALE.get(lang, "en"), "allow_symbol_change": True,
            "hide_side_toolbar": False, "container_id": f"tv_chart_{i}"})
        blocs.append(f"<h2>{html.escape(CHART_TITRE[lang])} · {html.escape(paire)}</h2>"
                     f"<div class='chart'><div id='tv_chart_{i}' style='height:100%'></div></div>"
                     f"<script>new TradingView.widget({config});</script>")
    return "<script src='https://s3.tradingview.com/tv.js'></script>" + "".join(blocs)


def afficher_navigateur(evenements, titre_page, maintenant, concl, lang="fr",
                        source="Forex Factory", avert="", paires=None):
    L = T[lang]
    h = html.escape
    lignes = []
    for ev in evenements:
        quand, e, ind = ev["quand"], ev["e"], ev["ind"]
        passe = quand < maintenant
        classe = "passe" if passe else ""
        imp = e.get("impact", "")
        if e.get("actual"):
            reel = f"<b class='reel'>{h(e['actual'])}</b>"
        elif passe:
            # Pas de résultat dans les données : lien vers la page TradingView
            reel = f"<a href='{TV_PAGE}' target='_blank'>TradingView ↗</a>"
        else:
            reel = "-"
        lignes.append(
            f"<tr class='{classe}'><td>{L['jours'][quand.weekday()]} {quand:%d.%m}</td>"
            f"<td>{quand:%H:%M}</td><td><b>{h(e['country'])}</b></td>"
            f"<td class='etoiles'>{etoiles(ind[0]).strip()}</td>"
            f"<td><span class='imp {h(imp)}'>{h(L['impact'].get(imp, imp))}</span></td>"
            f"<td>{h(e['title'])}</td><td class='bed'>{h(bedeutung(e['title'], ind[1], lang))}</td><td>{reel}</td><td>{h(e.get('forecast') or '-')}</td>"
            f"<td>{h(e.get('previous') or '-')}</td></tr>")

    vus = sorted({(ev["ind"][0], ev["ind"][1]) for ev in evenements if ev["ind"][0] < 99})
    guide = ""
    for r, n in vus:
        expl = next(i[3] for i in INDICATEURS if i[1] == n)
        col_ar = "" if lang == "ar" else f"<td dir='rtl' class='ar'>{h(expl['ar'])}</td>"
        guide += (f"<tr><td class='etoiles'>{etoiles(r).strip()}</td><td><b>{h(n)}</b></td>"
                  f"<td>{h(expl[lang])}</td>{col_ar}</tr>")
    couleurs = {"hausse": "#16803c", "baisse": "#c0262d", "devise_fort": "#16803c",
                "devise_faible": "#c0262d"}
    concl_html = ""
    for typ, texte in concl:
        if typ == "vide":
            concl_html += "<br>"
        elif typ == "detail":
            concl_html += f"<div class='det'>{h(texte)}</div>"
        elif typ == "note":
            concl_html += f"<div class='note'>{h(texte)}</div>"
        else:
            concl_html += (f"<div style='font-weight:600;color:{couleurs.get(typ, '#1d232b')}'>"
                           f"{h(texte)}</div>")
    noms_cols = L["cols"][:6] + [COL_BEDEUTUNG[lang]] + L["cols"][6:]
    cols = "".join(f"<th>{c}</th>" for c in noms_cols)

    rtl = lang == "ar"
    th_ar = "" if rtl else '<th dir="rtl">الشرح</th>'
    regle_ar = ("" if rtl else
                '<div dir="rtl" class="ar">إذا جاء الرقم أفضل من المتوقع ترتفع العملة عادةً، أما البطالة فالعكس.</div>')
    page = f"""<!DOCTYPE html><html lang="{lang}" dir="{'rtl' if rtl else 'ltr'}"><head><meta charset="utf-8">
<title>{h(L['page_titre'])}</title><style>
body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; background:#f6f7f9; color:#1d232b; }}
h1 {{ font-size: 22px; margin-bottom: 4px; }} h2 {{ font-size: 18px; margin-top: 28px; }}
.sous {{ color:#5b6470; margin-bottom: 16px; }}
table {{ border-collapse: collapse; width: 100%; background:#fff; box-shadow: 0 1px 3px #0001; }}
th, td {{ padding: 7px 10px; border-bottom: 1px solid #e6e8eb; text-align: start; vertical-align: top; }}
th {{ background:#24364b; color:#fff; font-weight:600; }}
tr.passe td {{ color:#9aa1aa; }}
.etoiles {{ color:#d99a00; white-space:nowrap; }}
.bed {{ color:#3d5a80; font-size: 13px; }}
.imp {{ padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight:600; }}
.High {{ background:#fde2e1; color:#b42318; }} .Medium {{ background:#fff1d6; color:#9a6200; }}
.Low {{ background:#e9eef3; color:#4b5563; }} .Holiday {{ background:#e8e4f7; color:#5b3fb3; }}
[dir=rtl] {{ text-align: right; }}
.ar {{ font-family: "Segoe UI", Tahoma, Arial, sans-serif; font-size: 15px; }}
.concl {{ background:#fff; padding: 14px 18px; box-shadow: 0 1px 3px #0001; line-height: 1.5; }}
.det {{ color:#5b6470; padding-inline-start: 22px; font-size: 14px; }} .note {{ color:#8a929c; font-size: 13px; font-style: italic; }}
.regle {{ background:#fff; padding: 12px 16px; margin-top: 16px; border-inline-start: 4px solid #24364b; }}
.reel {{ color:#1d232b; }} tr.passe td .reel {{ color:#1d232b; }}
.chart {{ height: 520px; background:#fff; box-shadow: 0 1px 3px #0001; }}
.avert {{ background:#fff1d6; color:#7a4d00; padding: 10px 14px; margin-bottom: 14px; border-radius: 6px; font-weight:600; }}
</style></head><body>
<h1>{h(L['page_titre'])}</h1>
<div class="sous">{h(titre_page)} · {h(L['maj'].format(d=f"{maintenant:%d.%m.%Y %H:%M}"))} · {h(source)}</div>
{f'<div class="avert">{h(avert)}</div>' if avert else ''}
{html_charts(paires, lang)}
<h2>{h(L['page_titre'])}</h2>
<table><tr>{cols}</tr>{''.join(lignes)}</table>
<h2>{h(L['concl_titre'])}</h2>
<div class="concl">{concl_html}</div>
<h2>{h(L['guide_titre'])}</h2>
<table><tr><th>{L['cols'][3]}</th><th>{h(L['indicateur'])}</th><th>{h(L['explication'])}</th>{th_ar}</tr>{guide}</table>
<div class="regle">{h(L['regle'])}{regle_ar}</div>
</body></html>"""
    chemin = Path(__file__).with_name("calendrier_forex.html")
    chemin.write_text(page, encoding="utf-8")
    webbrowser.open(chemin.resolve().as_uri())
    print(L["page_ouverte"].format(c=chemin))


# ---------------------------------------------------------------------------
# Préparation des données (utilisée par la console et par la fenêtre)
# ---------------------------------------------------------------------------
def preparer(paires, cles=True, impact_min="Medium", periode="semaine", tri="date",
             feries=False, fuseau="Europe/Paris", lang="fr"):
    """periode : 'semaine', 'aujourdhui' ou 'prochaine'."""
    L = T[lang]
    try:
        tz = ZoneInfo(fuseau)
    except Exception:
        # Sous Windows sans le paquet "tzdata" : on prend l'heure locale du PC
        tz = datetime.now().astimezone().tzinfo
        fuseau = L["heure_locale"]

    paires = paires or ["EURUSD", "GBPUSD", "USDJPY"]
    paires = [ALIAS.get(p.upper().replace("/", ""), p.upper()) for p in paires]
    devises = sorted({d for p in paires for d in devises_de_la_paire(p, lang)})

    # Corrige l'affichage des paires mal tapées (CADJPG -> CADJPY)
    def corriger(p):
        p = p.upper()
        if len(p) != 6 or p in SPECIAL:
            return p
        parts = []
        for d in (p[:3], p[3:]):
            proche = difflib.get_close_matches(d, CONNUES, n=1, cutoff=0.5)
            parts.append(d if d in CONNUES or d in SPECIAL or not proche else proche[0])
        return "".join(parts)
    paires = [corriger(p) for p in paires]

    seuil = IMPACTS.index(impact_min)
    aujourdhui = periode == "aujourdhui"
    semaine = "semaine_prochaine" if periode == "prochaine" else "cette_semaine"
    maintenant = datetime.now(tz)

    evenements = []
    a_venir = []   # annonces des jours suivants, proposées si "aujourd'hui" est vide
    toutes = []    # toutes les annonces de la semaine pour ces devises (pour la conclusion)
    donnees, source, avert = charger(semaine, devises, tz, lang)
    for e in donnees:
        if e.get("country") not in devises:
            continue
        impact = e.get("impact", "Low")
        ind = indicateur(e.get("title", "")) or AUTRE
        # Un discours de faible impact n'est pas un indicateur clé
        if ind[1] == "Central Bank Speeches" and impact not in ("High", "Medium"):
            ind = AUTRE
        try:
            quand = datetime.fromisoformat(e["date"]).astimezone(tz)
        except (KeyError, ValueError):
            continue
        toutes.append({"e": e, "ind": ind, "quand": quand})
        if cles:
            if ind[0] == 99 and impact != "High":
                continue
        elif impact == "Holiday":
            if not feries:
                continue
        elif impact not in IMPACTS or IMPACTS.index(impact) < seuil:
            continue
        ev = {"quand": quand, "e": e, "ind": ind}
        if aujourdhui and quand.date() != maintenant.date():
            if quand > maintenant:
                a_venir.append(ev)
            continue
        evenements.append(ev)

    def cle_priorite(ev):
        imp = ev["e"].get("impact", "Low")
        # d'abord l'impact (fort > moyen > faible), puis le rang de l'indicateur, puis l'heure
        return (-IMPACTS.index(imp) if imp in IMPACTS else 0, ev["ind"][0], ev["quand"])

    if tri == "priorite":
        evenements.sort(key=cle_priorite)
    else:
        evenements.sort(key=lambda ev: (ev["quand"], ev["ind"][0]))

    info = ""
    if not evenements and aujourdhui and a_venir:
        a_venir.sort(key=lambda ev: ev["quand"])
        info = L["rien_aujourdhui"]
        evenements = a_venir[:5]
        if tri == "priorite":
            evenements.sort(key=cle_priorite)
        tri = "priorite"   # affiche le jour sur chaque ligne
    elif not evenements:
        info = L["rien"] + ("" if periode == "prochaine" else L["rien_astuce"])
    if avert:
        info = avert + ("\n" + info if info else "")

    nom_periode = L["periode"][periode]
    filtre = L["filtre_cles"] if cles else L["filtre_impact"].format(x=L["impact"][impact_min])
    titre = f"{L['paires']} : {', '.join(paires)} ({', '.join(devises)}) · {nom_periode} · {filtre}"
    return {"evenements": evenements, "concl": conclusion(toutes, paires, devises, lang, maintenant),
            "devises": devises, "paires": paires, "titre": titre, "maintenant": maintenant,
            "info": info, "tri": tri, "fuseau": fuseau, "periode": nom_periode, "filtre": filtre,
            "lang": lang, "source": source, "avert": avert}


def main():
    ap = argparse.ArgumentParser(description="Calendrier économique pour tes paires Forex")
    ap.add_argument("paires", nargs="*", default=["EURUSD", "GBPUSD", "USDJPY"],
                    help="ex. EURUSD GBPJPY XAUUSD (par défaut : EURUSD GBPUSD USDJPY)")
    ap.add_argument("--impact", choices=["Low", "Medium", "High"], default="Medium",
                    help="impact minimum affiché (défaut : Medium)")
    ap.add_argument("--cles", action="store_true",
                    help="indicateurs clés seulement (CPI, NFP, taux, PIB, PMI...) + fort impact")
    ap.add_argument("--tri", choices=["date", "priorite"], default="date",
                    help="ordre d'affichage (défaut : date)")
    ap.add_argument("--navigateur", action="store_true",
                    help="afficher dans le navigateur, avec explications + arabe")
    ap.add_argument("--fuseau", default="Europe/Paris",
                    help="fuseau horaire d'affichage (défaut : Europe/Paris)")
    ap.add_argument("--aujourdhui", action="store_true", help="seulement les annonces du jour")
    ap.add_argument("--semaine-prochaine", action="store_true", help="calendrier de la semaine prochaine")
    ap.add_argument("--feries", action="store_true", help="afficher aussi les jours fériés")
    ap.add_argument("--langue", choices=list(LANGUES), default="fr", help="fr, de, en, it ou ar")
    args = ap.parse_args()

    periode = "aujourdhui" if args.aujourdhui else "prochaine" if args.semaine_prochaine else "semaine"
    r = preparer(args.paires, args.cles, args.impact, periode, args.tri, args.feries,
                 args.fuseau, args.langue)
    L = T[args.langue]
    print(f"{L['paires']} : {', '.join(r['paires'])}  ->  {L['devises']} : {', '.join(r['devises'])}")
    print(f"{L['periode_lbl']} : {r['periode']}   {L['filtre_lbl']} : {r['filtre']}   "
          f"{L['fuseau_lbl']} : {r['fuseau']}\n")
    if r["info"]:
        print(r["info"] + "\n")
    if not r["evenements"]:
        return
    if args.navigateur:
        afficher_navigateur(r["evenements"], r["titre"], r["maintenant"], r["concl"], args.langue,
                            r["source"], r["avert"], r["paires"])
    else:
        afficher_console(r["evenements"], r["tri"], r["maintenant"], r["concl"], args.langue,
                         r["source"])


if __name__ == "__main__":
    main()
