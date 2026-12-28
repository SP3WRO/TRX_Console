"""Tabele poleceń starego, binarnego CAT Yaesu (5 bajtów na polecenie).

Źródła: rozdziały CAT instrukcji obsługi (rigpix.com) i – dla potwierdzenia kodów –
dane o protokole zebrane w projekcie hamlib. Kod jest napisany od nowa; tu są tylko fakty
o protokole (kody operacji i układ danych).

Rodziny:
  "817"  – kod operacji w 5. bajcie, częstotliwość BCD od najstarszej cyfry, jednostka 10 Hz
           (FT-817/818/857/897, FT-847, FT-736R)
  "1000" – P4 P3 P2 P1 OPCODE, częstotliwość BCD od najmłodszej cyfry, jednostka 10 Hz
           (FT-1000MP/1000D/990/920/900/890/840/747GX/757GX/767GX, FT-100)

Klucze "read": polecenie odczytu, długość odpowiedzi, położenie częstotliwości i trybu.
"freq_dec": bcd_be_10 | bin_be_10 | bin_be (Hz) | bin_be_mp (×10/16) | bin_be_125 (×1.25) | bcd_le_10 | bcd_be_1 (Hz)
"rev" – bajty przychodzą od końca; "every" – najmniejszy odstęp między odczytami (s); "opt" – brak odpowiedzi nie jest błędem.
"flags": polecenie, długość i położenie bitów stanu (nadawanie, SPLIT, blokada, skrzynka) – z tabel „Status Flags” instrukcji.
"meter": polecenie, długość odpowiedzi, bajt S-metra i skala (wartość -> dB względem S9).
"""


def B(*x):
    return bytes(x)


M817 = {"LSB": 0x00, "USB": 0x01, "CW-U": 0x02, "CW-L": 0x03, "AM": 0x04, "FM": 0x08, "FM-N": 0x88,
        "DATA-U": 0x0A, "PKT": 0x0C}
R817 = {0x00: "LSB", 0x01: "USB", 0x02: "CW-U", 0x03: "CW-L", 0x04: "AM", 0x06: "FM", 0x08: "FM",
        0x88: "FM-N", 0x82: "CW-U", 0x83: "CW-L", 0x84: "AM", 0x0A: "DATA-U", 0x0C: "PKT"}

C817 = {
    "lock_on": B(0, 0, 0, 0, 0x00), "lock_off": B(0, 0, 0, 0, 0x80),
    "ptt_on": B(0, 0, 0, 0, 0x08), "ptt_off": B(0, 0, 0, 0, 0x88),
    "clar_on": B(0, 0, 0, 0, 0x05), "clar_off": B(0, 0, 0, 0, 0x85),
    "vfo_toggle": B(0, 0, 0, 0, 0x81),
    "split_on": B(0, 0, 0, 0, 0x02), "split_off": B(0, 0, 0, 0, 0x82),
    "rpt_minus": B(0x09, 0, 0, 0, 0x09), "rpt_plus": B(0x49, 0, 0, 0, 0x09), "rpt_simplex": B(0x89, 0, 0, 0, 0x09),
    "rpt_offset": 0xF9,                                    # + BCD offsetu /10 Hz
    "tone_dcs": B(0x0A, 0, 0, 0, 0x0A), "tone_tsql": B(0x2A, 0, 0, 0, 0x0A),
    "tone_enc": B(0x4A, 0, 0, 0, 0x0A), "tone_off": B(0x8A, 0, 0, 0, 0x0A),
    "ctcss_tone": 0x0B,                                    # P1P2 = BCD tonu ×10 (88.5 -> 08 85)
    "dcs_code": 0x0C,
    "read_rx": B(0, 0, 0, 0, 0xE7), "read_tx": B(0, 0, 0, 0, 0xF7),
}

