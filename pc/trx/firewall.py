"""Zapora Windows: sprawdzenie i dodanie reguł dla zdalnego dostępu (telefon w LAN).

Reguły są przypisane do portów (TCP serwera WWW/WS i UDP 7399 – wyszukiwanie), a nie do
pliku programu, więc działają tak samo dla start.bat (python.exe) i dla TRX Console.exe.
Wpuszczają ruch tylko z podsieci lokalnej (remoteip=LocalSubnet) we wszystkich profilach
sieci – także gdy Windows uznał Wi-Fi za "publiczną".

Gdy przy pierwszym uruchomieniu ktoś kliknął "Anuluj" w okienku Zapory, Windows tworzy regułę
BLOKUJĄCĄ dla python.exe / TRX Console.exe, która ma pierwszeństwo przed regułami zezwalającymi.
Naprawa usuwa takie blokady dla pliku, z którego działa program.

Dodanie reguł wymaga uprawnień administratora – uruchamiamy PowerShell przez "runas" (okno UAC).
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time

RULE_TCP = "TRX Console TCP"
RULE_UDP = "TRX Console UDP"
DISCOVERY_PORT = 7399


def program_path():
    return os.path.abspath(sys.executable)


def _ps(script, timeout=20):
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", script], capture_output=True, timeout=timeout, creationflags=flags)
    return r.stdout.decode("ascii", "ignore").strip()


def check(http_port):
    """Stan zapory. Na innych systemach niż Windows zwraca {"supported": False}."""
    if sys.platform != "win32":
        return {"supported": False, "ok": True}
    exe = program_path().replace("'", "''")
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$o = @{}
$t = Get-NetFirewallRule -DisplayName '%s' | Where-Object { $_.Enabled -eq 'True' -and $_.Action -eq 'Allow' }
$u = Get-NetFirewallRule -DisplayName '%s' | Where-Object { $_.Enabled -eq 'True' -and $_.Action -eq 'Allow' }
$o.tcp = [bool]$t
$o.tcp_port = if ($t) { ($t | Get-NetFirewallPortFilter).LocalPort } else { '' }
$o.udp = [bool]$u
$o.block = @(Get-NetFirewallApplicationFilter -Program '%s' | Get-NetFirewallRule |
  Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' -and $_.Enabled -eq 'True' } |
  ForEach-Object { $_.DisplayName })
$o.networks = @(Get-NetConnectionProfile | ForEach-Object { @{ name = $_.Name; category = [string]$_.NetworkCategory } })
# Base64: polskie litery w nazwach reguł i sieci nie zależą od strony kodowej konsoli
[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($o | ConvertTo-Json -Compress -Depth 4)))
""" % (RULE_TCP, RULE_UDP, exe)
    try:
        d = json.loads(base64.b64decode(_ps(script)).decode("utf-8") or "{}")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"supported": True, "ok": False, "error": "Nie udało się odczytać zapory: %s" % e}
    port_ok = str(d.get("tcp_port", "")) == str(http_port)
    block = [b for b in (d.get("block") or []) if b]
    ok = bool(d.get("tcp")) and port_ok and bool(d.get("udp")) and not block
    msg = []
    if not d.get("tcp") or not port_ok:
        msg.append("brak reguły dla TCP %s (telefon nie połączy się)" % http_port)
    if not d.get("udp"):
        msg.append("brak reguły dla UDP %d (SZUKAJ w telefonie nie znajdzie PC)" % DISCOVERY_PORT)
    if block:
        msg.append("Windows blokuje program regułą: %s" % ", ".join(block[:3]))
    return {"supported": True, "ok": ok, "problems": msg, "networks": d.get("networks") or [],
            "program": program_path()}


def fix(http_port, wait=60):
    """Dodaje reguły (okno UAC). Zwraca wynik check() po wykonaniu."""
    if sys.platform != "win32":
        return {"supported": False, "ok": True}
    import ctypes
    exe = program_path().replace("'", "''")
    out = os.path.join(tempfile.gettempdir(), "trxconsole_fw_%d.txt" % os.getpid())
    try:
        os.remove(out)
    except OSError:
        pass
    script = r"""
$ErrorActionPreference = 'Continue'
Get-NetFirewallApplicationFilter -Program '%(exe)s' | Get-NetFirewallRule |
  Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Block' } | Remove-NetFirewallRule
Remove-NetFirewallRule -DisplayName '%(tcp)s' -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName '%(udp)s' -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName '%(tcp)s' -Description 'TRX Console - zdalny panel (telefon) w sieci lokalnej' -Direction Inbound -Action Allow -Protocol TCP -LocalPort %(port)d -RemoteAddress LocalSubnet -Profile Any | Out-Null
New-NetFirewallRule -DisplayName '%(udp)s' -Description 'TRX Console - wyszukiwanie w sieci lokalnej' -Direction Inbound -Action Allow -Protocol UDP -LocalPort %(udpport)d -RemoteAddress LocalSubnet -Profile Any | Out-Null
'done' | Out-File -Encoding ascii '%(out)s'
""" % {"exe": exe, "tcp": RULE_TCP, "udp": RULE_UDP, "port": int(http_port), "udpport": DISCOVERY_PORT,
       "out": out.replace("'", "''")}
    ps1 = os.path.join(tempfile.gettempdir(), "trxconsole_fw.ps1")
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(script)
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe",
                                             '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%s"' % ps1,
                                             None, 0)
    if rc <= 32:
        return dict(check(http_port), error="Nie uruchomiono (odmowa uprawnień administratora albo anulowano okno UAC).")
    t0 = time.time()
    while time.time() - t0 < wait:
        if os.path.exists(out):
            break
        time.sleep(0.5)
    else:
        return dict(check(http_port), error="Brak potwierdzenia – czy okno uprawnień administratora zostało zaakceptowane?")
    return check(http_port)
