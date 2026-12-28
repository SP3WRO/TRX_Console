"""Rdzeń TRX Console: łączy CAT, audio, VOICE CQ, cluster, rigctld, WSJT-X i klientów."""
import asyncio
import base64
import hmac
import json
import logging
import os
import secrets
import socket
import sys
import struct
import threading
import time

from . import rigs, audio as audiomod
from . import port as portmod
from .cat import Radio, CatError, list_ports, power_on_any
from .diag import Diag, Stop as DiagStop
from . import catalog, menudefs
from .tools import RadioTools, ToolError, import_csv, export_csv
from .iktools import EngineTools
from .ikbase import CatError as IkError
from . import backup, opus, repeaters, firewall, i18n, remote_link, update, webauth
from .recorder import Recorder, rec_dir
from .cluster import Cluster
from .names import StationNames
from .rigctld import RigctldServer
from .server import HttpServer, Discovery
from .settings import Settings, data_dir, voice_dir
from .voicecq import VoiceCQ
from .wsjtx import start_wsjtx

log = logging.getLogger("core")
VERSION = "2.4.4"

LOCAL_ONLY = {"cat_test", "cat_test_stop", "ptt_test", "connect", "disconnect", "settings_set", "cat_raw", "audio_start", "audio_stop",
              "voice_delete", "voice_name", "remote_pin_new", "cluster_cmd", "cat_overrides",
              "menu_write", "menu_restore", "mem_write", "mycall_write", "cat_item_set", "rpt_offset_set",
              "mem_import_csv", "mem_export_csv", "rpt_fetch", "rpt_load", "rpt_send", "firewall_check",
              "firewall_fix", "admin_pw_set", "rec_folder", "link_search", "link_open", "link_forget", "freq_name", "remote_plan", "remote_apply", "remote_restore", "rpt_check"}
# z telefonu niedostępne, gdy wyłączono "Pozwól nadawać z telefonu"
REMOTE_TX = {"voice_tx", "beacon_start"}
# polecenia przestrajające - wstrzymane, gdy program zapisuje pamięci radia
TUNING = {"freq", "step", "mode", "band", "level", "toggle", "select", "action", "clar_step", "mem_recall", "spot_tune",
          "wsjtx_mode"}
# operacje długie (blokują radio na kilka-kilkadziesiąt sekund) - po jednej naraz
BULK = {"cat_all", "menu_read_all", "menu_restore", "mem_read", "mem_write", "rpt_offsets", "clock_read", "rpt_send",
        "remote_plan", "remote_apply", "remote_restore", "rpt_check"}
WRITES = {"mem_read", "mem_write", "rpt_send", "menu_restore", "remote_apply", "remote_restore"}
# operacje dostępne także bez połączonego radia
NO_RADIO = {"rpt_fetch", "rpt_load", "rpt_list", "rpt_export", "models"}
# operacje wymagające protokołu ASCII (nowego CAT)
NEW_ONLY = {"cat_all", "cat_item_set", "cat_item_read", "menu_read_all", "menu_read", "menu_write", "menu_restore",
            "clock_read", "clock_sync", "mycall_read", "mycall_write", "mem_read", "mem_write", "mem_recall",
            "rpt_offsets", "rpt_offset_set", "rpt_send", "remote_plan", "remote_apply", "remote_restore", "rpt_check"}
RPT_KEY = {"10": "28", "6": "50", "2": "144", "70cm": "430"}
RADIO_RESET = dict({k: False for k in ("split", "rit", "xit", "nb", "nr", "dnf", "notch", "contour", "proc", "vox", "lock", "fine", "txw",
                                         "atu", "atu_tuning", "tx", "rf_scope")},
                   freq_a=0, freq_b=0, clar=0, mem_ch="", vfo_mem="VFO", rpt_shift=0, tone_mode=0, s_raw=0, s_text="", po=0, vdd=0, width_txt="")
RPT_BANDS = ("10", "6", "4", "2", "70cm", "23cm")