DEFS = {
    "FT-817": {"family": "817", "freq_op": 0x01, "freq_enc": "bcd_be_10",
               "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "FM-N", "DATA-U", "PKT"], "mode_set": M817,
               "mode_op": 0x07, "cmds": dict(C817, power_on=B(0, 0, 0, 0, 0x0F), power_off=B(0, 0, 0, 0, 0x8F)),
               "wake": B(0xFF, 0xFF, 0xFF, 0xFF, 0xFF),
               "read": {"cmd": B(0, 0, 0, 0, 0x03), "len": 5, "freq_off": 0, "freq_dec": "bcd_be_10",
                        "mode_off": 4, "mode_map": R817},
               "smeter": "e7", "meters": ["S"], "stopbits": 2,
               "limits": ["Pamięci tylko przez klonowanie (CHIRP); CAT ich nie obsługuje."]},
}
DEFS["FT-818"] = dict(DEFS["FT-817"])
DEFS["FT-857"] = dict(DEFS["FT-817"], limits=["Pamięci tylko przez klonowanie (CHIRP)."])
DEFS["FT-897"] = dict(DEFS["FT-857"])

TONES39 = (67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8, 118.8, 123.0, 127.3,
           131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 162.2, 167.9, 173.8, 179.9, 186.2, 192.8, 203.5, 210.7, 218.1, 225.7, 233.6, 241.8, 250.3)
# FT-847: kody tonów z tabeli „CTCSS Tone Data”
T847 = dict(zip(TONES39, (0x3F, 0x39, 0x1F, 0x3E, 0x0F, 0x3D, 0x1E, 0x3C, 0x0E, 0x3B, 0x1D, 0x3A, 0x0D, 0x1C, 0x0C, 0x1B, 0x0B, 0x1A, 0x0A,
                          0x19, 0x09, 0x18, 0x08, 0x17, 0x07, 0x16, 0x06, 0x15, 0x05, 0x14, 0x04, 0x13, 0x03, 0x12, 0x02, 0x11, 0x01,
                          0x10, 0x00)))

DEFS["FT-847"] = {
    "tone_codes": T847,
    "family": "817", "freq_op": 0x01, "freq_enc": "bcd_be_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "FM-N"],
    "mode_set": {"LSB": 0x00, "USB": 0x01, "CW-U": 0x02, "CW-L": 0x03, "AM": 0x04, "FM": 0x08, "FM-N": 0x88},
    "mode_op": 0x07,
    "cmds": {"cat_on": B(0, 0, 0, 0, 0x00), "cat_off": B(0, 0, 0, 0, 0x80),
             "ptt_on": B(0, 0, 0, 0, 0x08), "ptt_off": B(0, 0, 0, 0, 0x88),
             "rpt_minus": B(0x09, 0, 0, 0, 0x09), "rpt_plus": B(0x49, 0, 0, 0, 0x09), "rpt_simplex": B(0x89, 0, 0, 0, 0x09),
             "rpt_offset": 0xF9,
             "tone_dcs": B(0x0A, 0, 0, 0, 0x0A), "tone_tsql": B(0x2A, 0, 0, 0, 0x0A),
             "tone_enc": B(0x4A, 0, 0, 0, 0x0A), "tone_off": B(0x8A, 0, 0, 0, 0x0A),
             "ctcss_tone": 0x0B, "dcs_code": 0x0C, "read_rx": B(0, 0, 0, 0, 0xE7), "read_tx": B(0, 0, 0, 0, 0xF7)},
    "read": {"cmd": B(0, 0, 0, 0, 0x03), "len": 5, "freq_off": 0, "freq_dec": "bcd_be_10", "mode_off": 4,
             "mode_map": R817},
    "smeter": "e7", "meters": ["S"], "stopbits": 2,
    "limits": ["Tryb satelitarny (SAT RX/TX) nieobsługiwany – tylko VFO główne.", "Brak SPLIT przez CAT."],
}

