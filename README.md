# TRX Console by SP3WRO

**[English](#english) · [Polski](#polski)** · [Download / Pobierz](../../releases)

![TRX Console with an IC-7300 profile](Screenshots/pc-ic7300-en.png)

<a id="english"></a>
## English

TRX Console controls amateur radio transceivers and receivers over CAT: **33 Yaesu, 73 Icom and 38 Kenwood models**. Run it on Windows, or on a Linux computer next to the radio and operate from a browser. **TRX Remote** is the companion Android app, with receive audio, waterfall and PTT over your home Wi-Fi.

You see only what your radio has. Bands, modes, buttons and sliders come from the profile of the connected model, on the PC and on the phone.

> **These programs are free and will stay free.** Apps for radio amateurs should always be free: for everyone, with every function. Read the [manifesto](MANIFEST.md).

### What it does

- **Control:** VFO-A/B, split, RIT/XIT, bands, modes, levels, filters, DSP, meters, PTT and power on/off, as far as the radio's CAT allows.
- **Spectrum and waterfall:** audio spectrum from any radio with a sound interface; the radio's own RF spectrum from Icom models that send it over CI-V, such as the IC-7300, IC-705 and IC-9700.
- **Memories and repeaters:** read, edit and write memory channels, import and export CHIRP CSV, and fill the radio from the [przemienniki.net](https://przemienniki.net) list sorted by distance.
- **Yaesu menu editor:** the whole EX menu of the FTDX10, FT-991, FT-991A and FT-891, with backup to a file.
- **Other programs:** `rigctld` server for WSJT-X, JTDX and Log4OM, DX Cluster with click-to-tune, voice CQ with a beacon.
- **Languages:** English and Polish, chosen separately on each device.

### Screenshots

| | |
|---|---|
| ![FT-991A panel](Screenshots/pc-ft991a-en.png) Main panel, FT-991A | ![Repeaters](Screenshots/pc-repeaters-en.png) Repeaters by distance |
| ![Memories](Screenshots/pc-memories-en.png) Radio memories | ![Menu editor](Screenshots/pc-menu-en.png) Yaesu menu editor |
| ![All functions](Screenshots/pc-functions-en.png) Every CAT function of the model | ![Model limits](Screenshots/pc-limits-en.png) Known limitations of each model |

<p>
<img src="Screenshots/phone-connect-en.png" width="30%" alt="TRX Remote: connection screen">
<img src="Screenshots/phone-radio-en.png" width="30%" alt="TRX Remote: radio panel">
<img src="Screenshots/phone-controls-en.png" width="30%" alt="TRX Remote: controls">
</p>

The screenshots were taken with the built-in radio simulator.

### Quick start

| Where | How |
|---|---|
| **Windows** | Install [Python 3.11+](https://www.python.org/downloads/) (tick *Add to PATH*), unpack `TRX-Console-2.3.1-Windows.zip` and run `pc\start.bat`. |
| **Linux server** | Unpack `TRX-Console-2.3.1-Linux.tar.gz`, then `cd TRX-Console-2.3.1-Linux/linux && sudo ./install.sh`. |
| **Android 8+** | Install `TRX-Remote-2.3.1.apk`, press **SEARCH** and enter the PIN shown by TRX Console. |

No radio at hand? Choose the port `SIM` and any model to try everything on a simulator.

You can also start without a release: *Code → Download ZIP* contains the Windows program, and on Linux run `git clone https://github.com/SP3WRO/TRX_Console && cd TRX_Console/linux && sudo ./install.sh`.

**[Full manual in English](docs/MANUAL.en.md)** · [Changelog](CHANGELOG.md)

### Before you transmit

- **Icom and Kenwood support has been tested on simulators only**, not on real radios. Make the first transmission into a dummy load at low power and check that the radio returns to receive.
- For 85 of the 111 Icom and Kenwood models the command set comes from [hamlib](https://github.com/Hamlib/Hamlib) tables, not from a manufacturer's command manual. If the radio rejects a command, its button disappears.
- Remote access works in the local network only. Do not forward the ports on your router; from outside use a VPN such as WireGuard.

Reports from owners of real radios are very welcome: open an [issue](../../issues) with the model and the output of the *CAT terminal* tab.

---

<a id="polski"></a>
## Polski

TRX Console steruje radiostacjami i odbiornikami przez CAT: **33 modele Yaesu, 73 Icom i 38 Kenwood**. Działa na Windows albo na komputerze z Linuksem stojącym przy radiu, a wtedy obsługujesz je z przeglądarki. **TRX Remote** to aplikacja na Androida z odsłuchem, waterfallem i PTT przez domowe Wi-Fi.

Widzisz tylko to, co ma Twoje radio. Pasma, tryby, przyciski i suwaki pochodzą z profilu podłączonego modelu, na PC i w telefonie.

> **Te programy są darmowe i takie pozostaną.** Aplikacje dla krótkofalowców powinny być zawsze darmowe: dla każdego i z wszystkimi funkcjami. Przeczytaj [manifest](MANIFEST.md).

### Co potrafi

- **Sterowanie:** VFO-A/B, split, RIT/XIT, pasma, tryby, poziomy, filtry, DSP, mierniki, PTT oraz włączanie i wyłączanie radia, jeśli pozwala na to jego CAT.
- **Widmo i waterfall:** widmo dźwięku z każdego radia z interfejsem audio, a w Icomach, które wysyłają je przez CI-V (np. IC-7300, IC-705, IC-9700), także prawdziwe widmo pasma.
- **Pamięci i przemienniki:** odczyt, edycja i zapis kanałów, import i eksport CSV z CHIRP, wysyłanie do radia przemienników z [przemienniki.net](https://przemienniki.net) według odległości.
- **Menu Yaesu:** całe menu EX w FTDX10, FT-991, FT-991A i FT-891, z kopią do pliku.
- **Inne programy:** serwer `rigctld` dla WSJT-X, JTDX i Log4OM, DX Cluster ze strojeniem kliknięciem, VOICE CQ z beaconem.
- **Języki:** polski i angielski, osobno na każdym urządzeniu.

### Zrzuty ekranu

| | |
|---|---|
| ![Panel FT-991A](Screenshots/pc-ft991a-pl.png) Panel główny, FT-991A | ![Przemienniki](Screenshots/pc-repeaters-pl.png) Przemienniki według odległości |

<p>
<img src="Screenshots/phone-connect-pl.png" width="30%" alt="TRX Remote: ekran łączenia">
<img src="Screenshots/phone-radio-pl.png" width="30%" alt="TRX Remote: panel radia">
<img src="Screenshots/phone-controls-pl.png" width="30%" alt="TRX Remote: przyciski i suwaki">
</p>

Zrzuty pochodzą z wbudowanego symulatora radia.

### Szybki start

| Gdzie | Jak |
|---|---|
| **Windows** | Zainstaluj [Pythona 3.11+](https://www.python.org/downloads/) (zaznacz *Add to PATH*), rozpakuj `TRX-Console-2.3.1-Windows.zip` i uruchom `pc\start.bat`. |
| **Serwer Linux** | Rozpakuj `TRX-Console-2.3.1-Linux.tar.gz`, potem `cd TRX-Console-2.3.1-Linux/linux && sudo ./install.sh`. |
| **Android 8+** | Zainstaluj `TRX-Remote-2.3.1.apk`, naciśnij **SZUKAJ** i wpisz PIN z TRX Console. |

Nie masz radia pod ręką? Wybierz port `SIM` i dowolny model, a sprawdzisz wszystko na symulatorze.

Możesz też pobrać sam kod: *Code → Download ZIP* zawiera program na Windows, a na Linuksie wystarczy `git clone https://github.com/SP3WRO/TRX_Console && cd TRX_Console/linux && sudo ./install.sh`.

**[Pełna instrukcja po polsku](docs/INSTRUKCJA.pl.md)** · [Historia zmian](CHANGELOG.md)

### Zanim nadasz

- **Obsługa Icomów i Kenwoodów jest sprawdzona tylko na symulatorach**, nie na prawdziwych radiach. Pierwsze nadawanie zrób na sztuczne obciążenie i z małą mocą, i sprawdź, czy radio wraca na odbiór.
- Dla 85 ze 111 modeli Icom i Kenwood zestaw poleceń pochodzi z tabel [hamlib](https://github.com/Hamlib/Hamlib), a nie z instrukcji poleceń producenta. Jeśli radio odrzuci polecenie, przycisk zniknie.
- Zdalny dostęp działa tylko w sieci lokalnej. Nie przekierowuj portów na routerze; spoza domu użyj VPN, np. WireGuard.

Masz takie radio? Napisz w [Issues](../../issues), jaki to model i co pokazuje zakładka *Terminal CAT*.

---

## Credits / Podziękowania

- [hamlib](https://github.com/Hamlib/Hamlib) – protocol facts used to build the model profiles (no hamlib code is included) / dane o protokołach użyte w profilach modeli (bez kodu hamlib).
- [przemienniki.net](https://przemienniki.net) – repeater list / lista przemienników.
- [pyserial](https://github.com/pyserial/pyserial), [NumPy](https://numpy.org), [python-sounddevice](https://github.com/spatialaudio/python-sounddevice), [pywebview](https://pywebview.flowrl.com).

Yaesu, Icom and Kenwood are trademarks of their owners. This project is not affiliated with them. / Yaesu, Icom i Kenwood to znaki towarowe ich właścicieli. Projekt nie jest z nimi powiązany.

73 de SP3WRO
