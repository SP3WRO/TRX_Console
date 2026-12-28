"""Rejestr radiostacji. Tu są modele Yaesu; Icom i Kenwood dokłada rigs_ik.py.

Protokoły Yaesu:
  * "new" – polecenia ASCII zakończone ';' (FT-450 i nowsze). Zestaw poleceń każdego
    modelu pochodzi z indeksu poleceń w instrukcji CAT (defs/cmdsets.json); dla modeli,
    których instrukcji CAT nie mamy, z tabeli poprawnych poleceń hamlib.
    Dodatkowo silnik CAT po połączeniu sam wyłącza polecenia, na które radio odpowiada '?;'.
  * "old" – 5-bajtowe bloki binarne (FT-817/857/897, FT-847, FT-1000MP, FT-990 …),
    obsługiwane przez oldcat.py. Tylko podstawowe sterowanie.

Każdy profil ma:
  name, protocol, family, ids (CAT ID dla autodetekcji), baud, bands, modes, caps,
  cmd (formaty różniące się między modelami), channels, fmax, mem (format pamięci),
  status ("sprzęt" – sprawdzony na radiu, "instrukcja" – wg instrukcji CAT, "przybliżony"),
  limits – lista ograniczeń pokazywana w programie.
Wartości "cmd" można nadpisać w settings.json (klucz "cat_overrides").
"""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
try:
    with open(os.path.join(_HERE, "defs", "cmdsets.json"), encoding="utf-8") as _f:
        _CMDSETS = json.load(_f)
except OSError:
    _CMDSETS = {"cmds": {}, "source": {}}

# Długości poleceń (zapis, odczyt, odpowiedź; bez ';', -1 = zmienna) spisane z tabel instrukcji CAT.
# Wzorzec dla katalogu funkcji, symulatora i testów.
try:
    with open(os.path.join(_HERE, "defs", "formats.json"), encoding="utf-8") as _f:
        FORMATS = json.load(_f)
except OSError:
    FORMATS = {}


def format_ok(model, cmd, kind):
    """Czy polecenie (bez ';') ma długość z instrukcji. kind: 0 zapis, 1 odczyt, 2 odpowiedź. Brak danych = tak."""
    f = FORMATS.get(model, {}).get(cmd[:2])
    if f is None:
        return True
    return len(cmd) in f[kind] or -1 in f[kind]


# Kody trybów MD0x wspólne dla rodziny (CAT "new style")
MODE_CODES = {
    "1": "LSB", "2": "USB", "3": "CW-U", "4": "FM", "5": "AM",
    "6": "RTTY-L", "7": "CW-L", "8": "DATA-L", "9": "RTTY-U",
    "A": "DATA-FM", "B": "FM-N", "C": "DATA-U", "D": "AM-N",
    "E": "PSK", "F": "DATA-FM-N",
}
MODE_TO_CODE = {v: k for k, v in MODE_CODES.items()}

# Pasma: nazwa, dolna, górna granica [Hz], domyślna częstotliwość, kod BS
HF_BANDS = [
    ("160", 1_800_000, 2_000_000, 1_840_000, "00"),
    ("80", 3_500_000, 4_000_000, 3_700_000, "01"),
    ("60", 5_250_000, 5_450_000, 5_357_000, "02"),
    ("40", 7_000_000, 7_300_000, 7_100_000, "03"),
    ("30", 10_100_000, 10_150_000, 10_120_000, "04"),
    ("20", 14_000_000, 14_350_000, 14_200_000, "05"),
    ("17", 18_068_000, 18_168_000, 18_120_000, "06"),
    ("15", 21_000_000, 21_450_000, 21_200_000, "07"),
    ("12", 24_890_000, 24_990_000, 24_940_000, "08"),
    ("10", 28_000_000, 29_700_000, 28_500_000, "09"),
    ("6", 50_000_000, 54_000_000, 50_150_000, "10"),
]
BAND_4M = ("4", 69_900_000, 70_500_000, 70_200_000, None)
BAND_2M = ("2", 144_000_000, 146_000_000, 145_500_000, "15")
BAND_70CM = ("70cm", 430_000_000, 440_000_000, 433_500_000, "16")


def _nobs(bands, *names):
    """Pasma bez kodu BS (strojenie przez FA) – dla podanych nazw lub wszystkich."""
    return [(b[0], b[1], b[2], b[3], None) if (not names or b[0] in names) else b for b in bands]


HF_NO60 = [b for b in HF_BANDS if b[0] != "60"]
HF_ONLY = [b for b in HF_BANDS if b[0] != "6"]
HF_ONLY_NO60 = [b for b in HF_ONLY if b[0] != "60"]

