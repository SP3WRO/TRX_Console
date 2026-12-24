"""Katalog poleceń CAT (wg instrukcji CAT Yaesu) z formatami dla każdego modelu.

Na jego podstawie panel "Wszystkie funkcje" buduje się sam. Każda pozycja:
  id, grp, name      - identyfikator, grupa, nazwa po polsku
  models             - modele, które mają to polecenie
  kind               - toggle | enum | int | text | action | ro | multi
  read               - polecenie odczytu (np. "NA0;")
  ans                - prefiks odpowiedzi, za którym stoi wartość (domyślnie = read bez ';')
  set                - format ustawienia, {v} = wartość zakodowana
  w                  - liczba cyfr wartości
  opts               - lista [kod, opis] (enum) albo (wył, wł) dla toggle
  min/max/scale/unit - dla liczb
  confirm            - tekst ostrzeżenia przed wykonaniem
Wartości z instrukcji: FTDX10 CAT OM (2022), FT-991A/FT-991 CAT Reference (2015), FT-891 CAT Reference (2017).
"""
ALL = ("FTDX10", "FT-991A", "FT-991", "FT-891")
DX10 = ("FTDX10",)
F991 = ("FT-991A", "FT-991")
NOT891 = ("FTDX10", "FT-991A", "FT-991")

ONOFF = ("0", "1")


def E(*pairs):
    return [[str(a), b] for a, b in pairs]


CAT = []


def add(**kw):
    kw.setdefault("models", ALL)
    kw.setdefault("ans", (kw.get("read") or "").rstrip(";"))
    CAT.append(kw)


# ------------------------------------------------------------------ VFO i strojenie
G = "VFO i strojenie"
add(id="vs", grp=G, name="Wybór VFO (VFO-A / VFO-B)", models=DX10, kind="enum", read="VS;", set="VS{v};", w=1,
    opts=E((0, "VFO-A"), (1, "VFO-B")))
add(id="fs", grp=G, name="FAST (szybkie strojenie)", models=("FT-991A", "FT-991", "FT-891"), kind="toggle",
    read="FS;", set="FS{v};", w=1)
add(id="fn", grp=G, name="FINE (dokładne strojenie)", models=DX10, kind="toggle", read="FN;", set="FN{v};", w=1)
add(id="lk", grp=G, name="Blokada pokrętła (LOCK)", kind="toggle", read="LK;", set="LK{v};", w=1)
add(id="st", grp=G, name="SPLIT", models=("FTDX10", "FT-891"), kind="enum", read="ST;", set="ST{v};", w=1,
    opts=E((0, "wył."), (1, "wł."), (2, "wł. + 5 kHz w górę")))
add(id="ft", grp=G, name="Nadawanie na VFO (SPLIT)", models=F991, kind="enum", read="FT;", set="FT{v};", w=1,
    opts=E((2, "VFO-A"), (3, "VFO-B")), ans_map={"0": "2", "1": "3"})
add(id="ft10", grp=G, name="Nadajnik (FT)", models=DX10, kind="enum", read="FT;", set="FT{v};", w=1,
    opts=E((2, "MAIN"), (3, "SUB")), ans_map={"0": "2", "1": "3"})
add(id="qs", grp=G, name="QUICK SPLIT", kind="action", set="QS;")
add(id="rt", grp=G, name="RX CLAR (RIT)", models=NOT891, kind="toggle", read="RT;", set="RT{v};", w=1)
add(id="xt", grp=G, name="TX CLAR (XIT)", models=NOT891, kind="toggle", read="XT;", set="XT{v};", w=1)
add(id="cf891", grp=G, name="CLAR", models=("FT-891",), kind="toggle", read="CF0;", ans="CF0", set="CF0{v}0;", w=1)
add(id="rc", grp=G, name="CLAR = 0 (CLEAR)", kind="action", set="RC;")
add(id="sc", grp=G, name="Skanowanie", kind="enum", read="SC;", set="SC{v};", w=1,
    opts=E((0, "stop"), (1, "w górę"), (2, "w dół")))
