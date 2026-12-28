"""Serwer zgodny z hamlib rigctld (NET rigctl, model 2) na 127.0.0.1:4532.

WSJT-X / Log4OM / JTDX łączą się tutaj zamiast otwierać port COM -
TRX Console jest jedynym właścicielem portu radia.
"""
import asyncio
import logging

log = logging.getLogger("rigctld")

H2Y = {"USB": "USB", "LSB": "LSB", "CW": "CW-U", "CWR": "CW-L", "RTTY": "RTTY-L", "RTTYR": "RTTY-U",
       "AM": "AM", "AMN": "AM-N", "FM": "FM", "FMN": "FM-N", "PKTUSB": "DATA-U", "PKTLSB": "DATA-L",
       "PKTFM": "DATA-FM", "C4FM": "C4FM", "PSK": "PSK", "PKTFMN": "DATA-FM-N", "PKTAM": "DATA-AM", "PSKR": "PSK-R", "WFM": "WFM", "D-STAR": "DV"}
Y2H = {v: k for k, v in H2Y.items()}

DUMP_STATE = """1
2
2
30000.000000 10500000000.000000 0x1ff -1 -1 0x3 0x0
0 0 0 0 0 0 0
1800000.000000 10500000000.000000 0x1ff 5000 100000 0x3 0x0
0 0 0 0 0 0 0
0x1ff 1
0x1ff 0
0 0
0x1ff 3000
0x1ff 2400
0x1ff 500
0 0
9999
9999
1200
0
0 10 20
0 6 12 18
0x0
0x0
0x0
0x0
0x0
0x0
vfo_ops=0x0
ptt_type=0x1
targetable_vfo=0x0
has_set_vfo=1
has_get_vfo=1
has_set_freq=1
has_get_freq=1
has_set_conf=0
has_get_conf=0
has_power2mW=0
has_mW2power=0
has_get_ant=0
has_set_ant=0
done
"""


