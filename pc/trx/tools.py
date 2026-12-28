"""Narzędzia radia: wszystkie polecenia CAT (katalog), menu EX, zegar, znak, pamięci/przemienniki."""
import csv
import datetime as dt
import io
import logging
import re
import time

from . import catalog, menudefs, rigs
from .menudefs import CTCSS, DCS

log = logging.getLogger("tools")


class ToolError(Exception):
    pass


def _ans_value(resp, prefix):
    if not resp or resp.startswith("?") or not resp.startswith(prefix):
        return None
    return resp[len(prefix):].rstrip(";")


class RadioTools:
    def __init__(self, cat, notify):
        self.cat = cat
        self._w = {}
        self.notify = notify        # funkcja(dict) - postęp do panelu

    @property
    def model(self):
        if not self.cat.connected:
            raise ToolError("Radio nie jest połączone")
        return self.cat.model

    # ================================================================ katalog CAT
    def cat_items(self):
        return {x["id"]: x for x in catalog.for_model(self.model)}

    def cat_read(self, item):
        if not item.get("read"):
            return None
        r = self.cat.ask(item["read"])
        if item["kind"] == "multi":
            v = _ans_value(r, item["multi"]["prefix"])
            if v is None:
                return None
            out, i = [], 0
            for f in item["multi"]["fields"]:
                out.append(int(v[i:i + f[3]]))
                i += f[3]
            return out
        v = _ans_value(r, item["ans"])
        if v is None:
            return None
        k = item["kind"]
        if item.get("w_auto"):               # format różni się między wydaniami oprogramowania radia (np. VD: 2 albo 4 cyfry)
            self._w[self.model, item["id"]] = len(v)
            v = v[-item["w"]:]
        if k in ("toggle", "enum", "ro") and item.get("w") and len(v) > item["w"]:
            v = v[:item["w"]]            # za wartością bywają pola stałe albo stan drugiego VFO (np. BY, MS, SS, AN)
        if item.get("ans_map"):
            v = item["ans_map"].get(v, v)
        if k in ("toggle",):
            return v == item["opts"][1]
        if k in ("int", "tone", "dcs"):
            if item.get("fmt") == "ss_level":
                try:
                    return float(v)
                except ValueError:
                    return None
            try:
                return int(v.replace("+", ""))
            except ValueError:
                return None
        if k == "text":
            return v.rstrip("}").rstrip()
        return v

    def cat_read_all(self, ids=None):
        items = self.cat_items()
        out = {}
        self.cat.pause()
        try:
            for i, (iid, it) in enumerate(items.items()):
                if ids and iid not in ids:
                    continue
                if it.get("read"):
                    out[iid] = self.cat_read(it)
        finally:
            self.cat.resume()
        return out

    def cat_set(self, iid, value):
        items = self.cat_items()
        it = items.get(iid)
        if not it:
            raise ToolError("Funkcja %s niedostępna w %s" % (iid, self.model))
        k = it["kind"]
        if k == "ro":
            raise ToolError("Tylko do odczytu")
        if k == "action":
            self.cat.send(it["set"])
            return None
        if k == "toggle":
            v = it["opts"][1] if value else it["opts"][0]
            if it.get("set_tpl") == "is891":
                cur = self.cat.state.get("shift", 0)
                cmd = "IS0%s%+05d;" % ("1" if value else "0", cur)
            elif it.get("set_tpl") == "sh891":
                cur = self.cat.state.get("width", 0)
                cmd = "SH0%s%02d;" % ("1" if value else "0", cur)
            else:
                cmd = it["set"].format(v=v)
        elif k == "enum":
            codes = [c for c, _ in it["opts"]]
            if str(value) not in codes:
                raise ToolError("Wartość spoza listy")
            if it.get("w_auto") and (self.model, iid) not in self._w:
                self.cat_read(it)
            cmd = it["set"].format(v=str(value).zfill(self._w.get((self.model, iid), it["w"])))
        elif k in ("int", "tone", "dcs"):
            v = int(round(float(value))) if it.get("fmt") != "ss_level" else float(value)
            if k == "tone":
                lo, hi = 0, len(CTCSS) - 1
            elif k == "dcs":
                lo, hi = 0, len(DCS) - 1
            else:
                lo, hi = it["min"], it["max"]
            if it.get("fmt") == "ss_level":
                v = max(-30.0, min(30.0, v))
                enc = "%+05.1f" % v
            else:
                v = max(lo, min(hi, int(v)))
                enc = str(v).zfill(it["w"])
            cmd = it["set"].format(v=enc)
        elif k == "text":
            t = str(value).upper()[:it.get("max", 50)]
            if not re.fullmatch(r"[A-Z0-9 /?.,\-=]*", t):
                raise ToolError("Dozwolone: A-Z 0-9 spacja / ? . , - =")
            cmd = it["set"].format(v=t)
        elif k == "multi":
            vals = list(value)
            fl = it["multi"]["fields"]
            enc = "".join(str(max(f[1], min(f[2], int(v)))).zfill(f[3]) for f, v in zip(fl, vals))
            cmd = it["multi"]["prefix"] + enc + ";"
        else:
            raise ToolError("Nieobsługiwany typ")
        self.cat.send(cmd)
        return cmd

    # ================================================================ menu EX
    def menu_defs(self):
        return menudefs.load(self.model)

    def _ex_cmd(self, key):
        return "EX%s;" % key

    def menu_read(self, key):
        it = menudefs.by_key(self.model).get(key)
        if not it:
            raise ToolError("Brak pozycji menu %s" % key)
        r = self.cat.ask(self._ex_cmd(key))
        v = _ans_value(r, "EX" + key)
        if v is None:
            return None, None
        return menudefs.decode(it, v), v

    def menu_read_all(self, keys=None, progress=None):
        defs = self.menu_defs()
        out = {}
        self.cat.pause()
        try:
            n = len(defs)
            for i, it in enumerate(defs):
                if keys and it["key"] not in keys:
                    continue
                if it["field"]["t"] == "action":
                    continue
                r = self.cat.ask(self._ex_cmd(it["key"]))
                v = _ans_value(r, "EX" + it["key"])
                out[it["key"]] = {"raw": v, "value": menudefs.decode(it, v) if v is not None else None}
                if progress and i % 5 == 0:
                    progress(i + 1, n)
        finally:
            self.cat.resume()
        return out

    def menu_write(self, key, value):
        it = menudefs.by_key(self.model).get(key)
        if not it:
            raise ToolError("Brak pozycji menu %s" % key)
        try:
            enc = menudefs.encode(it, value)
        except ValueError as e:
            raise ToolError("%s: %s" % (it["name"], e))
        cmd = "EX%s%s;" % (key, enc)
        if key in SKIP_ON_RESTORE.get(self.model, ()):       # prędkość CAT itp. - po zmianie odpowiedzi nie będzie
            self.cat.send(cmd)
            return enc
        if not self._ex_put(key, enc):
            raise ToolError("Radio nie przyjęło zmiany: %s" % it["name"])
        return enc

    def _ex_put(self, key, enc):
        """Zapis pozycji menu z odczytem zwrotnym. True, gdy radio ma zapisaną wartość."""
        for _ in range(2):
            self.cat.put("EX%s%s;" % (key, enc))
            time.sleep(0.05)
            back = _ans_value(self.cat.ask(self._ex_cmd(key)), "EX" + key)
            if back is not None and back.strip() == str(enc).strip():
                return True
        return False

    def menu_restore(self, backup, only_changed=True, progress=None):
        """backup: {"model":..., "items": {key: raw}}"""
        if backup.get("model") != self.model:
            raise ToolError("Kopia jest z %s, a podłączone jest %s" % (backup.get("model"), self.model))
        cur = self.menu_read_all() if only_changed else {}
        defs = menudefs.by_key(self.model)
        written = 0
        skipped, failed = [], []
        self.cat.pause()
        try:
            items = list(backup.get("items", {}).items())
            for i, (key, raw) in enumerate(items):
                it = defs.get(key)
                if not it or raw is None or it["field"]["t"] in ("ro", "action"):
                    continue
                if key in SKIP_ON_RESTORE.get(self.model, ()):
                    skipped.append(it["name"])
                    continue
                if only_changed and cur.get(key, {}).get("raw") == raw:
                    continue
                if self._ex_put(key, raw):
                    written += 1
                else:
                    failed.append(it["name"])
                if progress and i % 5 == 0:
                    progress(i + 1, len(items))
        finally:
            self.cat.resume()
        return written, skipped, failed

    # ================================================================ praca zdalna: modulacja z gniazda USB/REAR
    def remote_plan(self):
        """Pozycje menu, które muszą wskazywać tylne gniazdo/USB, żeby radio nadawało dźwięk z komputera.
        Szukamy po nazwie - numery różnią się między FT-991 i FT-991A."""
        want = {"SSB MIC SELECT": "1", "AM MIC SELECT": "1", "FM MIC SELECT": "1", "DATA IN SELECT": "1",
                "SSB PORT SELECT": "1", "AM PORT SELECT": "1", "FM PKT PORT SELECT": "2", "DATA PORT SELECT": "2",
                "SSB MOD SOURCE": "1", "AM MOD SOURCE": "1", "FM MOD SOURCE": "1", "DATA MOD SOURCE": "1",
                "REAR SELECT": "1"}
        out = []
        for it in self.menu_defs():
            v = want.get(it["name"])
            if v is None:
                continue
            raw = _ans_value(self.cat.ask(self._ex_cmd(it["key"])), "EX" + it["key"])
            lab = dict((str(c), n) for c, n in it["field"]["opts"])
            out.append({"key": it["key"], "name": it["name"], "group": it.get("group", ""), "raw": raw, "want": v,
                        "now": lab.get(raw, raw or "?"), "to": lab.get(v, v)})
        if not out:
            raise ToolError("%s: brak opisu menu – ustaw źródło modulacji (REAR/USB) ręcznie w radiu" % self.model)
        return out

    def menu_put_many(self, items):
        """items: {klucz: wartość surowa}. Zwraca nazwy pozycji, których radio nie przyjęło."""
        defs = menudefs.by_key(self.model)
        failed = []
        self.cat.pause()
        try:
            for k, raw in items.items():
                if k in defs and raw is not None and not self._ex_put(k, raw):
                    failed.append(defs[k]["name"])
        finally:
            self.cat.resume()
        return failed

    def _ct(self, v):
        """Tryb tonu programu (1 = TSQ, 2 = ENC, 3 = DCS) -> parametr CT radia. FTX-1 ma 1 i 2 odwrotnie."""
        m = self.cat.profile["cmd"]["ct_map"]
        return next((k for k, x in m.items() if x == v), 0) if m else v

    def apply_fm(self, shift=0, tone_mode=0, ctcss=None, offset_hz=None):
        """Kierunek przesunięcia i ton na VFO-A."""
        p = self.cat.profile
        if p.get("protocol") == "old":
            return bool(p["caps"].get("rpt")) and self.cat.engine.set_repeater(shift, offset_hz, tone_mode, ctcss)
        if p.get("protocol") != "new" or not p["caps"].get("rpt"):
            return False
        self.cat.send("OS0%d;" % int(shift or 0))
        if p["caps"].get("tone"):
            if ctcss:
                i = min(range(len(CTCSS)), key=lambda k: abs(CTCSS[k] - float(ctcss)))
                self.cat.send(("CN0%02d;" if p.get("tone2") else "CN00%03d;") % i)
            self.cat.send("CT0%d;" % self._ct(int(tone_mode or 0)))
        return True

    # ================================================================ zegar, znak
    def sync_clock(self, tz_minutes=None):
        """Ustawia datę i godzinę UTC w radiu (FTDX10, FT-991/991A) oraz strefę (FT-991/991A)."""
        p = self.cat.profile
        if not p["caps"].get("dt"):
            raise ToolError("%s nie ma zegara ustawianego przez CAT" % self.model)
        # czekamy na początek sekundy, żeby zegar radia był co do sekundy
        now = time.time()
        time.sleep(max(0.0, 1.0 - (now % 1.0)) + 0.02)
        t = dt.datetime.now(dt.timezone.utc)
        if rigs.format_ok(self.model, "DT0" + "0" * 8, 0):       # FTDX1200 ma tylko godzinę
            self.cat.send("DT0%s;" % t.strftime("%Y%m%d"))
        self.cat.send("DT1%s;" % t.strftime("%H%M%S"))
        res = {"utc": t.strftime("%Y-%m-%d %H:%M:%S")}
        if tz_minutes is not None and self.model in ("FT-991A", "FT-991"):
            enc = menudefs.encode(menudefs.by_key(self.model)["027"], int(tz_minutes))
            self.cat.send("EX027%s;" % enc)
            res["tz"] = enc
        return res

    def read_clock(self):
        if not self.cat.profile["caps"].get("dt"):
            return None
        self.cat.pause()
        try:
            d = _ans_value(self.cat.ask("DT0;"), "DT0") if rigs.format_ok(self.model, "DT0" + "0" * 8, 0) else None
            t = _ans_value(self.cat.ask("DT1;"), "DT1")
            tz = None
            if self.model in ("FT-991A", "FT-991"):
                tz = _ans_value(self.cat.ask("EX027;"), "EX027")
        finally:
            self.cat.resume()
        return {"date": d, "time": t, "tz": tz}

    def read_mycall(self):
        if self.model != "FTDX10":
            return None
        v, raw = self.menu_read("040101")
        return v

    def write_mycall(self, call):
        if self.model != "FTDX10":
            raise ToolError("Znak (MY CALL) przez CAT da się zapisać tylko w FTDX10")
        return self.menu_write("040101", call)

    # ================================================================ pamięci / przemienniki
    def channels(self):
        p = self.cat.profile
        if not p.get("mem") or not p["caps"].get("mem_read"):
            raise ToolError("%s: odczyt pamięci przez CAT niedostępny%s" % (
                self.model, " (protokół binarny – użyj eksportu CSV do CHIRP)" if p.get("protocol") == "old" else ""))
        return list(p["channels"])

    def _fd(self):
        return self.cat.profile["cmd"]["fa_digits"]

    def _mode_code(self, name):
        return rigs.mode_code(self.cat.profile, name)

    def parse_mr(self, r):
        """MR/MT: ch(3) f(9) clar(5) rx tx mode p7 tone 00 shift [p11 tag(12)]
        rodzina FT-2000 (mw8): ch(3) f(8) clar(5) rx tx mode p8 ct tone(2) shift"""
        p = self.cat.profile
        if not r or r.startswith("?"):
            return None
        b = r[2:].rstrip(";")
        fd, n = self._fd(), 5 if p.get("mem") == "mt5" else 3
        o = n + fd
        if len(b) < o + 12:
            return None
        try:
            d = {"ch": b[0:n], "freq": int(b[n:o]), "clar": int(b[o:o + 5]),
                 "rx_clar": b[o + 5] == "1", "tx_clar": b[o + 6] == "1",
                 "mode": rigs.mode_name(p, b[o + 7]), "tone_mode": int(b[o + 9])}
            if p.get("mem") == "mw8":
                tn = int(b[o + 10:o + 12])
                d["shift"] = int(b[o + 12])
                if d["tone_mode"] and tn < len(CTCSS) and p["cmd"]["mem_tone_read"]:
                    d["ctcss"] = CTCSS[tn]
            else:
                d["shift"] = int(b[o + 12])
                if len(b) > o + 14:
                    d["name"] = b[o + 14:].rstrip()
        except (ValueError, IndexError):
            return None
        if d["freq"] == 0:
            return None
        return d

    def _parse_tag(self, r, ch):
        """FT-710: MT zwraca tylko nazwę: MT ch(3) flaga(1) nazwa(12); FTX-1: MT ch(5) nazwa(12)"""
        if not r or r.startswith("?") or not r.startswith("MT" + ch):
            return None
        return r[2 + len(ch) + (self.cat.profile.get("mem") != "mt5"):].rstrip(";").rstrip()

    def read_channel(self, ch):
        p = self.cat.profile
        if p.get("mem") in ("mw_tag", "mt5"):
            d = self.parse_mr(self.cat.ask("MR%s;" % ch))
            if d:
                name = self._parse_tag(self.cat.ask("MT%s;" % ch), ch)
                if name is not None:
                    d["name"] = name
            return d
        if p["cmd"]["has_mt"] and p.get("mem") == "mt_full" and p["caps"].get("mt"):
            r = self.cat.ask("MT%s;" % ch)
            d = self.parse_mr(r)
            if d:
                return d
        return self.parse_mr(self.cat.ask("MR%s;" % ch))

    def read_memories(self, with_tones=False, progress=None, only=None):
        """Odczyt wszystkich kanałów. with_tones: wywołuje kolejno kanały z tonem, żeby odczytać CTCSS/DCS
        (radio na chwilę przechodzi w tryb pamięci, potem wraca do VFO)."""
        chs = only or self.channels()
        out = []
        self.cat.pause()
        try:
            for i, ch in enumerate(chs):
                d = self.read_channel(ch)
                if d:
                    d["ch"] = ch
                    out.append(d)
                if progress and (i % 4 == 0):
                    progress(i + 1, len(chs), "Odczyt kanałów")
            if with_tones and (self.cat.profile.get("mem") != "mw8" or not self.cat.profile["cmd"]["mem_tone_read"]):
                todo = [d for d in out if d["tone_mode"]]
                if todo:
                    saved = self._save_vfo()
                    try:
                        for j, d in enumerate(todo):
                            self.cat.put(self._mc(d["ch"]))
                            time.sleep(0.15)
                            d.update(self._read_tone())
                            if progress:
                                progress(j + 1, len(todo), "Odczyt tonów")
                    finally:
                        self._restore_vfo(saved)
        finally:
            self.cat.resume()
        return out

    def _mc(self, ch):
        return ("MC0%s;" if self.cat.profile["cmd"]["mc_vfo"] else "MC%s;") % ch

    def _read_tone(self):
        p = self.cat.profile
        out = {}
        if p.get("tone2"):
            v = _ans_value(self.cat.ask("CN0;"), "CN0")
        else:
            v = _ans_value(self.cat.ask("CN00;"), "CN00")
        if v is not None and v.isdigit() and int(v) < len(CTCSS):
            out["ctcss"] = CTCSS[int(v)]
        if p.get("dcs") and not p.get("tone2"):
            v = _ans_value(self.cat.ask("CN01;"), "CN01")
            if v is not None and v.isdigit() and int(v) < len(DCS):
                out["dcs"] = DCS[int(v)]
        return out

    def _info(self):
        r = self.cat.ask("IF;")
        cm = self.cat.profile["cmd"]
        o = 2 + cm["mem_digits"]
        fd = cm["fa_digits"]
        if r and r.startswith("IF") and len(r) > o + fd + 9:
            return {"mem": r[o + fd + 8] != "0", "ch": r[2:o], "freq": int(r[o:o + fd]), "mode": r[o + fd + 7]}
        return None

    def _save_vfo(self):
        i = self._info() or {}
        fa = _ans_value(self.cat.ask("FA;"), "FA")
        md = _ans_value(self.cat.ask("MD0;"), "MD0")
        ct = _ans_value(self.cat.ask("CT0;"), "CT0")
        os_ = _ans_value(self.cat.ask("OS0;"), "OS0")
        cn = _ans_value(self.cat.ask("CN0;" if self.cat.profile.get("tone2") else "CN00;"),
                        "CN0" if self.cat.profile.get("tone2") else "CN00")
        return {"was_mem": i.get("mem"), "ch": i.get("ch"), "fa": fa, "md": md, "ct": ct, "os": os_, "cn": cn}

    def _to_vfo(self):
        i = self._info()
        if i and i["mem"] and self.cat.profile["cmd"]["mc_vfo"]:       # FTX-1: VM; kopiuje do pamięci, do VFO wraca VM000
            self.cat.put("VM000;")
            time.sleep(0.15)
            return
        if i and i["mem"]:
            self.cat.put("VM;")
            time.sleep(0.15)
            i = self._info()
            if i and i["mem"]:  # niektóre stany (MT) wymagają drugiego naciśnięcia
                self.cat.put("VM;")
                time.sleep(0.15)

    def _restore_vfo(self, s):
        self._to_vfo()
        if s.get("fa"):
            self.cat.put("FA%s;" % s["fa"])
        if s.get("md"):
            self.cat.put("MD0%s;" % s["md"])
        if s.get("cn") is not None:
            self.cat.put(("CN0%s;" if self.cat.profile.get("tone2") else "CN00%s;") % s["cn"])
        if s.get("ct") is not None:
            self.cat.put("CT0%s;" % s["ct"])
        if s.get("os") is not None and s.get("md") in ("4", "B", "A", "F", "E"):
            self.cat.put("OS0%s;" % s["os"])
        if s.get("was_mem"):
            self.cat.put(self._mc(s["ch"]) if s.get("ch") and self.cat.profile["cmd"]["mc_vfo"] else "VM;")

    def _tone_codes(self, d):
        p = self.cat.profile
        ct = int(d.get("tone_mode") or 0)
        tone_idx = dcs_idx = None
        if d.get("ctcss"):
            f = float(d["ctcss"])
            tone_idx = min(range(len(CTCSS)), key=lambda i: abs(CTCSS[i] - f))
            if abs(CTCSS[tone_idx] - f) > 0.6:
                raise ToolError("Nieznany ton CTCSS %.1f Hz" % f)
        if d.get("dcs"):
            if not p.get("dcs"):
                raise ToolError("%s nie obsługuje DCS" % self.model)
            c = int(d["dcs"])
            if c not in DCS:
                raise ToolError("Nieznany kod DCS %03d" % c)
            dcs_idx = DCS.index(c)
        maxct = {"FT-991A": 4, "FT-991": 3, "FT-891": 3}.get(self.model, 3 if p.get("dcs") else 2)
        if ct > maxct:
            raise ToolError("Tryb tonu %d niedostępny w %s" % (ct, self.model))
        return ct, tone_idx, dcs_idx

    def _mt_string(self, d, cmd):
        p = self.cat.profile
        ch = d["ch"]
        f = int(d["freq"])
        if not 30_000 <= f <= p["fmax"]:
            raise ToolError("Kanał %s: częstotliwość %.4f MHz poza zakresem %s" % (ch, f / 1e6, self.model))
        mc = self._mode_code(d["mode"])
        if not mc or d["mode"] not in p["modes"]:
            raise ToolError("Kanał %s: tryb %s niedostępny w %s" % (ch, d["mode"], self.model))
        ct, tone_idx, _ = self._tone_codes(d)
        clar = int(d.get("clar") or 0)
        shift = int(d.get("shift") or 0)
        if shift and d["mode"] not in ("FM", "FM-N", "DATA-FM", "DATA-FM-N", "C4FM"):
            shift = 0
        if p.get("mem") == "mw8":
            # FT-2000/FTDX3000/…: ton CTCSS jest częścią MW (w FTDX1200/3000 to pole jest stałe: 00)
            if not p["cmd"]["mem_tone"]:
                tone_idx = 0
            return "MW%s%08d%+05d%d%d%s0%d%02d%d;" % (ch, f, clar, 1 if d.get("rx_clar") else 0,
                                                      1 if d.get("tx_clar") else 0, mc, ct, tone_idx or 0, shift)
        s = "%s%s%0*d%+05d%d%d%s0%d00%d" % (cmd, ch, self._fd(), f, clar, 1 if d.get("rx_clar") else 0,
                                             1 if d.get("tx_clar") else 0, mc, ct, shift)
        if cmd == "MT":
            name = re.sub(r"[^ -~]", "?", (d.get("name") or ""))[:12]
            p11 = ("1" if name.strip() else "0") if self.model == "FT-891" else "0"
            s += p11 + name.ljust(12)
        return s + ";"

    def write_channel(self, d, with_tone=True, verify=True):
        """Zapis kanału. Gdy jest ton CTCSS/DCS: VFO-A ustawiane jest jak kanał i kopiowane do pamięci (AM),
        bo MT/MW nie przenoszą częstotliwości tonu. Potem MT dopisuje nazwę."""
        p = self.cat.profile
        ch = d["ch"]
        if not p["caps"].get("mem_write"):
            raise ToolError("%s: zapis pamięci przez CAT niedostępny" % self.model)
        if ch not in p["channels"]:
            raise ToolError("Kanał %s nie istnieje w %s" % (ch, self.model))
        ct, tone_idx, dcs_idx = self._tone_codes(d)
        result = {"ch": ch, "ok": True, "notes": []}
        mem = p.get("mem")
        need_tone = with_tone and ct and (tone_idx is not None or dcs_idx is not None) and (mem != "mw8" or not p["cmd"]["mem_tone"])
        if p.get("mem") == "mw8" and dcs_idx is not None:
            raise ToolError("Kanał %s: DCS niedostępny w %s" % (ch, self.model))
        use_mt = p["cmd"]["has_mt"] and mem == "mt_full" and p["caps"].get("mt")
        write = self._mt_string(d, "MT" if use_mt else "MW")
        if mem == "mw8":                            # najpierw kanał, potem (jeśli trzeba) ton: MW po nim skasowałoby numer tonu
            self.cat.put(write)
            time.sleep(0.12)
        if need_tone:
            saved = self._save_vfo()
            try:
                self.cat.put(self._mc(ch))          # wybór kanału (radio przechodzi do pamięci)
                time.sleep(0.15)
                self._to_vfo()                      # powrót do VFO - wybrany kanał zostaje
                mc = self._mode_code(d["mode"])
                self.cat.put("FA%0*d;" % (self._fd(), int(d["freq"])))
                self.cat.put("MD0%s;" % mc)
                time.sleep(0.1)
                if d["mode"] in ("FM", "FM-N", "DATA-FM", "DATA-FM-N", "C4FM"):
                    self.cat.put("OS0%d;" % int(d.get("shift") or 0))
                if tone_idx is not None:
                    self.cat.put(("CN0%02d;" if p.get("tone2") else "CN00%03d;") % tone_idx)
                if dcs_idx is not None:
                    self.cat.put("CN01%03d;" % dcs_idx)
                self.cat.put("CT0%d;" % self._ct(ct))
                time.sleep(0.1)
                self.cat.put("AM;")                 # VFO-A -> wybrany kanał (z tonem i przesunięciem)
                time.sleep(0.2)
            finally:
                self._restore_vfo(saved)
        # częstotliwość, tryb, przesunięcie, tryb tonu + nazwa
        if mem != "mw8":
            self.cat.put(write)
            time.sleep(0.12)
        if mem == "mw_tag" and p["caps"].get("mt"):
            name = re.sub(r"[^ -}]", "?", (d.get("name") or ""))[:12]
            self.cat.put("MT%s%d%s;" % (ch, 1 if name.strip() else 0, name.ljust(12)))
            time.sleep(0.08)
        if verify:
            back = self.read_channel(ch)
            if not back:
                result["ok"] = False
                result["notes"].append("radio nie zwraca kanału po zapisie")
            else:
                for k in ("freq", "mode", "shift", "tone_mode"):
                    if back.get(k) != (int(d.get(k) or 0) if k in ("freq", "shift", "tone_mode") else d.get(k)):
                        result["ok"] = False
                        result["notes"].append("%s: radio=%s, oczekiwano=%s" % (k, back.get(k), d.get(k)))
                if (use_mt or mem == "mw_tag") and (d.get("name") or "").strip() and \
                        back.get("name", "").strip() != d["name"][:12].strip():
                    result["notes"].append("nazwa: radio='%s'" % back.get("name", ""))
                if mem == "mw8" and ct and tone_idx is not None and p["cmd"]["mem_tone_read"] and back.get("ctcss") != CTCSS[tone_idx]:
                    result["ok"] = False
                    result["notes"].append("ton CTCSS w radiu %s" % back.get("ctcss"))
                if need_tone and not (mem == "mw8" and p["cmd"]["mem_tone_read"]):
                    saved = self._save_vfo()
                    try:
                        self.cat.put(self._mc(ch))
                        time.sleep(0.15)
                        t = self._read_tone()
                    finally:
                        self._restore_vfo(saved)
                    if tone_idx is not None and abs(t.get("ctcss", 0) - CTCSS[tone_idx]) > 0.05:
                        result["ok"] = False
                        result["notes"].append("ton CTCSS w radiu %.1f Hz" % t.get("ctcss", 0))
                    if dcs_idx is not None and t.get("dcs") != DCS[dcs_idx]:
                        result["ok"] = False
                        result["notes"].append("DCS w radiu %s" % t.get("dcs"))
        return result

    def write_memories(self, rows, progress=None):
        res = []
        self.cat.pause()
        try:
            for i, d in enumerate(rows):
                try:
                    res.append(self.write_channel(d))
                except ToolError as e:
                    res.append({"ch": d.get("ch"), "ok": False, "notes": [str(e)]})
                if progress:
                    progress(i + 1, len(rows), "Zapis kanałów")
        finally:
            self.cat.resume()
        return res

    def recall_channel(self, ch):
        self.cat.send(self._mc(ch))

    # ---- przesunięcia przemienników (globalne, z menu)
    def repeater_offsets(self):
        sp = menudefs.SPECIAL.get(self.model, {})
        out = {}
        self.cat.pause()
        try:
            for band in ("28", "50", "144", "430"):
                k = sp.get("rpt_" + band)
                if k:
                    r = _ans_value(self.cat.ask("EX%s;" % k), "EX" + k)
                    out[band] = int(r) if r and r.isdigit() else None  # kHz
        finally:
            self.cat.resume()
        return out

    def set_repeater_offset(self, band, khz):
        k = menudefs.SPECIAL.get(self.model, {}).get("rpt_" + str(band))
        if not k:
            raise ToolError("Brak ustawienia przesunięcia dla pasma %s w %s" % (band, self.model))
        khz = int(round(int(khz) / 10.0)) * 10        # radio zapisuje kHz, co 10 kHz
        mx = menudefs.by_key(self.model)[k]["field"]["max"]
        if not 0 <= khz <= mx:
            raise ToolError("Przesunięcie %d kHz poza zakresem radia (0-%d kHz)" % (khz, mx))
        return self.menu_write(k, khz)

    def max_offset(self, band):
        k = menudefs.SPECIAL.get(self.model, {}).get("rpt_" + str(band))
        return menudefs.by_key(self.model)[k]["field"]["max"] if k else None