add(id="up", grp=G, name="Mikrofon UP", kind="action", set="UP;")
add(id="dn", grp=G, name="Mikrofon DOWN", kind="action", set="DN;")
add(id="eu", grp=G, name="Pokrętło główne +1 krok", kind="action", set="EU001;")
add(id="ed", grp=G, name="Pokrętło główne −1 krok", kind="action", set="ED001;")
add(id="ek", grp=G, name="Klawisz ENT", models=("FT-991A", "FT-991", "FT-891"), kind="action", set="EK;")
add(id="bu", grp=G, name="BAND ▲", kind="action", set="BU0;")
add(id="bd", grp=G, name="BAND ▼", kind="action", set="BD0;")
add(id="sv", grp=G, name="Zamiana VFO-A ↔ VFO-B", kind="action", set="SV;")
add(id="ab", grp=G, name="VFO-A → VFO-B", kind="action", set="AB;")
add(id="ba", grp=G, name="VFO-B → VFO-A", kind="action", set="BA;")
add(id="qi", grp=G, name="QMB zapisz", kind="action", set="QI;")
add(id="qr", grp=G, name="QMB przywołaj", kind="action", set="QR;")

# ------------------------------------------------------------------ Odbiór / DSP
G = "Odbiór i DSP"
add(id="na", grp=G, name="NARROW (wąski filtr)", kind="toggle", read="NA0;", set="NA0{v};", w=1)
add(id="nl", grp=G, name="Poziom NB", kind="int", read="NL0;", set="NL0{v};", w=3, min=0, max=10)
add(id="bpf", grp=G, name="Częstotliwość NOTCH", kind="int", read="BP01;", set="BP01{v};", w=3, min=1, max=320,
    scale=10, unit="Hz")
add(id="cof", grp=G, name="Częstotliwość CONTOUR", kind="int", read="CO01;", set="CO01{v};", w=4, min=10,
    max=3200, unit="Hz")
add(id="apf", grp=G, name="APF (filtr szczytowy CW)", kind="toggle", read="CO02;", set="CO02{v};", w=4,
    opts=("0000", "0001"))
add(id="apff", grp=G, name="Częstotliwość APF", kind="int", read="CO03;", set="CO03{v};", w=4, min=0, max=50,
    offset=-25, scale=10, unit="Hz")
add(id="rf", grp=G, name="Filtr ROOFING", models=DX10, kind="enum", read="RF0;", set="RF0{v};", w=1,
    opts=E((1, "12 kHz"), (2, "3 kHz"), (4, "500 Hz"), (5, "300 Hz (opcja)")),
    ans_map={"6": "1", "7": "2", "9": "4", "A": "5"})
add(id="ml", grp=G, name="Monitor TX", kind="toggle", read="ML0;", set="ML0{v};", w=3, opts=("000", "001"))
add(id="mll", grp=G, name="Poziom monitora", kind="int", read="ML1;", set="ML1{v};", w=3, min=0, max=100)
add(id="by", grp=G, name="Squelch otwarty (BUSY)", kind="ro", read="BY;", w=1, opts=E((0, "nie"), (1, "TAK")))
add(id="ul", grp=G, name="PLL", models=("FT-991A", "FT-991", "FT-891"), kind="ro", read="UL;", w=1,
    opts=E((0, "zatrzaśnięta"), (1, "NIE zatrzaśnięta!")))
add(id="is891", grp=G, name="IF SHIFT włączony", models=("FT-891",), kind="toggle", read="IS0;", ans="IS0", w=1,
    set_tpl="is891")
add(id="sh891", grp=G, name="WIDTH włączony", models=("FT-891",), kind="toggle", read="SH0;", ans="SH0", w=1,
    set_tpl="sh891")

