"""Nazwa stacji przy częstotliwości: własna, kanał pamięci radia albo przemiennik z listy przemienniki.net."""
import bisect

from . import repeaters

TOL = 2600            # Hz; odstęp 12,5 kHz (cyfrowe 6,25), a po przestrojeniu o krok nazwa ma zniknąć
WORKING = ("", "WORKING", "ON", "CZYNNY", "1", "ACTIVE")
DIGITAL = {"MOTOTRBO": "DMR", "DSTAR": "D-STAR", "C4FM": "C4FM", "M17": "M17", "TETRA": "TETRA", "NXDN": "NXDN"}


class StationNames:
    def __init__(self):
        self.out, self.inp = [], []

    def set_list(self, reps):
        self.out = sorted(((r["out_hz"], i, r) for i, r in enumerate(reps)), key=lambda x: x[:2])
        self.inp = sorted(((r["in_hz"], i, r) for i, r in enumerate(reps)
                           if r.get("in_hz") and r["in_hz"] != r["out_hz"]), key=lambda x: x[:2])

    @staticmethod
    def _near(lst, hz):
        i = bisect.bisect_left(lst, (hz - TOL, -1))
        while i < len(lst) and lst[i][0] <= hz + TOL:
            yield lst[i][2]
            i += 1

    def find(self, hz, mode="FM", center=None, max_km=100):
        """Najbliższy przemiennik na tej częstotliwości albo None. Bez lokatora podajemy pierwszy i liczbę pozostałych."""
        if not hz or not mode or "FM" not in mode:
            return None
        for lst, side in ((self.out, "out"), (self.inp, "in")):
            cand = []
            for r in self._near(lst, hz):
                if str(r.get("status", "")).strip().upper() not in WORKING:
                    continue
                d = None
                if center:
                    if r.get("lat") is None or r.get("lon") is None:
                        continue
                    d = repeaters.distance_km(center, (r["lat"], r["lon"]))
                    if max_km and d > max_km:
                        continue
                dig = r.get("mode") in DIGITAL
                other = (r.get("mode") != "C4FM") if mode == "C4FM" else dig
                cand.append((other, d if d is not None else 0, r))
            if cand:
                cand.sort(key=lambda x: x[:2])
                _, d, r = cand[0]
                calls = {c[2]["call"] for c in cand}
                return {"name": r["call"], "qth": str(r.get("qth") or "").strip(), "km": round(d, 1) if center else None,
                        "side": side, "more": len(calls) - 1, "ctcss": r.get("ctcss"),
                        "mode": DIGITAL.get(r.get("mode"), ""), "src": "list"}
        return None
