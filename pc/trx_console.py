"""TRX Console by SP3WRO - panel sterowania radiostacji Yaesu, Icom i Kenwood + zdalny dostęp z Androida.

Uruchomienie:  python trx_console.py            (okno programu, jeśli jest pywebview, inaczej przeglądarka)
               python trx_console.py --browser  (zawsze w przeglądarce)
               python trx_console.py --headless (sam serwer, np. dla telefonu)
               python trx_console.py --server   (serwer Linux: panel przez HTTPS z hasłem + aplikacja na telefon)
               python trx_console.py --server --set-password   (hasło administratora ze standardowego wejścia)
               python trx_console.py --server --info           (adresy i PIN)
"""
import argparse
import asyncio
import logging
import logging.handlers
import hashlib
import os
import signal
import ssl
import sys
import threading
import time
import webbrowser

from trx.core import Core
from trx import i18n, remote_link, webauth
from trx.settings import Settings, data_dir

NAME = "TRX Console by SP3WRO"


def resource(*p):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *p)


def T(text):
    """Komunikat w języku użytkownika (ustawienie albo język systemu)."""
    return i18n.tr(text, LANG)


LANG = "pl"


def set_password():
    """Hasło z klawiatury (bez wyświetlania) albo z potoku - używa tego instalator."""
    if sys.stdin.isatty():
        import getpass
        pw = getpass.getpass(T("Nowe hasło administratora: "))
        if getpass.getpass(T("Powtórz hasło: ")) != pw:
            print(T("Hasła są różne"))
            return 1
    else:
        pw = sys.stdin.readline().rstrip("\r\n")
    if len(pw) < webauth.MIN_LEN:
        print(T("Hasło musi mieć co najmniej %d znaków" % webauth.MIN_LEN))
        return 1
    s = Settings()
    s["admin_pw"] = webauth.make_hash(pw)
    s.save()
    print(T("Hasło zapisane. Uruchom serwer ponownie, żeby zaczęło działać."))
    return 0


def show_info(pin=True):
    s = Settings()
    for a in Core.lan_addresses() or ["127.0.0.1"]:
        print("%-28s https://%s:%s/" % (T("Panel w przeglądarce:"), a, s["https_port"]))
        print("%-28s %s:%s" % (T("Aplikacja TRX Remote:"), a, s["http_port"]))
    if pin:
        print("%-28s %s" % (T("PIN dla telefonu:"), s["remote_pin"]))
    crt = os.path.join(data_dir(), "server.crt")
    if os.path.exists(crt):             # do porównania przy pierwszym połączeniu z programu na PC
        with open(crt) as f:
            fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(f.read())).hexdigest()
        print("%-28s %s" % (T("Odcisk certyfikatu:"), remote_link.fmt_fp(fp)))
    if not s.get("admin_pw"):
        print(T("Hasło administratora nie jest ustawione (--set-password)."))
    return 0


def main():
    global LANG
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--server", action="store_true")
    ap.add_argument("--set-password", action="store_true")
    ap.add_argument("--info", action="store_true")
    args = ap.parse_args()
    LANG = Settings().get("lang") or i18n.system_lang()
    if args.set_password:
        return set_password()
    if args.info:
        return show_info()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.handlers.RotatingFileHandler(os.path.join(data_dir(), "trxconsole.log"),
                                                                       maxBytes=1_000_000, backupCount=2, encoding="utf8")])
    if args.server:
        args.headless = True
        s = Settings()
        if not s.get("admin_pw"):
            print(T("Hasło administratora nie jest ustawione (--set-password)."))
            return 2
        s.update(server_mode=True, remote_enabled=True)
        s.save()
    else:
        s = Settings()
        if s.get("server_mode"):        # ten sam katalog ustawień uruchomiony jako zwykły program
            s["server_mode"] = False
            s.save()
    core = Core(resource("web"))
    loop = asyncio.new_event_loop()
    started = threading.Event()
    err = {}

    def run_loop():
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(core.start())
        except Exception as e:
            err["e"] = e
            started.set()
            return
        started.set()
        loop.run_forever()

    t = threading.Thread(target=run_loop, daemon=True, name="asyncio")
    t.start()
    started.wait(15)
    if "e" in err:
        port = core.settings["http_port"]
        if isinstance(err["e"], OSError):
            msg = ("TRX Console już działa albo port %s zajął inny program.\n\nPoszukaj otwartego okna TRX Console. "
                   "Jeśli go nie ma, zakończ proces w Menedżerze zadań." % port)
        else:
            msg = "TRX Console nie uruchomił się:\n%s" % err["e"]
        logging.error("start: %s", err["e"])
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, T(msg), NAME, 0x30)
        else:
            print(T(msg))
        return 1
    url = "http://127.0.0.1:%d/" % int(core.settings["http_port"])

    def shutdown():
        fut = asyncio.run_coroutine_threadsafe(core.shutdown(), loop)
        try:
            fut.result(5)
        except Exception:
            pass

    if args.headless:
        if args.server:
            show_info(pin=False)        # to trafia do dziennika systemowego - bez PIN-u
        else:
            print(T("TRX Console działa:"), url, T("(Ctrl+C kończy)"))
        stop = threading.Event()        # systemctl stop wysyła SIGTERM - trzeba zwolnić PTT i zamknąć port
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        try:
            while not stop.wait(1):
                pass
        except KeyboardInterrupt:
            pass
        shutdown()
        return

    use_window = not args.browser
    if use_window:
        try:
            import webview  # pywebview
        except Exception:
            use_window = False
    if use_window:
        try:                    # „Pobierz” nagranie i kopia ustawień; domyślnie okno blokuje pobieranie
            webview.settings["ALLOW_DOWNLOADS"] = True
        except (AttributeError, KeyError):
            pass
        win = webview.create_window(NAME, url, width=1440, height=900, min_size=(1100, 720),
                                    background_color="#0d1117")
        webview.start(private_mode=False, storage_path=os.path.join(data_dir(), "webview"))
        shutdown()
    else:
        webbrowser.open(url)
        print(T("TRX Console działa w przeglądarce:"), url)
        print(T("Zamknij to okno, aby zakończyć program."))
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        shutdown()


if __name__ == "__main__":
    sys.exit(main() or 0)