# Częstotliwości FT8 / FT4 (dial) dla skoku z przycisków pasm, gdy WSJT-X jest w FT8/FT4
FT8_DIAL = {"160": 1_840_000, "80": 3_573_000, "60": 5_357_000, "40": 7_074_000,
            "30": 10_136_000, "20": 14_074_000, "17": 18_100_000, "15": 21_074_000,
            "12": 24_915_000, "10": 28_074_000, "6": 50_313_000, "4": 70_154_000,
            "2": 144_174_000, "1.25": 222_065_000, "70cm": 432_174_000, "23cm": 1_296_174_000, "13cm": 2_320_174_000}
FT4_DIAL = {"80": 3_575_000, "40": 7_047_500, "30": 10_140_000, "20": 14_080_000,
            "17": 18_104_000, "15": 21_140_000, "12": 24_919_000, "10": 28_180_000,
            "6": 50_318_000, "2": 144_170_000}

# Wspólne formaty poleceń (rodzina FTDX10/FT-991/FT-891)
COMMON_CMD = {
    "proc_off": "1", "proc_on": "2",      # PR0x: 1=OFF 2=ON (FT-891: 0/1)
    "width_prefix": "SH0",                # FT-991: SH0nn, FTDX10: SH00nn, FT-891: SH01nn (1 = WIDTH wł.)
    "shift_prefix": "IS0",                # FT-991: IS0+0000, FTDX10: IS00+0000, FT-891: IS01+0000
    "contour_prefix": "CO00",             # CO00 0000/0001
    "contour_digits": 4,                  # FTDX3000/FT-2000: CO00 00/01
    "split": "ST",                        # ST0/ST1 (FTDX10, FT-891); FT-991: FT2/FT3
    "zi": "ZI;",                          # FTDX10: ZI0;
    "rit": "RT",                          # FT-891: CF0x0, FT-710: CF000x x000
    "rf_max": 255,                        # FT-891: RF GAIN 0-30
    "shift_max": 1200,
    "has_dt": True,                       # zegar (DT)
    "has_mt": True,                       # MT - zapis kanału z nazwą
    "has_vdd": True,
    "fa_digits": 9,                       # FT-2000/FTDX3000/5000/9000/950/1200/450: 8 cyfr
    "mem_digits": 3,                      # FTX-1: 5 cyfr
    "meter_digits": 3,
    # poniższe różnią się między modelami; wartości wg instrukcji FTDX10/FT-991A
    "proc_read": "PR0;", "proc_set": "PR0%s;",
    "split_on": "", "split_off": "",      # puste = FT3/FT2 albo ST1/ST0 wg "split"
    "atu_set": "AC00%d;",
    "notch_read": "BP00;",                # FTDX9000: BP0; z częstotliwością w tym samym poleceniu
    "contour_on": 1,
    "a_to_b": "AB;",
    "agc": {"OFF": "0", "FAST": "1", "MID": "2", "SLOW": "3", "AUTO": "4"},
    "mic_max": 100, "sql_max": 100, "width_max": 23, "nr_max": 15,
    "lock47": False,                      # LK/FS odpowiada stanem obu VFO (4-7)
    "mem_tone": True,                     # MW zapisuje numer tonu (rodzina mw8)
    "mem_tone_read": True,                # MR podaje numer tonu
    "mem_write": True,
    "atu_tune": "",                       # puste = atu_set z parametrem 2
    # odmienności FTX-1
    "pc_head": False, "nb_by_level": False, "pa_by_band": False, "mc_vfo": False, "ct_map": None,
}

