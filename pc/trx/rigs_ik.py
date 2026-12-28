"""Rejestr radiostacji Icom (CI-V) i Kenwood.

defs/icom_kenwood.json zawiera fakty o modelach (adres CI-V, prędkość, zakresy, moc, funkcje, poziomy, kalibracja
S-metra) zebrane z tabel projektu hamlib i poprawione wg instrukcji producentów. Z tych danych powstaje profil w takim
samym kształcie jak dla Yaesu, więc panel, telefon, rigctld i lista przemienników działają bez zmian.

Protokoły:
  "civ"     – Icom CI-V (ramki FE FE … FD), civ.py
  "kenwood" – Kenwood HF, polecenia ASCII zakończone ';', kenwood.py
  "kenth"   – Kenwood TM/TH, polecenia ASCII zakończone CR, kenth.py
"""
import json
import os

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "defs", "icom_kenwood.json"), encoding="utf-8") as _f:
    DATA = json.load(_f)

M = 1_000_000
# nazwa, dół, góra, częstotliwość po wybraniu pasma
BANDS = [("160", 1_800_000, 2_000_000, 1_840_000), ("80", 3_500_000, 4_000_000, 3_700_000),
         ("60", 5_250_000, 5_450_000, 5_357_000), ("40", 7_000_000, 7_300_000, 7_100_000),
         ("30", 10_100_000, 10_150_000, 10_120_000), ("20", 14_000_000, 14_350_000, 14_200_000),
         ("17", 18_068_000, 18_168_000, 18_120_000), ("15", 21_000_000, 21_450_000, 21_200_000),
         ("12", 24_890_000, 24_990_000, 24_940_000), ("10", 28_000_000, 29_700_000, 28_500_000),
         ("6", 50_000_000, 54_000_000, 50_150_000), ("4", 69_900_000, 70_500_000, 70_200_000),
         ("2", 144 * M, 146 * M, 145_500_000), ("1.25", 222 * M, 225 * M, 223_500_000),
         ("70cm", 430 * M, 440 * M, 433_500_000), ("23cm", 1240 * M, 1300 * M, 1_297_500_000),
         ("13cm", 2300 * M, 2450 * M, 2_320_200_000), ("6cm", 5650 * M, 5850 * M, 5_760_200_000),
         ("3cm", 10_000 * M, 10_500 * M, 10_368_200_000)]
# dodatkowe zakresy w odbiornikach
RX_BANDS = [("MW", 526_500, 1_606_500, 999_000), ("UKF", 87_500_000, 108 * M, 98 * M), ("AIR", 118 * M, 137 * M, 121_500_000)]

TONES38 = [67.0, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0,
           127.3, 131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 162.2, 167.9, 173.8, 179.9, 186.2, 192.8, 203.5, 210.7, 218.1,
           225.7, 233.6, 241.8, 250.3]
TONES42 = [67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8,
           123.0, 127.3, 131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 162.2, 167.9, 173.8, 179.9, 186.2, 192.8, 203.5, 206.5,
           210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1]

KENTH = {"TH-D7", "TH-D72", "TH-D74", "TH-D75", "TH-F6A", "TH-F7E", "TH-G71", "TM-D700", "TM-D710", "TM-V7", "TM-V71"}
# modele z poleceniami sprawdzonymi z instrukcją CAT/CI-V danego radia
MANUAL = {"IC-9700", "IC-7300", "IC-7300MK2", "IC-705", "IC-905", "IC-7100", "IC-7600", "IC-7700", "IC-7851", "IC-7410", "IC-9100",
          "IC-718", "IC-703", "IC-910H", "IC-746", "IC-746PRO", "IC-7000", "IC-7200", "IC-756", "IC-756PRO", "IC-7610", "IC-7800", "IC-706", "IC-821H",
          "ID-4100", "ID-5100", "IC-2730",
          # tabela poleceń z „Icom CI-V Reference Manual” (1993)
          "IC-271", "IC-275", "IC-375", "IC-471", "IC-475", "IC-575", "IC-725", "IC-726", "IC-728", "IC-729", "IC-735", "IC-737", "IC-751", "IC-761",
          "IC-765", "IC-781", "IC-970", "IC-1275", "IC-R71", "IC-R72", "IC-R7000", "IC-R7100", "IC-R9000",
          "TS-790", "TS-590S", "TS-590SG", "TS-890S", "TS-990S", "TS-480SAT",
          "TS-480HX", "TS-2000", "TS-870S", "TS-570D", "TS-570S"}

