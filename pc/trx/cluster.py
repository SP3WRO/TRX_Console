"""Klient DX Cluster (telnet). Spoty trafiają do panelu PC i telefonu."""
import asyncio
import logging
import re
import time
from collections import deque

log = logging.getLogger("cluster")

SPOT_RE = re.compile(r"^DX de\s+([A-Z0-9/\-#]+):?\s+(\d+\.\d+)\s+([A-Z0-9/]+)\s+(.*?)\s+(\d{4})Z", re.I)


class Cluster:
    def __init__(self, core):
        self.core = core
        self.spots = deque(maxlen=150)
        self.task = None
        self.writer = None
        self.state = "off"
        self.host = ""
        self.port = 0
        self.call = ""

    def start(self, host, port, call):
        self.stop()
        if not host or not call:
            self._set("off", "Podaj host clustra i znak w Ustawieniach")
            return
        self.host, self.port, self.call = host, int(port), call.upper()
        self.task = asyncio.ensure_future(self._run())

    def stop(self):
        if self.task:
            self.task.cancel()
            self.task = None
        self._set("off", "")

    def _set(self, state, info):
        self.state = state
        self.core.notify({"cluster_state": state, "cluster_info": info})

    async def _run(self):
        while True:
            try:
                self._set("connecting", "Łączenie z %s:%d" % (self.host, self.port))
                reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), 15)
                self.writer = writer
                logged = False
                buf = b""
                self._set("on", "%s:%d" % (self.host, self.port))
                while True:
                    chunk = await reader.read(4096)
                    if not chunk:
                        raise ConnectionError("rozłączono")
                    buf += chunk
                    low = buf.lower()
                    if not logged and (b"login" in low or b"call" in low or b"callsign" in low) and not buf.endswith(b"\n"):
                        writer.write((self.call + "\r\n").encode())
                        await writer.drain()
                        logged = True
                        buf = b""
                        continue
                    *lines, buf = buf.split(b"\n")
                    for ln in lines:
                        self._line(ln.decode("latin1").strip())
            except asyncio.CancelledError:
                if self.writer:
                    self.writer.close()
                raise
            except Exception as e:
                self._set("error", "Cluster: %s - ponawiam za 30 s" % e)
                await asyncio.sleep(30)

    def _line(self, ln):
        m = SPOT_RE.match(ln)
        if not m:
            return
        spot = {"de": m.group(1).upper(), "khz": float(m.group(2)), "call": m.group(3).upper(),
                "comment": m.group(4).strip()[:40], "utc": m.group(5), "t": time.time()}
        self.spots.appendleft(spot)
        self.core.broadcast({"t": "spot", "spot": spot})

    def send(self, text):
        if self.writer:
            self.writer.write((text + "\r\n").encode())