# ------------------------------------------------------------------ Nadawanie
G = "Nadawanie"
add(id="pl", grp=G, name="Poziom procesora mowy", kind="int", read="PL;", set="PL{v};", w=3, min=0, max=100)
add(id="pr1", grp=G, name="Korektor mikrofonu (MIC EQ)", kind="toggle", read="PR1;", set="PR1{v};", w=1,
    opts_by_model={"FT-891": ("0", "1")}, opts=("1", "2"))
add(id="ao", grp=G, name="Poziom AMC", models=DX10, kind="int", read="AO;", set="AO{v};", w=3, min=1, max=100)
add(id="vg", grp=G, name="Czułość VOX", kind="int", read="VG;", set="VG{v};", w=3, min=0, max=100)
add(id="av", grp=G, name="ANTI VOX", models=DX10, kind="int", read="AV;", set="AV{v};", w=3, min=1, max=100)
add(id="vd", grp=G, name="Opóźnienie VOX", models=("FT-991A", "FT-991", "FT-891"), kind="int", read="VD;",
    set="VD{v};", w=4, min=30, max=3000, unit="ms")
add(id="vd10", grp=G, name="Opóźnienie VOX (kod)", models=DX10, kind="enum", read="VD;", set="VD{v};", w=4,
    opts=E(*[("%04d" % i, "%d ms" % ([30, 50, 100, 150, 200, 250][i] if i < 6 else 300 + (i - 6) * 100))
             for i in range(34)]))
add(id="mx", grp=G, name="MOX (nadawanie nośnej / PTT)", kind="toggle", read="MX;", set="MX{v};", w=1,
    confirm="MOX włącza nadajnik. Na pewno?")
add(id="ms991", grp=G, name="Wskaźnik w trakcie TX", models=("FT-991A", "FT-991", "FT-891"), kind="enum", read="MS;",
    set="MS{v};", w=1, opts=E((0, "COMP"), (1, "ALC"), (2, "PO"), (3, "SWR"), (4, "ID"), (5, "VDD")))
add(id="ms10", grp=G, name="Wskaźnik w trakcie TX", models=DX10, kind="enum", read="MS;", set="MS{v}0;", w=1,
    opts=E((0, "PO"), (1, "COMP"), (2, "ALC"), (3, "VDD"), (4, "ID"), (5, "SWR")))

# ------------------------------------------------------------------ CW
G = "CW"
add(id="kr", grp=G, name="Klucz elektroniczny (KEYER)", kind="toggle", read="KR;", set="KR{v};", w=1)
add(id="bi", grp=G, name="BREAK-IN", kind="toggle", read="BI;", set="BI{v};", w=1)
add(id="kp", grp=G, name="Ton CW (PITCH)", kind="int", read="KP;", set="KP{v};", w=2, min=0, max=75, scale=10,
    offset=30, unit="Hz")
add(id="ks", grp=G, name="Szybkość klucza", kind="int", read="KS;", set="KS{v};", w=3, min=4, max=60, unit="WPM")
add(id="cs", grp=G, name="CW SPOT", kind="toggle", read="CS;", set="CS{v};", w=1)
add(id="sd", grp=G, name="Opóźnienie BREAK-IN", models=("FT-991A", "FT-991", "FT-891"), kind="int", read="SD;",
    set="SD{v};", w=4, min=30, max=3000, unit="ms")
add(id="sd10", grp=G, name="Opóźnienie BREAK-IN", models=DX10, kind="enum", read="SD;", set="SD{v};", w=2,
    opts=E(*[("%02d" % i, "%d ms" % ([30, 50, 100, 150, 200, 250][i] if i < 6 else 300 + (i - 6) * 100))
             for i in range(34)]))
add(id="zi", grp=G, name="ZERO IN (auto dostrojenie CW)", kind="action", set="ZI;", set_by_model={"FTDX10": "ZI0;"})
for i in range(1, 6):
    add(id="km%d" % i, grp=G, name="Pamięć klucza %d (tekst)" % i, kind="text", read="KM%d;" % i, ans="KM%d" % i,
        set="KM%d{v}}};" % i, max=50, cw=True)
