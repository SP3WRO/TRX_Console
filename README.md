# TRX Console by SP3WRO

<img src="docs/icon/trx-remote-512.png" width="96" align="right" alt="TRX Remote icon">

**[English](#english) · [Polski](#polski)** · [Download / Pobierz](../../releases)

![TRX Console with an IC-7300 profile](Screenshots/pc-ic7300-en.png)

<a id="english"></a>
## English

TRX Console controls amateur radio transceivers and receivers over CAT: **33 Yaesu, 73 Icom and 38 Kenwood models**. Run it on Windows, or on a Linux computer next to the radio and operate it from the Windows program or a browser. **TRX Remote** is the companion Android app, with receive audio, waterfall and PTT over your home Wi-Fi.

You see only what your radio has. Bands, modes, buttons and sliders come from the profile of the connected model, on the PC and on the phone.

> **These programs are free and will stay free.** Apps for radio amateurs should always be free: for everyone, with every function. Read the [manifesto](MANIFEST.md).

### What it does

- **Control:** VFO-A/B, split, RIT/XIT, bands, modes, levels, filters, DSP, meters, PTT and power on/off, as far as the radio's CAT allows.
- **Spectrum and waterfall:** audio spectrum from any radio with a sound interface; the radio's own RF spectrum from Icom models that send it over CI-V, such as the IC-7300, IC-705 and IC-9700.
- **Memories and repeaters:** read, edit and write memory channels, import and export CHIRP CSV, and fill the radio from the [przemienniki.net](https://przemienniki.net) list sorted by distance.
- **Yaesu menu editor:** the whole EX menu of the FTDX10, FT-991, FT-991A and FT-891, with backup to a file.
- **Other programs:** `rigctld` server for WSJT-X, JTDX and Log4OM, DX Cluster with click-to-tune, voice CQ with a beacon. With the radio on a Linux server, WSJT-X and loggers can stay on your PC.
- **Recording and protection:** reception recorded to WAV, transmission stopped at high SWR (can be turned off), settings backup, notice of a new version.
- **Languages:** English and Polish, chosen separately on each device.

### Supported radios

All 144 models with bands, PTT, memories and other functions: **[full table](docs/RADIOS.md)**.

<details>
<summary><b>Yaesu</b> (33)</summary>

FTDX10, FT-991A, FT-991, FT-891, FTDX101D, FTDX101MP, FT-710, FTX-1, FTDX3000, FTDX1200, FT-950, FT-2000 / FT-2000D, FTDX5000, FTDX9000 (D/MP/Contest), FT-450D, FT-450, FT-817 / FT-817ND, FT-818ND, FT-857 / FT-857D, FT-897 / FT-897D, FT-847, FT-100 / FT-100D, FT-920, FT-1000MP / MARK-V / Field, FT-1000D, FT-990, FT-900, FT-890, FT-840, FT-747GX, FT-757GXII (FT-757GX), FT-767GX, FT-736R

</details>

<details>
<summary><b>Icom</b> (73)</summary>

IC-7300, IC-7300MK2, IC-7610, IC-7760, IC-7850 / IC-7851, IC-7800, IC-7700, IC-7600, IC-7410, IC-7200, IC-705, IC-905, IC-9700, IC-9100, IC-7100, IC-7000, IC-718, IC-78, IC-703, IC-706, IC-706MkII, IC-706MkIIG, IC-746, IC-746PRO, IC-756, IC-756PRO, IC-756PROII, IC-756PROIII, IC-775, IC-781, IC-765, IC-761, IC-751, IC-738, IC-737, IC-736, IC-735, IC-729, IC-728, IC-726, IC-725, IC-707, IC-910H, IC-970, IC-821H, IC-820H, IC-275, IC-271, IC-375, IC-475, IC-471, IC-575, IC-1275, ID-52A/E (PLUS), ID-51, ID-31, ID-5100, ID-4100, IC-2730, IC-R8600, IC-R9500, IC-R9000, IC-R8500, IC-R7100, IC-R7000, IC-R75, IC-R72, IC-R71, IC-R30, IC-R20, IC-R10, IC-R6, IC-RX7

</details>

<details>
<summary><b>Kenwood</b> (38)</summary>

TS-990S, TS-890S, TS-590SG, TS-590S, TS-480HX (200 W), TS-480SAT (100 W), TS-2000, TS-870S, TS-570S, TS-570D, TS-950SDX, TS-950S, TS-940S, TS-930S, TS-850S, TS-790A/E, TS-711, TS-811, TS-690S, TS-450S, TS-440S, TS-680S, TS-140S, TS-60S, TS-50S, TRC-80, R-5000, TM-D710 / D710G, TM-V71A/E, TM-D700A/E, TM-V7A/E, TH-D75A/E, TH-D74A/E, TH-D72A/E, TH-D7A/E, TH-F7E, TH-F6A, TH-G71A/E

</details>

### Screenshots

| | |
|---|---|
| ![FT-991A panel](Screenshots/pc-ft991a-en.png) Main panel, FT-991A | ![Repeaters](Screenshots/pc-repeaters-en.png) Repeaters by distance |
| ![Memories](Screenshots/pc-memories-en.png) Radio memories | ![Menu editor](Screenshots/pc-menu-en.png) Yaesu menu editor |
| ![Linux server in the Windows program](Screenshots/pc-server-en.png) Radio on a Linux server, operated from Windows | ![Connecting to a server](Screenshots/pc-link-en.png) Finding the server in the network |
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
| **Windows** | Unpack `TRX-Console-2.4.4-Windows-exe.zip` and run `TRX Console by SP3WRO.exe`. The program is [not signed yet](CODE_SIGNING.md): if SmartScreen stops it, choose *More info → Run anyway*. |
| **Windows, from source** | Install [Python 3.11+](https://www.python.org/downloads/) (tick *Add to PATH*), unpack `TRX-Console-2.4.4-Windows.zip` and run `pc\start.bat`. |
| **Linux server** | Unpack `TRX-Console-2.4.4-Linux.tar.gz`, then `cd TRX-Console-2.4.4-Linux/linux && sudo ./install.sh`. |
| **Android 8+** | Install `TRX-Remote-2.4.4.apk`, press **SEARCH** and enter the PIN shown by TRX Console. |

No radio at hand? Choose the port `SIM` and any model to try everything on a simulator.

You can also start without a release: *Code → Download ZIP* contains the Windows program, and on Linux run `git clone https://github.com/SP3WRO/TRX_Console && cd TRX_Console/linux && sudo ./install.sh`.

**[Full manual in English](docs/MANUAL.en.md)** · [Changelog](CHANGELOG.md)

### Before you transmit

- **Icom and Kenwood support has been tested on simulators only**, not on real radios. Make the first transmission into a dummy load at low power and check that the radio returns to receive.
- For 53 of the 144 models (3 Yaesu, 50 Icom and Kenwood) the command set comes from [hamlib](https://github.com/Hamlib/Hamlib) tables, because no command manual was found. The other 91 were checked against the manufacturer's manual. If the radio rejects a command, its button disappears.
- Remote access works in the local network only. Do not forward the ports on your router; from outside use a VPN such as WireGuard.

Do you own one of these radios? [Fill in a short report](../../issues/new/choose): it is the best way to help.

---

<a id="polski"></a>
## Polski

TRX Console steruje radiostacjami i odbiornikami przez CAT: **33 modele Yaesu, 73 Icom i 38 Kenwood**. Działa na Windows albo na komputerze z Linuksem stojącym przy radiu, a wtedy obsługujesz je z programu na Windows albo z przeglądarki. **TRX Remote** to aplikacja na Androida z odsłuchem, waterfallem i PTT przez domowe Wi-Fi.

Widzisz tylko to, co ma Twoje radio. Pasma, tryby, przyciski i suwaki pochodzą z profilu podłączonego modelu, na PC i w telefonie.

> **Te programy są darmowe i takie pozostaną.** Aplikacje dla krótkofalowców powinny być zawsze darmowe: dla każdego i z wszystkimi funkcjami. Przeczytaj [manifest](MANIFEST.md).

### Co potrafi

- **Sterowanie:** VFO-A/B, split, RIT/XIT, pasma, tryby, poziomy, filtry, DSP, mierniki, PTT oraz włączanie i wyłączanie radia, jeśli pozwala na to jego CAT.
- **Widmo i waterfall:** widmo dźwięku z każdego radia z interfejsem audio, a w Icomach, które wysyłają je przez CI-V (np. IC-7300, IC-705, IC-9700), także prawdziwe widmo pasma.
- **Pamięci i przemienniki:** odczyt, edycja i zapis kanałów, import i eksport CSV z CHIRP, wysyłanie do radia przemienników z [przemienniki.net](https://przemienniki.net) według odległości.
- **Menu Yaesu:** całe menu EX w FTDX10, FT-991, FT-991A i FT-891, z kopią do pliku.
- **Inne programy:** serwer `rigctld` dla WSJT-X, JTDX i Log4OM, DX Cluster ze strojeniem kliknięciem, VOICE CQ z beaconem. Gdy radio stoi przy serwerze Linux, WSJT-X i log mogą zostać na Twoim PC.
- **Nagrywanie i ochrona:** zapis odbioru do WAV, przerwanie nadawania przy wysokim SWR (można wyłączyć), kopia ustawień, informacja o nowej wersji.
- **Języki:** polski i angielski, osobno na każdym urządzeniu.

### Obsługiwane radiostacje

Wszystkie 144 modele z pasmami, PTT, pamięciami i innymi funkcjami: **[pełna tabela](docs/RADIOS.md)**.

<details>
<summary><b>Yaesu</b> (33)</summary>

FTDX10, FT-991A, FT-991, FT-891, FTDX101D, FTDX101MP, FT-710, FTX-1, FTDX3000, FTDX1200, FT-950, FT-2000 / FT-2000D, FTDX5000, FTDX9000 (D/MP/Contest), FT-450D, FT-450, FT-817 / FT-817ND, FT-818ND, FT-857 / FT-857D, FT-897 / FT-897D, FT-847, FT-100 / FT-100D, FT-920, FT-1000MP / MARK-V / Field, FT-1000D, FT-990, FT-900, FT-890, FT-840, FT-747GX, FT-757GXII (FT-757GX), FT-767GX, FT-736R

</details>

<details>
<summary><b>Icom</b> (73)</summary>

IC-7300, IC-7300MK2, IC-7610, IC-7760, IC-7850 / IC-7851, IC-7800, IC-7700, IC-7600, IC-7410, IC-7200, IC-705, IC-905, IC-9700, IC-9100, IC-7100, IC-7000, IC-718, IC-78, IC-703, IC-706, IC-706MkII, IC-706MkIIG, IC-746, IC-746PRO, IC-756, IC-756PRO, IC-756PROII, IC-756PROIII, IC-775, IC-781, IC-765, IC-761, IC-751, IC-738, IC-737, IC-736, IC-735, IC-729, IC-728, IC-726, IC-725, IC-707, IC-910H, IC-970, IC-821H, IC-820H, IC-275, IC-271, IC-375, IC-475, IC-471, IC-575, IC-1275, ID-52A/E (PLUS), ID-51, ID-31, ID-5100, ID-4100, IC-2730, IC-R8600, IC-R9500, IC-R9000, IC-R8500, IC-R7100, IC-R7000, IC-R75, IC-R72, IC-R71, IC-R30, IC-R20, IC-R10, IC-R6, IC-RX7

</details>

<details>
<summary><b>Kenwood</b> (38)</summary>

TS-990S, TS-890S, TS-590SG, TS-590S, TS-480HX (200 W), TS-480SAT (100 W), TS-2000, TS-870S, TS-570S, TS-570D, TS-950SDX, TS-950S, TS-940S, TS-930S, TS-850S, TS-790A/E, TS-711, TS-811, TS-690S, TS-450S, TS-440S, TS-680S, TS-140S, TS-60S, TS-50S, TRC-80, R-5000, TM-D710 / D710G, TM-V71A/E, TM-D700A/E, TM-V7A/E, TH-D75A/E, TH-D74A/E, TH-D72A/E, TH-D7A/E, TH-F7E, TH-F6A, TH-G71A/E

</details>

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
| **Windows** | Rozpakuj `TRX-Console-2.4.4-Windows-exe.zip` i uruchom `TRX Console by SP3WRO.exe`. Program [nie jest jeszcze podpisany](CODE_SIGNING.md): jeśli SmartScreen go zatrzyma, wybierz *Więcej informacji → Uruchom mimo to*. |
| **Windows, ze źródeł** | Zainstaluj [Pythona 3.11+](https://www.python.org/downloads/) (zaznacz *Add to PATH*), rozpakuj `TRX-Console-2.4.4-Windows.zip` i uruchom `pc\start.bat`. |
| **Serwer Linux** | Rozpakuj `TRX-Console-2.4.4-Linux.tar.gz`, potem `cd TRX-Console-2.4.4-Linux/linux && sudo ./install.sh`. |
| **Android 8+** | Zainstaluj `TRX-Remote-2.4.4.apk`, naciśnij **SZUKAJ** i wpisz PIN z TRX Console. |

Nie masz radia pod ręką? Wybierz port `SIM` i dowolny model, a sprawdzisz wszystko na symulatorze.

Możesz też pobrać sam kod: *Code → Download ZIP* zawiera program na Windows, a na Linuksie wystarczy `git clone https://github.com/SP3WRO/TRX_Console && cd TRX_Console/linux && sudo ./install.sh`.

**[Pełna instrukcja po polsku](docs/INSTRUKCJA.pl.md)** · [Historia zmian](CHANGELOG.md)

### Zanim nadasz

- **Obsługa Icomów i Kenwoodów jest sprawdzona tylko na symulatorach**, nie na prawdziwych radiach. Pierwsze nadawanie zrób na sztuczne obciążenie i z małą mocą, i sprawdź, czy radio wraca na odbiór.
- Dla 53 ze 144 modeli (3 Yaesu, 50 Icom i Kenwood) zestaw poleceń pochodzi z tabel [hamlib](https://github.com/Hamlib/Hamlib), bo nie znaleziono instrukcji poleceń. Pozostałe 91 sprawdzono z instrukcją producenta. Jeśli radio odrzuci polecenie, przycisk zniknie.
- Zdalny dostęp działa tylko w sieci lokalnej. Nie przekierowuj portów na routerze; spoza domu użyj VPN, np. WireGuard.

Masz takie radio? [Wypełnij krótkie zgłoszenie](../../issues/new/choose): to najlepsza pomoc dla projektu.

---

## Code signing policy

See [CODE_SIGNING.md](CODE_SIGNING.md) for signing, roles, privacy and uninstalling. Third-party licenses: [THIRD-PARTY.md](THIRD-PARTY.md).

Podpisywanie programu, prywatność i odinstalowanie: [CODE_SIGNING.md](CODE_SIGNING.md).

## Credits / Podziękowania

- [hamlib](https://github.com/Hamlib/Hamlib) – protocol facts used to build the model profiles (no hamlib code is included) / dane o protokołach użyte w profilach modeli (bez kodu hamlib).
- [przemienniki.net](https://przemienniki.net) – repeater list / lista przemienników.
- [pyserial](https://github.com/pyserial/pyserial), [NumPy](https://numpy.org), [python-sounddevice](https://github.com/spatialaudio/python-sounddevice), [pywebview](https://pywebview.flowrl.com).

## License / Licencja

[MIT](LICENSE) © 2026 Mateusz SP3WRO. You may use, change and share the program; keep the copyright notice. / Wolno używać, zmieniać i przekazywać program dalej; zachowaj informację o autorze.

Yaesu, Icom and Kenwood are trademarks of their owners. This project is not affiliated with them. / Yaesu, Icom i Kenwood to znaki towarowe ich właścicieli. Projekt nie jest z nimi powiązany.

73 de SP3WRO
