import json
import os
import secrets
import shutil
import sys

APP = "TRXConsole"


def data_dir():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, APP)
    else:
        d = os.path.join(os.path.expanduser("~"), ".trxconsole")
    os.makedirs(d, exist_ok=True)
    return d


def voice_dir():
    music = os.path.join(os.path.expanduser("~"), "Music")
    base = music if os.path.isdir(music) else data_dir()
    d = os.path.join(base, "TRX Console", "CQAudio")
    os.makedirs(d, exist_ok=True)
    return d


DEFAULTS = {
    "port": "", "baud": 0, "model": "auto", "stopbits": 0, "auto_connect": True, "poll": 0.15,
    "audio_in": "", "audio_out": "", "audio_autostart": True,
    "http_port": 7800,
    "remote_enabled": False, "remote_pin": "", "allow_remote_ptt": True, "max_tx_s": 180,
    "rigctld_enabled": True, "rigctld_port": 4532,
    "wsjtx_enabled": True, "wsjtx_port": 2237,
    "cluster_enabled": False, "cluster_host": "dxc.ve7cc.net", "cluster_port": 23,
    "callsign": "", "locator": "",
    "memories": [None] * 6, "band_mem": {}, "auto_sideband": True,
    "ptt_key": "Space", "ptt_key_mode": "momentary", "keyboard_ptt": True,
    "beacon_pause": 10, "beacon_minutes": 10,
    "cat_overrides": {}, "clock_autosync": True,
    "rpt_url": "https://przemienniki.net/export/rxf.xml", "rpt_max_km": 60, "rpt_only_working": True,
    "last_model": "",
    "auto_reconnect": True, "cat_ai": True, "rpt_auto": True, "name_max_km": 100, "freq_names": {},
    "mic_gain": 100, "remote_prep_backup": {},
    "civ_addr": "", "ptt_line": "cat", "ptt_port": "", "cat_rts": "auto", "cat_dtr": "auto", "serial_ok": {}, "cfg_ver": 0,
    "lang": "", "server_mode": False, "https_port": 7843, "admin_pw": "",
    "link_servers": [], "link_auto": "", "link_rig": False, "link_rx_out": "", "link_tx_in": "",
    "swr_limit": 3.0, "update_check": True,
}


# ustawienia, których nie wysyłamy do panelu i których panel nie zmienia wprost
PRIVATE = {"admin_pw"}


class Settings(dict):
    def public(self):
        return {k: v for k, v in self.items() if k not in PRIVATE}

    def __init__(self):
        super().__init__(DEFAULTS)
        self.path = os.path.join(data_dir(), "settings.json")
        self.load()
        if not self.get("remote_pin"):
            self["remote_pin"] = "%06d" % secrets.randbelow(1000000)
            self.save()
        if self.get("cfg_ver", 0) < 243:        # do 2.4.2 wartość 1 była domyślna i oznaczała „nie zmieniałem”
            if self.get("stopbits") == 1:
                self["stopbits"] = 0
            self["cfg_ver"] = 243
            self.save()

    def load(self):
        for p in (self.path, self.path + ".bak"):
            try:
                with open(p, encoding="utf8") as f:
                    d = json.load(f)
                self.update({k: v for k, v in d.items()})
                return
            except FileNotFoundError:
                continue
            except Exception:
                continue

    def save(self):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)    # w pliku są PIN i skrót hasła
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(dict(self), f, ensure_ascii=False, indent=1)
        if os.path.exists(self.path):
            shutil.copyfile(self.path, self.path + ".bak")
            os.chmod(self.path + ".bak", 0o600)
        os.replace(tmp, self.path)