for i in range(1, 6):
    add(id="ky%d" % i, grp=G, name="Odtwórz pamięć klucza %d" % i, kind="action", set="KY%d;" % i)
for i in range(1, 6):
    add(id="kyt%d" % i, grp=G, name="Odtwórz tekst %d" % i, kind="action", set="KY%s;" % "6789A"[i - 1])

# ------------------------------------------------------------------ FM / przemienniki
G = "FM i przemienniki"
add(id="os", grp=G, name="Przesunięcie przemiennika", kind="enum", read="OS0;", set="OS0{v};", w=1,
    opts=E((0, "simpleks"), (1, "+ (w górę)"), (2, "− (w dół)")))
add(id="ct", grp=G, name="Ton (tryb)", kind="enum", read="CT0;", set="CT0{v};", w=1,
    opts=E((0, "wył."), (1, "CTCSS ENC/DEC (TSQ)"), (2, "CTCSS ENC")),
    opts_by_model={"FT-991A": E((0, "wył."), (1, "CTCSS ENC/DEC (TSQ)"), (2, "CTCSS ENC"), (3, "DCS ENC/DEC"),
                                (4, "DCS ENC")),
                   "FT-991": E((0, "wył."), (1, "CTCSS ENC/DEC (TSQ)"), (2, "CTCSS ENC"), (3, "DCS")),
                   "FT-891": E((0, "wył."), (1, "CTCSS ENC/DEC (TSQ)"), (2, "CTCSS ENC"), (3, "DCS"))})
add(id="cn", grp=G, name="Ton CTCSS", kind="tone", read="CN00;", set="CN00{v};", w=3, models=("FTDX10", "FT-991A", "FT-891"))
add(id="cn991", grp=G, name="Ton CTCSS", kind="tone", read="CN0;", set="CN0{v};", w=2, models=("FT-991",))
add(id="dcs", grp=G, name="Kod DCS", kind="dcs", read="CN01;", set="CN01{v};", w=3, models=("FT-991A", "FT-891"))

# ------------------------------------------------------------------ Głosowe pamięci radia (DVS) i RTTY/PSK
G = "Pamięci głosowe radia (DVS)"
for i in range(1, 6):
    add(id="lm%d" % i, grp=G, name="Nagraj / stop kanał %d (mikrofon radia)" % i, kind="action", set="LM0%d;" % i)
add(id="lm0", grp=G, name="Zatrzymaj nagrywanie", kind="action", set="LM00;")
for i in range(1, 6):
    add(id="pb%d" % i, grp=G, name="Nadaj kanał %d" % i, kind="action", set="PB0%d;" % i)
add(id="pb0", grp=G, name="Zatrzymaj odtwarzanie", kind="action", set="PB00;")
G = "RTTY / PSK (pamięci nadawania)"
for mode, lab in ((0, "RTTY"), (1, "PSK/DATA")):
    for i in range(1, 6):
        add(id="em%d%d" % (mode, i), grp=G, name="%s tekst %d" % (lab, i), models=DX10, kind="text",
            read="EM%d%d;" % (mode, i), ans="EM%d%d" % (mode, i), set="EM%d%d{v};" % (mode, i), max=50)
    for i in range(1, 6):
        add(id="en%d%d" % (mode, i), grp=G, name="Nadaj %s %d" % (lab, i), models=DX10, kind="action",
            set="EN%d%d;" % (mode, i))

# ------------------------------------------------------------------ Ekran
G = "Ekran i podświetlenie"
add(id="da", grp=G, name="Podświetlenie / kontrast", kind="multi", read="DA;", models=ALL,
    multi_by_model={
        "FTDX10": {"prefix": "DA00", "fields": [["Kontrast", 0, 20, 2], ["Jasność TFT", 0, 20, 2], ["Diody LED", 0, 20, 2]]},
        "FT-991A": {"prefix": "DA00", "fields": [["Diody LED", 1, 2, 2], ["Jasność TFT", 0, 15, 2]]},
        "FT-991": {"prefix": "DA00", "fields": [["Diody LED", 1, 2, 2], ["Jasność TFT", 0, 15, 2]]},
        "FT-891": {"prefix": "DA", "fields": [["Kontrast LCD", 1, 15, 2], ["Podświetlenie", 1, 15, 2],
                                              ["Jasność LCD", 0, 15, 2], ["Diody TX/BUSY", 0, 15, 2]]}})
