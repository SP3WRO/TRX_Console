"""Odbiór statusu WSJT-X (UDP 2237) i przełączanie jego trybu (FT8/FT4)."""
import asyncio
import logging
import socket
import struct

log = logging.getLogger("wsjtx")
MAGIC = 0xADBCCBDA


class _R:
    def __init__(self, b):
        self.b, self.i = b, 0

    def u32(self):
        v = struct.unpack_from(">I", self.b, self.i)[0]; self.i += 4; return v

    def u64(self):
        v = struct.unpack_from(">Q", self.b, self.i)[0]; self.i += 8; return v

    def boolean(self):
        v = self.b[self.i] != 0; self.i += 1; return v

    def utf8(self):
        n = self.u32()
        if n == 0xFFFFFFFF:
            return ""
        s = self.b[self.i:self.i + n].decode("utf8", "replace"); self.i += n; return s


def _w_utf8(s):
    b = s.encode("utf8")
    return struct.pack(">I", len(b)) + b


class WsjtxListener(asyncio.DatagramProtocol):
    def __init__(self, core):
        self.core = core
        self.transport = None
        self.peer = None
        self.client_id = "WSJT-X"
        self.status = {}

    def connection_made(self, t):
        self.transport = t

    def datagram_received(self, data, addr):
        try:
            r = _R(data)
            if r.u32() != MAGIC:
                return
            r.u32()
            typ = r.u32()
            cid = r.utf8()
            if typ == 1:  # Status
                self.peer = addr
                self.client_id = cid
                dial = r.u64()
                mode = r.utf8()
                r.utf8(); r.utf8()
                txmode = r.utf8()
                txen = r.boolean()
                transmitting = r.boolean()
                st = {"wsjtx_mode": mode or txmode, "wsjtx_dial": dial, "wsjtx_tx": transmitting,
                      "wsjtx_txen": txen, "wsjtx_id": cid}
                if st != self.status:
                    self.status = st
                    self.core.notify(st)
            elif typ == 6:  # Close
                self.status = {}
                self.peer = None
                self.core.notify({"wsjtx_mode": "", "wsjtx_id": ""})
        except Exception as e:
            log.debug("wsjtx parse: %s", e)

    def set_mode(self, mode):
        """Wyślij Configure (typ 15) - wymaga 'Accept UDP requests' w WSJT-X."""
        if not (self.transport and self.peer):
            return "WSJT-X nie wysyła statusu na UDP (Settings → Reporting → UDP Server 127.0.0.1:2237)"
        none32 = 0xFFFFFFFF
        msg = struct.pack(">III", MAGIC, 2, 15) + _w_utf8(self.client_id) + _w_utf8(mode) + \
            struct.pack(">I", none32) + _w_utf8("") + b"\x00" + struct.pack(">II", none32, none32) + \
            _w_utf8("") + _w_utf8("") + b"\x00"
        self.transport.sendto(msg, self.peer)
        return None


async def start_wsjtx(core, port=2237, host="127.0.0.1"):
    loop = asyncio.get_running_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    t, p = await loop.create_datagram_endpoint(lambda: WsjtxListener(core), sock=sock)
    return p