PROFILES = {
    "FTDX10": {
        "name": "Yaesu FTDX10", "ids": ["0761"], "baud": 38400,
        "bands": HF_BANDS + [BAND_4M],
        "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "AM-N", "FM", "FM-N",
                  "RTTY-L", "RTTY-U", "DATA-L", "DATA-U", "DATA-FM", "DATA-FM-N", "PSK"],
        "max_power": 100, "min_power": 5,
        "caps": {"fine": True, "txw": True, "zin": True, "qmb": True, "split": True,
                 "atu": True, "contour": True, "dnf": True, "dnr": True, "nb": True,
                 "notch": True, "vox": True, "lock": True, "ipo": ["IPO", "AMP1", "AMP2"],
                 "att": ["OFF", "6dB", "12dB", "18dB"], "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"],
                 "roofing": True, "power_onoff": True, "agc": ["OFF", "FAST", "MID", "SLOW", "AUTO"]},
        "cmd": dict(COMMON_CMD, width_prefix="SH00", shift_prefix="IS00", zi="ZI0;"),
        "channels": ["%03d" % i for i in range(1, 100)] + ["P%d%s" % (i, s) for i in range(1, 10) for s in "LU"],
        "fmax": 75_000_000, "mem": "mt_full",
        "family": "FTDX10", "status": "instrukcja",
    },
    "FT-991A": {
        "name": "Yaesu FT-991A", "ids": ["0670"], "baud": 38400,
        "bands": HF_BANDS + [BAND_2M, BAND_70CM],
        "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "AM-N", "FM", "FM-N",
                  "RTTY-L", "RTTY-U", "DATA-L", "DATA-U", "DATA-FM", "C4FM"],
        "max_power": 100, "min_power": 5,
        "caps": {"fine": False, "txw": False, "zin": True, "qmb": True, "split": True,
                 "atu": True, "contour": True, "dnf": True, "dnr": True, "nb": True,
                 "notch": True, "vox": True, "lock": True, "ipo": ["IPO", "AMP1", "AMP2"],
                 "att": ["OFF", "ON"], "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"],
                 "roofing": False, "power_onoff": True, "agc": ["OFF", "FAST", "MID", "SLOW", "AUTO"]},
        "cmd": dict(COMMON_CMD, split="FT"),
        "mode_override": {"E": "C4FM"},
        "channels": ["%03d" % i for i in range(1, 118)],
        "fmax": 470_000_000, "dcs": True, "mem": "mt_full",
        "family": "FT-991", "status": "instrukcja",
    },
    "FT-991": {
        "name": "Yaesu FT-991", "ids": ["0570"], "baud": 38400,
        "bands": HF_BANDS + [BAND_2M, BAND_70CM],
        "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "AM-N", "FM", "FM-N",
                  "RTTY-L", "RTTY-U", "DATA-L", "DATA-U", "DATA-FM", "C4FM"],
        "max_power": 100, "min_power": 5,
        "caps": {"fine": False, "txw": False, "zin": True, "qmb": True, "split": True,
                 "atu": True, "contour": True, "dnf": True, "dnr": True, "nb": True,
                 "notch": True, "vox": True, "lock": True, "ipo": ["IPO", "AMP1", "AMP2"],
                 "att": ["OFF", "ON"], "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"],
                 "roofing": False, "power_onoff": True, "agc": ["OFF", "FAST", "MID", "SLOW", "AUTO"]},
        "cmd": dict(COMMON_CMD, split="FT", has_mt=False, shift_max=1000),
        "mode_override": {"E": "C4FM"},
        "channels": ["%03d" % i for i in range(1, 118)],
        "fmax": 470_000_000, "dcs": True, "tone2": True, "mem": "mt_full",
        "family": "FT-991", "status": "instrukcja",
    },
    "FT-891": {
        "name": "Yaesu FT-891", "ids": ["0650", "0135"], "baud": 38400,
        "bands": list(HF_BANDS),
        "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "AM-N", "FM", "FM-N",
                  "RTTY-L", "RTTY-U", "DATA-L", "DATA-U"],
        "max_power": 100, "min_power": 5,
        "caps": {"fine": False, "txw": True, "zin": True, "qmb": True, "split": True,
                 # FT-891 nie ma wbudowanego ATU - AC steruje zewnętrznym FC-50
                 "atu": True, "contour": True, "dnf": True, "dnr": True, "nb": True,
                 "notch": True, "vox": True, "lock": True, "ipo": ["IPO", "AMP"],
                 "att": ["OFF", "ON"], "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"],
                 "roofing": False, "power_onoff": True, "agc": ["OFF", "FAST", "MID", "SLOW", "AUTO"]},
        "cmd": dict(COMMON_CMD, proc_on="1", proc_off="0", width_prefix="SH01", shift_prefix="IS01",
                    rit="CF", rf_max=30, has_dt=False, has_vdd=False),
        "channels": ["%03d" % i for i in range(1, 100)] + ["P%d%s" % (i, s) for i in range(1, 10) for s in "LU"],
        "fmax": 56_000_000, "dcs": True, "mem": "mt_full",
        "family": "FT-891", "status": "instrukcja",
    },
}

PROFILES["FT-891"]["bands"] = [b if b[0] != "60" else (b[0], b[1], b[2], b[3], None) for b in HF_BANDS]
PROFILES["FT-891"]["caps"]["xit"] = False
for _m in ("FTDX10", "FT-991A", "FT-991"):
    PROFILES[_m]["caps"]["xit"] = True