SCOPE = [("ss0", "Scope: szybkość", E((0, "SLOW1"), (1, "SLOW2"), (2, "FAST1"), (3, "FAST2"), (4, "FAST3"))),
         ("ss1", "Scope: PEAK", E(*[(i, "LV%d" % (i + 1)) for i in range(5)])),
         ("ss2", "Scope: znacznik", E((0, "wył."), (1, "wł."))),
         ("ss3", "Scope: kolor", E(*[("0123456789A"[i], "COLOR-%d" % (i + 1)) for i in range(11)])),
         ("ss5", "Scope: SPAN", E((0, "1 kHz"), (1, "2 kHz"), (2, "5 kHz"), (3, "10 kHz"), (4, "20 kHz"), (5, "50 kHz"),
                                  (6, "100 kHz"), (7, "200 kHz"), (8, "500 kHz"), (9, "1 MHz"))),
         ("ss6", "Scope: tryb", E((0, "3DSS CENTER"), (1, "3DSS CURSOR"), (2, "3DSS FIX"), (3, "W/F CENTER L"),
                                  (4, "W/F CENTER N"), (5, "W/F CENTER S"), (6, "W/F CURSOR L"), (7, "W/F CURSOR N"),
                                  (8, "W/F CURSOR S"), (9, "W/F FIX L"), ("A", "W/F FIX N"), ("B", "W/F FIX S"))),
         ("ss8", "Scope: HOLD", E((0, "wył."), (1, "wł.")))]
for sid, nm, op in SCOPE:
    p = sid[-1]
    add(id=sid, grp=G, name=nm, models=DX10, kind="enum", read="SS0%s;" % p, ans="SS0%s" % p,
        set="SS0%s{v}0000;" % p, w=1, opts=op)
add(id="ss4", grp=G, name="Scope: poziom odniesienia", models=DX10, kind="int", read="SS04;", ans="SS04",
    set="SS04{v};", w=5, min=-60, max=60, scale=0.5, unit="dB", fmt="ss_level")
add(id="sf0", grp=G, name="Funkcja pokrętła MPVD", models=DX10, kind="enum", read="SF0;", ans="SF0", set="SF0{v};",
    w=1, opts=E((1, "CLAR"), (3, "SUB"), (4, "CS"), (8, "STEP"), (9, "MCH")))
add(id="sf1", grp=G, name="Funkcja pokrętła FUNC", models=DX10, kind="enum", read="SF1;", ans="SF1", set="SF1{v};",
    w=1, opts=E((0, "RF POWER"), (1, "MONI LEVEL"), (4, "VOX GAIN"), (5, "VOX DELAY"), (6, "ANTI VOX"),
                (9, "GROUP"), ("C", "PEAK"), ("D", "COLOR"), ("E", "S.LEVEL"), ("F", "PROC LEVEL"),
                ("G", "MIC GAIN"), ("H", "CW SPEED"), ("I", "CW PITCH"), ("J", "BK-IN DELAY"), ("K", "AMC LEVEL"),
                ("M", "CONTRAST"), ("N", "DIMMER")))

# ------------------------------------------------------------------ Pamięci (proste akcje)
G = "Pamięci"
add(id="vm", grp=G, name="Klawisz V/M (VFO ↔ pamięć)", kind="action", set="VM;")
add(id="am", grp=G, name="VFO-A → bieżący kanał pamięci", kind="action", set="AM;",
    confirm="Nadpisać bieżący kanał pamięci zawartością VFO-A?")
add(id="bm", grp=G, name="VFO-B → bieżący kanał pamięci", models=DX10, kind="action", set="BM;",
    confirm="Nadpisać bieżący kanał pamięci zawartością VFO-B?")