DEFS["FT-736R"] = {
    "family": "817", "freq_op": 0x01, "freq_enc": "bcd_be_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "FM", "FM-N"],
    "mode_set": {"LSB": 0x00, "USB": 0x01, "CW-U": 0x02, "CW-L": 0x82, "FM": 0x08, "FM-N": 0x88},
    "mode_op": 0x07,
    "cmds": {"cat_on": B(0, 0, 0, 0, 0x00), "cat_off": B(0x80, 0x80, 0x80, 0x80, 0x80),
             "ptt_on": B(0, 0, 0, 0, 0x08), "ptt_off": B(0, 0, 0, 0, 0x88),
             "split_on": B(0, 0, 0, 0, 0x0E), "split_off": B(0, 0, 0, 0, 0x8E),
             "rpt_minus": B(0, 0, 0, 0, 0x09), "rpt_plus": B(0, 0, 0, 0, 0x49), "rpt_simplex": B(0, 0, 0, 0, 0x89),
             "rpt_offset": 0xF9, "tone_enc": B(0, 0, 0, 0, 0x4A), "tone_off": B(0, 0, 0, 0, 0x8A)},
    # po włączeniu splitu („full duplex”) odbiór i nadawanie mają własne polecenia
    "duplex": {"fa": 0x1E, "ma": 0x17, "fb": 0x2E, "mb": 0x27},
    "read": None, "meters": [], "stopbits": 2,
    "limits": ["Radio nie odsyła częstotliwości – program pokazuje ostatnio ustawioną.",
               "CW-N (0x82) zamiast CW-L. Pasmo 23 cm (moduł opcjonalny) nieobsługiwane."],
}

# ---------------------------------------------------------------- rodzina "1000" (P4 P3 P2 P1 OP)
def P4(v, op):
    return B(0, 0, 0, v, op)


C1000 = {"split_off": P4(0, 0x01), "split_on": P4(1, 0x01), "vfo_a": P4(0, 0x05), "vfo_b": P4(1, 0x05),
         "ptt_off": P4(0, 0x0F), "ptt_on": P4(1, 0x0F)}
M1000_SET = {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "FM": 6, "RTTY-L": 8, "RTTY-U": 9,
             "DATA-L": 0x0A, "DATA-FM": 0x0B}

def F(cmd, n, **m):
    return {"cmd": cmd, "len": n, "map": m}


# FT-990/1000D: „Flags Byte 1-3”; FT-840/890/900: trzy bajty flag; FT-920: 8 bajtów; FT-1000MP: 5 bajtów (3 flagi + ID)
F990 = F(P4(0, 0xFA), 5, tx=(0, 0x80), split=(0, 0x01), atu_tuning=(0, 0x10), lock=(1, 0x08), atu=(2, 0x40))
F890 = F(P4(0, 0xFA), 5, tx=(2, 0x80), split=(0, 0x04), lock=(0, 0x01), atu=(2, 0x20), atu_tuning=(1, 0x20))
F920 = F(P4(1, 0xFA), 8, tx=(0, 0x80), split=(0, 0x01), lock=(2, 0x08), atu=(2, 0x02), atu_tuning=(0, 0x04))
FMP = F(P4(0, 0xFA), 5, tx=(0, 0x80), split=(0, 0x01), atu_tuning=(0, 0x04), lock=(2, 0x08), atu=(2, 0x02))
CALMP = ((0, -60), (17, -54), (34, -42), (68, -30), (102, -18), (136, -6), (160, 0), (255, 60))
CAL900 = ((0, -54), (0x44, 0), (0x9D, 60))
MMP = {"cmd": P4(0, 0xF7), "len": 5, "off": 0, "cal": CALMP}
M900 = dict(MMP, cal=CAL900)
RPT = {"rpt_simplex": P4(0, 0x84), "rpt_minus": P4(1, 0x84), "rpt_plus": P4(2, 0x84)}