for _m in list(PROFILES):
    PROFILES[_m]["caps"]["dt"] = PROFILES[_m]["cmd"]["has_dt"]
    PROFILES[_m]["caps"]["mycall"] = _m == "FTDX10"
    PROFILES[_m]["caps"]["mt"] = PROFILES[_m]["cmd"]["has_mt"]
    PROFILES[_m]["caps"]["rf_max"] = PROFILES[_m]["cmd"]["rf_max"]
    PROFILES[_m]["caps"]["shift_max"] = PROFILES[_m]["cmd"]["shift_max"]
    if not PROFILES[_m]["cmd"]["has_vdd"]:
        PROFILES[_m]["caps"]["meters"] = [x for x in PROFILES[_m]["caps"]["meters"] if x != "VDD"]
PROFILES["FTDX10"]["meter_digits"] = 6
for _m in ("FT-991A", "FT-991"):              # menu 139/140: 5-50 W
    PROFILES[_m]["band_power"] = {"2": 50, "70cm": 50}
PROFILES["FTDX10"]["cmd"]["meter_digits"] = 6

# ====================================================================================
# Pozostałe modele z protokołem ASCII
# ====================================================================================
MODES_2000 = ["LSB", "USB", "CW-U", "CW-L", "AM", "AM-N", "FM", "FM-N",
              "RTTY-L", "RTTY-U", "DATA-L", "DATA-U", "DATA-FM"]
MODES_DX10 = PROFILES["FTDX10"]["modes"]
PMS = ["P%d%s" % (i, s) for i in range(1, 10) for s in "LU"]
CH99_PMS = ["%03d" % i for i in range(1, 100)] + PMS
CH117 = ["%03d" % i for i in range(1, 118)]
CMD_2000 = dict(COMMON_CMD, split="FT", fa_digits=8, contour_digits=2, has_dt=False, has_mt=False, zi="ZI;", shift_max=1000,
                sql_max=255, mic_max=255, proc_read="PR;", proc_set="PR%s;", proc_on="1", proc_off="0")
# FTDX1200/3000: nowsze formaty procesora i blokady; numeru tonu nie ma w zapisie pamięci
CMD_3000 = dict(CMD_2000, proc_read="PR0;", proc_set="PR0%s;", proc_on="2", proc_off="1", mic_max=100, width_max=25,
                lock47=True, mem_tone=False)
CMD_450 = dict(CMD_2000, split_on="FT1;", split_off="FT0;", a_to_b="VV;", nr_max=11, width_max=31,
               agc={"OFF": "0", "FAST": "1", "SLOW": "2", "AUTO": "4"})
MODES_1200 = [m for m in MODES_2000 if m not in ("AM-N", "DATA-FM")]
MODES_NOAMN = [m for m in MODES_2000 if m != "AM-N"]
# menu radia: prędkość CAT, limit czasu, linia RTS (numery z instrukcji) - do podpowiedzi
CAT_MENU = {"FTDX1200": ("039", "041"), "FTDX3000": ("038", "040"), "FTDX5000": ("032", "034"), "FT-950": ("026", "028"),
            "FT-2000": ("", "030"), "FTDX9000": ("034", "036"), "FT-450D": ("CATRATE", "CAT RTS"), "FT-450": ("CATRATE", "CAT RTS"),
            "FT-991A": ("031", "033"), "FT-991": ("031", "033"), "FT-891": ("05-06", "05-08")}


def _base_caps():
    return {"fine": False, "txw": False, "zin": False, "qmb": True, "split": True, "atu": True,
            "contour": True, "dnf": True, "dnr": True, "nb": True, "notch": True, "vox": True, "lock": True,
            "ipo": ["IPO", "AMP1", "AMP2"], "att": ["OFF", "6dB", "12dB", "18dB"],
            "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD"], "roofing": False, "power_onoff": True,
            "agc": ["OFF", "FAST", "MID", "SLOW", "AUTO"], "xit": True}


def _new(model, name, ids, bands, modes, cmd, channels, fmax, family, status, mem, limits,
         max_power=100, min_power=5, caps=None, **extra):
    c = _base_caps()
    c.update(caps or {})
    p = {"name": name, "ids": ids, "baud": extra.pop("baud", 38400), "bands": bands, "modes": modes,
         "max_power": max_power, "min_power": min_power, "caps": c, "cmd": cmd, "channels": channels,
         "fmax": fmax, "family": family, "status": status, "mem": mem, "limits": limits}
    p.update(extra)
    PROFILES[model] = p


L_HAMLIB = "Zestaw poleceń wg hamlib (brak instrukcji CAT w programie) – nieobsługiwane polecenia program wyłączy sam po połączeniu."
L_NOMENU = "Brak tabeli menu EX – edytor menu niedostępny (pojedyncze EX można wysłać z terminala CAT)."
L_NOHW = "Nie testowane na prawdziwym radiu – sprawdzone tylko na symulatorze wg instrukcji."