ICOM_ORDER = ["IC-7300", "IC-7300MK2", "IC-7610", "IC-7760", "IC-7851", "IC-7800", "IC-7700", "IC-7600", "IC-7410", "IC-7200", "IC-705",
              "IC-905", "IC-9700", "IC-9100", "IC-7100", "IC-7000", "IC-718", "IC-78", "IC-703", "IC-706", "IC-706MkII",
              "IC-706MkIIG", "IC-746", "IC-746PRO", "IC-756", "IC-756PRO", "IC-756PROII", "IC-756PROIII", "IC-775", "IC-781",
              "IC-765", "IC-761", "IC-751", "IC-738", "IC-737", "IC-736", "IC-735", "IC-729", "IC-728", "IC-726", "IC-725",
              "IC-707", "IC-910H", "IC-970", "IC-821H", "IC-820H", "IC-275", "IC-271", "IC-375", "IC-475", "IC-471", "IC-575",
              "IC-1275", "ID-52", "ID-51", "ID-31", "ID-5100", "ID-4100", "IC-2730", "IC-R8600", "IC-R9500", "IC-R9000",
              "IC-R8500", "IC-R7100", "IC-R7000", "IC-R75", "IC-R72", "IC-R71", "IC-R30", "IC-R20", "IC-R10", "IC-R6", "IC-RX7"]
KEN_ORDER = ["TS-990S", "TS-890S", "TS-590SG", "TS-590S", "TS-480HX", "TS-480SAT", "TS-2000", "TS-870S", "TS-570S", "TS-570D",
             "TS-950SDX", "TS-950S", "TS-940S", "TS-930S", "TS-850S", "TS-790", "TS-711", "TS-811", "TS-690S", "TS-450S", "TS-440S",
             "TS-680S", "TS-140S", "TS-60S", "TS-50S", "TRC-80", "R-5000", "TM-D710", "TM-V71", "TM-D700", "TM-V7", "TH-D75",
             "TH-D74", "TH-D72", "TH-D7", "TH-F7E", "TH-F6A", "TH-G71"]
assert set(ICOM_ORDER + KEN_ORDER) == set(DATA), set(ICOM_ORDER + KEN_ORDER) ^ set(DATA)

L_NOHW = "Nie sprawdzono na żywym radiu – pierwsze nadawanie zrób na sztuczne obciążenie i z małą mocą."
L_RIG = "Zestaw funkcji wg tabel hamlib (brak instrukcji poleceń tego modelu) – jeśli radio odrzuci polecenie, przycisk zniknie."
L_NOPTT = "To radio nie ma włączania nadawania przez CAT. Nadawaj mikrofonem radia, VOX-em albo linią RTS/DTR interfejsu (Ustawienia → Radio → PTT)."

# układ pamięci Icom: opis w civ_mem.py
ICOM_MEM = {"IC-7300": "s7300", "IC-7300MK2": "s7300", "IC-7700": "s7300", "IC-7600": "s7600", "IC-7851": "s7600", "IC-7410": "s7410",
            "IC-9700": "ds", "IC-7100": "ds", "IC-9100": "ds", "IC-705": "ds", "IC-905": "ds"}


# starsze Kenwoody (interfejs IF-232C): mały zestaw poleceń, bez poziomów i DSP
OLDK = {"TS-50S", "TS-60S", "TS-450S", "TS-690S", "TS-850S", "TS-950S", "TS-950SDX", "TS-940S", "TS-930S", "TS-440S", "TS-140S",
        "TS-680S", "TS-711", "TS-811", "TS-790", "TRC-80", "R-5000"}
FN_VFO = {"TS-440S", "TS-140S", "TS-680S", "TS-940S", "TS-930S", "TS-711", "TS-811", "TS-790", "R-5000"}     # wybór VFO: FN0/FN1


def _chn(n):
    return "%03d" % n