DEFS["FT-1000MP"] = {
    "flags": FMP, "meter": MMP,
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "RTTY-L", "RTTY-U", "DATA-L", "DATA-FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "FM": 6, "RTTY-L": 8, "RTTY-U": 9,
                 "DATA-L": 0x0A, "DATA-FM": 0x0B},
    "mode_op": 0x0C, "freq_b_op": 0x8A,
    "cmds": dict(C1000, **RPT, rpt_offset=0xF9, lock_on=P4(0, 0x04), lock_off=P4(1, 0x04), clar_on=P4(1, 0x09), clar_off=P4(0, 0x09),
                 a_to_b=P4(0, 0x85), tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82)),
    "read": {"cmd": P4(3, 0x10), "len": 32, "b_off": 16, "freq_off": 1, "freq_dec": "bin_be_mp", "mode_off": 7,
             "mode_mask": 0x07, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM", 5: "RTTY-L", 6: "DATA-L"}},
    "meters": ["S"], "stopbits": 2,
    "limits": ["Odczyt trybu przybliżony (bez rozróżnienia CW-L/RTTY-U)."],
}
DEFS["FT-1000D"] = {
    "flags": F990, "meter": MMP,
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM", "RTTY-L", "RTTY-U", "DATA-L", "DATA-FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 6, "RTTY-L": 8, "RTTY-U": 9, "DATA-L": 0x0A,
                 "DATA-FM": 0x0B},
    "mode_op": 0x0C, "freq_b_op": 0x8A,
    "cmds": dict(C1000, lock_off=P4(0, 0x04), lock_on=P4(1, 0x04), clar_on=P4(1, 0x09), clar_off=P4(0, 0x09),
                 a_to_b=P4(0, 0x85), tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82),
                 rpt_offset=0xF9, rpt_simplex=P4(0, 0x84), rpt_minus=P4(1, 0x84), rpt_plus=P4(2, 0x84)),
    "read": {"cmd": P4(2, 0x10), "len": 16, "freq_off": 1, "freq_dec": "bin_be_10", "mode_off": 7,
             "mode_mask": 0x07, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM", 5: "RTTY-L", 6: "DATA-L"}},
    "meters": ["S"], "stopbits": 2, "limits": ["Odczyt trybu przybliżony."],
}
# FT-990 z oprogramowaniem starszym niż 1.3 na każde zapytanie wysyła całe 1508 bajtów (flagi, numer kanału, potem rekordy)
DEFS["FT-990"] = dict(DEFS["FT-1000D"], read={"cmd": P4(2, 0x10), "len": 32, "full": (1508, 4), "freq_off": 1, "freq_dec": "bin_be_10",
                                              "mode_off": 7, "mode_mask": 0x07,
                                              "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM",
                                                           5: "RTTY-L", 6: "DATA-L"}})
DEFS["FT-920"] = {
    "flags": F920, "meter": dict(MMP, cal=((0, -54), (128, 0), (255, 60))),
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "DATA-L", "DATA-U", "DATA-FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "FM": 6, "DATA-L": 8, "DATA-U": 0x0A, "DATA-FM": 0x0B},
    "mode_op": 0x0C, "freq_b_op": 0x8A,
    "cmds": dict(C1000, **RPT, clar_on=P4(1, 0x09), clar_off=P4(0, 0x09), tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82)),
    "read": {"cmd": P4(2, 0x10), "len": 28, "freq_off": 1, "freq_dec": "bin_be", "mode_off": 7,
             "mode_mask": 0x07, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "CW-L", 4: "AM", 5: "FM", 6: "DATA-L",
                                             7: "DATA-U"}},
    "meters": ["S"], "stopbits": 2, "limits": ["Odczyt trybu przybliżony."],
}
_M890 = {"cmd": P4(3, 0x10), "len": 18, "b_off": 9, "freq_off": 1, "freq_dec": "bin_be_10", "mode_off": 6, "mode_mask": 0x07,
         "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM"}}