_new("FTDX101D", "Yaesu FTDX101D", ["0681"], HF_BANDS + [BAND_4M], MODES_DX10,
     dict(COMMON_CMD, width_prefix="SH00", shift_prefix="IS00", zi="ZI;", lock47=True, meter_digits=6), CH99_PMS,
     75_000_000, "FTDX10", "instrukcja", "mt_full", [L_NOMENU, L_NOHW],
     caps={"fine": True, "txw": True, "zin": True, "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"]})
_new("FTDX101MP", "Yaesu FTDX101MP", ["0682"], HF_BANDS + [BAND_4M], MODES_DX10,
     dict(COMMON_CMD, width_prefix="SH00", shift_prefix="IS00", zi="ZI;", lock47=True, meter_digits=6), CH99_PMS,
     75_000_000, "FTDX10", "instrukcja", "mt_full", [L_NOMENU, L_NOHW], max_power=200,
     caps={"fine": True, "txw": True, "zin": True, "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"]})
_new("FT-710", "Yaesu FT-710", ["0800"], HF_BANDS + [BAND_4M], MODES_DX10,
     dict(COMMON_CMD, width_prefix="SH00", shift_prefix="IS00", zi="ZI0;", rit="CF710", meter_digits=6),
     CH99_PMS, 75_000_000, "FTDX10", "instrukcja", "mw_tag",
     [L_NOMENU, "Zapis pamięci: MW + nazwa przez MT (MT w FT-710 zapisuje tylko nazwę).", L_NOHW],
     caps={"zin": True, "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"]})
_new("FTX-1", "Yaesu FTX-1", ["0840"], _nobs(HF_BANDS + [BAND_2M, BAND_70CM]), MODES_DX10 + ["C4FM"],
     dict(COMMON_CMD, width_prefix="SH00", shift_prefix="IS00", zi="ZI0;", mem_digits=5, meter_digits=6, rit="CF710", split="FT",
          split_on="FT1;", split_off="FT0;", sql_max=255, nr_max=10, atu_tune="AC003;", pc_head=True, nb_by_level=True,
          pa_by_band=True, mc_vfo=True, ct_map={0: 0, 1: 2, 2: 1, 3: 3}, mem_write=False),
     ["%05d" % i for i in range(1, 100)], 470_000_000, "FTDX10", "instrukcja", "mt5",
     ["Wymaga firmware MAIN 1.08 lub nowszego.",
      "Pamięci: odczyt z nazwami. Zapis przez CAT jest wyłączony, bo radio odrzuca polecenie MW.",
      "Moc do 10 W (sam panel) albo do 100 W (z SPA-1) – program rozpoznaje to sam.", L_NOMENU, L_NOHW],
     max_power=100, min_power=1, dcs=True, mode_override={"E": "PSK", "H": "C4FM", "I": "C4FM-VW"},
     caps={"zin": True, "meters": ["S", "PO", "SWR", "ALC", "COMP", "IDD", "VDD"], "att": ["OFF", "ON"]})
_new("FTDX3000", "Yaesu FTDX3000", ["0462", "0460"], _nobs(HF_BANDS, "60"), MODES_2000, dict(CMD_3000), CH117,
     60_000_000, "FT-2000", "instrukcja", "mw8", [L_NOMENU, L_NOHW])
_new("FTDX1200", "Yaesu FTDX1200", ["0583", "0582"], _nobs(HF_BANDS, "60"), MODES_1200, dict(CMD_3000, has_dt=True, mem_tone_read=False), CH117,
     56_000_000, "FT-2000", "instrukcja", "mw8", [L_NOMENU, L_NOHW], caps={"txw": True, "zin": True})
_new("FT-950", "Yaesu FT-950", ["0310"], _nobs(HF_BANDS, "60"), MODES_2000, dict(CMD_2000, width_max=13), CH117,
     56_000_000, "FT-2000", "instrukcja", "mw8", [L_NOMENU, L_NOHW], caps={"txw": True})
_new("FT-2000", "Yaesu FT-2000 / FT-2000D", ["0251", "0252"], HF_BANDS, MODES_NOAMN, dict(CMD_2000, width_max=31),
     CH117, 60_000_000, "FT-2000", "instrukcja", "mw8", [L_NOMENU, L_NOHW], max_power=100, caps={"txw": True})
_new("FTDX5000", "Yaesu FTDX5000", ["0362"], HF_BANDS, MODES_NOAMN, dict(CMD_2000, width_max=25, lock47=True), CH117,
     60_000_000, "FT-2000", "instrukcja", "mw8", [L_NOMENU, L_NOHW], max_power=200,
     caps={"txw": True, "ipo": ["IPO1", "AMP1", "AMP2", "IPO2"]})