class Core:
    def __init__(self, webroot):
        self.settings = Settings()
        self.diag = None                # trwający test połączenia
        self._serial_saved = dict(self.settings.get("serial_ok") or {})
        self.loop = None
        self.clients = {}
        self.app = {"version": VERSION, "audio": "off", "cluster_state": "off", "rigctld_clients": 0,
                    "ptt_source": "", "remote_clients": 0, "wsjtx_mode": "", "rec": False, "swr_trip": 0}
        self.cat = Radio(on_change=self._cat_change, overrides=self.settings.get("cat_overrides", {}),
                         settings=self.settings)
        self.cat.poll_interval = float(self.settings.get("poll", 0.15))
        self.cat.auto_info = bool(self.settings.get("cat_ai", True))
        self.audio = audiomod.AudioEngine(self._on_pcm, self._on_fft, self.notify)
        self.audio.mic_gain = float(self.settings.get("mic_gain", 100)) / 100
        self.audio.on_level = lambda pk: self.notify({"mic_level": round(pk, 3)})
        self.voice = VoiceCQ(voice_dir(), self._voice_ptt, self.audio, self.notify)
        self.cluster = Cluster(self)
        self.http = HttpServer(self, webroot)
        self.https = None               # panel administratora (tryb serwera)
        self.sessions = webauth.Sessions()
        self.link = remote_link.Link(self)      # panel serwera Linux w oknie programu
        self._webroot = webroot
        self.rigctld = None
        self.rignet = RigctldServer(self, src="rignet")     # WSJT-X i logi z innego PC (przez zalogowany program)
        self.bridge_seen = 0            # ostatni znak życia tego programu
        self.rec = Recorder(self._rec_label, self.notify)
        self._opus = None
        self._swr_hits = 0
        self._rec_tick = 0
        self.wsjtx = None
        self.discovery = None
        self.ptt_source = ""
        self.ptt_since = 0
        self.ptt_keepalive = 0
        self.cat.raw_listeners.append(self._cat_raw)
        self._raw_watchers = set()
        self._tools = {"yaesu": RadioTools(self.cat, self.notify), "ik": EngineTools(self.cat, self.notify)}
        self.cat.engines["civ"].on_scope = self._on_scope
        self.cat.on_step = lambda t: self.notify({"error": t, "waiting": False})
        self.tools_busy = ""
        self.rpt_all = []
        self.rpt_views = {}
        self.names = StationNames()
        self._chan_names = {}           # (model, kanał) -> {"freq":…, "name":…}
        self._name_timer = None
        self._ptt_lock = threading.RLock()
        self.want_conn = False          # utrzymuj połączenie z radiem (do ręcznego "Rozłącz")
        self._connecting = False
        self._lost_at = 0
        self._pin_fail = {}             # ip -> [nieudane próby]
        self._pin_known = set()

    @property
    def tools(self):
        """Narzędzia (pamięci, zegar, menu…) właściwe dla podłączonego radia."""
        return self._tools["yaesu" if self.cat.protocol in ("new", "old") else "ik"]

    def _catalog(self):
        if not self.cat.connected:
            return []
        t = self.tools
        return t.catalog() if isinstance(t, EngineTools) else catalog.public(self.cat.model)

    # ================================================================ start
    async def start(self):
        self.loop = asyncio.get_running_loop()
        s = self.settings
        await self._start_http()
        if s.get("server_mode"):
            ctx = await self.loop.run_in_executor(None, webauth.ssl_context, data_dir())
            self.https = HttpServer(self, self._webroot, ctx)
            await self.https.start("0.0.0.0", int(s["https_port"]))
        if s.get("rigctld_enabled"):
            await self._start_rigctld()
        if s.get("wsjtx_enabled"):
            try:
                self.wsjtx = await start_wsjtx(self, int(s["wsjtx_port"]))
            except OSError as e:
                self.notify({"wsjtx_error": "UDP %s zajęty: %s" % (s["wsjtx_port"], e)})
        if s.get("cluster_enabled"):
            self.cluster.start(s["cluster_host"], s["cluster_port"], s["callsign"])
        if s.get("auto_connect") and s.get("port"):
            self.want_conn = bool(s.get("auto_reconnect", True))
            await self.loop.run_in_executor(None, self._connect, s["port"], s["baud"], s["model"], s["stopbits"])
        self.loop.create_task(self._watchdog())
        self.loop.create_task(self._reconnector())
        self.loop.create_task(self._rpt_startup())
        self.loop.create_task(self._updates())
        if s.get("remote_enabled"):
            self.loop.create_task(self._firewall_notify())

    async def _firewall_notify(self, c=None, fix=False):
        port = int(self.settings.get("http_port", 7800))
        f = firewall.fix if fix else firewall.check
        try:
            res = await self.loop.run_in_executor(None, f, port)
        except Exception as e:
            res = {"supported": True, "ok": False, "error": str(e)}
        self.app["firewall"] = res
        self.notify({"firewall": res})
        if not res.get("ok") and res.get("supported"):
            log.warning("Zapora: %s", "; ".join(res.get("problems") or [res.get("error", "")]))
        return res

    async def _start_http(self):
        s = self.settings
        host = "0.0.0.0" if s.get("remote_enabled") else "127.0.0.1"
        await self.http.start(host, int(s["http_port"]))
        if self.discovery:
            self.discovery.t.close()
            self.discovery = None
        if s.get("remote_enabled"):
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("0.0.0.0", 7399))
                _, self.discovery = await self.loop.create_datagram_endpoint(lambda: Discovery(self), sock=sock)
            except OSError as e:
                log.warning("discovery: %s", e)
        self.notify({"remote_enabled": bool(s.get("remote_enabled")), "remote_addrs": self.lan_addresses(),
                     "http_port": int(s["http_port"])})

    async def _start_rigctld(self):
        if self.rigctld:
            await self.rigctld.stop()
        self.rigctld = RigctldServer(self, "127.0.0.1", int(self.settings["rigctld_port"]))
        try:
            await self.rigctld.start()
            self.notify({"rigctld": "on", "rigctld_port": int(self.settings["rigctld_port"])})
        except OSError as e:
            self.rigctld = None
            self.notify({"rigctld": "off", "rigctld_error": "Port %s zajęty (inny rigctld?): %s" % (self.settings["rigctld_port"], e)})

    def station_name(self):
        return (self.settings.get("callsign") or socket.gethostname()) + " · " + (self.cat.model or "brak radia")

    @staticmethod
    def lan_addresses():
        out = set()
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            out.add(s.getsockname()[0])
            s.close()
        except Exception:
            pass
        try:
            for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                if not a[4][0].startswith("127."):
                    out.add(a[4][0])
        except Exception:
            pass
        return sorted(out)

    # ================================================================ PIN
    def pin_error(self, ip, pin):
        """None = PIN dobry. Po 5 błędach z adresu blokada 60 s; przy zgadywaniu z wielu adresów
        (30 błędów w 10 min) wpuszczamy tylko telefony, które już podały dobry PIN."""
        now = time.time()
        fails = [t for t in self._pin_fail.get(ip, []) if now - t < 60]
        total = sum(1 for v in self._pin_fail.values() for t in v if now - t < 600)
        if len(fails) >= 5 or (total >= 30 and ip not in self._pin_known):
            return "Za dużo błędnych prób PIN - odczekaj minutę"
        if hmac.compare_digest(str(pin).encode("utf8"), str(self.settings["remote_pin"]).encode("utf8")):
            self._pin_fail.pop(ip, None)
            self._pin_known.add(ip)
            return None
        self._pin_fail.setdefault(ip, []).append(now)
        self._pin_fail = {k: [t for t in v if now - t < 600] for k, v in self._pin_fail.items() if v and now - v[-1] < 600}
        log.warning("Zły PIN z %s", ip)
        return "Zły PIN - sprawdź PIN w TRX Console na PC (Ustawienia → Zdalny dostęp)"

    # ================================================================ utrzymanie połączenia, audio, lista przemienników
    async def _reconnector(self):
        nxt = 0
        while True:
            await asyncio.sleep(1.0)
            s = self.settings
            now = time.time()
            if (self.audio.stalled() and not getattr(self, "_audio_wait", 0) > now and not self.ptt_source):
                self._audio_wait = now + 6
                log.warning("Audio stanęło - uruchamiam ponownie")
                await self.loop.run_in_executor(None, self._audio_restart)
            if self.cat.connected or self._connecting or self.diag or not self.want_conn or not s.get("port") or now < nxt:
                continue
            await self.loop.run_in_executor(None, lambda: self._connect(s["port"], s["baud"], s["model"], s["stopbits"],
                                                                        quiet=True))
            nxt = time.time() + (3 if now - self._lost_at < 60 else 12)

    def _audio_restart(self):
        self.audio.start(self.settings.get("audio_in") or None, self.settings.get("audio_out") or None, False)

    def _set_rpt(self, data, name):
        """Parsowanie listy (wołać poza pętlą programu)."""
        reps = repeaters.parse(data, name)
        self.rpt_all = reps
        self.names.set_list(reps)
        self._names_soon()
        return len(reps)

    async def _rpt_startup(self):
        run = lambda f, *a: self.loop.run_in_executor(None, f, *a)
        data, meta = await run(repeaters.cached)
        if data:
            try:
                await run(self._set_rpt, data, "cache")
            except repeaters.RepeaterError as e:
                log.warning("lista przemienników: %s", e)
        url = self.settings.get("rpt_url") or ""
        from_file = str((meta or {}).get("url", "")).startswith("plik")
        old = time.time() - float((meta or {}).get("time") or 0) > 7 * 86400
        if self.settings.get("rpt_auto", True) and url.startswith("https://") and old and not from_file:
            try:
                n = await run(lambda: self._set_rpt(repeaters.download(url), url))
                log.info("Odświeżono listę przemienników: %d", n)
            except Exception as e:
                log.warning("Lista przemienników nieodświeżona: %s", e)

    # ================================================================ nazwa stacji przy częstotliwości
    def _names_soon(self):
        def later():
            if self._name_timer:
                self._name_timer.cancel()
            self._name_timer = self.loop.call_later(0.08, lambda: self.loop.create_task(self._names_update()))
        if self.loop:
            try:
                self.loop.call_soon_threadsafe(later)
            except RuntimeError:
                pass

    def _own_name(self, hz):
        n = (self.settings.get("freq_names") or {}).get(str(hz))
        return {"name": n, "src": "own"} if n else None

    async def _names_update(self):
        st = self.cat.state
        s = self.settings
        center = repeaters.locator_to_latlon(s.get("locator"))
        km = float(s.get("name_max_km") or 0)
        fa, mode = st.get("freq_a"), st.get("mode_a")
        found = self.names.find(fa, mode, center, km)
        a = self._own_name(fa) or found
        ch = st.get("mem_ch") if st.get("vfo_mem") in ("MEM", "PMS") else None
        if a and a["src"] == "own":
            pass
        elif ch and self.cat.connected and self.cat.profile["caps"].get("mem_read"):
            tag = await self._channel_name(ch, fa)
            if tag:
                a = dict(found or {}, name=tag, src="mem", ch=ch)
                if found and found["name"].upper() not in tag.upper():
                    a["call"] = found["name"]
            elif a:
                a = dict(a, ch=ch)
            else:
                a = {"name": "", "src": "mem", "ch": ch}
        fb = st.get("freq_b")
        b = self._own_name(fb) or self.names.find(fb, mode, center, km)
        if a != self.app.get("name_a") or b != self.app.get("name_b"):
            self.notify({"name_a": a, "name_b": b})

    async def _channel_name(self, ch, freq):
        """Nazwa kanału zapisana w radiu; czytana raz i pamiętana."""
        k = (self.cat.model, ch)
        c = self._chan_names.get(k)
        if (not c or c["freq"] != freq) and not self.tools_busy and self.cat.protocol != "old":
            try:
                d = await self.loop.run_in_executor(None, self.tools.read_channel, ch)
            except Exception:
                d = None
            c = {"freq": freq, "name": ((d or {}).get("name") or "").strip()}
            self._chan_names[k] = c
        return c["name"] if c else ""

    def _remember_channels(self, rows):
        for d in rows or []:
            if d.get("ch"):
                self._chan_names[(self.cat.model, d["ch"])] = {"freq": d.get("freq"), "name": (d.get("name") or "").strip()}
        self._names_soon()

    def max_power(self):
        p = self.cat.profile or {}
        return p.get("band_power", {}).get(self.cat.state.get("band")) or p.get("max_power") or 100

    def pwr_top(self):
        """Koniec suwaka mocy: waty albo 100 % (Icom podaje moc w procentach)."""
        p = self.cat.profile or {}
        return 100 if p.get("caps", {}).get("pwr_pct") else self.max_power()

    def tuning_blocked(self):
        return "Trwa zapis lub odczyt pamięci radia - poczekaj na koniec" if self.tools_busy in WRITES else None

    # ================================================================ stan / rozgłaszanie
    def full_state(self):
        st = dict(self.cat.state)
        st.update(self.app)
        st.update(self.voice.status)
        # zawsze stan faktyczny, a nie zapamiętany z ostatniego nieudanego łączenia
        st["connected"] = self.cat.connected
        st["memories"] = self.settings.get("memories")
        return st

    def notify(self, d):
        """Zmiana stanu aplikacji (z dowolnego wątku)."""
        self.app.update({k: v for k, v in d.items() if k != "connected"})
        self._post({"t": "state", "s": d})

    def _cat_change(self, d):
        if "profile" in d and d.get("connected"):        # nowe radio: pola poprzedniego nie mogą zostać na ekranie
            now = self.cat.state                         # wątek CAT mógł już odczytać wartości nowego radia
            for k, v in RADIO_RESET.items():
                d.setdefault(k, now.get(k, v))
        if "profile" in d:
            self._post({"t": "profile", "profile": d.pop("profile")})
        if d.pop("lost", False):
            self._lost_at = time.time()
            self.want_conn = bool(self.settings.get("auto_reconnect", True)) and bool(self.settings.get("port"))
            if self.want_conn:
                d["error"] = (d.get("error") or "") + " – łączę ponownie, gdy wróci"
        if d.pop("ptt_fail", False):                     # nadajnik nie ruszył: PTT nie może zostać wciśnięte na ekranie
            self.voice.stop("PTT")
            self.audio.clear_tx()
            self.ptt_source = d["ptt_source"] = ""
            self.app["ptt_source"] = ""
        if d.get("connected") is False:
            self.voice.stop("rozłączono radio")
            if self.ptt_source:
                self.ptt_source = ""
                self.notify({"ptt_source": ""})
            self._chan_names.clear()
        if "band" in d:
            d["pwr_max"], d["po_max"] = self.pwr_top(), self.max_power()
            self.app.update(pwr_max=d["pwr_max"], po_max=d["po_max"])
        if d.keys() & {"freq_a", "freq_b", "mode_a", "vfo_mem", "mem_ch"}:
            self._names_soon()
        if "band" in d or "mode_a" in d:
            if self.voice.status.get("beacon") and "band" in d and d["band"] is not None:
                self.voice.stop("zmiana pasma")
        if "freq_a" in d and self.cat.state.get("band"):
            self._remember_band()
        self._post({"t": "state", "s": d})

    def _remember_band(self):
        b = self.cat.state.get("band")
        bm = self.settings.setdefault("band_mem", {})
        bm[b] = [self.cat.state.get("freq_a"), self.cat.state.get("mode_a")]
        self.cat.state["band_mem"] = bm

    def broadcast(self, msg):
        self._post(msg)

    def _post(self, msg):
        if self.loop is None:
            return
        try:
            self.loop.call_soon_threadsafe(self._send_all, msg)
        except RuntimeError:
            pass

    def _send_all(self, msg):
        enc = {}
        for c in list(self.clients.values()):
            if c.authed:
                if c.lang not in enc:
                    enc[c.lang] = json.dumps(i18n.walk(msg, c.lang), separators=(",", ":")).encode("utf8")
                c.send_text(enc[c.lang])

    def _on_pcm(self, pcm):
        self.rec.feed(pcm)
        if self.loop:
            self.loop.call_soon_threadsafe(self._audio_all, pcm)

    def _audio_all(self, pcm):
        """0x01 = PCM16 12 kHz, 0x04 = ramka Opus 40 ms (klienci, którzy ją umieją)."""
        want = [c for c in list(self.clients.values()) if c.authed and c.want_audio]
        for c in want:
            if not c.opus:
                c.send_bin(b"\x01" + pcm)
        comp = [c for c in want if c.opus]
        if not comp:
            self._opus = None
            return
        if self._opus is None:
            self._opus = opus.Encoder()
        for pkt in self._opus.feed(pcm):
            for c in comp:
                c.send_bin(b"\x04" + pkt)

    def _rec_label(self):
        st = self.cat.state
        return "%.4fMHz_%s" % ((st.get("freq_a") or 0) / 1e6, st.get("mode_a") or "")

    async def _updates(self):
        await asyncio.sleep(20)
        while True:
            if self.settings.get("update_check", True):
                try:
                    v = await self.loop.run_in_executor(None, update.latest, VERSION)
                    if v:
                        self.notify({"update": {"latest": v, "newer": update.newer(v, VERSION), "url": update.PAGE}})
                except Exception as e:
                    log.info("sprawdzenie nowej wersji: %s", e)
            await asyncio.sleep(24 * 3600)

    def _on_fft(self, line):
        if self.loop:
            self.loop.call_soon_threadsafe(self._bin_all, b"\x02" + line, "fft")

    def _on_scope(self, lo, hi, pts):
        """Linia widma RF z radia: częstotliwość dolna i górna (float64 LE), potem punkty 0-255."""
        if self.loop:
            self.loop.call_soon_threadsafe(self._bin_all, b"\x03" + struct.pack("<dd", lo, hi) + pts, "fft")

    def _bin_all(self, data, kind):
        for c in list(self.clients.values()):
            if c.authed and ((kind == "audio" and c.want_audio) or (kind == "fft" and c.want_fft)):
                c.send_bin(data)

    def _cat_raw(self, d, t):
        if self._raw_watchers:
            self._post({"t": "raw", "d": d, "x": t})

    def log_bridge(self, on):
        """Programy na tym komputerze przełączyły się na inne radio: zamknij stare połączenia, WSJT-X połączy się od nowa."""
        log.info("rigctld steruje radiem %s", "na serwerze" if on else "tego komputera")
        if self.rigctld:
            self.rigctld.kick()

    # ================================================================ PTT
    def set_ptt(self, on, source):
        """Zwraca None gdy OK, albo tekst błędu. Wołane z pętli programu i z wątku VOICE CQ."""
        with self._ptt_lock:
            if not self.cat.connected:
                return "Radio nie jest połączone"
            if on and self.cat.profile["caps"].get("ptt") is False:
                return "%s nie włącza nadawania przez CAT" % self.cat.profile["name"]
            if on and self.app.get("swr_trip"):
                return "Nadawanie zablokowane po wysokim SWR (%.1f). Sprawdź antenę i naciśnij ODBLOKUJ" % self.app["swr_trip"]
            if on and source == "rignet" and time.time() - self.bridge_seen > 2:
                return "Utracono łączność z programem na PC"
            if on:
                if self.tools_busy:
                    return "Trwa odczyt lub zapis danych w radiu - nadawanie po zakończeniu"
                if source.startswith("ws:"):
                    c = self.clients.get(source[3:])
                    if c and not c.local and not self.settings.get("allow_remote_ptt"):
                        return "Nadawanie z telefonu jest wyłączone w Ustawieniach PC"
                if self.ptt_source and self.ptt_source != source:
                    if self.ptt_source != "voice":
                        return "PTT trzyma inne źródło (%s)" % self._src_name(self.ptt_source)
                    self.audio.clear_tx()               # ręczny PTT przejmuje nadawanie od VOICE CQ
                if source != "voice" and self.voice.busy():
                    self.voice.stop("ręczny PTT")
                if source != self.ptt_source:
                    self.ptt_since = time.time()
                    self._swr_hits = 0
                    self.cat.state["swr"] = 0       # wskazanie z poprzedniego nadawania jest nieaktualne
                self.ptt_source = source
                self.ptt_keepalive = time.time()
                if self.cat.ptt(True) is False:
                    self.ptt_source = ""
                    return self.cat.last_error or "Radio nie przyjęło polecenia nadawania"
            else:
                if self.ptt_source and source not in (self.ptt_source, "panic"):
                    return "PTT trzyma inne źródło (%s)" % self._src_name(self.ptt_source)
                self.audio.clear_tx()
                self.ptt_source = ""
                self.cat.ptt(False)
        self.notify({"ptt_source": self.ptt_source})
        return None

    def _src_name(self, src):
        if src.startswith("ws:"):
            c = self.clients.get(src[3:])
            return "panel WWW" if c and c.web else "panel PC" if c and c.local else "telefon"
        return {"test": "test PTT", "voice": "VOICE CQ", "rigctld": "WSJT-X / rigctld", "rignet": "WSJT-X / rigctld"}.get(src, src)

    def _voice_ptt(self, on, source):
        return self.set_ptt(on, "voice")

    async def _watchdog(self):
        while True:
            await asyncio.sleep(0.25)
            src = self.ptt_source
            now = time.time()
            self._swr_guard()
            if self.rec.on and now - self._rec_tick >= 1:
                self._rec_tick = now
                self.notify({"rec_s": self.rec.seconds()})
            if not src or not self.ptt_source:
                continue
            if src == "voice" and not self.voice.busy():
                self.set_ptt(False, "panic")
                continue
            max_tx = float(self.settings.get("max_tx_s", 180))
            if (src.startswith("ws:") and now - self.ptt_keepalive > 1.5) or (src == "rignet" and now - self.bridge_seen > 2):
                log.warning("PTT: brak sygnału od klienta - odpuszczam")
                self.set_ptt(False, "panic")
                self.notify({"error": "PTT zwolnione - utracono łączność z klientem"})
            elif src != "voice" and now - self.ptt_since > max_tx:
                self.set_ptt(False, "panic")
                self.notify({"error": "PTT zwolnione - przekroczony limit nadawania %d s" % max_tx})

    def _swr_guard(self):
        """SWR powyżej granicy przez ponad pół sekundy przerywa nadawanie i blokuje je do potwierdzenia."""
        st = self.cat.state
        lim = float(self.settings.get("swr_limit") or 0)
        v = st.get("swr") or 0
        if not (lim and self.cat.connected and st.get("tx") and not st.get("atu_tuning") and v >= lim):
            self._swr_hits = 0
            if not st.get("tx") and v:
                st["swr"] = 0           # stare wskazanie nie może przerwać następnego nadawania
            return
        self._swr_hits += 1
        if self._swr_hits < 3:
            return
        self._swr_hits = 0
        log.warning("SWR %.1f >= %.1f - przerywam nadawanie", v, lim)
        first = not self.app.get("swr_trip")
        self.app["swr_trip"] = v
        self.voice.stop("wysokie SWR")
        if self.ptt_source:
            self.set_ptt(False, "panic")
        else:                                   # nadajnik włączony mikrofonem przy radiu: próbujemy, ale radio może nie posłuchać
            self.cat.ptt(False)
        if first:
            self.notify({"swr_trip": v, "error": "Wysokie SWR: %.1f. Nadawanie przerwane – sprawdź antenę" % v})

    # ================================================================ klienci
    def client_open(self, c):
        self.clients[c.id] = c
        if c.local:
            self._welcome(c)
        self._count()

    def client_close(self, c):
        self.clients.pop(c.id, None)
        self._raw_watchers.discard(c.id)
        if self.ptt_source == "ws:" + c.id or (c.kind == "bridge" and self.ptt_source == "rignet"):
            self.set_ptt(False, "panic")
        self._count()

    def _count(self):
        n = sum(1 for c in self.clients.values() if c.authed and not c.local)
        self.notify({"remote_clients": n,
                     "remote_list": [c.name for c in self.clients.values() if c.authed and not c.local]})

    def _welcome(self, c):
        prof = self.cat.public_profile() if self.cat.connected else None
        if not prof:
            # radio niepołączone/wyłączone: profil ostatniego (albo wybranego) modelu, żeby telefon
            # mógł pokazać panel i przycisk włączenia
            m = self.settings.get("model")
            if m not in rigs.PROFILES:
                m = self.settings.get("last_model")
            if m not in rigs.PROFILES:
                m = "FTDX10"
            prof = dict(rigs.public_profile(m, rigs.PROFILES[m]), offline=True)
        msg = {"t": "welcome", "state": self.full_state(), "profile": prof,
               "models": rigs.model_list(),
               "spots": list(self.cluster.spots)[:60], "voice": self.voice.listing(), "id": c.id,
               "local": c.local, "version": VERSION, "codecs": ["opus"] if opus.available else [],
               "catalog": self._catalog()}
        if c.local:
            msg["settings"] = self.settings.public()
            msg["server"] = bool(self.settings.get("server_mode"))
            msg["ports"] = list_ports()
            msg["audio_devices"] = audiomod.list_devices()
        c.send_json(msg)

    def client_bin(self, c, data):
        if not c.authed or not data:
            return
        own = self.ptt_source == "ws:" + c.id
        if own:
            self.ptt_keepalive = time.time()
        elif not (self.ptt_source == "rignet" and c.web and c.kind == "bridge"):
            return
        if data[0] == 0x10:                 # dźwięk z WSJT-X ma ustawiony poziom, wzmocnienie mikrofonu go nie dotyczy
            self.audio.push_tx_pcm12(data[1:], None if own else 1.0)
        elif data[0] == 0x11 and opus.available:        # mikrofon w Opus
            if c.opus_dec is None:
                c.opus_dec = opus.Decoder()
            self.audio.push_tx_pcm12(c.opus_dec.decode(data[1:]))

    async def client_msg(self, c, m):
        t = m.get("t")
        if t == "hello":
            if not c.authed:
                err = self.pin_error(c.ip, m.get("pin", ""))
                if err:
                    c.send_json({"t": "auth_failed", "msg": err})
                    await asyncio.sleep(1.0)
                    c.closed = True
                    c.writer.close()
                    return
                c.authed = True
            c.name = str(m.get("name") or c.name)[:40]
            c.kind = m.get("kind", c.kind)
            if m.get("lang") in i18n.LANGS:
                c.lang = m["lang"]
            c.want_audio = bool(m.get("audio", c.want_audio))
            c.want_fft = bool(m.get("fft", True))
            c.opus = opus.available and "opus" in (m.get("codecs") or [])
            if c.local and not c.web and c.kind == "pc":
                self.link.leave()               # na ekranie znów jest panel tego komputera
            if not c.local:
                self._welcome(c)
                log.info("Klient zdalny: %s (%s)", c.name, c.ip)
            self._count()
            return
        if not c.authed:
            return
        if t == "sub":
            if "audio" in m:
                c.want_audio = bool(m["audio"])
            if "fft" in m:
                c.want_fft = bool(m["fft"])
            if "codecs" in m:
                c.opus = opus.available and "opus" in (m["codecs"] or [])
            return
        if t == "ping":
            c.send_json({"t": "pong", "ts": m.get("ts")})
            return
        if t == "tool":
            remote_ok = m.get("op") == "cat_item_set" and m.get("id") in ("os", "ct", "cn", "cn991", "vm", "chu", "chd")
            if m.get("op") in LOCAL_ONLY and not c.local and not remote_ok:
                c.send_json({"t": "error", "msg": "Ta funkcja jest dostępna tylko na PC"})
                return
            self.loop.create_task(self._tool(c, m))
            return
        if t != "cmd":
            return
        cmd = m.get("c")
        if cmd in LOCAL_ONLY and not c.local:
            c.send_json({"t": "error", "msg": "Ta funkcja jest dostępna tylko na PC"})
            return
        try:
            err = await self._command(c, cmd, m)
        except (CatError, IkError) as e:
            err = str(e)
        except Exception as e:
            log.exception("cmd %s", cmd)
            err = "%s: %s" % (cmd, e)
        if err:
            c.send_json({"t": "error", "msg": err})

    async def _command(self, c, cmd, m):
        cat = self.cat
        s = self.settings
        src = "ws:" + c.id
        if not c.local and not s.get("allow_remote_ptt") and \
                (cmd in REMOTE_TX or (cmd == "action" and m.get("a") == "atu_tune")):
            return "Nadawanie z telefonu jest wyłączone w Ustawieniach PC"
        if cmd in TUNING and self.tuning_blocked():
            return self.tuning_blocked()
        if self.tools_busy and (cmd in REMOTE_TX or (cmd == "action" and m.get("a") == "atu_tune")):
            return "Trwa odczyt lub zapis danych w radiu - nadawanie po zakończeniu"
        if cmd == "ptt":
            if not m.get("on") and self.ptt_source and self.ptt_source != src:
                return None                     # spóźnione puszczenie - nadaje już ktoś inny
            err = self.set_ptt(bool(m.get("on")), src)
            if err:
                c.send_json({"t": "ptt_refused", "msg": err})
            elif m.get("on") and (not c.local or m.get("mic")) and not self.audio.can_tx():
                return "Nadajesz bez dźwięku: na PC nie działa audio do radia (Ustawienia → Audio)"
            return err
        if cmd == "bridge_alive":
            if c.web and c.kind == "bridge":
                self.bridge_seen = time.time()
            return None
        if cmd == "swr_reset":
            self.app["swr_trip"] = 0
            self.notify({"swr_trip": 0, "error": ""})
            return None
        if cmd == "rec":
            if not m.get("on"):
                self.rec.stop()
                return None
            if not self.audio.running:
                return "Najpierw włącz AUDIO – bez dźwięku z radia nie ma czego nagrywać"
            return self.rec.start()
        if cmd == "rec_folder":
            if sys.platform == "win32" and not s.get("server_mode"):
                os.startfile(rec_dir())
            return None
        if cmd == "ptt_keepalive":
            if self.ptt_source == src:
                self.ptt_keepalive = time.time()
            return None
        if cmd == "panic":
            self.voice.stop("STOP")
            self.set_ptt(False, "panic")
            return None
        if cmd == "connect":
            port = m.get("port") or s.get("port")
            s.update({"port": port, "baud": int(m.get("baud", 0) or 0), "model": m.get("model", "auto"),
                      "stopbits": int(m.get("stopbits", 0) or 0)})
            s.save()
            err = await self.loop.run_in_executor(None, self._connect, port, s["baud"], s["model"], s["stopbits"])
            self.want_conn = not err and bool(s.get("auto_reconnect", True))
            return err
        if cmd == "cat_test":
            if self.diag:
                return "Test połączenia już trwa"
            port = m.get("port") or s.get("port")
            if not port:
                return "Najpierw wybierz port COM radia w Ustawieniach"
            if self.ptt_source:
                return "Najpierw zakończ nadawanie"
            self.loop.create_task(self._cat_test(c, port, m.get("model") or "auto"))
            return None
        if cmd == "cat_test_stop":
            if self.diag:
                self.diag.stop = True
            return None
        if cmd == "ptt_test":
            self.loop.create_task(self._ptt_test(c))
            return None
        if cmd == "disconnect":
            self.want_conn = False
            self.voice.stop("rozłączenie")
            await self.loop.run_in_executor(None, cat.disconnect)
            if self.audio.mode == "sim":
                self.audio.stop()
                self.notify({"audio": "off"})
            return None
        if cmd == "power_on_port":
            if cat.connected:
                cat.power(True)
                return None
            port = s.get("port")
            if not port:
                return "Najpierw wybierz port COM radia w Ustawieniach"
            self.want_conn = bool(s.get("auto_reconnect", True))
            self._lost_at = time.time()
            mdl = s.get("model") if s.get("model") in rigs.PROFILES else s.get("last_model")
            if mdl not in rigs.PROFILES:
                mdl = "FTDX10"
            p = rigs.PROFILES[mdl]
            if p["caps"].get("power_onoff"):
                try:
                    await self.loop.run_in_executor(None, lambda: power_on_any(port, mdl, s.get("baud") or 0, s.get("stopbits") or 0, s))
                except Exception as e:
                    return "Nie udało się włączyć radia: %s" % e
                wait = {"new": 3.0, "old": 2.0}.get(p["protocol"], 5.0)
                self.notify({"info": "Wysłano polecenie włączenia - łączę za %d s…" % wait})
                await asyncio.sleep(wait)
            return await self.loop.run_in_executor(None, self._connect, port, s["baud"],
                                                   mdl if p["protocol"] == "old" else s["model"], s["stopbits"])
        if cmd in ("firewall_check", "firewall_fix"):
            self.loop.create_task(self._firewall_notify(c, fix=cmd == "firewall_fix"))
            return None
        if cmd == "ports":
            if self.audio.mode != "dev":
                await self.loop.run_in_executor(None, audiomod.refresh_devices)
            c.send_json({"t": "ports", "ports": list_ports(), "audio_devices": audiomod.list_devices()})
            return None
        if cmd == "freq_name":
            names = s.setdefault("freq_names", {})
            name = str(m.get("name") or "").strip()[:24]
            if name:
                names[str(int(m["hz"]))] = name
            else:
                names.pop(str(int(m["hz"])), None)
            s.save()
            self._names_soon()
            return None
        if cmd == "audio_start":
            simulate = (cat.port or "").upper().startswith("SIM") and not m.get("in")
            if m.get("in") is not None:
                s["audio_in"], s["audio_out"] = m.get("in") or "", m.get("out") or ""
                s.save()
            ok = await self.loop.run_in_executor(None, self.audio.start, s["audio_in"] or None,
                                                 s["audio_out"] or None, simulate)
            return None if ok else self.app.get("audio_error")
        if cmd == "audio_stop":
            self.voice.stop("audio stop")
            self.rec.stop()
            self.audio.stop()
            self.notify({"audio": "off"})
            return None
        if cmd == "settings_set":
            return await self._settings_set(m.get("settings") or {})
        if cmd in ("link_search", "link_open", "link_forget"):
            return await remote_link.handle(self, c, m)
        if cmd == "remote_pin_new":
            s["remote_pin"] = "%06d" % secrets.randbelow(1000000)
            s.save()
            c.send_json({"t": "settings", "settings": s.public()})
            return None
        if cmd == "admin_pw_set":
            if not s.get("server_mode"):
                return "Hasło dotyczy tylko serwera"
            new = str(m.get("new") or "")
            if self.sessions.blocked(c.ip):
                return "Za dużo błędnych prób - odczekaj minutę"
            if not await self.loop.run_in_executor(None, webauth.check_hash, str(m.get("old") or ""), s.get("admin_pw", "")):
                self.sessions.failed(c.ip)
                return "Złe hasło"
            if len(new) < webauth.MIN_LEN:
                return "Hasło musi mieć co najmniej %d znaków" % webauth.MIN_LEN
            s["admin_pw"] = await self.loop.run_in_executor(None, webauth.make_hash, new)
            s.save()
            self.sessions.drop()
            for x in list(self.clients.values()):
                if x.web:
                    x.send_json({"t": "relogin"})
                    self.loop.call_later(0.5, x.writer.close)
            return None
        if cmd == "cat_raw":
            self._raw_watchers.add(c.id)
            raw = (m.get("x") or "").strip().upper()
            if not raw:
                return None
            if cat.protocol in ("civ", "kenwood", "kenth"):
                try:
                    r = await self.loop.run_in_executor(None, cat.query, m["x"].strip() if cat.protocol == "kenth" else raw)
                except IkError as e:
                    r = str(e)
                c.send_json({"t": "cat_raw", "q": raw, "r": r or "(brak odpowiedzi – polecenie ustawiające albo nieobsługiwane)"})
                return None
            if cat.protocol == "old":
                parts = raw.split("/")
                try:
                    r = await self.loop.run_in_executor(None, cat.query_hex, parts[0],
                                                        int(parts[1]) if len(parts) > 1 else 0)
                except (ValueError, CatError, Exception) as e:
                    r = "błąd: %s (format: 00 00 00 00 03 /5 – bajty hex, po '/' liczba bajtów odpowiedzi)" % e
                c.send_json({"t": "cat_raw", "q": raw, "r": r or "(brak odpowiedzi)"})
                return None
            if not raw.endswith(";"):
                raw += ";"
            r = await self.loop.run_in_executor(None, cat.query, raw, 1.0)
            c.send_json({"t": "cat_raw", "q": raw, "r": r or "(brak odpowiedzi - polecenie ustawiające lub nieobsługiwane)"})
            return None
        if cmd == "cluster_cmd":
            self.cluster.send(m.get("x", ""))
            return None
        # ---------------- polecenia radia
        if not cat.connected:
            return "Radio nie jest połączone"
        if cmd == "freq":
            cat.set_freq(int(m["hz"]), m.get("vfo", "A"))
        elif cmd == "step":
            vfo = m.get("vfo", "A")
            cur = cat.state.get("freq_a" if vfo == "A" else "freq_b") or 0
            stp = int(m.get("step", 0)) or 0
            hz = cur + int(m["hz"])
            if m.get("snap") and stp > 1:
                hz = round(hz / stp) * stp
            cat.set_freq(hz, vfo)
        elif cmd == "mode":
            if not cat.set_mode(m["m"]):
                return "Tryb %s nie jest dostępny w %s" % (m["m"], cat.model)
            if self.voice.status.get("beacon"):
                self.voice.stop("zmiana trybu")
        elif cmd == "band":
            self.voice.stop("zmiana pasma")
            ft = self.app.get("wsjtx_mode") if self.app.get("wsjtx_mode") in ("FT8", "FT4") else None
            if not cat.set_band(m["b"], ft, s.get("auto_sideband", True)):
                return "Pasmo %s niedostępne w %s" % (m["b"], cat.model)
        elif cmd == "level":
            cat.set_level(m["n"], m["v"])
        elif cmd == "toggle":
            if not cat.toggle(m["n"], m.get("on")):
                return "Nieznana funkcja %s" % m["n"]
        elif cmd == "select":
            cat.select(m["n"], m["v"])
        elif cmd == "action":
            cat.action(m["a"])
        elif cmd == "clar_step":
            cat.clar_step(m["hz"])
        elif cmd == "mem_store":
            i = int(m["i"])
            mem = s.get("memories") or [None] * 6
            st = cat.state
            mem[i] = {"f": st.get("freq_a"), "m": st.get("mode_a"), "n": (self.app.get("name_a") or {}).get("name", "")}
            if "FM" in (st.get("mode_a") or "") and st.get("rpt_shift") is not None:
                mem[i].update({"sh": st.get("rpt_shift"), "ct": st.get("tone_mode"), "cn": st.get("tone")})
            s["memories"] = mem
            s.save()
            self.notify({"memories": mem})
        elif cmd == "mem_recall":
            mem = (s.get("memories") or [None] * 6)[int(m["i"])]
            if not mem:
                return "Pamięć M%d jest pusta" % (int(m["i"]) + 1)
            cat.set_freq(mem["f"])
            if mem.get("m") and mem["m"] != cat.state.get("mode_a"):
                cat.set_mode(mem["m"])
            if mem.get("sh") is not None:
                tn = mem.get("cn")
                self.tools.apply_fm(mem["sh"], mem.get("ct") or 0,
                                    menudefs.CTCSS[tn] if tn is not None and tn < len(menudefs.CTCSS) else None)
        elif cmd == "voice_tx":
            return self.voice.transmit(int(m["slot"]))
        elif cmd == "voice_name":
            self.voice.set_name(int(m["slot"]), str(m.get("name", "")))
            self.broadcast({"t": "voice", "voice": self.voice.listing()})
        elif cmd == "voice_stop":
            self.voice.stop("STOP")
        elif cmd == "beacon_start":
            s["beacon_pause"], s["beacon_minutes"] = m.get("pause", 10), m.get("minutes", 10)
            return self.voice.start_beacon(int(m["slot"]), s["beacon_pause"], s["beacon_minutes"])
        elif cmd == "spot_tune":
            hz = int(round(float(m["khz"]) * 1000))
            cat.set_freq(hz)
            b = rigs.band_of(cat.profile, hz)
            if b is None:
                return "%.1f kHz poza pasmami %s" % (hz / 1000, cat.model)
            self._spot_mode(hz, m.get("comment", ""))
        elif cmd == "wsjtx_mode":
            mode = m["m"]
            cat.set_mode("DATA-U" if "DATA-U" in cat.profile["modes"] else "USB")
            if self.wsjtx:
                return self.wsjtx.set_mode(mode)
            return "Odbiór UDP WSJT-X jest wyłączony"
        else:
            return "Nieznane polecenie: %s" % cmd
        return None

    def _spot_mode(self, hz, comment):
        cmt = comment.upper()
        if "FT8" in cmt or "FT4" in cmt:
            want = "DATA-U"
        elif "CW" in cmt.split() or self._cw_segment(hz):
            want = "CW-U"
        else:
            want = rigs.default_sideband(hz)
        modes = self.cat.profile["modes"]
        if want not in modes:
            want = {"DATA-U": "USB", "CW-U": "CW-L"}.get(want, want)
        if want in modes and want != self.cat.state.get("mode_a"):
            self.cat.set_mode(want)

    def _cw_segment(self, hz):
        b = rigs.band_entry(self.cat.profile, rigs.band_of(self.cat.profile, hz) or "")
        if not b or hz >= 30_000_000:
            return False
        if b[0] == "30":
            return hz < 10_130_000
        return hz < b[1] + 60_000

    async def _cat_test(self, c, port, model):
        """Test połączenia: na czas testu program oddaje port, a po nim wraca do poprzedniego stanu."""
        s = self.settings
        was, want = self.cat.connected, self.want_conn
        self.want_conn = False
        self.voice.stop("test")
        send = lambda d: self.loop.call_soon_threadsafe(c.send_json, dict(d, t="cat_test"))
        d = self.diag = Diag(port, model if model in rigs.PROFILES else "auto", dict(s), c.lang, lambda t: send({"step": t}), VERSION)
        try:
            if was:
                await self.loop.run_in_executor(None, self.cat.disconnect)
            r = await self.loop.run_in_executor(None, d.run)
            ok = r["ok"]
            if ok:                       # następne łączenie zacznie od tego, co zadziałało
                for k in {ok.get("model") or model, model}:
                    portmod.remember(s, port, k, {"baud": ok["baud"], "stop": ok["stop"], "rts": ok["rts"], "dtr": ok["dtr"]})
                s.save()
            send({"done": True, "ok": bool(ok), "baud": (ok or {}).get("baud", 0), "model": (ok or {}).get("model", ""), "advice": r["advice"],
                  "raw": r["text"]})
        except DiagStop:
            send({"done": True, "stopped": True, "ok": False, "advice": [], "raw": "\n".join(d.out)})
        except Exception as e:
            log.exception("test połączenia")
            send({"done": True, "ok": False, "advice": [str(e)], "raw": "\n".join(d.out)})
        finally:
            self.diag = None
            self.want_conn = want
            self._lost_at = time.time()

    async def _ptt_test(self, c):
        """Sekunda nadawania wybraną metodą PTT i sprawdzenie, czy radio samo potwierdza nadawanie."""
        err = self.set_ptt(True, "test")
        if err:
            c.send_json({"t": "error", "msg": err})
            return
        try:
            await asyncio.sleep(1.2)
            tx, reads = bool(self.cat.state.get("tx")), self.cat.reads_tx()
        finally:
            self.set_ptt(False, "test")
        await asyncio.sleep(0.9)
        still = reads and bool(self.cat.state.get("tx"))
        if not reads:
            m = "Sprawdź na wyświetlaczu, czy radio przez sekundę nadawało. Ten model nie zgłasza nadawania przez CAT."
        elif still:
            m = "UWAGA: radio nadal nadaje po puszczeniu PTT! Wyłącz nadawanie w radiu i sprawdź, czy linia RTS lub DTR nie trzyma PTT."
        elif tx:
            m = "PTT działa: radio potwierdziło nadawanie i wróciło na odbiór."
        else:
            m = "Radio nie przeszło na nadawanie. Zmień metodę PTT (CAT, RTS, DTR) albo port PTT."
        c.send_json({"t": "ptt_test", "ok": tx and not still if reads else None, "msg": m})

    def _connect(self, port, baud, model, stopbits, quiet=False):
        self._connecting = True
        try:
            self.cat.connect(port, int(baud or 0), model or "auto", int(stopbits or 0), quick=quiet)
        except Exception as e:
            if not quiet:
                self.notify({"connected": False, "error": str(e), "waiting": self.want_conn})
            return str(e)
        finally:
            self._connecting = False
        self.notify({"error": "", "waiting": False, "pwr_max": self.pwr_top(), "po_max": self.max_power(),
                     "catalog": self._catalog()})
        if self.settings.get("server_mode") and not self.ptt_source and self.cat.profile["caps"].get("ptt") is not False:
            try:                        # serwer bez nadzoru: po awarii lub restarcie w trakcie nadawania radio ma wrócić na odbiór
                self.cat.ptt(False)
            except Exception as e:
                log.warning("zwolnienie PTT po połączeniu: %s", e)
        if self.settings.get("last_model") != self.cat.model or self.settings.get("serial_ok") != self._serial_saved:
            self.settings["last_model"] = self.cat.model
            self._serial_saved = dict(self.settings.get("serial_ok") or {})
            self.settings.save()
        if (self.settings.get("clock_autosync", True) and self.cat.profile["caps"].get("dt")):
            try:
                self.tools.sync_clock(self._pc_tz_minutes())
                self.notify({"info": "Zegar radia ustawiony wg PC"})
            except Exception as e:
                log.warning("sync zegara: %s", e)
        if self.settings.get("audio_autostart") and (not self.audio.can_tx() or self.audio.stalled()):
            simulate = port.upper().startswith("SIM") and not self.settings.get("audio_in")
            self.audio.start(self.settings.get("audio_in") or None, self.settings.get("audio_out") or None, simulate)
        return None

    async def _settings_set(self, new):
        s = self.settings
        old = dict(s)
        allowed = set(s.keys()) - {"memories", "band_mem", "freq_names", "remote_prep_backup", "remote_pin", "admin_pw", "server_mode", "link_servers", "serial_ok", "cfg_ver",
                                 "https_port"}
        for k, v in new.items():
            if k in allowed:
                s[k] = v
        s.save()
        if self.cat.connected and any(old.get(k) != s.get(k) for k in ("cat_rts", "cat_dtr", "ptt_line", "ptt_port", "stopbits", "civ_addr")):
            self.notify({"info": "Zmiany portu i PTT zadziałają po ponownym połączeniu z radiem"})
        self.cat.poll_interval = float(s.get("poll", 0.15))
        self.audio.mic_gain = max(0.1, min(4.0, float(s.get("mic_gain") or 100) / 100))
        if bool(old.get("cat_ai", True)) != bool(s.get("cat_ai", True)):
            self.cat.set_auto_info(bool(s.get("cat_ai", True)))
        if not s.get("auto_reconnect", True):
            self.want_conn = False
        if not s.get("swr_limit") and self.app.get("swr_trip"):         # ochrona wyłączona: blokada też znika
            self.app["swr_trip"] = 0
            self.notify({"swr_trip": 0, "error": ""})
        if any(old.get(k) != s.get(k) for k in ("link_rig", "link_rx_out", "link_tx_in")):
            self.link.reconfigure()
        self._names_soon()
        if (old["remote_enabled"], old["http_port"]) != (s["remote_enabled"], s["http_port"]):
            await self._start_http()
            if s["remote_enabled"]:
                self.loop.create_task(self._firewall_notify())
        if (old["rigctld_enabled"], old["rigctld_port"]) != (s["rigctld_enabled"], s["rigctld_port"]):
            if s["rigctld_enabled"]:
                await self._start_rigctld()
            elif self.rigctld:
                await self.rigctld.stop()
                self.rigctld = None
                self.notify({"rigctld": "off"})
        if (old["cluster_enabled"], old["cluster_host"], old["cluster_port"], old["callsign"]) != \
                (s["cluster_enabled"], s["cluster_host"], s["cluster_port"], s["callsign"]):
            if s["cluster_enabled"]:
                self.cluster.start(s["cluster_host"], s["cluster_port"], s["callsign"])
            else:
                self.cluster.stop()
        if not s.get("allow_remote_ptt") and self.ptt_source.startswith("ws:"):
            c = self.clients.get(self.ptt_source[3:])
            if c and not c.local:
                self.set_ptt(False, "panic")
        for c in self.clients.values():
            if c.local:
                c.send_json({"t": "settings", "settings": s.public()})
        return None

    # ================================================================ HTTP API
    def http_api(self, method, path, q, body, local):
        if path.startswith("/api/voice/"):
            name = path[len("/api/voice/"):]
            slot = name.split(".")[0]
            if not slot.isdigit() or not 1 <= int(slot) <= 5:
                return 404, "text/plain", b"slot"
            slot = int(slot)
            if method == "GET":
                p = self.voice.path(slot)
                if not os.path.exists(p):
                    return 404, "text/plain", b"empty"
                with open(p, "rb") as f:
                    return 200, "audio/wav", f.read()
            if method == "POST" and local:
                try:
                    self.voice.save(slot, body)
                except ValueError as e:
                    return 400, "text/plain", str(e).encode()
                self.broadcast({"t": "voice", "voice": self.voice.listing()})
                return 200, "application/json", b'{"ok":true}'
            if method == "DELETE" and local:
                self.voice.delete(slot)
                self.broadcast({"t": "voice", "voice": self.voice.listing()})
                return 200, "application/json", b'{"ok":true}'
        if path.startswith("/api/rec") and local:
            name = path[len("/api/rec/"):]
            if not name:
                return 200, "application/json", json.dumps({"items": self.rec.listing(), "folder": rec_dir()}).encode()
            p = self.rec.path(name)
            if not p:
                return 404, "text/plain", b"404"
            if method == "DELETE":
                if self.rec.on and self.rec.file == name:
                    return 400, "text/plain", "To nagranie jeszcze trwa".encode()
                os.remove(p)
                return 200, "application/json", b'{"ok":true}'
            with open(p, "rb") as f:
                return 200, "attachment:" + name, f.read()
        if path == "/api/settings" and local:
            if method == "GET":
                return 200, "attachment:TRX-Console-settings-%s.json" % time.strftime("%Y-%m-%d"), json.dumps(
                    backup.export(self.settings, VERSION), ensure_ascii=False, indent=1).encode("utf8")
            if method == "POST" and len(body) < 2_000_000:
                try:
                    new = backup.read(json.loads(body.decode("utf8")))
                except (ValueError, UnicodeDecodeError) as e:
                    return 400, "text/plain", ("To nie jest kopia ustawień TRX Console" if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)) else str(e)).encode()
                direct = {k: new.pop(k) for k in ("memories", "freq_names", "link_servers", "remote_prep_backup") if k in new}
                self.settings.update(direct)
                self.loop.create_task(self._settings_set(new))
                if "memories" in direct:
                    self.notify({"memories": direct["memories"]})
                return 200, "application/json", json.dumps({"ok": True, "count": len(new) + len(direct)}).encode()
        if path == "/api/state":
            return 200, "application/json", json.dumps(self.full_state()).encode()
        return 404, "text/plain", b"404"

    async def shutdown(self):
        self.voice.stop("zamknięcie")
        self.rec.stop()
        if self.ptt_source:
            self.set_ptt(False, "panic")
        self.audio.stop()
        self.cat.disconnect()
        self.settings.save()
        for h in (self.http, self.https, self.link):
            if h:
                await h.stop()


