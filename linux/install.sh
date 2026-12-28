#!/bin/bash
# TRX Console by SP3WRO - instalator serwera na Linuksie (Debian, Ubuntu, Raspberry Pi OS)
# Linux server installer. Uruchom / run:  sudo ./install.sh
# Ponowne uruchomienie aktualizuje program i zachowuje ustawienia. / Run again to update; settings are kept.
set -euo pipefail

case "${LC_ALL:-${LANG:-}}" in pl*) PL=1 ;; *) PL=0 ;; esac
say() { if [ "$PL" = 1 ]; then echo "$1"; else echo "$2"; fi; }
die() { say "BŁĄD: $1" "ERROR: $2" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "uruchom przez sudo: sudo ./install.sh" "run with sudo: sudo ./install.sh"
SRC="$(cd "$(dirname "$0")/.." && pwd)/pc"
[ -f "$SRC/trx_console.py" ] || die "brak katalogu pc obok katalogu linux – rozpakuj całą paczkę" "the pc folder is missing next to linux – unpack the whole archive"
command -v systemctl >/dev/null || die "ten system nie ma systemd" "this system has no systemd"

say "1/5 Pakiety systemowe…" "1/5 System packages…"
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq || say "   (nie udało się odświeżyć listy pakietów – próbuję dalej)" "   (could not refresh the package list – trying anyway)"
  apt-get install -y -qq python3 python3-venv python3-pip python3-numpy python3-serial libportaudio2 libopus0 openssl >/dev/null
else
  say "   Nie ma apt-get. Potrzebne: python3 (3.9+), venv, pip, numpy, pyserial, PortAudio, Opus, openssl." \
      "   No apt-get. Required: python3 (3.9+), venv, pip, numpy, pyserial, PortAudio, Opus, openssl."
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die "potrzebny Python 3.9 lub nowszy" "Python 3.9 or newer is required"

say "2/5 Program w /opt/trxconsole…" "2/5 Program in /opt/trxconsole…"
id trxconsole >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/lib/trxconsole --shell /usr/sbin/nologin trxconsole
for g in dialout audio; do getent group "$g" >/dev/null || groupadd --system "$g"; usermod -aG "$g" trxconsole; done
systemctl stop trxconsole 2>/dev/null || true
install -d /opt/trxconsole
rm -rf /opt/trxconsole/trx /opt/trxconsole/web
cp -r "$SRC/trx" "$SRC/web" "$SRC/trx_console.py" /opt/trxconsole/
find /opt/trxconsole -name __pycache__ -type d -prune -exec rm -rf {} +
chown -R root:root /opt/trxconsole/trx /opt/trxconsole/web /opt/trxconsole/trx_console.py
chmod -R a+rX /opt/trxconsole
install -d -m 700 -o trxconsole -g trxconsole /var/lib/trxconsole

say "3/5 Biblioteki Pythona…" "3/5 Python libraries…"
[ -x /opt/trxconsole/venv/bin/python ] || python3 -m venv --system-site-packages /opt/trxconsole/venv
/opt/trxconsole/venv/bin/python -m pip install -q --disable-pip-version-check "pyserial>=3.5" numpy "sounddevice>=0.4.6"

say "4/5 Hasło administratora panelu…" "4/5 Panel administrator password…"
run() { runuser -u trxconsole -- env HOME=/var/lib/trxconsole LANG="${LANG:-C.UTF-8}" /opt/trxconsole/venv/bin/python /opt/trxconsole/trx_console.py --server "$@"; }
SHOWPW=""
if grep -qs '"admin_pw": "pbkdf2' /var/lib/trxconsole/.trxconsole/settings.json; then
  say "   zostaje dotychczasowe (zmiana: sudo trxconsole password)" "   keeping the current one (to change: sudo trxconsole password)"
elif [ -n "${TRX_ADMIN_PASSWORD:-}" ]; then
  printf '%s\n' "$TRX_ADMIN_PASSWORD" | run --set-password >/dev/null || die "hasło musi mieć co najmniej 8 znaków" "the password must have at least 8 characters"
elif [ -t 0 ]; then
  until run --set-password; do :; done
else
  SHOWPW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(9))')"
  printf '%s\n' "$SHOWPW" | run --set-password >/dev/null
fi

say "5/5 Usługa systemowa…" "5/5 System service…"
install -m 644 "$SRC/../linux/trxconsole.service" /etc/systemd/system/trxconsole.service
install -m 755 "$SRC/../linux/trxconsole" /usr/local/bin/trxconsole
systemctl daemon-reload
systemctl enable -q trxconsole
systemctl restart trxconsole

UFW="$(command -v ufw >/dev/null && LC_ALL=C ufw status 2>/dev/null || true)"
if [[ "$UFW" == *"Status: active"* ]]; then
  for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
    ufw allow proto tcp from "$net" to any port 7800,7843 comment 'TRX Console' >/dev/null
    ufw allow proto udp from "$net" to any port 7399 comment 'TRX Console' >/dev/null
  done
  say "   Zapora ufw: dodano reguły tylko dla sieci lokalnych." "   ufw firewall: rules added for local networks only."
fi
if systemctl is-active -q ModemManager 2>/dev/null; then
  say "   Uwaga: działa ModemManager i może zajmować port radia. Jeśli CAT się nie łączy: sudo systemctl disable --now ModemManager" \
      "   Note: ModemManager is running and may grab the radio port. If CAT does not connect: sudo systemctl disable --now ModemManager"
fi

sleep 4
echo
if systemctl is-active -q trxconsole; then
  say "Gotowe. Serwer działa i wystartuje sam po włączeniu komputera." "Done. The server is running and will start by itself at boot."
else
  say "Usługa nie wystartowała. Szczegóły: sudo trxconsole log" "The service did not start. Details: sudo trxconsole log"; exit 1
fi
echo
/usr/local/bin/trxconsole info
[ -z "$SHOWPW" ] || say "Hasło administratora: $SHOWPW" "Administrator password: $SHOWPW"
say "
Przeglądarka ostrzeże, że certyfikat jest nieznany. To normalne: serwer wystawił go sobie sam. Wybierz „Zaawansowane → Przejdź”." "
The browser will warn about an unknown certificate. This is expected: the server issued it to itself. Choose “Advanced → Proceed”."