_new("FTDX9000", "Yaesu FTDX9000 (D/MP/Contest)", ["0101", "0102", "0103"], _nobs(HF_BANDS, "60"), MODES_2000,
     dict(CMD_2000, width_max=31, split_on="FT1;", split_off="FT0;", atu_set="AC%d;", notch_read="BP0;"), CH117, 60_000_000, "FT-2000", "instrukcja", "mw8",
     ["Pod-odbiornik (VFO-B) obsługiwany tylko jako drugi VFO.", L_NOMENU, L_NOHW], max_power=200,
     caps={"power_onoff": False, "ipo": ["IPO", "AMP"]})
_new("FT-450D", "Yaesu FT-450D", ["0244"], _nobs(HF_BANDS, "60"),
     ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "FM-N", "RTTY-L", "RTTY-U", "DATA-L", "DATA-U"],
     dict(CMD_450), ["%03d" % i for i in range(1, 505)], 56_000_000, "FT-450", "instrukcja", "mw8",
     ["Brak PROC, auto-notch (BC), XIT i wyboru anteny przez CAT.", "Kanały 501-504 to P1L, P1U, P2L i P2U.", L_NOMENU, L_NOHW],
     caps={"dnf": False, "xit": False, "ipo": ["IPO", "AMP"], "att": ["OFF", "ON"], "txw": True, "proc": False,
           "agc": ["OFF", "FAST", "SLOW", "AUTO"], "meters": ["S", "PO", "SWR", "ALC"]})
_new("FT-450", "Yaesu FT-450", ["0241"], _nobs(HF_BANDS, "60"),
     ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "FM-N", "RTTY-L", "RTTY-U", "DATA-L", "DATA-U"],
     dict(CMD_450), ["%03d" % i for i in range(1, 505)], 56_000_000, "FT-450", "przybliżony", "mw8",
     ["Formaty poleceń wg instrukcji FT-450D.", "Brak PROC, auto-notch (BC), XIT i wyboru anteny przez CAT.", "Kanały 501-504 to P1L, P1U, P2L i P2U.", L_NOMENU, L_NOHW],
     caps={"dnf": False, "xit": False, "ipo": ["IPO", "AMP"], "att": ["OFF", "ON"], "txw": True, "proc": False,
           "agc": ["OFF", "FAST", "SLOW", "AUTO"], "meters": ["S", "PO", "SWR", "ALC"]})

for _m, _p in PROFILES.items():
    _p.setdefault("protocol", "new")
    _p.setdefault("limits", [])
    _p["cmdset"] = sorted(_CMDSETS["cmds"].get(_m, []))
    _p["cmdset_source"] = _CMDSETS["source"].get(_m, "")
    _p.setdefault("meter_digits", _p["cmd"].get("meter_digits", 3))
    if _p["cmd"]["fa_digits"] == 8:
        _p["tone2"] = True                          # CN0nn: dwie cyfry numeru tonu
        _p["rs232"] = True                          # gniazdo RS-232, bez własnego USB
    if _m in CAT_MENU:
        _p["cat_menu"] = CAT_MENU[_m][0]
        _p["rts_menu"] = CAT_MENU[_m][1]
    _p["caps"]["mic_max"], _p["caps"]["sql_max"] = _p["cmd"]["mic_max"], _p["cmd"]["sql_max"]
    _p["caps"]["width_max"], _p["caps"]["nr_max"] = _p["cmd"]["width_max"], _p["cmd"]["nr_max"]

# ====================================================================================
# Modele z protokołem binarnym (5 bajtów) – szczegóły w oldcat.py
# ====================================================================================
OLD_LIMITS = ["Protokół binarny (stary CAT): tylko częstotliwość, tryb, PTT, VFO A/B, SPLIT"
              " i to, co ma dany model – bez menu, poziomów i pamięci przez CAT.",
              "Model trzeba wybrać ręcznie – stare radia nie odpowiadają na zapytanie ID.",
              "Pamięci programuj przez eksport CSV do CHIRP (zakładka Przemienniki).", L_NOHW]

