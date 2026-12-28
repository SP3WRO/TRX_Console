# Changelog / Historia zmian

## 2.4.3 – 2026-12-28
- EN:
  - RTS and DTR lines: the program finds the combination that the radio and the cable need, and remembers it. Both lines can also be set by hand.
  - PTT over CAT, RTS or DTR for every make, also through a second COM port.
  - New *Test connection* and *Test PTT* in *Settings → Radio*, with a report you can send to the author.
  - Commands checked against the CAT manuals. Main corrections: FTDX1200 (also with the FFT-1 unit), FTDX3000/5000/9000, FT-950, FT-2000, FT-450, FTDX101, FT-710, FTX-1.
  - Icom: corrected clock on the IC-7850/7851 and IC-705, VFO copy, attenuators, AGC and tones in many models, FM on the IC-910H.
  - Kenwood: corrected antenna tuner on the TS-570, tones and levels on the TS-990, repeater and tone on the TS-790, RIT sign on the TS-2000, filters on the TS-870.
  - Old Yaesu radios: S-meter, SPLIT, lock and transmit state read from the radio in most HF models. The FT-747GX, FT-757GXII and FT-767GX now report their frequency. Repeater shift and tone on the FT-817/857/897/847/100.
- PL:
  - Linie RTS i DTR: program sam znajduje ustawienie, którego potrzebuje radio i kabel, i je zapamiętuje. Obie linie można też ustawić ręcznie.
  - PTT przez CAT, RTS albo DTR dla każdej marki, także przez drugi port COM.
  - Nowe przyciski *Test połączenia* i *Test PTT* w *Ustawienia → Radio*, z raportem do wysłania autorowi.
  - Polecenia sprawdzone z instrukcjami CAT. Główne poprawki: FTDX1200 (także z modułem FFT-1), FTDX3000/5000/9000, FT-950, FT-2000, FT-450, FTDX101, FT-710, FTX-1.
  - Icom: poprawiony zegar w IC-7850/7851 i IC-705, kopiowanie VFO, tłumiki, AGC i tony w wielu modelach, FM w IC-910H.
  - Kenwood: poprawiona skrzynka antenowa w TS-570, tony i poziomy w TS-990, przemienniki i ton w TS-790, znak RIT w TS-2000, filtry w TS-870.
  - Stare Yaesu: S-metr, SPLIT, blokada i stan nadawania odczytywane z radia w większości modeli KF. FT-747GX, FT-757GXII i FT-767GX podają teraz częstotliwość. Przesunięcie i ton w FT-817/857/897/847/100.

## 2.4.2 – 2026-12-28
- EN:
  - Ready-made Windows program (`.exe`), built by GitHub from the source code.
  - Audio to the phone and to the server's browser panel takes about 25 kb/s instead of 192 kb/s (Opus). Older versions still work together.
  - WSJT-X and loggers on your PC can control a radio connected to a Linux server, with audio through virtual cables. The server must also be version 2.4.2.
  - Transmission stops at high SWR and stays blocked until you confirm. On by default at SWR 3; can be changed or turned off in *Settings → Radio*.
  - Reception recording to WAV, also started from the phone. Settings backup to a file. Notice of a new version.
  - Phone: an incoming call mutes the radio and releases PTT. The volume slider ends at 300%.
  - Fixed: closing a logger no longer ends a transmission started by WSJT-X.
- PL:
  - Gotowy program dla Windows (`.exe`), budowany przez GitHub z kodu źródłowego.
  - Dźwięk do telefonu i do panelu serwera w przeglądarce zajmuje ok. 25 kb/s zamiast 192 kb/s (Opus). Starsze wersje nadal ze sobą współpracują.
  - WSJT-X i logi na PC mogą sterować radiem przy serwerze Linux, z dźwiękiem przez wirtualne kable. Serwer też musi mieć wersję 2.4.2.
  - Wysokie SWR przerywa nadawanie i blokuje je do potwierdzenia. Domyślnie włączone od SWR 3; zmienisz to lub wyłączysz w *Ustawienia → Radio*.
  - Nagrywanie odbioru do WAV, także z telefonu. Kopia ustawień do pliku. Informacja o nowej wersji.
  - Telefon: rozmowa przychodząca wycisza radio i puszcza PTT. Suwak głośności kończy się na 300%.
  - Poprawka: zamknięcie logu nie kończy już nadawania rozpoczętego przez WSJT-X.

## 2.4.1 – 2026-12-25
- EN: TRX Remote: listening volume slider, up to 600% with a limiter, on the phone only.
- PL: TRX Remote: suwak głośności odsłuchu, do 600% z ogranicznikiem, tylko w telefonie.

## 2.4.0 – 2026-12-25
- EN: The Windows program connects to a TRX Console server on Linux (search, saved servers, connection at start). New TRX Remote icon, also in the Android 13+ themed style. `trxconsole info` prints the certificate fingerprint.
- PL: Program na Windows łączy się z serwerem TRX Console na Linuksie (wyszukiwanie, zapisane serwery, łączenie przy starcie). Nowa ikona TRX Remote, także w wersji motywowej Androida 13+. `trxconsole info` wypisuje odcisk certyfikatu.

## 2.3.1 – 2026-12-25
- EN: First public release. Fixed: after switching the radio model the frequency could stay blank until it changed; the old waterfall is cleared.
- PL: Pierwsze publiczne wydanie. Poprawka: po zmianie modelu radia częstotliwość mogła pozostać pusta do pierwszej zmiany; stary waterfall jest czyszczony.

## 2.3
- EN: New names "by SP3WRO" and the manifesto, English language, Linux server with a browser panel over HTTPS.
- PL: Nowe nazwy „by SP3WRO” i manifest, język angielski, serwer na Linuksa z panelem w przeglądarce przez HTTPS.

## 2.2
- EN: 73 Icom (CI-V) and 38 Kenwood models, RF spectrum from Icom radios, 23 cm and higher bands, PTT over RTS/DTR.
- PL: 73 modele Icom (CI-V) i 38 Kenwood, widmo RF z radia Icom, pasma 23 cm i wyższe, PTT linią RTS/DTR.

## 2.1
- EN: Station names next to the frequency, safer transmit handling, automatic reconnection, "Prepare the radio". **Versions 2.0 and 2.0.1 stored repeater offsets ten times too small** – if you used them, check the offsets in *RADIO → Radio memories*.
- PL: Nazwy stacji przy częstotliwości, bezpieczniejsze nadawanie, ponowne łączenie, „Przygotuj radio”. **Wersje 2.0 i 2.0.1 zapisywały przesunięcie przemienników 10 razy za małe** – jeśli ich używałeś, sprawdź przesunięcia w *RADIO → Pamięci radia*.

## 2.0
- EN: All Yaesu radios with CAT, repeater lists, memory programming.
- PL: Wszystkie radia Yaesu z CAT, listy przemienników, programowanie pamięci.