# Pozycje, których nie przywracamy z kopii (zmiana zerwałaby łączność CAT)
SKIP_ON_RESTORE = {
    "FTDX10": ("030108", "030109", "030106", "030107"),
    "FT-991A": ("031", "032", "029", "030"),
    "FT-991": ("031", "032", "029", "030"),
    "FT-891": ("0506", "0507", "1701"),
}

# ================================================================ CSV
CHIRP_COLS = ["Location", "Name", "Frequency", "Duplex", "Offset", "Tone", "rToneFreq", "cToneFreq", "DtcsCode",
              "DtcsPolarity", "Mode", "TStep", "Skip", "Comment", "URCALL", "RPT1CALL", "RPT2CALL", "DVCODE"]
CHIRP_MODE = {"FM": "FM", "NFM": "FM-N", "AM": "AM", "USB": "USB", "LSB": "LSB", "CW": "CW-U", "CWR": "CW-L",
              "DN": "C4FM", "DIG": "DATA-U", "RTTY": "RTTY-L"}
Y2CHIRP = {"FM": "FM", "FM-N": "NFM", "AM": "AM", "AM-N": "AM", "USB": "USB", "LSB": "LSB", "CW-U": "CW",
           "CW-L": "CWR", "C4FM": "DN", "DATA-U": "USB", "DATA-L": "LSB", "DATA-FM": "FM", "RTTY-L": "RTTY",
           "RTTY-U": "RTTY", "PSK": "USB", "DATA-FM-N": "NFM"}


