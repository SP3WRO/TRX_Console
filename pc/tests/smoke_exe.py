"""Sprawdzenie gotowego programu .exe: start, symulator radia, panel, Opus, dźwięk, okno.  python smoke_exe.py ścieżka.exe"""
import json, os, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wsutil import WS, chk, done, req, wait

exe, port = sys.argv[1], 7899
home = tempfile.mkdtemp()
d = os.path.join(home, "TRXConsole" if sys.platform == "win32" else ".trxconsole")
os.makedirs(d)
json.dump({"port": "SIM:FT-991A", "model": "FT-991A", "http_port": port, "rpt_auto": False, "update_check": False}, open(os.path.join(d, "settings.json"), "w"))
env = dict(os.environ, APPDATA=home, HOME=home)


def stop(p):
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        p.terminate()
    p.wait(20)


p = subprocess.Popen([exe, "--headless"], env=env)
try:
    wait(port)
    w = WS(port)
    m = w.until(lambda o: o["t"] == "welcome") or {}
    print("wersja", m.get("version"))
    chk(m.get("state", {}).get("connected") and m["profile"]["model"] == "FT-991A", "symulator FT-991A połączony")
    chk(m.get("codecs") == ["opus"], "Opus w programie")
    chk(m.get("audio_devices", {}).get("available"), "obsługa kart dźwiękowych")
    chk(b"btnRec" in req(port, "GET", "/")[1], "panel")
    w.send(t="cmd", c="audio_start")
    w.send(t="sub", audio=True)
    chk(w.count(2).get(1, 0) > 20000, "dźwięk płynie")
finally:
    stop(p)
if sys.platform == "win32":
    p = subprocess.Popen([exe], env=env)
    try:
        wait(port)
        time.sleep(12)
        chk(p.poll() is None and os.path.isdir(os.path.join(d, "webview")), "okno programu się otwiera")
    finally:
        stop(p)
    v = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Item -LiteralPath '%s').VersionInfo | ForEach-Object { $_.ProductName + '|' + $_.ProductVersion }" % exe],
                       capture_output=True, text=True).stdout.strip()
    chk(v == "TRX Console|" + m.get("version", "?"), "dane pliku: " + v)
done()