for _m in ("FT-890", "FT-840", "FT-900"):
    DEFS[_m] = {"family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
                "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
                "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 6}, "mode_op": 0x0C,
                "cmds": dict(C1000, **RPT, rpt_offset=0xF9, lock_on=P4(1, 0x04), lock_off=P4(0, 0x04), clar_on=P4(1, 0x09), clar_off=P4(0, 0x09),
                             a_to_b=P4(0, 0x85), tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82)),
                "flags": F890, "meter": M900,
                "read": dict(_M890), "meters": ["S"], "stopbits": 2,
                "limits": ["Częstotliwość odczytywana z VFO-A."]}

DEFS["FT-100D"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "DATA-U"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "DATA-U": 5, "FM": 6}, "mode_op": 0x0C,
    "cmds": {"ptt_on": P4(1, 0x0F), "ptt_off": P4(0, 0x0F), "vfo_a": P4(0, 0x05), "vfo_b": P4(1, 0x05),
             "split_on": P4(1, 0x01), "split_off": P4(0, 0x01),
             "rpt_simplex": P4(0, 0x84), "rpt_minus": P4(1, 0x84), "rpt_plus": P4(2, 0x84),
             "lock_on": P4(1, 0x04), "lock_off": P4(0, 0x04), "ctcss_tone": 0x90, "dcs_code": 0x91,
             "tone_off": P4(0, 0x92), "tone_enc": P4(1, 0x92), "tone_tsql": P4(2, 0x92), "tone_dcs": P4(3, 0x92)},
    "tone_codes": {t: i for i, t in enumerate(TONES39)}, "dcs_index": True,
    # S-metr FT-100 działa odwrotnie: mniejsza wartość = silniejszy sygnał
    "flags": F(P4(1, 0xFA), 8, tx=(0, 0x80), split=(0, 0x01), lock=(2, 0x08)),
    "meter": {"cmd": P4(0, 0xF7), "len": 9, "off": 3, "cal": ((90, 60), (105, 40), (115, 20), (120, 0), (140, -12), (160, -18), (180, -24), (200, -54))},
    "read": {"cmd": P4(0, 0x10), "len": 32, "freq_off": 1, "freq_dec": "bin_be_125", "mode_off": 5,
             "mode_mask": 0x0F, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "CW-L", 4: "AM", 5: "DATA-U", 6: "FM"}},
    "meters": ["S"], "stopbits": 2, "limits": ["Kabel CAT do FT-100 jest skrosowany („null modem”), inny niż do reszty radiów Yaesu.",
                                              "Wartość przesunięcia przemiennika ustaw w menu radia."]}

DEFS["FT-747GX"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 6}, "mode_op": 0x0C,
    "cmds": dict(C1000, lock_off=P4(0, 0x04), lock_on=P4(1, 0x04), clar_off=P4(0, 0x09), clar_on=P4(1, 0x09)),
    # radio zawsze wysyła 345 bajtów (ok. 0,8 s): flagi, częstotliwość (Hz, 10 cyfr BCD), …, bajt 24 = bity trybu
    "read": {"cmd": P4(0, 0x10), "len": 345, "freq_off": 1, "freq_dec": "bcd_be_1", "mode_off": 24, "mode_mask": 0x1F, "every": 2.5, "opt": True,
             "mode_map": {0x01: "FM", 0x02: "AM", 0x04: "CW-U", 0x08: "USB", 0x10: "LSB"},
             "map": {"tx": (0, 0x20), "split": (0, 0x02), "lock": (0, 0x01), "rit": (0, 0x04)}},
    "meters": [], "stopbits": 2,
    "limits": ["Stan radia program odczytuje co 2–3 s (radio wysyła za każdym razem 345 bajtów)."]}