OLD_MODELS = {
    # model: name, bands, modes, baud, fmax, extra caps, extra limits
    "FT-817": ("Yaesu FT-817 / FT-817ND", HF_NO60 + [BAND_2M, BAND_70CM], 4800, 470_000_000, 5),
    "FT-818": ("Yaesu FT-818ND", HF_BANDS + [BAND_2M, BAND_70CM], 4800, 470_000_000, 6),
    "FT-857": ("Yaesu FT-857 / FT-857D", HF_BANDS + [BAND_2M, BAND_70CM], 4800, 470_000_000, 100),
    "FT-897": ("Yaesu FT-897 / FT-897D", HF_BANDS + [BAND_2M, BAND_70CM], 4800, 470_000_000, 100),
    "FT-847": ("Yaesu FT-847", HF_NO60 + [BAND_2M, BAND_70CM], 57600, 470_000_000, 100),
    "FT-100D": ("Yaesu FT-100 / FT-100D", HF_NO60 + [BAND_2M, BAND_70CM], 4800, 470_000_000, 100),
    "FT-920": ("Yaesu FT-920", HF_NO60, 4800, 56_000_000, 100),
    "FT-1000MP": ("Yaesu FT-1000MP / MARK-V / Field", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-1000D": ("Yaesu FT-1000D", HF_ONLY_NO60, 4800, 30_000_000, 200),
    "FT-990": ("Yaesu FT-990", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-900": ("Yaesu FT-900", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-890": ("Yaesu FT-890", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-840": ("Yaesu FT-840", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-747GX": ("Yaesu FT-747GX", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-757GXII": ("Yaesu FT-757GXII (i FT-757GX)", HF_ONLY_NO60, 4800, 30_000_000, 100),
    "FT-767GX": ("Yaesu FT-767GX", HF_ONLY_NO60 + [("6", 50_000_000, 54_000_000, 50_150_000, None), BAND_2M, BAND_70CM],
                 4800, 470_000_000, 100),
    "FT-736R": ("Yaesu FT-736R", [BAND_2M, BAND_70CM], 4800, 450_000_000, 25),
}


# modele, których tabele poleceń i danych sprawdzono z rozdziałem CAT instrukcji obsługi
OLD_MANUAL = {"FT-817", "FT-818", "FT-857", "FT-897", "FT-847", "FT-100D", "FT-920", "FT-1000MP", "FT-990", "FT-900", "FT-890", "FT-840",
              "FT-747GX", "FT-757GXII", "FT-767GX"}


def _register_old():
    from . import oldcat_defs as od  # tabele kodów
    for m, (name, bands, baud, fmax, pmax) in OLD_MODELS.items():
        d = od.DEFS[m]
        caps = {k: False for k in _base_caps()}
        caps.update({"ipo": [], "att": [], "agc": [], "meters": d.get("meters", ["S"]),
                     "split": "split_on" in d["cmds"], "lock": "lock_on" in d["cmds"],
                     "atu": "tuner_on" in d["cmds"], "atu_tune": "tuner_tune" in d["cmds"],
                     "power_onoff": "power_on" in d["cmds"], "rit": "clar_on" in d["cmds"],
                     "swap": "vfo_toggle" in d["cmds"] or "vfo_a" in d["cmds"],
                     "a_to_b": "a_to_b" in d["cmds"], "rpt": "rpt_minus" in d["cmds"],
                     "tone": "ctcss_tone" in d["cmds"], "xit": False, "qmb": False,
                     "ptt": "ptt_on" in d["cmds"], "read_back": bool(d.get("read")), "rf_max": 0, "shift_max": 0,
                     "meter_tx": d.get("smeter") == "e7", "meter_vdd": False, "mem_read": False, "mem_write": False,
                     "menu": False, "dt": False, "mt": False, "fm_panel": "rpt_minus" in d["cmds"], "band_updown": False, "catalog": False, "clock_tab": False})
        PROFILES[m] = {"name": name, "ids": [], "baud": baud, "bands": _nobs(bands), "modes": d["modes"],
                       "max_power": pmax, "min_power": 0, "caps": caps, "cmd": dict(COMMON_CMD),
                       "channels": [], "fmax": fmax, "protocol": "old", "family": d["family"],
                       "status": "instrukcja" if m in OLD_MANUAL else "przybliżony", "mem": None, "dcs": "tone_dcs" in d["cmds"],
                       "limits": OLD_LIMITS + d.get("limits", []), "cmdset": [],
                       "cmdset_source": "tabela kodów binarnych (instrukcja obsługi / hamlib)", "meter_digits": 3,
                       "stopbits": d.get("stopbits", 2)}


_register_old()

from . import rigs_ik  # noqa: E402  Icom i Kenwood
for _p in PROFILES.values():
    _p.setdefault("vendor", "Yaesu")
    _p["caps"].setdefault("ptt", True)
    _p["caps"].setdefault("vfo_b", True)
    _p["caps"].setdefault("mem_ch", _p["protocol"] == "new")
YAESU = list(PROFILES)
PROFILES.update(rigs_ik.PROFILES)

ID_TO_MODEL = {i: k for k, p in PROFILES.items() for i in p["ids"]}
BAUD_CANDIDATES = [38400, 4800, 9600, 19200, 115200]

# Kolejność na liście w ustawieniach
MODEL_ORDER = ["FTX-1", "FTDX101MP", "FTDX101D", "FTDX10", "FT-710", "FT-991A", "FT-991", "FT-891",
               "FTDX9000", "FTDX5000", "FTDX3000", "FT-2000", "FTDX1200", "FT-950", "FT-450D", "FT-450",
               "FT-818", "FT-817", "FT-857", "FT-897", "FT-847", "FT-100D", "FT-920", "FT-1000MP", "FT-1000D",
               "FT-990", "FT-900", "FT-890", "FT-840", "FT-747GX", "FT-757GXII", "FT-767GX", "FT-736R"] + rigs_ik.ICOM_ORDER + rigs_ik.KEN_ORDER
assert set(MODEL_ORDER) == set(PROFILES), set(PROFILES) ^ set(MODEL_ORDER)


def model_list():
    """Lista modeli dla ustawień i aplikacji."""
    return [{"model": m, "name": PROFILES[m]["name"], "vendor": PROFILES[m]["vendor"], "protocol": PROFILES[m]["protocol"],
             "status": PROFILES[m]["status"], "baud": PROFILES[m]["baud"]} for m in MODEL_ORDER]


def public_profile(model, p):
    """Profil wysyłany do panelu i telefonu."""
    if not p:
        return None
    return {"model": model, "name": p["name"], "vendor": p.get("vendor", "Yaesu"), "modes": p["modes"],
            "bands": [{"name": b[0], "lo": b[1], "hi": b[2]} for b in p["bands"]],
            "caps": p["caps"], "max_power": p["max_power"], "min_power": p["min_power"],
            "channels": p["channels"], "fmax": p.get("fmax"), "fmin": p.get("fmin", 30_000), "dcs": bool(p.get("dcs")),
            "protocol": p.get("protocol", "new"), "status": p.get("status"), "limits": p.get("limits", []),
            "band_power": p.get("band_power", {}),
            "family": p.get("family"), "mem": p.get("mem"), "cmdset_source": p.get("cmdset_source", ""),
            "unsupported": sorted(p.get("unsupported", []))}


def has_cmd(profile, c):
    """Czy model ma polecenie CAT (2 litery). Pusty zestaw = brak informacji = tak."""
    cs = profile.get("cmdset")
    return (not cs) or c in cs


def can_tx(model):
    """Czy to nadajnik (odbiorniki komunikacyjne nie mają PTT w żadnej postaci)."""
    p = PROFILES.get(model) or {}
    return p.get("protocol") in ("new", "old") or bool(p.get("band_power"))


def mode_name(profile, code):
    ov = profile.get("mode_override", {})
    return ov.get(code) or MODE_CODES.get(code, "?")


def mode_code(profile, name):
    for c, n in profile.get("mode_override", {}).items():
        if n == name:
            return c
    return MODE_TO_CODE.get(name)


def band_of(profile, hz):
    for b in profile["bands"]:
        if b[1] <= hz <= b[2]:
            return b[0]
    return None


def band_entry(profile, name):
    for b in profile["bands"]:
        if b[0] == name:
            return b
    return None


def default_sideband(hz):
    return "LSB" if hz < 10_000_000 else "USB"


# --- Przeliczanie surowych odczytów 0-255 na jednostki (przybliżenie) ---

def _interp(table, x):
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in zip(table, table[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


# S-metr: 0 = S0, ~130 = S9, 255 = S9+60 (wartość w dBm względnym: S-jednostki)
S_TABLE = [(0, 0), (15, 1), (30, 2), (45, 3), (60, 4), (75, 5), (90, 6), (105, 7), (118, 8), (130, 9),
           (150, 9 + 10 / 6), (172, 9 + 20 / 6), (192, 9 + 30 / 6), (212, 9 + 40 / 6), (233, 9 + 50 / 6), (255, 19)]
PO_TABLE = [(0, 0), (35, 5), (60, 10), (95, 25), (120, 40), (140, 50), (160, 70), (182, 90), (195, 100), (255, 150)]
SWR_TABLE = [(0, 1.0), (26, 1.2), (48, 1.5), (80, 2.0), (120, 3.0), (160, 5.0), (255, 10.0)]


def s_units(raw):
    return _interp(S_TABLE, raw)


def s_text(raw):
    s = s_units(raw)
    if s <= 9:
        return "S%d" % round(s)
    return "S9+%d" % round((s - 9) * 6)


def po_watts(raw, maxp=100):
    return _interp(PO_TABLE, raw) * maxp / 100.0


def swr_value(raw):
    return _interp(SWR_TABLE, raw)


def idd_amps(raw):
    return raw / 255.0 * 25.0


def vdd_volts(raw):
    return raw / 255.0 * 17.0
