"""
Or, argent, pétrole et indices : monte ou baisse, et pourquoi.

Pour chaque marché : le prix (tendance), puis les facteurs qui l'influencent, chacun avec son chiffre du
moment et son effet (+1 pousse vers le haut, -1 vers le bas). Règles fixes, visibles sur la page.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import actions
import moteur
import resume
from moteur import cf

MOIS = 21               # séances : « il y a un mois »
# marché -> facteurs (clé, effet quand le facteur monte ; 0 = pour information)
MARCHES = {
    "XAUUSD": [("DXY", -1), ("US10Y", -1), ("USD", -1), ("VIX", 1), ("USOIL", 0)],
    "XAGUSD": [("XAUUSD", 1), ("DXY", -1), ("US10Y", -1), ("COPPER", 1)],
    "USOIL": [("STOCKS", -1), ("DXY", -1), ("COPPER", 1), ("SPX500", 1), ("OVX", 0)],
    "NAS100": [("US10Y", -1), ("USD", -1), ("SOX", 1), ("VIX", -1), ("GEANTS", 1), ("BENEFICES", 0)],
    "SPX500": [("US10Y", -1), ("USD", -1), ("VIX", -1), ("USOIL", 0)],
    "US30": [("US10Y", -1), ("USD", -1), ("VIX", -1), ("SPX500", 1)],
    "GER40": [("EUR", -1), ("EURUSD", -1), ("SPX500", 1), ("VIX", -1)],
    "UK100": [("GBP", -1), ("GBPUSD", -1), ("USOIL", 1), ("SPX500", 1)],
}
GUIDE_DE = {"XAUUSD": "or", "XAGUSD": "or", "USOIL": "petrole", "GER40": "eu", "UK100": "eu"}      # "us" sinon
BANQUES = {"USD", "EUR", "GBP"}
RDV = {"GER40": "EUR", "UK100": "GBP"}      # devise dont on montre les prochaines dates (USD sinon)

TX = {
    "ar": {
        "noms": {"XAUUSD": "الذهب", "XAGUSD": "الفضة", "USOIL": "البترول", "NAS100": "ناسداك 100", "SPX500": "S&P 500",
                 "US30": "داو جونز", "GER40": "داكس (ألمانيا)", "UK100": "فوتسي (بريطانيا)"},
        "f": {"DXY": "الدولار (مؤشر DXY)", "US10Y": "عائد السندات الأمريكية 10 سنوات", "USD": "فائدة البنك الفيدرالي",
              "EUR": "فائدة البنك المركزي الأوروبي", "GBP": "فائدة بنك إنجلترا", "VIX": "الخوف في الأسواق (VIX)",
              "USOIL": "البترول", "XAUUSD": "الذهب", "COPPER": "النحاس (نشاط المصانع)", "SPX500": "الأسهم الأمريكية (S&P 500)",
              "SOX": "شركات الرقائق (الذكاء الاصطناعي)", "STOCKS": "مخزون البترول في أمريكا", "OVX": "توتر سوق البترول (OVX)",
              "EURUSD": "اليورو أمام الدولار", "GBPUSD": "الجنيه أمام الدولار",
              "GEANTS": "أكبر 30 شركة في ناسداك", "BENEFICES": "أرباح هذه الشركات"},
        "geants": "{h} طالعة، {b} هابطة من {t}", "benefices": "{m} من {c} ربحت أكثر من المتوقع",
        "etat": {1: "{n}: السعر طالع الآن", -1: "{n}: السعر هابط الآن", 0: "{n}: السعر بدون اتجاه واضح الآن"},
        "mixte": {1: "{n}: السعر طالع هذه الأيام، لكنه ما زال تحت متوسط 50 يومًا", -1: "{n}: السعر هابط هذه الأيام، لكنه ما زال فوق متوسط 50 يومًا"},
        "fact": {1: "والعوامل تدفعه إلى الأعلى", -1: "والعوامل تدفعه إلى الأسفل", 0: "والعوامل متعاكسة"},
        "contre": "انتبه: السعر عكس العوامل. قد يكون السبب خبرًا أو عاملًا لا يظهر هنا، فالصورة أقل وضوحًا.",
        "stocks": "{a} مليون برميل (كان متوقعًا {f})", "banque": "{a} (كان {p})",
        "dates": {"taux": "قرار الفائدة", "inflation": "التضخم (CPI)", "chomage": "البطالة", "stocks": "مخزون البترول (EIA)"},
        "pq": {
            "XAUUSD": {"DXY": "الذهب يُباع بالدولار: إذا ارتفع الدولار صار أغلى على بقية العالم، فيقل الطلب.",
                       "US10Y": "الذهب لا يعطي فائدة: إذا ارتفع عائد السندات صارت أكثر جاذبية منه.",
                       "USD": "رفع الفائدة يضغط على الذهب، وخفضها يساعده.",
                       "VIX": "عند الخوف يشتري الناس الذهب كملاذ آمن.",
                       "USOIL": "تأثيره مزدوج: ارتفاعه يخيف من التضخم (جيد للذهب)، لكنه قد يدفع البنوك إلى رفع الفائدة (سيئ للذهب). لذلك لا نحسبه."},
            "XAGUSD": {"XAUUSD": "الفضة تتبع الذهب في الغالب.", "DXY": "الدولار القوي يجعلها أغلى على بقية العالم.",
                       "US10Y": "الفضة لا تعطي فائدة، فالعائد المرتفع ضدها.", "COPPER": "الفضة تُستعمل في الصناعة: نشاط المصانع يساعدها."},
            "USOIL": {"STOCKS": "مخزون أقل من المتوقع يعني طلبًا أقوى أو عرضًا أقل، فيرتفع السعر.",
                      "DXY": "البترول يُباع بالدولار: الدولار القوي يضغط عليه.", "COPPER": "عندما تعمل المصانع أكثر يزيد استهلاك الطاقة.",
                      "SPX500": "صعود الأسهم يدل على تفاؤل بالاقتصاد وبالطلب.",
                      "OVX": "كلما ارتفع زاد انتظار حركات قوية (حرب، أوبك+). لا يحدد الاتجاه، لذلك لا نحسبه."},
            "NAS100": {"US10Y": "العائد المرتفع يخفض قيمة أرباح المستقبل، وشركات التكنولوجيا هي الأكثر تأثرًا.",
                       "USD": "رفع الفائدة يجعل التمويل أغلى على الشركات.", "SOX": "شركات الرقائق والذكاء الاصطناعي لها وزن كبير في ناسداك.",
                       "GEANTS": "هي التي تحرك المؤشر أكثر من غيرها: أكبر 10 وحدها تقارب نصف وزنه.", "BENEFICES": "آخر النتائج. السعر يعرفها من قبل، لذلك لا نحسبها: المهم هو النتائج القادمة.",
                       "VIX": "عندما يزيد الخوف يبيع المستثمرون الأسهم."},
            "SPX500": {"US10Y": "العائد المرتفع يجعل السندات منافسة للأسهم.", "USD": "رفع الفائدة يجعل التمويل أغلى على الشركات.",
                       "VIX": "عندما يزيد الخوف يبيع المستثمرون الأسهم.", "USOIL": "تأثيره مزدوج: يفيد شركات الطاقة ويرفع التكاليف على غيرها. لذلك لا نحسبه."},
            "US30": {"US10Y": "العائد المرتفع يجعل السندات منافسة للأسهم.", "USD": "رفع الفائدة يجعل التمويل أغلى على الشركات.",
                     "VIX": "عندما يزيد الخوف يبيع المستثمرون الأسهم.", "SPX500": "داو جونز يتحرك غالبًا مع بقية السوق الأمريكي."},
            "GER40": {"EUR": "رفع الفائدة يجعل التمويل أغلى على الشركات.", "EURUSD": "شركات ألمانيا تصدّر كثيرًا: اليورو القوي يجعل سلعها أغلى.",
                      "SPX500": "البورصات الأوروبية تتبع أمريكا في الغالب.", "VIX": "عندما يزيد الخوف يبيع المستثمرون الأسهم."},
            "UK100": {"GBP": "رفع الفائدة يجعل التمويل أغلى على الشركات.", "GBPUSD": "شركات فوتسي تربح كثيرًا خارج بريطانيا: الجنيه القوي يُنقص هذه الأرباح.",
                      "USOIL": "فيه شركات بترول كبيرة (Shell وBP).", "SPX500": "البورصات الأوروبية تتبع أمريكا في الغالب."}},
        "info": {
            "XAUUSD": ["لماذا نتابعه؟ هو الملاذ الآمن: يشتريه الناس والبنوك المركزية لحفظ القيمة عند الأزمات والتضخم.",
                       "الذهب والدولار يتحركان غالبًا عكس بعضهما، وليس في نفس الاتجاه. أحيانًا يصعدان معًا عند خوف كبير.",
                       "الحرب ترفع الذهب عادةً في البداية. لكن إذا رفعت البترول والتضخم، قد ترفع البنوك الفائدة فيهبط الذهب: هذا ما حدث في 2026.",
                       "لا يظهر في الحساب: مشتريات البنوك المركزية، والطلب في الصين والهند، وأموال صناديق الذهب."],
            "XAGUSD": ["لماذا نتابعها؟ هي معدن ثمين وصناعي في الوقت نفسه (الألواح الشمسية، الإلكترونيات).", "تتحرك مثل الذهب، لكن بقوة أكبر في الاتجاهين."],
            "USOIL": ["لماذا نتابعه؟ يدخل في النقل والصناعة، لذلك يؤثر في التضخم، ثم في الفائدة والعملات.",
                      "الأهم هو العرض والطلب: قرارات أوبك+، وإنتاج أمريكا، والطلب في الصين.",
                      "الحرب أو تهديد طرق النقل (مضيق هرمز) يرفعان السعر، لأن السوق يخاف من نقص البترول.",
                      "الدولار الكندي (CAD) يستفيد غالبًا من ارتفاع البترول، لأن كندا بلد مصدّر.",
                      "لا يظهر في الحساب: قرارات أوبك+ والحرب. تابعها في الأخبار تحت."],
            "NAS100": ["لماذا نتابعه؟ فيه 100 من أكبر الشركات غير المالية في بورصة ناسداك، وأغلب وزنه في التكنولوجيا.",
                       "أهم ما يحركه: الفائدة وعائد السندات، وأرباح الشركات الكبرى، وأخبار الذكاء الاصطناعي.",
                       "لا يظهر في الحساب: نتائج الشركات (Nvidia وApple وMicrosoft…). يوم إعلانها قد يغيّر كل شيء."],
            "SPX500": ["لماذا نتابعه؟ 500 شركة أمريكية كبيرة: أفضل صورة عن السوق الأمريكي.", "لا يظهر في الحساب: أرباح الشركات والتوقعات الاقتصادية."],
            "US30": ["لماذا نتابعه؟ 30 شركة أمريكية كبيرة من قطاعات مختلفة، وتأثير التكنولوجيا فيه أقل من ناسداك.", "لا يظهر في الحساب: أرباح الشركات."],
            "GER40": ["لماذا نتابعه؟ 40 من أكبر شركات ألمانيا، أول اقتصاد في أوروبا.", "لا يظهر في الحساب: الطلب في الصين، وأسعار الطاقة في أوروبا، والرسوم الجمركية."],
            "UK100": ["لماذا نتابعه؟ 100 من أكبر الشركات في بورصة لندن: بترول، بنوك، مناجم.", "لا يظهر في الحساب: أرباح الشركات وأسعار المعادن."]}},
    "fr": {
        "noms": {"XAUUSD": "Or", "XAGUSD": "Argent", "USOIL": "Pétrole", "NAS100": "Nasdaq 100", "SPX500": "S&P 500",
                 "US30": "Dow Jones", "GER40": "DAX (Allemagne)", "UK100": "FTSE (Royaume-Uni)"},
        "f": {"DXY": "Dollar (indice DXY)", "US10Y": "Taux américain à 10 ans", "USD": "Taux de la Fed", "EUR": "Taux de la BCE",
              "GBP": "Taux de la Banque d'Angleterre", "VIX": "Peur sur les marchés (VIX)", "USOIL": "Pétrole", "XAUUSD": "Or",
              "COPPER": "Cuivre (activité des usines)", "SPX500": "Actions américaines (S&P 500)", "SOX": "Fabricants de puces (IA)",
              "STOCKS": "Stocks de pétrole aux États-Unis", "OVX": "Nervosité du pétrole (OVX)", "EURUSD": "Euro face au dollar",
              "GBPUSD": "Livre face au dollar", "GEANTS": "Les 30 plus grandes sociétés du Nasdaq", "BENEFICES": "Bénéfices de ces sociétés"},
        "geants": "{h} montent, {b} baissent sur {t}", "benefices": "{m} sur {c} ont gagné plus que prévu",
        "etat": {1: "{n} : le prix monte en ce moment", -1: "{n} : le prix baisse en ce moment", 0: "{n} : pas de direction nette du prix"},
        "mixte": {1: "{n} : le prix monte ces jours-ci, mais reste sous sa moyenne 50 jours", -1: "{n} : le prix baisse ces jours-ci, mais reste au-dessus de sa moyenne 50 jours"},
        "fact": {1: "et les facteurs le poussent vers le haut", -1: "et les facteurs le poussent vers le bas", 0: "et les facteurs se contredisent"},
        "contre": "Attention : le prix va à l'inverse des facteurs. Une nouvelle ou un élément absent d'ici peut l'expliquer ; l'image est moins claire.",
        "stocks": "{a} M de barils (prévu {f})", "banque": "{a} (avant {p})",
        "dates": {"taux": "décision de taux", "inflation": "inflation (CPI)", "chomage": "chômage", "stocks": "stocks de pétrole (EIA)"},
        "pq": {
            "XAUUSD": {"DXY": "L'or se paie en dollars : un dollar plus fort le rend plus cher ailleurs, la demande baisse.",
                       "US10Y": "L'or ne rapporte pas d'intérêts : des taux plus hauts rendent les obligations plus attirantes.",
                       "USD": "Une hausse des taux pèse sur l'or, une baisse l'aide.", "VIX": "Quand la peur monte, l'or sert de refuge.",
                       "USOIL": "Double effet : sa hausse fait craindre l'inflation (bon pour l'or) mais peut pousser les banques à monter les taux (mauvais). Non compté."},
            "XAGUSD": {"XAUUSD": "L'argent suit souvent l'or.", "DXY": "Un dollar fort le rend plus cher ailleurs.",
                       "US10Y": "L'argent ne rapporte pas d'intérêts : des taux hauts jouent contre lui.", "COPPER": "L'argent sert dans l'industrie : l'activité des usines l'aide."},
            "USOIL": {"STOCKS": "Des stocks plus bas que prévu : demande plus forte ou offre plus faible, le prix monte.",
                      "DXY": "Le pétrole se paie en dollars : un dollar fort pèse sur lui.", "COPPER": "Des usines plus actives consomment plus d'énergie.",
                      "SPX500": "Des actions en hausse : confiance dans l'économie et la demande.",
                      "OVX": "Plus il est haut, plus on attend de gros mouvements (guerre, OPEP+). Il ne donne pas la direction. Non compté."},
            "NAS100": {"US10Y": "Des taux hauts réduisent la valeur des bénéfices futurs ; la tech est la plus touchée.",
                       "USD": "Une hausse des taux rend le financement plus cher.", "SOX": "Les puces et l'IA pèsent lourd dans le Nasdaq.",
                       "GEANTS": "Ce sont elles qui font bouger l'indice : les 10 premières pèsent près de la moitié.", "BENEFICES": "Derniers résultats. Le prix les connaît déjà, donc non compté : ce sont les prochains qui comptent.", "VIX": "Quand la peur monte, on vend des actions."},
            "SPX500": {"US10Y": "Des taux hauts rendent les obligations concurrentes des actions.", "USD": "Une hausse des taux rend le financement plus cher.",
                       "VIX": "Quand la peur monte, on vend des actions.", "USOIL": "Double effet : bon pour l'énergie, coûteux pour les autres. Non compté."},
            "US30": {"US10Y": "Des taux hauts rendent les obligations concurrentes des actions.", "USD": "Une hausse des taux rend le financement plus cher.",
                     "VIX": "Quand la peur monte, on vend des actions.", "SPX500": "Le Dow suit en général le reste du marché américain."},
            "GER40": {"EUR": "Une hausse des taux rend le financement plus cher.", "EURUSD": "L'Allemagne exporte beaucoup : un euro fort rend ses produits plus chers.",
                      "SPX500": "Les Bourses européennes suivent souvent les États-Unis.", "VIX": "Quand la peur monte, on vend des actions."},
            "UK100": {"GBP": "Une hausse des taux rend le financement plus cher.", "GBPUSD": "Le FTSE gagne beaucoup hors du Royaume-Uni : une livre forte réduit ces gains.",
                      "USOIL": "Il contient de grands pétroliers (Shell, BP).", "SPX500": "Les Bourses européennes suivent souvent les États-Unis."}},
        "info": {
            "XAUUSD": ["Pourquoi le suivre ? C'est la valeur refuge : particuliers et banques centrales en achètent en cas de crise ou d'inflation.",
                       "L'or et le dollar vont le plus souvent en sens inverse. En cas de grande peur, ils peuvent monter ensemble.",
                       "La guerre fait souvent monter l'or au début. Mais si elle fait grimper le pétrole et l'inflation, les banques montent les taux et l'or baisse : c'est ce qui s'est passé en 2026.",
                       "Absent du calcul : achats des banques centrales, demande en Chine et en Inde, fonds investis en or."],
            "XAGUSD": ["Pourquoi le suivre ? Métal précieux et industriel à la fois (solaire, électronique).", "Il bouge comme l'or, mais plus fort dans les deux sens."],
            "USOIL": ["Pourquoi le suivre ? Transport et industrie en dépendent : il touche l'inflation, puis les taux et les devises.",
                      "Le plus important : l'offre et la demande (OPEP+, production américaine, demande chinoise).",
                      "Une guerre ou une menace sur les routes (détroit d'Ormuz) fait monter le prix, par peur de manquer.",
                      "Le dollar canadien (CAD) profite souvent d'un pétrole en hausse : le Canada en exporte.",
                      "Absent du calcul : décisions de l'OPEP+ et guerre. À suivre dans les actualités ci-dessous."],
            "NAS100": ["Pourquoi le suivre ? 100 des plus grandes sociétés non financières du Nasdaq, surtout la tech.",
                       "Ce qui le fait bouger : les taux, les bénéfices des géants et les nouvelles sur l'IA.",
                       "Absent du calcul : les résultats des sociétés (Nvidia, Apple, Microsoft…). Ce jour-là, tout peut changer."],
            "SPX500": ["Pourquoi le suivre ? 500 grandes sociétés : la meilleure image du marché américain.", "Absent du calcul : bénéfices des sociétés et perspectives économiques."],
            "US30": ["Pourquoi le suivre ? 30 grandes sociétés de secteurs variés ; la tech y pèse moins qu'au Nasdaq.", "Absent du calcul : bénéfices des sociétés."],
            "GER40": ["Pourquoi le suivre ? 40 des plus grandes sociétés d'Allemagne, première économie d'Europe.", "Absent du calcul : demande chinoise, prix de l'énergie, droits de douane."],
            "UK100": ["Pourquoi le suivre ? 100 des plus grandes sociétés cotées à Londres : pétrole, banques, mines.", "Absent du calcul : bénéfices des sociétés et prix des métaux."]}},
    "en": {
        "noms": {"XAUUSD": "Gold", "XAGUSD": "Silver", "USOIL": "Oil", "NAS100": "Nasdaq 100", "SPX500": "S&P 500", "US30": "Dow Jones",
                 "GER40": "DAX (Germany)", "UK100": "FTSE (UK)"},
        "f": {"DXY": "Dollar (DXY index)", "US10Y": "US 10-year yield", "USD": "Fed rate", "EUR": "ECB rate", "GBP": "Bank of England rate",
              "VIX": "Market fear (VIX)", "USOIL": "Oil", "XAUUSD": "Gold", "COPPER": "Copper (factory activity)", "SPX500": "US stocks (S&P 500)",
              "SOX": "Chip makers (AI)", "STOCKS": "US oil stocks", "OVX": "Oil nervousness (OVX)", "EURUSD": "Euro vs dollar", "GBPUSD": "Pound vs dollar", "GEANTS": "The 30 largest Nasdaq companies", "BENEFICES": "Earnings of these companies"},
        "geants": "{h} rising, {b} falling of {t}", "benefices": "{m} of {c} earned more than expected",
        "etat": {1: "{n}: the price is rising now", -1: "{n}: the price is falling now", 0: "{n}: no clear price direction now"},
        "mixte": {1: "{n}: the price is rising these days, but still below its 50-day average", -1: "{n}: the price is falling these days, but still above its 50-day average"},
        "fact": {1: "and the drivers push it up", -1: "and the drivers push it down", 0: "and the drivers disagree"},
        "contre": "Careful: the price goes against the drivers. News or something not shown here may explain it, so the picture is less clear.",
        "stocks": "{a}M barrels (expected {f})", "banque": "{a} (was {p})",
        "dates": {"taux": "rate decision", "inflation": "inflation (CPI)", "chomage": "unemployment", "stocks": "oil stocks (EIA)"},
        "pq": {
            "XAUUSD": {"DXY": "Gold is priced in dollars: a stronger dollar makes it dearer elsewhere, so demand falls.",
                       "US10Y": "Gold pays no interest: higher yields make bonds more attractive.", "USD": "A rate hike weighs on gold, a cut helps it.",
                       "VIX": "When fear rises, gold is a safe haven.",
                       "USOIL": "Two-sided: rising oil stokes inflation fears (good for gold) but can push banks to raise rates (bad). Not counted."},
            "XAGUSD": {"XAUUSD": "Silver often follows gold.", "DXY": "A strong dollar makes it dearer elsewhere.", "US10Y": "Silver pays no interest, so high yields work against it.",
                       "COPPER": "Silver is used in industry: busy factories help it."},
            "USOIL": {"STOCKS": "Stocks lower than expected mean stronger demand or less supply, so the price rises.", "DXY": "Oil is priced in dollars: a strong dollar weighs on it.",
                      "COPPER": "Busier factories use more energy.", "SPX500": "Rising stocks show confidence in the economy and demand.",
                      "OVX": "The higher it is, the bigger the expected moves (war, OPEC+). It gives no direction. Not counted."},
            "NAS100": {"US10Y": "High yields cut the value of future profits; tech is hit most.", "USD": "A rate hike makes funding dearer.",
                       "SOX": "Chips and AI weigh heavily in the Nasdaq.",
                       "GEANTS": "They move the index most: the top 10 alone make up nearly half of it.", "BENEFICES": "Latest results. The price already knows them, so not counted: the next ones matter.", "VIX": "When fear rises, investors sell stocks."},
            "SPX500": {"US10Y": "High yields make bonds compete with stocks.", "USD": "A rate hike makes funding dearer.", "VIX": "When fear rises, investors sell stocks.",
                       "USOIL": "Two-sided: good for energy firms, costly for others. Not counted."},
            "US30": {"US10Y": "High yields make bonds compete with stocks.", "USD": "A rate hike makes funding dearer.", "VIX": "When fear rises, investors sell stocks.",
                     "SPX500": "The Dow usually moves with the rest of the US market."},
            "GER40": {"EUR": "A rate hike makes funding dearer.", "EURUSD": "Germany exports a lot: a strong euro makes its goods dearer.",
                      "SPX500": "European markets often follow the US.", "VIX": "When fear rises, investors sell stocks."},
            "UK100": {"GBP": "A rate hike makes funding dearer.", "GBPUSD": "FTSE firms earn a lot abroad: a strong pound shrinks those earnings.",
                      "USOIL": "It includes big oil companies (Shell, BP).", "SPX500": "European markets often follow the US."}},
        "info": {
            "XAUUSD": ["Why follow it? It is the safe haven: people and central banks buy it in crises and inflation.",
                       "Gold and the dollar mostly move in opposite directions. In times of great fear they can rise together.",
                       "War often lifts gold at first. But if it drives up oil and inflation, banks raise rates and gold falls: that is what happened in 2026.",
                       "Not in the score: central bank buying, demand in China and India, gold funds."],
            "XAGUSD": ["Why follow it? It is both a precious and an industrial metal (solar, electronics).", "It moves like gold, but more sharply both ways."],
            "USOIL": ["Why follow it? Transport and industry depend on it, so it affects inflation, then rates and currencies.",
                      "What matters most is supply and demand: OPEC+, US output, Chinese demand.", "War or threats to shipping routes (Strait of Hormuz) lift the price, on fear of shortage.",
                      "The Canadian dollar (CAD) often gains from rising oil: Canada exports it.", "Not in the score: OPEC+ decisions and war. Follow them in the news below."],
            "NAS100": ["Why follow it? 100 of the largest non-financial companies on Nasdaq, mostly tech.", "What moves it: rates and yields, big tech profits and AI news.",
                       "Not in the score: company results (Nvidia, Apple, Microsoft…). That day can change everything."],
            "SPX500": ["Why follow it? 500 large companies: the best picture of the US market.", "Not in the score: company profits and the economic outlook."],
            "US30": ["Why follow it? 30 large companies from varied sectors, with less tech weight than the Nasdaq.", "Not in the score: company profits."],
            "GER40": ["Why follow it? 40 of the largest companies in Germany, Europe's biggest economy.", "Not in the score: Chinese demand, energy prices, tariffs."],
            "UK100": ["Why follow it? 100 of the largest companies listed in London: oil, banks, mining.", "Not in the score: company profits and metal prices."]}},
}

# Comment analyser chaque marché, dans l'ordre
GUIDE = {'ar': {'or': ['ابدأ بالدولار (DXY) وعائد السندات: إذا كانا ينخفضان فهذا في صالح الذهب، وإذا كانا يرتفعان فهو ضده.',
               'انظر إلى الفيدرالي: هل ينتظر السوق رفع الفائدة أم خفضها؟',
               'اقرأ الأخبار: حرب أو أزمة؟ وهل ترفع البترول والتضخم أيضًا؟',
               'تأكد من السعر: فوق متوسط 50 يومًا أم تحته؟',
               'انتبه لأيام التضخم (CPI) والبطالة وقرار الفائدة: الحركة تكون قوية.'],
        'petrole': ['ابدأ بالمخزون الأمريكي (EIA) كل أسبوع: أقل من المتوقع يرفع السعر، وأكثر من المتوقع يُنزله.',
                    'انظر إلى أوبك+: هل تزيد الإنتاج (السعر ينزل) أم تخفضه (السعر يرتفع)؟',
                    'اقرأ الأخبار: حرب أو تهديد لطرق النقل يرفع السعر بسرعة، والهدنة قد تُنزله بسرعة.',
                    'انظر إلى الطلب: الصين والمصانع والأسهم.',
                    'تأكد من السعر: فوق متوسط 50 يومًا أم تحته؟'],
        'us': ['ابدأ بعائد السندات والفيدرالي: ارتفاع الفائدة يضغط على الأسهم، خصوصًا التكنولوجيا.',
               'انظر إلى أكبر الشركات: كم شركة طالعة؟ إذا صعدت أغلبها فالصعود أقوى.',
               'تابع الأرباح: هل هي أعلى من المتوقع؟ وهل ما زالت تنمو؟ وماذا تتوقع الشركة للأشهر القادمة؟',
               'انظر إلى الخوف (VIX): إذا ارتفع بسرعة فغالبًا تهبط الأسهم.',
               'تأكد من السعر: فوق متوسط 50 يومًا أم تحته؟'],
        'eu': ['ابدأ بالبورصة الأمريكية: أوروبا تتبعها في الغالب.',
               'انظر إلى البنك المركزي وإلى العملة: العملة القوية تضر الشركات التي تبيع في الخارج.',
               'انظر إلى الخوف (VIX) وإلى أخبار التجارة والرسوم.',
               'تأكد من السعر: فوق متوسط 50 يومًا أم تحته؟']},
 'fr': {'or': ["Commence par le dollar (DXY) et les taux à 10 ans : s'ils baissent, c'est bon pour l'or ; s'ils montent, c'est contre lui.",
               'Regarde la Fed : le marché attend-il une hausse ou une baisse des taux ?',
               "Lis les nouvelles : guerre ou crise ? Fait-elle aussi monter le pétrole et l'inflation ?",
               'Vérifie le prix : au-dessus ou au-dessous de la moyenne 50 jours ?',
               "Attention aux jours d'inflation (CPI), de chômage et de décision de taux : le prix bouge fort."],
        'petrole': ['Commence par les stocks américains (EIA), chaque semaine : plus bas que prévu, le prix monte ; plus hauts, il baisse.',
                    "Regarde l'OPEP+ : produit-elle plus (le prix baisse) ou moins (il monte) ?",
                    'Lis les nouvelles : une guerre ou une route menacée fait vite monter le prix, une trêve peut vite le faire baisser.',
                    'Regarde la demande : Chine, usines, actions.',
                    'Vérifie le prix : au-dessus ou au-dessous de la moyenne 50 jours ?'],
        'us': ['Commence par les taux à 10 ans et la Fed : des taux en hausse pèsent sur les actions, surtout la tech.',
               'Regarde les plus grandes sociétés : combien montent ? Si la plupart montent, la hausse est plus solide.',
               'Suis les bénéfices : meilleurs que prévu ? toujours en croissance ? et que prévoit la société pour la suite ?',
               'Regarde la peur (VIX) : si elle grimpe vite, les actions baissent souvent.',
               'Vérifie le prix : au-dessus ou au-dessous de la moyenne 50 jours ?'],
        'eu': ["Commence par la Bourse américaine : l'Europe la suit souvent.",
               "Regarde la banque centrale et la devise : une devise forte gêne les sociétés qui vendent à l'étranger.",
               'Regarde la peur (VIX) et les nouvelles sur le commerce et les droits de douane.',
               'Vérifie le prix : au-dessus ou au-dessous de la moyenne 50 jours ?']},
 'en': {'or': ['Start with the dollar (DXY) and 10-year yields: falling is good for gold, rising is against it.',
               'Look at the Fed: does the market expect a hike or a cut?',
               'Read the news: war or crisis? Does it also push up oil and inflation?',
               'Check the price: above or below its 50-day average?',
               'Watch inflation (CPI), unemployment and rate decision days: moves are strong.'],
        'petrole': ['Start with weekly US stocks (EIA): lower than expected lifts the price, higher lowers it.',
                    'Look at OPEC+: producing more (price falls) or less (price rises)?',
                    'Read the news: war or threatened routes lift the price fast, a truce can lower it fast.',
                    'Look at demand: China, factories, stocks.',
                    'Check the price: above or below its 50-day average?'],
        'us': ['Start with 10-year yields and the Fed: rising rates weigh on stocks, tech above all.',
               'Look at the largest companies: how many are rising? If most are, the rise is more solid.',
               'Follow earnings: better than expected? still growing? and what does the company expect next?',
               'Look at fear (VIX): when it jumps, stocks often fall.',
               'Check the price: above or below its 50-day average?'],
        'eu': ['Start with the US market: Europe often follows it.',
               'Look at the central bank and the currency: a strong currency hurts firms that sell abroad.',
               'Look at fear (VIX) and trade and tariff news.',
               'Check the price: above or below its 50-day average?']}}


def _mesure(sym):
    """Prix, variations et tendance d'un symbole, ou None."""
    b = resume._bougies(sym)
    if not b:
        return None
    cl = [x[2] for x in b]
    ampl = sum(max(h, cl[i - 1]) - min(l, cl[i - 1]) for i, (h, l, _) in enumerate(b) if i >= len(b) - 14) / 14
    der, avant = cl[-1], cl[-1 - MOIS]

    def sens(ecart, seuil):
        return 0 if abs(ecart) < seuil else 1 if ecart > 0 else -1
    m20, m50 = sum(cl[-20:]) / 20, sum(cl[-50:]) / 50
    return {"der": der, "ampl": ampl, "mois": avant, "sens_mois": sens(der - avant, ampl), "m20": m20, "m50": m50,
            "court": sens(der - m20, 0.5 * ampl), "long": sens(der - m50, 0.5 * ampl),
            "var": {k: 100 * (der / cl[-1 - n] - 1) for k, n in (("jour", 1), ("semaine", 5), ("mois", MOIS))}}