class RigctldServer:
    def __init__(self, core, host="127.0.0.1", port=4532, src="rigctld"):
        self.core = core
        self.src = src              # „rigctld” – programy na tym komputerze, „rignet” – z programu na PC przez sieć
        self.owner = None           # połączenie, które włączyło nadawanie
        self.conns = set()
        self.host, self.port = host, port
        self.server = None
        self.clients = 0

    async def start(self):
        self.server = await asyncio.start_server(self._client, self.host, self.port)
        log.info("rigctld na %s:%d", self.host, self.port)

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None

    def _count(self):
        self.core.notify({"rigctld_clients" if self.src == "rigctld" else "rignet_clients": self.clients})

    def kick(self):
        """Zmiana radia (lokalne <-> na serwerze): programy muszą połączyć się od nowa, żeby nie sterować nie tym radiem."""
        for w in list(self.conns):
            w.close()

    async def _client(self, reader, writer):
        self.conns.add(writer)
        self.clients += 1
        self._count()
        try:
            if self.src == "rigctld" and self.core.link.rig_active():
                await self.core.link.rigctl(reader, writer)
                return
            while True:
                line = await reader.readline()
                if not line:
                    break
                for part in line.decode("ascii", "replace").replace(";", "\n").splitlines():
                    part = part.strip()
                    if not part:
                        continue
                    if part.split()[0] in ("w", "\\send_cmd"):      # czeka na odpowiedź radia - poza pętlą programu
                        resp = await asyncio.get_running_loop().run_in_executor(None, self.handle, part, writer)
                    else:
                        resp = self.handle(part, writer)
                    if resp is None:          # q
                        return
                    writer.write(resp.encode("ascii"))
                    await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.clients -= 1
            self.conns.discard(writer)
            self._count()
            if self.owner is writer:            # rozłączenie innego programu (np. logu) nie przerywa nadawania WSJT-X
                self.owner = None
                if self.core.ptt_source == self.src:
                    self.core.set_ptt(False, self.src)
            try:
                writer.close()
            except Exception:
                pass

    def handle(self, line, conn=None):
        ext = line.startswith("+")
        if ext:
            line = line[1:]
        parts = line.split()
        cmd, args = parts[0], parts[1:]
        st = self.core.cat.state
        cat = self.core.cat
        ok = "RPRT 0\n"
        busy = self.core.tuning_blocked()
        if cmd in ("q", "Q", "\\quit"):
            return None
        if cmd == "\\dump_state":
            return DUMP_STATE
        if cmd == "\\chk_vfo":
            return "0\n" if not ext else "ChkVFO: 0\nRPRT 0\n"
        if cmd in ("\\get_powerstat",):
            return "1\n"
        if cmd in ("\\get_lock_mode",):
            return "0\n"
        if not cat.connected:
            return "RPRT -9\n"
        if busy and cmd in ("F", "\\set_freq", "M", "\\set_mode", "S", "\\set_split_vfo", "I", "\\set_split_freq",
                            "L", "\\set_level", "w", "\\send_cmd"):
            return "RPRT -14\n"              # RIG_BUSBUSY: trwa zapis pamięci radia
        if cmd in ("f", "\\get_freq"):
            return "%d\n" % st.get("freq_a", 0)
        if cmd in ("F", "\\set_freq") and args:
            cat.set_freq(int(float(args[-1])), "A")
            return ok
        if cmd in ("m", "\\get_mode"):
            return "%s\n%d\n" % (Y2H.get(st.get("mode_a"), "USB"), 3000)
        if cmd in ("M", "\\set_mode") and args:
            mode = args[0] if args[0] not in ("VFOA", "VFOB", "currVFO") else args[1]
            y = H2Y.get(mode.upper())
            if y and y in cat.profile["modes"]:
                if st.get("mode_a") != y:
                    cat.set_mode(y)
                return ok
            return "RPRT -1\n"
        if cmd in ("t", "\\get_ptt"):
            return "%d\n" % (1 if st.get("tx") else 0)
        if cmd in ("T", "\\set_ptt") and args:
            on = args[-1] not in ("0",)
            r = self.core.set_ptt(on, self.src)
            if r is None:
                self.owner = conn if on else None
            return ok if r is None else "RPRT -1\n"
        if cmd in ("v", "\\get_vfo"):
            return "VFOA\n"
        if cmd in ("V", "\\set_vfo"):
            return ok
        if cmd in ("s", "\\get_split_vfo"):
            return "%d\nVFOB\n" % (1 if st.get("split") else 0)
        if cmd in ("S", "\\set_split_vfo") and args:
            on = args[0] == "1"
            if bool(st.get("split")) != on:
                cat.toggle("split", on)
            return ok
        if cmd in ("i", "\\get_split_freq"):
            return "%d\n" % st.get("freq_b", 0)
        if cmd in ("I", "\\set_split_freq") and args:
            cat.set_freq(int(float(args[-1])), "B")
            return ok
        if cmd in ("x", "\\get_split_mode"):
            return "%s\n3000\n" % Y2H.get(st.get("mode_a"), "USB")
        if cmd in ("X", "\\set_split_mode"):
            return ok
        if cmd in ("l", "\\get_level") and args:
            lv = args[-1].upper()
            if lv == "STRENGTH":
                from . import rigs
                s = rigs.s_units(st.get("s_raw", 0))
                return "%d\n" % int((s - 9) * 6)
            if lv == "RFPOWER":
                return "%.3f\n" % (min(1.0, (st.get("pwr") or 0) / float(self.core.pwr_top())))
            if lv == "AF":
                return "%.3f\n" % (st.get("af", 0) / 255.0)
            return "RPRT -11\n"
        if cmd in ("L", "\\set_level") and len(args) >= 2:
            lv, val = args[-2].upper(), float(args[-1])
            if lv == "RFPOWER":
                cat.set_level("pwr", round(val * self.core.pwr_top()))
                return ok
            if lv == "AF":
                cat.set_level("af", round(val * 255))
                return ok
            return "RPRT -11\n"
        if cmd in ("j", "\\get_rit"):
            return "%d\n" % (st.get("clar", 0) if st.get("rit") else 0)
        if cmd in ("z", "\\get_xit"):
            return "%d\n" % (st.get("clar", 0) if st.get("xit") else 0)
        if cmd in ("w", "\\send_cmd") and args:
            raw = " ".join(args)
            if getattr(cat, "protocol", "new") != "new":
                return "RPRT -11\n"
            try:
                r = cat.query(raw if raw.endswith(";") else raw + ";")
            except Exception:
                return "RPRT -9\n"
            return (r or "") + "\n"
        if cmd == "\\get_vfo_info":
            return "Freq: %d\nMode: %s\nWidth: 3000\nSplit: %d\nSatMode: 0\nRPRT 0\n" % (
                st.get("freq_a", 0), Y2H.get(st.get("mode_a"), "USB"), 1 if st.get("split") else 0)
        return "RPRT -11\n"