add(id="ma", grp=G, name="Kanał pamięci → VFO-A", kind="action", set="MA;")
add(id="mb", grp=G, name="Kanał pamięci → VFO-B", models=DX10, kind="action", set="MB;")
add(id="chu", grp=G, name="Kanał pamięci ▲", kind="action", set="CH0;")
add(id="chd", grp=G, name="Kanał pamięci ▼", kind="action", set="CH1;")

# ------------------------------------------------------------------ Informacje
G = "Informacje"
add(id="id", grp=G, name="Identyfikator radia (ID)", kind="ro", read="ID;", w=4)
add(id="rs", grp=G, name="Stan radia", kind="ro", read="RS;", w=1, opts=E((0, "normalny"), (1, "w MENU")))
for code, nm in (("0", "Wysokie SWR"), ("3", "Nagrywanie DVS"), ("4", "Odtwarzanie DVS")):
    add(id="ri" + code, grp=G, name=nm, kind="ro", read="RI%s;" % code, ans="RI%s" % code, w=1,
        opts=E((0, "nie"), (1, "TAK")))
add(id="riD", grp=G, name="Nadawanie zablokowane", models=DX10, kind="ro", read="RID;", ans="RID", w=1,
    opts=E((0, "nie"), (1, "TAK")))
add(id="riA", grp=G, name="Dioda TX", models=("FT-991A", "FT-991", "FT-891"), kind="ro", read="RIA;", ans="RIA", w=1,
    opts=E((0, "zgaszona"), (1, "świeci")))


# modele bez własnego katalogu -> katalog modelu wzorcowego, odfiltrowany zestawem poleceń modelu
CAT_BASE = {"FTDX101D": "FTDX10", "FTDX101MP": "FTDX10", "FT-710": "FTDX10", "FTX-1": "FTDX10",
            "FTDX3000": "FT-991A", "FTDX1200": "FT-991A", "FT-950": "FT-991A", "FT-2000": "FT-991A",
            "FTDX5000": "FT-991A", "FTDX9000": "FT-991A", "FT-450": "FT-991A", "FT-450D": "FT-991A"}
# pozycje zależne od formatu FM/C4FM/DCS modelu wzorcowego - nie przenosimy
NO_INHERIT = {"cn991", "dcs", "da", "ss", "ms991", "ms10", "em", "en", "lm", "pb"}


def for_model(model):
    """Pozycje katalogu dla modelu, z rozwiązanymi wariantami (opts_by_model, multi_by_model...)."""
    from . import rigs
    real = model
    model = CAT_BASE.get(model, model)
    cs = set(rigs.PROFILES.get(real, {}).get("cmdset") or [])
    out = []
    for it in CAT:
        if model not in it["models"]:
            continue
        if real != model:
            cmd = (it.get("read") or it.get("set") or "")[:2]
            if it["id"] in NO_INHERIT or (cs and cmd and cmd not in cs):
                continue
        x = dict(it)
        if "opts_by_model" in x:
            x["opts"] = x["opts_by_model"].get(model, x.get("opts"))
        if "multi_by_model" in x:
            x["multi"] = x["multi_by_model"][model]
        if "set_by_model" in x:
            x["set"] = x["set_by_model"].get(model, x.get("set"))
        for k in ("opts_by_model", "multi_by_model", "set_by_model", "models"):
            x.pop(k, None)
        if x["kind"] == "toggle" and "opts" not in x:
            x["opts"] = ONOFF
        out.append(x)
    return out


def public(model):
    """Wersja dla przeglądarki (bez pól wewnętrznych)."""
    pub = []
    for x in for_model(model):
        y = {k: v for k, v in x.items() if k in ("id", "grp", "name", "kind", "opts", "min", "max", "scale",
                                                  "offset", "unit", "max", "confirm", "multi", "w")}
        y["readable"] = bool(x.get("read"))
        pub.append(y)
    return pub