# ---------------------------------------------------------------- narzędzia radia (wywoływane z klientów)
async def _tool(self, c, m):
    op = m.get("op")
    rid = m.get("rid")

    def reply(data=None, error=None):
        self.loop.call_soon_threadsafe(c.send_json, {"t": "tool", "op": op, "rid": rid, "data": data, "error": error})

    def progress(i, n, label=""):
        self.loop.call_soon_threadsafe(c.send_json, {"t": "progress", "op": op, "i": i, "n": n, "label": label})

    if op in BULK:
        if self.tools_busy:
            return reply(error="Trwa inna operacja: %s" % self.tools_busy)
        if self.ptt_source or self.voice.busy():
            return reply(error="Najpierw zakończ nadawanie")
        self.tools_busy = op
    T = self.tools
    try:
        run = lambda f, *a: self.loop.run_in_executor(None, f, *a)
        if op in NO_RADIO:
            m["_cid"] = c.id
            data = await _rpt_op(self, op, m, run)
            return reply(data)
        if not self.cat.connected:
            raise ToolError("Radio nie jest połączone")
        if op == "cat_item_set" and self.cat.protocol == "old" and m.get("id") in ("os", "ct", "cn"):
            return reply({"ok": bool(self.cat.engine.fm_item(m["id"], m.get("v") or 0))})
        if op in NEW_ONLY and self.cat.protocol == "old":
            raise ToolError("%s używa starego (binarnego) protokołu CAT – ta funkcja jest niedostępna. "
                            "Pamięci zaprogramuj przez eksport CSV do CHIRP." % self.cat.model)
        if op == "catalog":
            data = {"items": self._catalog()}
        elif op == "rpt_tune":
            r = next((x for x in self.rpt_views.get(c.id, []) if x["id"] == m.get("id")), None)
            if not r:
                raise ToolError("Lista się zmieniła - odśwież ją")
            if self.tuning_blocked():
                raise ToolError(self.tuning_blocked())
            self.cat.set_freq(r["out_hz"])
            want = "C4FM" if r.get("mode") == "C4FM" and "C4FM" in self.cat.profile["modes"] else "FM"
            if want in self.cat.profile["modes"]:
                self.cat.set_mode(want)
            ik = isinstance(T, EngineTools)
            if ik:
                T.apply_fm(r.get("shift", 0), 2 if r.get("ctcss") else 0, r.get("ctcss"), r.get("offset_hz"))
            else:
                T.apply_fm(r.get("shift", 0), 2 if r.get("ctcss") else 0, r.get("ctcss"), r.get("offset_hz"))
            data = {"call": r["call"], "hz": r["out_hz"], "warn": ""}
            caps = self.cat.profile["caps"]
            if (ik or self.cat.protocol == "old") and r.get("shift") and not caps.get("rpt") and (not ik or not caps.get("split")):
                data["warn"] = "To radio nie ustawia przesunięcia przez CAT - ustaw je ręcznie"
            key = RPT_KEY.get(r["band"])
            if r.get("shift") and key and self.cat.protocol == "new" and not self.tools_busy:
                have = (await run(T.repeater_offsets)).get(key)
                need = round(r["offset_hz"] / 1000)
                if have is not None and have != need:
                    data["warn"] = "Radio ma przesunięcie %g MHz, a %s wymaga %g MHz" % (have / 1000, r["call"], need / 1000)
                    data["offset"] = {"band": key, "khz": need}
        elif op == "cat_all":
            data = await run(T.cat_read_all)
        elif op == "cat_item_set":
            data = await run(T.cat_set, m["id"], m.get("v"))
        elif op == "cat_item_read":
            it = T.cat_items()[m["id"]]
            data = await run(T.cat_read, it)
        elif op == "menu_defs":
            data = {"model": self.cat.model, "items": [{k: x[k] for k in ("key", "name", "group", "field", "digits")}
                                                       for x in T.menu_defs()]}
        elif op == "menu_read_all":
            data = await run(lambda: T.menu_read_all(progress=lambda i, n: progress(i, n, "Odczyt menu")))
        elif op == "menu_read":
            v, raw = await run(T.menu_read, m["key"])
            data = {"key": m["key"], "value": v, "raw": raw}
        elif op == "menu_write":
            data = await run(T.menu_write, m["key"], m["v"])
        elif op == "menu_restore":
            w, skipped, failed = await run(lambda: T.menu_restore(m["backup"], m.get("only_changed", True),
                                                          progress=lambda i, n: progress(i, n, "Przywracanie menu")))
            data = {"written": w, "skipped": skipped, "failed": failed}
        elif op == "remote_plan":
            data = {"items": await run(T.remote_plan),
                    "usb_audio": self.cat.model != "FT-891",
                    "backup": self.cat.model in self.settings.get("remote_prep_backup", {})}
        elif op == "remote_apply":
            plan = await run(T.remote_plan)
            if any(x["raw"] is None for x in plan):
                raise ToolError("Radio nie odczytało wszystkich pozycji menu - nic nie zmieniono, spróbuj ponownie")
            bk = self.settings.setdefault("remote_prep_backup", {})
            if self.cat.model not in bk:                # pierwsza zmiana: zapamiętaj ustawienia użytkownika
                bk[self.cat.model] = {x["key"]: x["raw"] for x in plan}
                self.settings.save()
            data = {"failed": await run(T.menu_put_many, {x["key"]: x["want"] for x in plan if x["raw"] != x["want"]})}
        elif op == "remote_restore":
            bk = self.settings.get("remote_prep_backup", {})
            if self.cat.model not in bk:
                raise ToolError("Brak zapamiętanych ustawień dla %s" % self.cat.model)
            failed = await run(T.menu_put_many, bk[self.cat.model])
            if not failed:
                bk.pop(self.cat.model)
                self.settings.save()
            data = {"failed": failed}
        elif op == "clock_read":
            data = await run(T.read_clock)
        elif op == "clock_sync":
            data = await run(T.sync_clock, m.get("tz", self._pc_tz_minutes()))
        elif op == "mycall_read":
            data = await run(T.read_mycall)
        elif op == "mycall_write":
            data = await run(T.write_mycall, m["call"])
        elif op == "mem_read":
            data = await run(lambda: T.read_memories(bool(m.get("tones")), progress=progress))
            self._remember_channels(data)
        elif op == "mem_write":
            data = await run(lambda: T.write_memories(m["rows"], progress=progress))
            self._remember_channels(m["rows"])
        elif op == "mem_recall":
            T.recall_channel(m["ch"])
            data = True
        elif op == "mem_import_csv":
            rows, errors = import_csv(m["text"], self.cat.model)
            data = {"rows": rows, "errors": errors}
        elif op == "mem_export_csv":
            data = export_csv(m["rows"], m.get("fmt", "chirp"))
        elif op == "rpt_offsets":
            data = await run(T.repeater_offsets)
        elif op == "rpt_offset_set":
            data = await run(T.set_repeater_offset, m["band"], m["khz"])
        elif op == "rpt_send":
            p = self.cat.profile
            sel = [r for r in self.rpt_views.get(c.id, []) if r["id"] in set(m.get("ids") or [])]
            if not sel:
                raise ToolError("Nie wybrano przemienników")
            sel, cross = _split_cross(T, sel)
            if not sel:
                raise ToolError("Wybrane przemienniki mają wejście w innym paśmie - tego radio nie zapisze jako przesunięcie")
            for band, khz in (m.get("offsets") or {}).items():
                await run(T.set_repeater_offset, band, khz)
            rows = _to_channels(self.cat.model, p, sel, m["start"], bool(m.get("narrow")))
            data = {"rows": rows, "cross": cross,
                    "results": await run(lambda: T.write_memories(rows, progress=progress))}
            self._remember_channels(rows)
        elif op == "rpt_check":
            sel = [r for r in self.rpt_views.get(c.id, []) if r["id"] in set(m.get("ids") or [])]
            sel, cross = _split_cross(T, sel)
            have = await run(T.repeater_offsets)
            bands = []
            for band, key in RPT_KEY.items():
                cnt = {}
                for r in sel:
                    if r["band"] == band and r.get("shift"):
                        k = round(r["offset_hz"] / 1000)
                        cnt.setdefault(k, []).append(r["call"])
                if cnt and key in have:
                    main_k = max(cnt, key=lambda k: len(cnt[k]))
                    bands.append({"key": key, "band": band, "have": have[key], "need": main_k,
                                  "other": [{"khz": k, "calls": v} for k, v in cnt.items() if k != main_k]})
            note = ""
            if m.get("start"):
                rows = _to_channels(self.cat.model, self.cat.profile, sel, m["start"], False)
                if rows and rigs.rigs_ik.bank_of(self.cat.model, 0):
                    note = "Kanały wg pasma: " + ", ".join("%s → %s" % (x["name"], x["ch"]) for x in rows[:12])
            data = {"count": len(sel), "cross": cross, "bands": bands, "note": note}
        else:
            raise ToolError("Nieznana operacja %s" % op)
        reply(data)
    except (ToolError, CatError, IkError, ValueError, KeyError, repeaters.RepeaterError) as e:
        reply(error=str(e))
    except Exception as e:
        log.exception("tool %s", op)
        reply(error="%s: %s" % (op, e))
    finally:
        if op in BULK:
            self.tools_busy = ""


