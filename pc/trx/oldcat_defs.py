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
"freq_dec": bcd_be_10 | bin_be_10 | bin_be (Hz) | bin_be_mp (×10/16) | bin_be_125 (×1.25) | bcd_le_10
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

DEFS["FT-847"] = {
    "family": "817", "freq_op": 0x01, "freq_enc": "bcd_be_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "FM-N"],
    "mode_set": {"LSB": 0x00, "USB": 0x01, "CW-U": 0x02, "CW-L": 0x03, "AM": 0x04, "FM": 0x08, "FM-N": 0x88},
    "mode_op": 0x07,
    "cmds": {"cat_on": B(0, 0, 0, 0, 0x00), "cat_off": B(0, 0, 0, 0, 0x80),
             "ptt_on": B(0, 0, 0, 0, 0x08), "ptt_off": B(0, 0, 0, 0, 0x88),
             "rpt_minus": B(0, 0, 0, 0, 0x09), "rpt_plus": B(0, 0, 0, 0, 0x49), "rpt_simplex": B(0, 0, 0, 0, 0x89),
             "rpt_offset": 0xF9,
             "tone_dcs": B(0x0A, 0, 0, 0, 0x0A), "tone_tsql": B(0x2A, 0, 0, 0, 0x0A),
             "tone_enc": B(0x4A, 0, 0, 0, 0x0A), "tone_off": B(0x8A, 0, 0, 0, 0x0A),
             "ctcss_tone": 0x0B, "read_rx": B(0, 0, 0, 0, 0xE7), "read_tx": B(0, 0, 0, 0, 0xF7)},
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

DEFS["FT-1000MP"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "RTTY-L", "RTTY-U", "DATA-L", "DATA-FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "FM": 6, "RTTY-L": 8, "RTTY-U": 9,
                 "DATA-L": 0x0A, "DATA-FM": 0x0B},
    "mode_op": 0x0C, "freq_b_op": 0x8A,
    "cmds": dict(C1000, clar_on=P4(1, 0x09), clar_off=P4(0, 0x09), a_to_b=P4(0, 0x85),
                 tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82)),
    "read": {"cmd": P4(3, 0x10), "len": 32, "freq_off": 1, "freq_dec": "bin_be_mp", "mode_off": 7,
             "mode_mask": 0x07, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM", 5: "RTTY-L", 6: "DATA-L"}},
    "meters": [], "stopbits": 2,
    "limits": ["Odczyt trybu przybliżony (bez rozróżnienia CW-L/RTTY-U)."],
}
DEFS["FT-1000D"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM", "RTTY-L", "RTTY-U", "DATA-L", "DATA-FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 6, "RTTY-L": 8, "RTTY-U": 9, "DATA-L": 0x0A,
                 "DATA-FM": 0x0B},
    "mode_op": 0x0C, "freq_b_op": 0x8A,
    "cmds": dict(C1000, lock_off=P4(0, 0x04), lock_on=P4(1, 0x04), clar_on=P4(1, 0x09), clar_off=P4(0, 0x09),
                 a_to_b=P4(0, 0x85), tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82),
                 rpt_simplex=P4(0, 0x84), rpt_minus=P4(1, 0x84), rpt_plus=P4(2, 0x84)),
    "read": {"cmd": P4(2, 0x10), "len": 16, "freq_off": 1, "freq_dec": "bin_be_10", "mode_off": 7,
             "mode_mask": 0x07, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM", 5: "RTTY-L", 6: "DATA-L"}},
    "meters": [], "stopbits": 2, "limits": ["Odczyt trybu przybliżony."],
}
DEFS["FT-990"] = dict(DEFS["FT-1000D"], read={"cmd": P4(2, 0x10), "len": 32, "freq_off": 1, "freq_dec": "bin_be_10",
                                              "mode_off": 7, "mode_mask": 0x07,
                                              "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM",
                                                           5: "RTTY-L", 6: "DATA-L"}})