def channels(m, d, proto):
    if m == "IC-9700":
        return ["%s-%02d" % (b, i) for b in ("144", "430", "1200") for i in range(1, 100)]
    if m == "IC-9100":
        return ["%s-%02d" % (b, i) for b in ("HF", "144", "430", "1200") for i in range(1, 100)]
    if m == "IC-7100":
        return ["%s%02d" % (b, i) for b in "ABCDE" for i in range(1, 100)]
    if m in ("IC-705", "IC-905"):
        return ["%02d-%02d" % (g, i) for g in range(5) for i in range(100)]
    if m == "IC-7600":
        return [_chn(i) for i in range(0, 100)]
    if m in ("TS-890S", "TS-990S"):
        return [_chn(i) for i in range(0, 100)]
    if m.startswith("TS-480"):
        return [_chn(i) for i in range(0, 90)]
    if m in ("TS-590S", "TS-590SG"):
        return [_chn(i) for i in range(0, 90)]
    if m == "TS-2000":
        return [_chn(i) for i in range(0, 290)]
    if m in ("TH-D72", "TH-D74", "TH-D75"):
        return [_chn(i) for i in range(0, 1000)]
    out = []
    for lo, hi, _ in d["chan"][:1]:
        out += [_chn(i) for i in range(lo, min(hi, 999) + 1)]
    return out


def bank_of(model, freq):
    """IC-9700/9100 mają osobne kanały dla każdego pasma: przedrostek kanału dla częstotliwości (None = nie dotyczy)."""
    if model not in ("IC-9700", "IC-9100"):
        return None
    return "HF" if freq < 100 * M else "144" if freq < 200 * M else "430" if freq < 600 * M else "1200"