DEFS["FT-757GXII"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 5}, "mode_op": 0x0C,
    "cmds": {"split_off": P4(0, 0x01), "split_on": P4(1, 0x01), "vfo_a": P4(0, 0x05), "vfo_b": P4(1, 0x05),
             "lock_on": P4(1, 0x04), "lock_off": P4(0, 0x04), "clar_on": P4(1, 0x09), "clar_off": P4(0, 0x09)},
    "read": {"cmd": P4(0, 0x10), "len": 75, "freq_off": 5, "freq_dec": "bcd_le_10", "mode_off": 9, "mode_mask": 0x07, "every": 0.5, "opt": True,
             "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "CW-U", 4: "AM", 5: "FM"},
             "map": {"lock": (0, 0x01), "split": (0, 0x02), "rit": (0, 0x04), "tx": (0, 0x20)}},
    "meter": {"cmd": P4(1, 0x10), "len": 1, "off": 0, "cal": ((0, -54), (8, 0), (15, 60))},
    "meters": ["S"], "stopbits": 2,
    "limits": ["Brak PTT przez CAT – użyj linii RTS/DTR albo VOX.",
               "Pierwsza wersja FT-757GX (bez „II”) nie odsyła danych – wtedy program pokazuje ostatnio ustawioną częstotliwość."]}
DEFS["FT-767GX"] = {
    "family": "767", "freq_op": 0x08, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM", "RTTY-L"],
    "mode_set": {"LSB": 0x10, "USB": 0x11, "CW-U": 0x12, "AM": 0x13, "FM": 0x14, "RTTY-L": 0x15}, "mode_op": 0x0A,
    "cmds": {"cat_on": B(0, 0, 0, 0, 0x00), "cat_off": B(0, 0, 0, 1, 0x00), "ack": B(0, 0, 0, 0, 0x0B),
             "vfo_a": P4(0, 0x09), "vfo_b": P4(1, 0x09), "split_toggle": P4(0x30, 0x0A), "clar_toggle": P4(0x40, 0x0A)},
    # długość odpowiedzi po ACK zależy od polecenia (tabela „Instruction Code Chart”)
    "resp": {0x00: 86, 0x01: 86, 0x08: 5, 0x09: 5, 0x0A: 26, 0x0C: 26, (0x0A, 1): 8},
    "read": {"cmd": P4(0, 0x01), "len": 86, "rev": True, "freq_off": 1, "freq_dec": "bcd_be_10", "mode_off": 6, "mode_mask": 0x07, "every": 0.7,
             "opt": True, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM", 5: "RTTY-L"},
             "map": {"tx": (0, 0x01), "split": (0, 0x08), "rit": (0, 0x40)}},
    "meters": [], "stopbits": 2,
    "limits": ["Każde polecenie wymaga potwierdzenia (echo + ACK) – sterowanie wolniejsze.",
               "Brak PTT przez CAT – użyj linii RTS/DTR albo VOX."]}


# Odstępy: (po każdym bajcie, po całym poleceniu) w ms. Starsze radia gubią polecenia wysłane „jednym ciągiem”.
for _m, _g in {"FT-1000D": (0, 5), "FT-1000MP": (5, 5), "FT-100D": (0, 25), "FT-747GX": (5, 10), "FT-757GXII": (50, 5),
               "FT-767GX": (0, 5), "FT-817": (1, 0), "FT-818": (1, 0), "FT-840": (50, 5), "FT-847": (5, 50), "FT-890": (50, 5),
               "FT-897": (5, 0), "FT-900": (5, 50), "FT-920": (0, 80), "FT-990": (50, 5), "FT-736R": (30, 0)}.items():
    if _m in DEFS:
        DEFS[_m]["gap"] = _g
# prędkości do sprawdzenia, gdy ustawiona nie działa (pozostałe modele mają na stałe 4800 bd)
for _m, _b in {"FT-817": (4800, 9600, 38400), "FT-818": (4800, 9600, 38400), "FT-857": (4800, 9600, 38400),
               "FT-897": (4800, 9600, 38400), "FT-847": (57600, 9600, 4800), "FT-920": (4800, 9600, 19200, 38400),
               "FT-100D": (4800, 9600, 19200, 38400)}.items():
    if _m in DEFS:
        DEFS[_m]["bauds"] = _b