DEFS["FT-920"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "DATA-L", "DATA-U"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "FM": 6, "DATA-L": 8, "DATA-U": 9},
    "mode_op": 0x0C, "freq_b_op": 0x8A,
    "cmds": dict(C1000, tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82)),
    "read": {"cmd": P4(2, 0x10), "len": 28, "freq_off": 1, "freq_dec": "bin_be", "mode_off": 7,
             "mode_mask": 0x07, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "CW-L", 4: "AM", 5: "FM", 6: "DATA-L",
                                             7: "DATA-U"}},
    "meters": [], "stopbits": 2, "limits": ["Odczyt trybu przybliżony."],
}
_M890 = {"cmd": P4(3, 0x10), "len": 18, "freq_off": 1, "freq_dec": "bin_be_10", "mode_off": 6, "mode_mask": 0x07,
         "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "AM", 4: "FM"}}
for _m in ("FT-890", "FT-840", "FT-900"):
    DEFS[_m] = {"family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
                "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
                "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 6}, "mode_op": 0x0C,
                "cmds": dict(C1000, tuner_off=P4(0, 0x81), tuner_on=P4(1, 0x81), tuner_tune=P4(0, 0x82)),
                "read": dict(_M890), "meters": [], "stopbits": 2,
                "limits": ["Częstotliwość odczytywana z VFO-A."]}
DEFS["FT-840"]["cmds"] = dict(C1000)

DEFS["FT-100D"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "CW-L", "AM", "FM", "DATA-U"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "CW-L": 3, "AM": 4, "DATA-U": 5, "FM": 6}, "mode_op": 0x0C,
    "cmds": {"ptt_on": P4(1, 0x0F), "ptt_off": P4(0, 0x0F), "vfo_a": P4(0, 0x05), "vfo_b": P4(1, 0x05),
             "split_on": P4(1, 0x01), "split_off": P4(0, 0x01),
             "rpt_simplex": P4(0, 0x84), "rpt_minus": P4(1, 0x84), "rpt_plus": P4(2, 0x84),
             "tone_off": P4(0, 0x92), "tone_enc": P4(1, 0x92), "tone_tsql": P4(2, 0x92), "tone_dcs": P4(3, 0x92)},
    "read": {"cmd": P4(0, 0x10), "len": 32, "freq_off": 1, "freq_dec": "bin_be_125", "mode_off": 5,
             "mode_mask": 0x0F, "mode_map": {0: "LSB", 1: "USB", 2: "CW-U", 3: "CW-L", 4: "AM", 5: "DATA-U", 6: "FM"}},
    "meters": [], "stopbits": 2, "limits": []}

DEFS["FT-747GX"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 6}, "mode_op": 0x0C,
    "cmds": dict(C1000, lock_off=P4(0, 0x04), lock_on=P4(1, 0x04), clar_off=P4(0, 0x09), clar_on=P4(1, 0x09)),
    "read": None, "meters": [], "stopbits": 2,
    "limits": ["Odczyt z radia wyłączony (nietypowy blok statusu) – program pokazuje ostatnio ustawioną częstotliwość."]}
DEFS["FT-757GXII"] = {
    "family": "1000", "freq_op": 0x0A, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
    "mode_set": {"LSB": 0, "USB": 1, "CW-U": 2, "AM": 4, "FM": 5}, "mode_op": 0x0C,
    "cmds": {"split_off": P4(0, 0x01), "split_on": P4(1, 0x01), "vfo_a": P4(0, 0x05), "vfo_b": P4(1, 0x05)},
    "read": None, "meters": [], "stopbits": 2,
    "limits": ["Brak PTT przez CAT.", "Odczyt z radia wyłączony – program pokazuje ostatnio ustawioną częstotliwość."]}
DEFS["FT-767GX"] = {
    "family": "767", "freq_op": 0x08, "freq_enc": "bcd_le_10",
    "modes": ["LSB", "USB", "CW-U", "AM", "FM"],
    "mode_set": {"LSB": 0x10, "USB": 0x11, "CW-U": 0x12, "AM": 0x13, "FM": 0x14}, "mode_op": 0x0A,
    "cmds": {"cat_on": B(0, 0, 0, 0, 0x00), "cat_off": B(0, 0, 0, 1, 0x00), "ack": B(0, 0, 0, 0, 0x0B)},
    "read": None, "meters": [], "stopbits": 2,
    "limits": ["Każde polecenie wymaga potwierdzenia (echo + ACK) – sterowanie wolniejsze.",
               "Brak PTT przez CAT. Odczyt z radia wyłączony."]}
