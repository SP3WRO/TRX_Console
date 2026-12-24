"""Narzędzia okna RADIO dla Icom i Kenwood – te same nazwy metod co RadioTools (Yaesu), formaty w silnikach."""
import time

from .ikbase import CatError
from .menudefs import CTCSS, DCS
from .rigs_ik import bank_of
from .tools import ToolError


class EngineTools:
    def __init__(self, cat, notify):
        self.cat = cat
        self.notify = notify
        self._items = (None, {})

    @property
    def model(self):
        if not self.cat.connected:
            raise ToolError("Radio nie jest połączone")
        return self.cat.model

    # ------------------------------------------------------------ okno „Wszystkie funkcje”
    def cat_items(self):
        e = self.cat.engine
        key = (id(e.profile), tuple(sorted(e.profile["unsupported"])))
        if self._items[0] != key:
            self._items = (key, {x["id"]: x for x in e.items()})
        return self._items[1]

    def catalog(self):
        out = []
        for x in self.cat_items().values():
            y = {k: v for k, v in x.items() if k not in ("get", "set")}
            y["readable"] = bool(x.get("get"))
            out.append(y)
        return out

    def cat_read(self, it):
        if not it.get("get"):
            return None
        try:
            v = self.cat.call(it["get"])
        except (CatError, ValueError, IndexError):
            return None
        if it["kind"] == "toggle":
            return bool(v)
        return v if v is None or it["kind"] in ("int", "tone", "dcs") else str(v)

    def cat_read_all(self, ids=None):
        self.cat.pause()
        try:
            return {i: self.cat_read(x) for i, x in self.cat_items().items() if x.get("get") and (not ids or i in ids)}
        finally:
            self.cat.resume()

    def cat_set(self, iid, value):
        it = self.cat_items().get(iid)
        if not it or not it.get("set"):
            raise ToolError("Funkcja %s niedostępna w %s" % (iid, self.model))
        k = it["kind"]
        if k == "toggle":
            v = bool(value)
        elif k == "enum":
            v = str(value)
            if v not in [str(a) for a, _ in it["opts"]]:
                raise ToolError("Wartość spoza listy")
        elif k in ("tone", "dcs"):
            v = max(0, min(len(CTCSS if k == "tone" else DCS) - 1, int(value)))
        elif k == "int":
            v = max(it["min"], min(it["max"], int(round(float(value)))))
        elif k == "text":
            v = str(value)[:it.get("max", 30)]
        else:
            v = None
        try:
            self.cat.call(lambda: it["set"](v))
        except CatError as e:
            raise ToolError(str(e))
        e = self.cat.engine
        st = {"os": ("rpt_shift", v), "ct": ("tone_mode", v), "cn": ("tone", v)}.get(iid)
        if st and st[1] is not None:
            e.put_state(**{st[0]: int(st[1])})
        return True

    # ------------------------------------------------------------ menu – nie dotyczy
    def _nomenu(self, *a, **k):
        raise ToolError("%s: menu przez CAT jest w programie dostępne tylko dla Yaesu" % self.model)
    menu_defs = menu_read = menu_read_all = menu_write = menu_restore = menu_put_many = _nomenu

    def remote_plan(self):
        """Icom z USB: skąd radio bierze dźwięk do nadawania."""
        src = getattr(self.cat.engine, "MODSRC", {}).get(self.model)
        items = self.cat_items()
        if src:
            plan = []
            usb = str(src[2].index("USB"))
            for iid in ("mod0", "mod1"):
                it = items[iid]
                raw = self.cat_read(it)
                plan.append({"key": iid, "name": it["name"], "raw": raw, "want": usb,
                             "now": dict(it["opts"]).get(raw, raw), "to": "USB"})
            return plan
        if "ds" in items:
            it = items["ds"]
            raw = self.cat_read(it)
            return [{"key": "ds", "name": it["name"], "raw": raw, "want": "1", "now": dict(it["opts"]).get(raw, raw), "to": "USB"}]
        raise ToolError("%s: źródło dźwięku ustaw ręcznie w menu radia (opis w instrukcji: MOD INPUT / modulation line)" % self.model)

    def remote_put(self, items):
        failed = []
        for k, v in items.items():
            try:
                self.cat_set(k, v)
                if self.cat_read(self.cat_items()[k]) != str(v):
                    failed.append(k)
            except ToolError:
                failed.append(k)
        return failed
    menu_put_many = remote_put

    # ------------------------------------------------------------ przemiennik na VFO
    def apply_fm(self, shift=0, tone_mode=0, ctcss=None, offset_hz=None, dcs=None):
        return self.cat.engine.set_repeater(shift, offset_hz, tone_mode, ctcss, dcs)

    # ------------------------------------------------------------ zegar
    def sync_clock(self, tz_minutes=None):
        if not self.cat.profile["caps"].get("dt"):
            raise ToolError("%s nie ma zegara ustawianego przez CAT" % self.model)
        now = time.time()
        if self.cat.protocol == "civ":           # Icom zeruje sekundy przy zapisie GG:MM – celujemy w początek minuty, gdy blisko
            left = 60 - now % 60
            if left < 4:
                time.sleep(left + 0.02)
        else:
            time.sleep(max(0.0, 1.0 - now % 1.0) + 0.02)
        try:
            self.cat.call(lambda: self.cat.engine.clock_set(int(tz_minutes or 0)))
        except CatError as e:
            raise ToolError(str(e))
        return {"utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())}

    def read_clock(self):
        if not self.cat.profile["caps"].get("dt"):
            return None
        try:
            return self.cat.call(self.cat.engine.clock_get)
        except (CatError, ValueError) as e:
            raise ToolError("Nie udało się odczytać zegara: %s" % e)

    def read_mycall(self):
        return None

    def write_mycall(self, call):
        raise ToolError("%s nie ma zapisu znaku przez CAT" % self.model)

    # ------------------------------------------------------------ pamięci
    def channels(self):
        if not self.cat.profile["caps"].get("mem_read"):
            raise ToolError("%s: odczyt pamięci przez CAT niedostępny" % self.model)
        return list(self.cat.profile["channels"])

    def read_channel(self, ch):
        try:
            return self.cat.call(lambda: self.cat.engine.mem_read(ch))
        except CatError:
            return None

    def read_memories(self, with_tones=False, progress=None, only=None):
        chs = only or self.channels()
        out, silent = [], 0
        self.cat.pause()
        try:
            for i, ch in enumerate(chs):
                try:
                    d = self.cat.call(lambda: self.cat.engine.mem_read(ch))
                    silent = 0
                except CatError as e:
                    d, silent = None, silent + 1
                    if silent >= 4:
                        raise ToolError("Radio przestało odpowiadać przy kanale %s: %s" % (ch, e))
                if d:
                    out.append(d)
                if progress and i % 4 == 0:
                    progress(i + 1, len(chs), "Odczyt kanałów")
        finally:
            self.cat.resume()
        return out

    def _check(self, d):
        p = self.cat.profile
        f = int(d["freq"])
        if not p.get("fmin", 30_000) <= f <= p["fmax"]:
            raise ToolError("Kanał %s: częstotliwość %.4f MHz poza zakresem %s" % (d["ch"], f / 1e6, self.model))
        if d["mode"] not in p["modes"]:
            if d["mode"] in ("FM-N", "C4FM") and "FM" in p["modes"]:
                d["mode"] = "FM"
            else:
                raise ToolError("Kanał %s: tryb %s niedostępny w %s" % (d["ch"], d["mode"], self.model))
        if d["ch"] not in p["channels"]:
            raise ToolError("Kanał %s nie istnieje w %s" % (d["ch"], self.model))
        if int(d.get("tone_mode") or 0) >= 3:
            if not p["caps"].get("dcs_ok"):
                raise ToolError("Kanał %s: DCS niedostępny w %s" % (d["ch"], self.model))
            if int(d.get("dcs") or 0) not in DCS:
                raise ToolError("Kanał %s: nieznany kod DCS" % d["ch"])
        if bank_of(self.model, f) not in (None, d["ch"].split("-")[0]):
            raise ToolError("Kanał %s jest z innego pasma niż %.4f MHz" % (d["ch"], f / 1e6))

    def write_channel(self, d):
        d = dict(d)
        self._check(d)
        fm = d["mode"] in ("FM", "FM-N", "DATA-FM", "DV")
        if not fm:
            d["shift"] = d["tone_mode"] = 0
        res = {"ch": d["ch"], "ok": True, "notes": []}
        try:
            back = self.cat.call(lambda: self.cat.engine.mem_write(d), 12)
        except CatError as e:
            return {"ch": d["ch"], "ok": False, "notes": [str(e)]}
        if not back:
            return {"ch": d["ch"], "ok": False, "notes": ["radio nie zwraca kanału po zapisie"]}
        if back.get("freq") != int(d["freq"]):
            res["ok"] = False
            res["notes"].append("częstotliwość w radiu %s" % back.get("freq"))
        if back.get("nocheck"):
            res["notes"].append("zapisano z VFO (sprawdzono tylko częstotliwość)")
            return res
        for k, nm in (("mode", "tryb"), ("shift", "kierunek"), ("tone_mode", "tryb tonu")):
            w = d.get(k) if k == "mode" else int(d.get(k) or 0)
            if back.get(k) != w:
                res["ok"] = False
                res["notes"].append("%s: radio=%s, oczekiwano=%s" % (nm, back.get(k), w))
        if int(d.get("shift") or 0) and abs((back.get("offset_khz") or 0) - int(d.get("offset_khz") or 0)) > 5:
            res["ok"] = False
            res["notes"].append("przesunięcie w radiu %s kHz" % back.get("offset_khz"))
        if int(d.get("tone_mode") or 0) in (1, 2) and d.get("ctcss") and abs((back.get("ctcss") or 0) - float(d["ctcss"])) > 0.6:
            res["ok"] = False
            res["notes"].append("ton CTCSS w radiu %s" % back.get("ctcss"))
        return res

    def write_memories(self, rows, progress=None):
        res = []
        if not self.cat.profile["caps"].get("mem_write"):
            raise ToolError("%s: zapis pamięci przez CAT niedostępny" % self.model)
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
        self.cat.engine.q(None, lambda: self.cat.engine.mem_recall(ch))

    # przesunięcie jest częścią kanału albo VFO, nie ma wspólnego ustawienia pasma
    def repeater_offsets(self):
        return {}

    def set_repeater_offset(self, band, khz):
        raise ToolError("W %s przesunięcie zapisuje się osobno dla każdego kanału" % self.model)

    def max_offset(self, band):
        return 60_000