def _v(sym, x):
    return f"{x:.2f}%" if sym == "US10Y" else f"{x:.2f}" if sym in resume.AUTRES and x < 1000 else resume._format(x)


def _petrole_stocks():
    """(dernier chiffre EIA, date du prochain) ; None si absent."""
    maintenant, der, proch = datetime.now(timezone.utc), None, None
    for x in moteur._charger_brut([cf.TV_PAYS["USD"]]):
        if (x.get("title") or "").strip().lower() != "eia crude oil stocks change":
            continue
        q = moteur._quand(x)
        if q and q <= maintenant and x.get("actual") is not None and (not der or q > der[0]):
            der = (q, x)
        elif q and q > maintenant and (not proch or q < proch):
            proch = q
    return der and der[1], proch


def analyser(lang="fr"):
    lang = lang if lang in TX else "fr"
    L = TX[lang]
    syms = sorted({s for f in MARCHES.values() for s, _ in f if s not in BANQUES and s not in ("STOCKS", "GEANTS", "BENEFICES")} | set(MARCHES) | {"UKOIL"})
    with ThreadPoolExecutor(10) as ex:          # tout en même temps : le plus lent décide de la durée
        f_geants, f_macro = ex.submit(actions.principales), ex.submit(moteur.donnees_macro, sorted(BANQUES))
        prix = dict(zip(syms, ex.map(_mesure, syms)))
        try:
            geants = f_geants.result()
        except Exception as e:  # noqa: BLE001
            print("sociétés", e)
            geants = None
        macro = f_macro.result()
    officielles = moteur._dates_banques()
    stocks, prochain_stocks = _petrole_stocks()
    aujourdhui = f"{datetime.now(timezone.utc):%Y-%m-%d}"
    sortie = []
    for code, facteurs in MARCHES.items():
        p, lignes, total = prix[code], [], 0
        if not p:
            sortie.append({"code": code, "nom": L["noms"][code], "erreur": True})
            continue
        for f, effet in facteurs:
            ligne = {"cle": f, "nom": L["f"][f], "pourquoi": L["pq"][code][f], "info": effet == 0, "poids": effet, "sens": None,
                     "effet": None, "valeur": "–", "avant": ""}
            if f in BANQUES:
                x = macro.get(f, {}).get("taux", {}).get("dernier")
                if x:
                    ligne["sens"] = moteur._sg(moteur._num(x.get("actual")), moteur._num(x.get("previous")))
                    ligne["valeur"] = L["banque"].format(a=moteur._fmt(x, "actual"), p=moteur._fmt(x, "previous"))
            elif f in ("GEANTS", "BENEFICES"):
                if geants and geants["total"]:
                    if f == "GEANTS":           # au moins 60 % des grandes sociétés dans le même sens
                        part = geants["hausse"] / geants["total"], geants["baisse"] / geants["total"]
                        ligne["sens"] = 1 if part[0] >= 0.6 else -1 if part[1] >= 0.6 else 0
                        ligne["valeur"] = L["geants"].format(h=geants["hausse"], b=geants["baisse"], t=geants["total"])
                    else:
                        ligne["valeur"] = L["benefices"].format(m=geants["mieux"], c=geants["connus"])
            elif f == "STOCKS":
                a, fo = (moteur._num(stocks.get(k)) for k in ("actual", "forecast")) if stocks else (None, None)
                if a is not None:
                    ligne["sens"] = moteur._sg(a, fo if fo is not None else 0)
                    ligne["valeur"] = L["stocks"].format(a=f"{a:+.1f}", f="–" if fo is None else f"{fo:+.1f}")
            elif prix.get(f):
                ligne.update(sens=prix[f]["sens_mois"], valeur=_v(f, prix[f]["der"]), avant=_v(f, prix[f]["mois"]))
            if ligne["sens"] is not None and effet:
                ligne["effet"] = ligne["sens"] * effet
                total += ligne["effet"]
            lignes.append(ligne)
        # prix : au-dessus ou au-dessous des moyennes 20 et 50 jours
        etat = p["court"] or p["long"]          # ce qui se passe ces jours-ci passe d'abord
        phrase = L["mixte" if p["court"] * p["long"] < 0 else "etat"][etat]
        sf = moteur._sens(total)
        d = RDV.get(code, "USD")
        dates = []
        for cle in ("taux", "inflation", "chomage"):
            n = macro.get(d, {}).get(cle, {}).get("prochain")
            iso = n["_quand"].isoformat() if n else None
            if cle == "taux" and not iso:
                iso = next((x for x in officielles.get(d, []) if x >= aujourdhui), None)
            if iso:
                dates.append({"iso": iso, "nom": f"{d}: {L['dates'][cle]}"})
        if code == "USOIL" and prochain_stocks:
            dates.append({"iso": prochain_stocks.isoformat(), "nom": L["dates"]["stocks"]})
        sortie.append({
            "code": code, "nom": L["noms"][code], "etat": etat, "facteurs_sens": sf, "total": total,
            "clair": bool(etat and p["court"] == p["long"] and sf == etat),
            "texte": phrase.format(n=L["noms"][code]) + ("، " if lang == "ar" else ", ") + L["fact"][sf] + ".",
            "contre": L["contre"] if etat * sf < 0 else "", "prix": resume._format(p["der"]), "prix_iso": resume.heures.get(code) and datetime.fromtimestamp(resume.heures[code], timezone.utc).isoformat(),
            "a_terme": code in ("XAUUSD", "XAGUSD", "USOIL"),
            "brent": resume._format(prix["UKOIL"]["der"]) if code == "USOIL" and prix["UKOIL"] else "",
            "var": {k: round(v, 1) for k, v in p["var"].items()},
            "m20": resume._format(p["m20"]), "m50": resume._format(p["m50"]),
            "guide": GUIDE[lang][GUIDE_DE.get(code, "us")], "societes": geants if code == "NAS100" else None,
            "facteurs": lignes, "info": L["info"][code], "dates": sorted(dates, key=lambda x: x["iso"])})
    return {"lang": lang, "iso": datetime.now(timezone.utc).isoformat(timespec="seconds"), "marches": sortie,
            "textes": {k: L[k] for k in ("etat", "mixte", "fact", "contre", "geants", "benefices")},
            "bases": {s: {k: p[k] for k in ("ampl", "m20", "m50")} for s, p in prix.items() if p}}