def _caps(m, d, proto):
    sf, sl, ops = set(d["sf"]), set(d["sl"]), set(d["ops"])
    c = {"af": "AF" in sl, "rf": "RF" in sl, "sql": "SQL" in sl, "mic": "MICGAIN" in sl, "pwr": "RFPOWER" in sl and proto != "kenth",
         "ks": "KEYSPD" in sl, "nr_level": "NR" in sl and "NR" in sf, "width": bool(d.get("width")), "shift": False,
         "nb": "NB" in sf, "nr": "NR" in sf, "dnf": bool(sf & {"ANF", "BC"}), "notch": "MN" in sf, "proc": "COMP" in sf,
         "vox": "VOX" in sf, "lock": "LOCK" in sf, "atu": "TUNER" in sf, "atu_tune": "TUNE" in ops and "TUNER" in sf,
         "split": d["split"], "swap": "XCHG" in ops, "a_to_b": "CPY" in ops, "rpt": d["rptr"], "offset": d["offs"],
         "tone": d["tone"] or d["tsql"], "power_onoff": d["ps"], "ptt": d["ptt"], "contour": False, "fine": False, "txw": False,
         "zin": False, "qmb": False, "band_updown": "BAND_UP" in ops, "mycall": False, "menu": False, "mt": False,
         "read_back": True, "catalog": True, "vfo_b": not d.get("novfob")}
    if proto == "civ":
        c["ipo"] = d.get("pren") or (["OFF"] + ["P.AMP%d" % (i + 1) for i in range(d["pre"])] if d["pre"] else [])
        c["att"] = ["OFF"] + ["%ddB" % a for a in d["att"]] if d["att"] else []
        c["agc"] = [a for a, _ in d["agcl"]]
        c["rit"] = "RIT" in sf
        c["xit"] = "XIT" in sf
        new = m in ICOM_MEM or "SWR" in d["gl"]
        c["meters"] = ["S"] + [n for n, k in (("PO", "RFPOWER_METER"), ("SWR", "SWR"), ("ALC", "ALC"), ("COMP", "COMP_METER"),
                                              ("IDD", "ID_METER"), ("VDD", "VD_METER")) if k in d["gl"]] if new else ["S"]
        c["pwr_pct"] = True
        c["dt"] = bool(d.get("clock"))
        c["rf_scope"] = bool(d.get("scope"))
        c["rf_span"] = ["±2.5k", "±5k", "±10k", "±25k", "±50k", "±100k", "±250k", "±500k"] if d.get("scope") else []
        mr = m in ICOM_MEM
        c["mem_names"] = mr
        c["mem_read"] = mr
        c["mem_write"] = mr or ({"FROM_VFO"} <= ops and bool(d["chan"]))
        c["mem_ch"] = bool(channels(m, d, proto)) and bool({"FROM_VFO", "TO_VFO"} & ops or mr)
        c["mem_clear"] = "MCL" in ops
        c["dcs_ok"] = d["dcs"]
        lvl = {"af": [0, 255, 1], "rf": [0, 255, 1], "sql": [0, 100, 1], "mic": [0, 100, 1], "pwr": [0, 100, 1],
               "ks": [6, d.get("ksmax", 48), 1], "nr_level": [0, 15, 1], "width": [0, 49, 1]}
    elif proto == "kenwood":
        big = m in ("TS-890S", "TS-990S")
        c["rit"] = c["xit"] = c["clar"] = bool(d["rit"])
        c["ipo"] = {"TS-890S": ["OFF", "PRE 1", "PRE 2"]}.get(m) or (["OFF", "PRE"] if d["pre"] else [])
        c["att"] = ["OFF"] + ["%ddB" % a for a in d["att"]] if len(d["att"]) > 1 else ["OFF", "ON"] if d["att"] else []
        c["agc"] = {"TS-890S": ["OFF", "SLOW", "MID", "FAST"], "TS-990S": ["OFF", "SLOW", "MID", "FAST"],
                    "TS-590S": ["OFF", "SLOW", "FAST"], "TS-590SG": ["OFF", "SLOW", "FAST"], "TS-480SAT": ["OFF", "FAST", "SLOW"],
                    "TS-480HX": ["OFF", "FAST", "SLOW"], "TS-2000": ["OFF", "FAST", "MID", "SLOW"], "TS-570D": ["FAST", "SLOW"],
                    "TS-570S": ["FAST", "SLOW"]}.get(m, [])
        mt = m in ("TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG", "TS-2000", "TS-890S", "TS-990S", "TS-870S", "TS-570D", "TS-570S")
        c["meters"] = ["S"] + (["PO", "SWR", "ALC", "COMP"] if mt else [])
        if big:
            c["meters"] += ["IDD", "VDD"]
        if m == "TS-2000":
            c["rpt"] = c["offset"] = True
        if m in ("TS-590S", "TS-590SG", "TS-890S", "TS-480SAT", "TS-480HX", "TS-990S", "TS-2000", "TS-570D", "TS-570S"):
            c["tone"] = True
        if big:
            c["notch"] = True
            c["vox"] = c["ks"] = c["mic"] = c["lock"] = c["nr_level"] = c["proc"] = True
        c["a_to_b"] = c["a_to_b"] or m in ("TS-890S", "TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG", "TS-2000")
        c["qmb"] = m in ("TS-890S", "TS-990S", "TS-590S", "TS-590SG", "TS-480SAT", "TS-480HX", "TS-2000")
        c["band_updown"] = m in ("TS-890S", "TS-990S", "TS-590S", "TS-590SG", "TS-480SAT", "TS-480HX", "TS-2000")
        c["atu"] = c["atu"] or m in ("TS-870S", "TS-990S")
        c["atu_tune"] = c["atu"]
        c["shift"] = m in ("TS-480SAT", "TS-480HX", "TS-570D", "TS-570S")
        c["dt"] = big
        c["pwr_pct"] = False
        if m in OLDK:
            for k in ("af", "rf", "sql", "mic", "pwr", "ks", "nr_level", "nb", "nr", "dnf", "notch", "proc", "vox", "atu", "atu_tune", "tone",
                      "shift", "a_to_b"):
                c[k] = False
            c["agc"], c["ipo"], c["att"] = [], [], []
            c["lock"] = True
            c["split"] = bool(d["tx"])
            c["rit"] = c["clar"] = m not in ("TRC-80", "R-5000")
            c["xit"] = c["rit"] and m not in ("TS-711", "TS-811", "TS-790", "TS-140S", "TS-680S")
            c["power_onoff"] = False
        if m == "TS-790":
            c["rpt"] = c["tone"] = True
        c["swap"] = True                         # zamiana częstotliwości i trybu wykonywana przez program
        old = m in ("TS-440S", "TS-140S", "TS-680S", "TS-940S", "TS-930S", "TRC-80", "R-5000", "TS-711", "TS-811", "TS-790")
        c["mem_read"] = c["mem_write"] = not old and bool(channels(m, d, proto))
        c["mem_names"] = m in ("TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG", "TS-2000", "TS-890S")
        if m == "TS-990S":
            c["mem_write"] = False
        c["mem_ch"] = bool(channels(m, d, proto))
        c["dcs_ok"] = m == "TS-2000"
        gen255 = m not in ("TS-480SAT", "TS-480HX")
        lvl = {"af": [0, 255, 1], "rf": [0, 255 if gen255 else 100, 1], "sql": [0, 255, 1],
               "mic": [0, 255 if m in ("TS-870S", "TS-990S") else 100, 1], "ks": [4 if big or m.startswith("TS-590") else 10, 60, 1],
               "nr_level": [1 if big or m.startswith("TS-590") else 0, 10 if big or m.startswith("TS-590") else 9, 1]}
        if m == "TS-870S":
            c["ks"] = True
            lvl["ks"] = [1, 100, 1]
    else:
        c["ipo"], c["agc"] = [], []
        c["att"] = ["OFF", "ON"] if d["att"] else []
        c["rit"] = c["xit"] = False
        c["meters"] = ["S"]
        c["dt"] = m in ("TH-D72", "TH-D74", "TH-D75", "TM-D710")
        fo = m in ("TM-D710", "TM-V71", "TH-D72", "TH-D74", "TH-D75")
        c["mem_read"] = True
        c["mem_write"] = m not in ("TH-D74", "TH-D7", "TM-V7")
        c["mem_names"] = m in ("TM-D710", "TM-V71", "TH-D72") or not fo
        c["mem_ch"] = True
        c["dcs_ok"] = fo or m in ("TH-F6A", "TH-F7E", "TM-D700")
        c["split"] = c["swap"] = c["a_to_b"] = c["vfo_b"] = False
        c["af"] = m in ("TH-D75", "TH-D74", "TH-F6A", "TH-F7E", "TH-G71") and "AF" in sl
        c["pwr_pct"] = False
        c["rpt"] = c["offset"] = c["tone"] = True
        c["pwr_step"] = ["EL", "LOW", "HIGH"] if m.startswith("TH-F") or m in ("TH-D7", "TH-G71", "TH-D72") else ["LOW", "MID", "HIGH"]
        smax = 31 if m.startswith("TM") else 5
        lvl = {"af": [0, 200 if m in ("TH-D74", "TH-D75") else 32, 1], "sql": [0, smax, 1]}
    c.setdefault("clar", c["rit"] or c["xit"])
    c["lvl"] = lvl
    c["meter_tx"] = len(c["meters"]) > 1
    c["meter_vdd"] = "VDD" in c["meters"]
    c["clar"] = c["rit"] or c["xit"]
    if not d["tx"]:                              # odbiornik
        for k in ("ptt", "mic", "pwr", "proc", "vox", "atu", "atu_tune", "split", "meter_tx", "meter_vdd", "ks", "xit"):
            c[k] = False
        c["meters"] = ["S"]
    c["fm_panel"] = bool(c["rpt"] or c["tone"] or c["mem_ch"])
    c["clock_tab"] = c["dt"]
    c["rf_max"] = lvl.get("rf", [0, 255])[1]
    c["shift_max"] = 1000
    return c