def channel_from_index(model, idx):
    """Numer z CSV (1, 2, ...) -> nazwa kanału radia."""
    chs = rigs.PROFILES[model]["channels"]
    if isinstance(idx, str) and idx.upper() in chs:
        return idx.upper()
    try:
        n = int(idx)
    except (TypeError, ValueError):
        return None
    k = "%03d" % n
    if k in chs:
        return k
    # radia z bankami (np. 144-01, A01): numer z CSV liczymy po kolei od pierwszego kanału
    return chs[n - 1] if chs and not chs[0].isdigit() and 1 <= n <= len(chs) else None


def import_csv(text, model):
    """Wczytuje CSV z CHIRP (np. eksport z przemienniki.net) albo własny format TRX Console."""
    rows = []
    errors = []
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    cols = rd.fieldnames or []
    chirp = "Frequency" in cols and "Duplex" in cols
    own = "freq_mhz" in cols
    if not (chirp or own):
        raise ToolError("Nieznany format CSV - oczekuję CSV z CHIRP lub z TRX Console")
    p = rigs.PROFILES[model]
    ik = bool(p.get("ik"))
    free = [c for c in p["channels"] if ik or c[:1].isdigit()]
    used = set()
    for n, r in enumerate(rd, 2):
        try:
            if chirp:
                f = round(float(r["Frequency"]) * 1e6)
                dup = (r.get("Duplex") or "").strip()
                tone = (r.get("Tone") or "").strip()
                d = {"freq": f, "name": (r.get("Name") or "").strip()[:16 if ik else 12],
                     "mode": CHIRP_MODE.get((r.get("Mode") or "FM").strip().upper(), "FM"),
                     "shift": {"+": 1, "-": 2}.get(dup, 0),
                     "offset_khz": round(float(r.get("Offset") or 0) * 1000)}
                if dup in ("split", "off"):
                    errors.append("wiersz %d: Duplex=%s nieobsługiwany - zapisano jako simpleks" % (n, dup))
                if tone == "Tone":
                    d["tone_mode"], d["ctcss"] = 2, float(r.get("rToneFreq") or 88.5)
                elif tone == "TSQL":
                    d["tone_mode"], d["ctcss"] = 1, float(r.get("cToneFreq") or 88.5)
                elif tone == "DTCS":
                    d["tone_mode"] = 3 if (p["dcs"] if ik else model in ("FT-991A", "FT-891", "FT-991")) else 0
                    d["dcs"] = int(r.get("DtcsCode") or 23)
                else:
                    d["tone_mode"] = 0
                ch = channel_from_index(model, r.get("Location"))
            else:
                d = {"freq": round(float(r["freq_mhz"]) * 1e6), "name": (r.get("name") or "")[:12],
                     "mode": r.get("mode") or "FM", "shift": int(r.get("shift") or 0),
                     "tone_mode": int(r.get("tone_mode") or 0),
                     "offset_khz": int(float(r.get("offset_khz") or 0))}
                if r.get("ctcss"):
                    d["ctcss"] = float(r["ctcss"])
                if r.get("dcs"):
                    d["dcs"] = int(r["dcs"])
                ch = channel_from_index(model, r.get("ch"))
            if d["mode"] not in rigs.PROFILES[model]["modes"]:
                if d["mode"] in ("C4FM", "FM-N") and "FM" in p["modes"]:
                    d["mode"] = "DV" if d["mode"] == "C4FM" and "DV" in p["modes"] else "FM"
                else:
                    raise ValueError("tryb %s niedostępny w %s" % (d["mode"], model))
            if not p.get("fmin", 30_000) <= d["freq"] <= rigs.PROFILES[model]["fmax"]:
                raise ValueError("%.4f MHz poza zakresem %s" % (d["freq"] / 1e6, model))
            bank = rigs.rigs_ik.bank_of(model, d["freq"])
            if bank and ch and not ch.startswith(bank + "-"):
                ch = bank + ch[ch.index("-"):]
            if ch is None or ch in used:
                ch = next((c for c in free if c not in used and (not bank or c.startswith(bank + "-"))), None)
                if ch is None:
                    raise ValueError("brak wolnego kanału")
            used.add(ch)
            d["ch"] = ch
            rows.append(d)
        except (ValueError, KeyError) as e:
            errors.append("wiersz %d: %s" % (n, e))
    return rows, errors