def _to_channels(model, p, sel, start, narrow):
    """Kanały dla wybranych przemienników; IC-9700/9100 mają osobne kanały w każdym paśmie."""
    groups = {}
    for r in sel:
        groups.setdefault(rigs.rigs_ik.bank_of(model, r["out_hz"]), []).append(r)
    rows = []
    for bank, rs in groups.items():
        chs, st = p["channels"], start
        if bank:
            chs = [c for c in chs if c.startswith(bank + "-")]
            st = bank + start[start.index("-"):]
        rows += repeaters.to_channels(rs, chs, st, p["modes"], narrow)
    return rows


def _split_cross(T, sel):
    """Oddziel przemienniki, których przesunięcia radio nie umie ustawić (wejście w innym paśmie)."""
    ok, cross = [], []
    for r in sel:
        mx = T.max_offset(RPT_KEY.get(r["band"], "")) or 10000
        (cross if r.get("shift") and r["offset_hz"] / 1000 > mx else ok).append(r)
    return ok, [r["call"] for r in cross]


async def _rpt_op(self, op, m, run):
    """Przemienniki: pobranie/wczytanie listy, filtrowanie, eksport (działa też bez radia)."""
    s = self.settings
    if op == "models":
        return rigs.model_list()
    if op == "rpt_fetch":
        url = (m.get("url") or s.get("rpt_url") or "").strip().replace("https://beta.repeater.info/export/",
                                                                         "https://przemienniki.net/export/")
        if not url.startswith(("http://", "https://")):
            raise ToolError("Podaj adres eksportu (http/https)")
        n = await run(lambda: self._set_rpt(repeaters.download(url), url))
        return {"count": n, "source": url}
    if op == "rpt_load":
        raw = m.get("b64")
        data = base64.b64decode(raw) if raw else (m.get("text") or "").encode("utf-8")
        n = await run(self._set_rpt, data, m.get("name", ""))
        repeaters.save_cache(data, m.get("name", ""))
        return {"count": n, "source": "plik " + m.get("name", "")}
    if not getattr(self, "rpt_all", None):
        data, meta = repeaters.cached()
        if data:
            try:
                await run(self._set_rpt, data, "cache")
            except repeaters.RepeaterError:
                self.rpt_all = []
    if op == "rpt_list":
        reps = getattr(self, "rpt_all", None) or []
        p = self.cat.profile if self.cat.connected else rigs.PROFILES.get(s.get("model")) or rigs.PROFILES["FT-991A"]
        bands = [(b[0], b[1], b[2]) for b in p["bands"] if b[0] in RPT_BANDS]
        want = m.get("bands")
        if want:
            bands = [b for b in bands if b[0] in want]
        loc = (m.get("locator") or s.get("locator") or "").strip()
        center = repeaters.locator_to_latlon(loc)
        km = m.get("max_km", s.get("rpt_max_km", 60))
        view = repeaters.filter_list(reps, bands, center, float(km) if km else None,
                                     bool(m.get("only_working", True)), modes=tuple(m.get("modes") or ("FM",)),
                                     query=m.get("q", ""))
        for i, r in enumerate(view):
            r["id"] = i
        self.rpt_views[m["_cid"]] = view
        _, meta = repeaters.cached()
        return {"items": view[:500], "total": len(reps), "shown": len(view), "center": loc if center else "",
                "bands": [b[0] for b in bands], "source": (meta or {}).get("url", ""),
                "time": (meta or {}).get("time"), "can_write": bool(self.cat.connected and
                                                                    self.cat.profile["caps"].get("mem_write")),
                "channels": self.cat.profile["channels"] if self.cat.connected else []}
    if op == "rpt_export":
        sel = [r for r in self.rpt_views.get(m["_cid"], []) if r["id"] in set(m.get("ids") or [])]
        if not sel:
            raise ToolError("Nie wybrano przemienników")
        chs = ["%03d" % i for i in range(1, 1000)]
        rows = repeaters.to_channels(sel, chs, chs[0], ["FM", "FM-N"], bool(m.get("narrow")))
        return export_csv(rows, "chirp")
    raise ToolError("Nieznana operacja %s" % op)


def _pc_tz_minutes(self):
    off = time.localtime().tm_gmtoff
    return int(round(off / 1800.0)) * 30


Core._tool = _tool
Core._pc_tz_minutes = _pc_tz_minutes