def _limits(m, d, proto, c):
    out = []
    if m not in MANUAL:
        out.append(L_RIG)
    if d["tx"] and not c["ptt"]:
        out.append(L_NOPTT)
    if not d["tx"]:
        out.append("Odbiornik – program pokazuje tylko funkcje odbioru.")
    if proto == "civ":
        out.append("Adres CI-V w radiu musi być fabryczny (%02Xh) albo wpisany w Ustawieniach → Radio." % d["civ"])
        if d.get("novfob"):
            out.append("Polecenia CI-V tego radia nie rozróżniają VFO-A i VFO-B – program steruje tym, które jest wybrane w radiu.")
        elif d.get("side"):
            out.append("Pole VFO-B to strona B radia; jej częstotliwość widać dopiero po ustawieniu z programu.")
        elif not d["x25"]:
            out.append("Radio nie podaje przez CI-V częstotliwości drugiego VFO – VFO-B widać dopiero po ustawieniu z programu.")
        if d["m731"]:
            out.append("Częstotliwość ma w tym radiu 4 bajty (tryb zgodności IC-735) – działa do 99,99 MHz lub wg zakresu radia.")
        if c["mem_write"] and not c["mem_read"]:
            out.append("Pamięci: zapis kanału z VFO (bez nazwy). Tego radia nie da się odczytać kanał po kanale jednym poleceniem –"
                       " program przy zapisie przełącza na chwilę VFO.")
        if m == "IC-705" or m == "IC-905":
            out.append("Pamięci: program obsługuje grupy 00–04 (500 kanałów).")
        if c["rf_scope"]:
            out.append("Widmo RF z radia wymaga szybkiego łącza CI-V (USB 115200 bd; w IC-7300 ustaw też CI-V USB Port = Unlink)."
                       " W IC-705/9700 przez USB działa bez zmian.")
    if proto == "kenwood":
        if m == "TS-990S":
            out.append("Pamięci: tylko odczyt.")
        if m == "TS-930S":
            out.append("Wymaga zewnętrznego interfejsu CAT zgodnego z TS-940.")
        if not c["mem_read"] and c["mem_ch"]:
            out.append("Pamięci w tym radiu: tylko wybór kanału.")
        if not c["rpt"] and "10" in d["tx"]:
            out.append("Przesunięcie przemiennika (10 m / 6 m) program ustawia jako SPLIT: VFO-A odbiór, VFO-B nadawanie.")
    if proto == "kenth":
        out.append("Sterowane jest pasmo A (lewe / górne). Radio musi być w trybie VFO, żeby przyjąć częstotliwość – program przełącza je sam.")
        if not c["mem_names"]:
            out.append("Nazwy kanałów nie są dostępne przez CAT.")
        if not c["mem_write"]:
            out.append("Pamięci: tylko odczyt.")
    out.append(L_NOHW)
    return out