def export_csv(rows, fmt="chirp"):
    buf = io.StringIO()
    if fmt == "chirp":
        w = csv.writer(buf)
        w.writerow(CHIRP_COLS)
        for i, d in enumerate(rows):
            loc = int(d["ch"]) if d["ch"].isdigit() else 900 + i
            tm = int(d.get("tone_mode") or 0)
            tone = {1: "TSQL", 2: "Tone", 3: "DTCS", 4: "DTCS"}.get(tm, "")
            ct = "%.1f" % (d.get("ctcss") or 88.5)
            w.writerow([loc, d.get("name", ""), "%.6f" % (d["freq"] / 1e6), {1: "+", 2: "-"}.get(int(d.get("shift") or 0), ""),
                        "%.6f" % ((d.get("offset_khz") or 0) / 1000), tone, ct, ct, "%03d" % int(d.get("dcs") or 23),
                        "NN", Y2CHIRP.get(d["mode"], "FM"), "5.00", "", "TRX Console %s" % d["ch"], "", "", "", ""])
    else:
        w = csv.writer(buf)
        w.writerow(["ch", "name", "freq_mhz", "mode", "shift", "offset_khz", "tone_mode", "ctcss", "dcs", "clar"])
        for d in rows:
            w.writerow([d["ch"], d.get("name", ""), "%.6f" % (d["freq"] / 1e6), d["mode"], d.get("shift", 0),
                        d.get("offset_khz", ""), d.get("tone_mode", 0), d.get("ctcss", ""), d.get("dcs", ""),
                        d.get("clar", 0)])
    return buf.getvalue()