def build():
    prof = {}
    for m, d in DATA.items():
        proto = "civ" if d["mfg"] == "Icom" else "kenth" if m in KENTH else "kenwood"
        inr = lambda f: any(lo <= f <= hi for lo, hi in d["rx"])
        if d["tx"]:
            bands = [b + (None,) for b in BANDS if b[0] in d["tx"]]
        else:
            bands = [b + (None,) for b in sorted(RX_BANDS + [x for x in BANDS if x[0] not in ("1.25", "4")], key=lambda b: b[1])
                     if inr(b[3])]
        if m == "IC-705":
            bands = [b for b in bands]
        tops = [hi for _, hi in d["rx"]] + [b[2] for b in bands]
        lows = [lo for lo, _ in d["rx"]] + [b[1] for b in bands]
        caps = _caps(m, d, proto)
        chs = channels(m, d, proto) if caps["mem_ch"] else []
        mp = max(d["tx"].values()) if d["tx"] else 0
        prof[m] = {
            "name": d["name"], "vendor": d["mfg"], "protocol": proto, "family": proto, "ids": [], "baud": d["baud"],
            "stopbits": d["stop"], "bands": bands, "band_power": dict(d["tx"]), "modes": list(d["modes"]),
            "max_power": mp, "min_power": 5 if mp >= 50 else 0, "caps": caps,
            "cmd": {"split": "", "rit": ""}, "channels": chs, "fmin": min(lows) if lows else 30_000, "fmax": max(tops) if tops else 0,
            "mem": ICOM_MEM.get(m) if proto == "civ" else proto, "dcs": bool(caps["dcs_ok"]),
            "status": "instrukcja" if m in MANUAL else "przybliżony", "limits": _limits(m, d, proto, caps), "cmdset": [],
            "cmdset_source": ("instrukcja producenta + hamlib" if m in MANUAL else "tabele hamlib"), "meter_digits": 3, "ik": True}
    return prof


def s_from_db(db):
    """dB względem S9 -> skala 0-255 wskaźnika programu (130 = S9, 255 = S9+60)."""
    if db >= 0:
        return min(255, round(130 + db * 125 / 60))
    pts = [0, 15, 30, 45, 60, 75, 90, 105, 118, 130]
    u = max(0.0, 9 + db / 6)
    i = min(8, int(u))
    return round(pts[i] + (pts[i + 1] - pts[i]) * (u - i))


def interp(tab, x):
    if x <= tab[0][0]:
        return tab[0][1]
    for (x0, y0), (x1, y1) in zip(tab, tab[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return tab[-1][1]


PROFILES = build()
