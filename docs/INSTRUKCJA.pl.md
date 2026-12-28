# TRX Console i TRX Remote: instrukcja

[English version](MANUAL.en.md) · [Powrót do README](../README.md#polski)

1. [Windows: instalacja](#1-windows-instalacja)
2. [Podłączenie radia](#2-podłączenie-radia)
3. [Panel główny](#3-panel-główny)
4. [Okno RADIO](#4-okno-radio)
5. [Przemienniki](#5-przemienniki)
6. [Dźwięk i nadawanie](#6-dźwięk-i-nadawanie)
7. [WSJT-X, logi i DX Cluster](#7-wsjt-x-logi-i-dx-cluster)
8. [Telefon: TRX Remote](#8-telefon-trx-remote)
9. [Serwer na Linuksie](#9-serwer-na-linuksie)
10. [Obsługiwane radia i ograniczenia](#10-obsługiwane-radia-i-ograniczenia)
11. [Pliki, budowanie i testy](#11-pliki-budowanie-i-testy)

## 1. Windows: instalacja

Rozpakuj `TRX-Console-2.4.4-Windows-exe.zip` i uruchom `TRX Console by SP3WRO.exe`; Python nie jest potrzebny. Program [nie jest jeszcze podpisany](../CODE_SIGNING.md), więc SmartScreen może go za pierwszym razem zatrzymać: *Więcej informacji → Uruchom mimo to*.

Uruchomienie ze źródeł:

1. Zainstaluj Pythona 3.11 lub nowszego z [python.org](https://www.python.org/downloads/) i zaznacz *Add to PATH*.
2. Rozpakuj archiwum i uruchom `pc\start.bat`. Pierwsze uruchomienie pobiera biblioteki `pyserial`, `numpy`, `sounddevice` i `pywebview`.
3. Opcjonalnie: `pc\build_exe.bat` tworzy samodzielny program w `pc\dist\TRX Console by SP3WRO`.

Przycisk **EN/PL** u góry zmienia język. Żeby sprawdzić program bez radia, w *Ustawienia → Radio* wybierz port `SIM` i dowolny model.

## 2. Podłączenie radia

Otwórz *Ustawienia → Radio*, wybierz port i model, potem *Połącz*. Strona pokazuje tylko pola i wskazówki dla wybranego producenta.

| Radio | Port i ustawienia |
|---|---|
| **Yaesu z CAT ASCII** | Radio z USB: port *Enhanced* (CP2105, zwykle wyższy numer COM). Radio z gniazdem RS-232 (np. FTDX1200, FTDX3000, FT-950): prosty kabel RS-232. Model i prędkość mogą zostać na *Auto*. |
| **Stare Yaesu z CAT binarnym** | Model wybierz ręcznie, bo te radia się nie przedstawiają. 4800 bd, 2 bity stopu (FT-847: 57600 bd). |
| **Icom** | *Adres CI-V* zostaw pusty, jeśli nie był zmieniany w radiu. Prędkość musi być taka jak w radiu. Do widma RF potrzebne jest 115200 bd przez USB, a w IC-7300 także *CI-V USB Port = Unlink*. *USB SEND* ustaw na OFF. Starsze modele wymagają interfejsu CI-V (CT-17 lub zgodny). |
| **Kenwood HF** | Prędkość COM jak w menu radia. Modele z RS-232 wymagają pełnego kabla z RTS/CTS, a najstarsze interfejsu IF-232C. |
| **Kenwood TM/TH** | Prędkość portu PC jak w menu radia; TNC nie może zajmować portu. Program steruje pasmem A. |

*Auto* rozpoznaje Yaesu z CAT ASCII, Icom i Kenwood. Pierwsze szukanie może trwać kilkanaście sekund.

Kliknij nazwę modelu u góry, żeby zobaczyć protokół, źródło zestawu poleceń i znane ograniczenia.

### Gdy radio się nie łączy

Kliknij *Test połączenia* w *Ustawienia → Radio*. Program sprawdza po kolei prędkości oraz linie RTS i DTR, a potem pokazuje, co ustawić. Raport z testu możesz skopiować albo wysłać autorowi przez GitHub.

Test może na chwilę włączyć nadawanie, jeśli Twój interfejs steruje PTT linią RTS lub DTR. Przed testem podłącz antenę albo sztuczne obciążenie.

| Ustawienie | Kiedy je zmienić |
|---|---|
| **Linia RTS, linia DTR** | Zostaw *auto*. Program zaczyna z obiema liniami wyłączonymi i włącza je dopiero, gdy radio milczy. Działające ustawienie zapamiętuje dla portu i modelu. *Zawsze włączona* lub *zawsze wyłączona* wybierz tylko wtedy, gdy wymaga tego instrukcja interfejsu. |
| **Bity stopu** | Zostaw *auto*. Program wybiera wartość właściwą dla modelu. |

### PTT (nadawanie)

| Sposób | Kiedy |
|---|---|
| **poleceniem CAT** | Domyślnie, jeśli radio to potrafi. |
| **linią RTS** albo **linią DTR** | Gdy radio nie ma PTT przez CAT albo gdy interfejs (np. Digirig) ma PTT na tej linii. |
| **port PTT** | Wskaż drugi port COM, jeśli PTT jest na innym porcie niż CAT. |

*Test PTT* włącza nadawanie na około sekundę. Ustaw małą moc i podłącz antenę albo sztuczne obciążenie.

**Włączanie i wyłączanie:** przycisk ⏻ działa także bez połączenia z radiem, jeśli dany model to potrafi.

## 3. Panel główny

![Panel główny](../Screenshots/pc-ft991a-pl.png)

- **Strojenie:** kółko myszy nad cyfrą zmienia tę cyfrę, a kliknięcie częstotliwości pozwala ją wpisać (`7.074`, `14250` albo `7.139.970`). Na widmie RF kliknięcie stroi radio.
- **Pasma i tryby:** tylko te, które ma radio. W fonii wstęga ustawia się sama: LSB poniżej 10 MHz, USB wyżej.
- **Poziomy:** prawy klik na suwaku przywraca wartość domyślną. W Icomach suwak mocy jest w procentach, bo tak podaje ją CI-V.
- **M1–M6:** pamięci programu z częstotliwością, trybem, nazwą, przesunięciem i tonem. Zapis: *STORE*, potem przycisk.
- **Nazwa stacji:** w trybie pamięci nazwa kanału z radia, w VFO najbliższy przemiennik z listy. Wpisz lokator w *Ustawienia → Przemienniki*. Kliknięcie nazwy pozwala wpisać własną.
- **PTT:** przycisk, spacja albo *PTT HOLD*. Utrata fokusu okna zwalnia PTT, a limit czasu nadawania ustawisz w *Ustawienia → Zdalny dostęp*.
- **Wysokie SWR:** gdy radio przez ponad pół sekundy podaje SWR 3 lub więcej, program przerywa nadawanie i blokuje je, dopóki nie klikniesz *ODBLOKUJ* tutaj albo w telefonie. Granicę zmienisz, a ochronę wyłączysz w *Ustawienia → Radio*. Radio musi podawać SWR przez CAT, wskazanie jest przybliżone, a nadawania włączonego mikrofonem ręcznym program może nie zdołać przerwać. Strojenia ATU nie przerywa.
- **REC:** nagrywa odbiór do WAV (ok. 86 MB na godzinę). Pliki, kopia ustawień i sprawdzanie nowej wersji są w *Ustawienia → Nagrania i kopia*.

## 4. Okno RADIO

Zakładki pojawiają się tylko wtedy, gdy radio ma daną funkcję.

- **Wszystkie funkcje:** pozostałe polecenia CAT modelu, pogrupowane tematycznie. Zmiana działa od razu.
- **Pamięci radia:** odczyt wszystkich kanałów, edycja w tabeli i zapis zmienionych. Program odczytuje każdy zapisany kanał i go porównuje. Import i eksport CSV ma format CHIRP.
- **Menu radia** (FTDX10, FT-991, FT-991A, FT-891): całe menu EX z wyszukiwarką oraz kopia do pliku. Przywracanie zapisuje tylko pozycje, które się różnią, i nigdy nie zmienia prędkości CAT.
- **Zegar i znak:** zegar radia ustawiany z PC, jeśli pozwala na to CAT.
- **Zasilanie:** włączanie i wyłączanie.

## 5. Przemienniki

![Przemienniki](../Screenshots/pc-repeaters-pl.png)

1. *Pobierz z przemienniki.net* albo *Wczytaj plik*: RXF, CHIRP CSV, GPX, KML lub JSON.
2. Filtruj po paśmie, odległości od lokatora, emisji, znaku lub miejscowości.
3. **▶ VFO** stroi radio na przemiennik, z przesunięciem i tonem.
4. Zaznacz przemienniki, wybierz pierwszy kanał i kliknij *Wyślij zaznaczone do radia*. Przed zapisem program pokaże, które kanały zostaną nadpisane.

W Yaesu wartość przesunięcia jest wspólna dla całego pasma (menu radia). Program porównuje ją z potrzebami przemienników i proponuje zmianę. Dla radia bez zapisu pamięci przez CAT wyeksportuj wybór do CHIRP.

## 6. Dźwięk i nadawanie

Program sam szuka karty *USB AUDIO CODEC* radia; inną wybierzesz w *Ustawienia → Audio*. *AUDIO* uruchamia odbiór, *MONI* odtwarza go na tym komputerze, a *PC MIC* nadaje jego mikrofonem.

Żeby nadawać dźwięk z PC lub telefonu, radio musi brać modulację z USB albo tylnego gniazda. Kliknij *Ustawienia → Audio → Przygotuj radio*: program pokaże, co zmieni, i zapamięta poprzednie wartości. *Przywróć mikrofon ręczny* cofa zmianę.

- **FT-891 nie ma karty dźwiękowej w USB.** Potrzebuje zewnętrznego interfejsu audio w gnieździe DATA.
- **Radia bez PTT w CAT** (np. IC-706MkIIG) nie mają przycisku PTT, dopóki nie wybierzesz RTS lub DTR w *Ustawienia → Radio → PTT* i nie masz odpowiedniego kabla.
- **VOICE CQ:** pięć nagrań z mikrofonu albo plików WAV/MP3, z powtarzanym beaconem. Beacon nie słucha odpowiedzi; w komunikacie podaj swój znak.

## 7. WSJT-X, logi i DX Cluster

**WSJT-X i JTDX** (*Settings → Radio*). Zakładka *WSJT-X* w programie pokazuje ustawienia dla podłączonego radia.

| Pole | Ustawienie |
|---|---|
| Rig | *Hamlib NET rigctl* |
| Network Server | `127.0.0.1:4532` |
| PTT Method | *CAT*, także wtedy, gdy TRX Console włącza nadawanie linią RTS albo DTR |
| Mode | *Data/Pkt*. Gdy radio nie ma w CAT trybu danych: *USB*, a gdy tryb danych włączasz na radiu: *None* |
| Split Operation | *Fake It*. *Rig* działa w radiach ze splitem w CAT; tryb VFO-B program ustawia taki sam jak w VFO-A |

WSJT-X 3 pokazuje moc i SWR po zaznaczeniu *Read and display PWR and SWR*, jeśli radio podaje je przez CAT.

- **Log4OM i inne logi:** wybierz *Hamlib NET rigctl* i ten sam adres. Programy dzielą jedno połączenie z radiem.
- **Przyciski FT8/FT4:** w WSJT-X włącz *Reporting → UDP Server* `127.0.0.1`, port 2237, oraz *Accept UDP requests*.
- **DX Cluster:** host i swój znak wpisz w *Ustawienia → DX Cluster*. Kliknięcie spotu stroi radio i dobiera tryb.
- **Radio na serwerze Linux:** zobacz [WSJT-X na PC, radio na serwerze](#wsjt-x-na-pc-radio-na-serwerze).

## 8. Telefon: TRX Remote

<p>
<img src="../Screenshots/phone-connect-pl.png" width="30%" alt="Ekran łączenia">
<img src="../Screenshots/phone-radio-pl.png" width="30%" alt="Panel radia">
<img src="../Screenshots/phone-controls-pl.png" width="30%" alt="Przyciski i suwaki">
</p>

1. Na PC: *Ustawienia → Zdalny dostęp* → włącz, zanotuj **PIN**, kliknij *Zezwól w Zaporze Windows*.
2. W telefonie: zainstaluj APK (Android zapyta o zgodę na instalację z tego źródła), naciśnij **SZUKAJ**, wpisz PIN i naciśnij **POŁĄCZ**.

Wyświetlacz z częstotliwością i waterfallem zostaje u góry, a przyciski przewijają się pod nim. Radio nastroisz, przeciągając częstotliwość, strzałkami, wpisując ją albo dotykając widma RF. Suwak **VOL** (*Odsłuch w telefonie*) ustawia głośność radia w tym telefonie, do 300%, z ogranicznikiem dla silnych sygnałów; niczego nie zmienia w radiu ani na PC. Przytrzymanie **PTT** nadaje, a **HOLD** je zatrzaskuje. Za pierwszym razem aplikacja prosi o zgodę na nadawanie.

**REC** nagrywa odbiór na PC lub serwerze. Rozmowa przychodząca wycisza radio i puszcza PTT; po rozmowie odsłuch wraca. Gdy dźwięk przejmie inna aplikacja, dotknij niebieskiego paska.

**Bezpieczeństwo:** telefon musi podać PIN i być w sieci lokalnej. Nie zmieni ustawień programu, menu radia ani pamięci. PTT zwalnia się 1,5 s po utracie łączności, po wyjściu z aplikacji i po przekroczeniu limitu czasu. Nadawanie z telefonu można wyłączyć na PC.

## 9. Serwer na Linuksie

Podłącz radio przez USB do komputera z Linuksem bez monitora, np. Raspberry Pi, i obsługuj je telefonem albo z przeglądarki na dowolnym komputerze w sieci. Panel w przeglądarce jest taki sam jak na Windows, z odsłuchem i mikrofonem.

**Wymagania:** Debian 11+, Ubuntu 22.04+ albo Raspberry Pi OS (Bullseye lub nowszy), Python 3.9+, systemd, internet podczas instalacji. Instalator był sprawdzany na Ubuntu 24.04.

```
tar xzf TRX-Console-2.4.4-Linux.tar.gz
cd TRX-Console-2.4.4-Linux/linux
sudo ./install.sh
```

Instalator pyta o hasło administratora, zakłada usługę, która startuje razem z komputerem, i wypisuje adres panelu oraz PIN. Uruchomienie instalatora nowszej wersji aktualizuje program i zachowuje ustawienia.

### Połączenie z programu TRX Console na Windows

1. W programie otwórz *Ustawienia → Serwer Linux* i kliknij *Szukaj w sieci* albo wpisz adres serwera.
2. Za pierwszym razem program pokaże odcisk certyfikatu. Porównaj go z tym, co wypisuje `sudo trxconsole info`, i zaakceptuj.
3. Wpisz hasło administratora. Panel serwera otworzy się w oknie programu, z głośnikami i mikrofonem tego komputera.

![Panel serwera w programie na Windows](../Screenshots/pc-server-en.png)

Niebieski pasek pokazuje, który serwer obsługujesz, a *Wróć do tego komputera* wraca do radia podłączonego lokalnie. Przycisk **SERWER** u góry łączy z zapisanym serwerem, a program może się z nim łączyć przy każdym uruchomieniu. Hasło nie jest zapisywane: logowanie jest pamiętane do 12 godzin. Jeśli certyfikat serwera się zmieni, program niczego nie wyśle, także hasła, i zapyta ponownie. Opuszczenie panelu zwalnia PTT.

### WSJT-X na PC, radio na serwerze

1. Serwer i program na PC muszą mieć wersję 2.4.4 lub nowszą. Ze starszym serwerem nowy WSJT-X czeka 40 sekund przy każdej zmianie trybu.
2. Na PC w *Ustawienia → Serwer Linux* zaznacz *Gdy otwarty jest panel serwera, programy na tym komputerze sterują radiem na serwerze*.
3. Do dźwięku WSJT-X zainstaluj **dwa różne** wirtualne kable, np. VB-CABLE A i B. Pierwszy wybierz jako *Dźwięk z radia do WSJT-X*, a w WSJT-X jako *Input*. Drugi wybierz w WSJT-X jako *Output*, a tu jako *Dźwięk z WSJT-X do radia*. Do samego logu kable nie są potrzebne.
4. Otwórz panel serwera. WSJT-X zostaje przy adresie `127.0.0.1:4532`; połączy się ponownie sam albo po kliknięciu *Test CAT*. Niebieski pasek pokazuje, czy programy są połączone.

Po powrocie do panelu tego komputera programy znów sterują radiem lokalnym. Gdy łącze padnie albo PC się zawiesi, serwer puszcza PTT po około 2 sekundach. Zamknięcie panelu kończy przekazywanie po 15 sekundach.

### Połączenie z przeglądarki

Otwórz `https://ADRES:7843/`. Przeglądarka ostrzeże o nieznanym certyfikacie, bo serwer wystawił go sobie sam: wybierz *Zaawansowane → Przejdź*. Potem w *Ustawienia → Radio* wybierz port `/dev/serial/by-id/…` i model.

| Polecenie | Działanie |
|---|---|
| `sudo trxconsole info` | adresy i PIN |
| `sudo trxconsole password` | nowe hasło administratora |
| `trxconsole status`, `trxconsole log` | stan i dziennik |
| `trxconsole devices` | wykryte porty radia i karty dźwiękowe |
| `sudo trxconsole restart` | ponowne uruchomienie |
| `sudo trxconsole uninstall` | usunięcie programu; ustawienia zostają |

**Bezpieczeństwo**
- Serwer przyjmuje połączenia tylko z sieci lokalnej. **Nie przekierowuj portów na routerze.** Spoza domu użyj VPN do własnej sieci, np. WireGuard.
- Po 5 błędnych hasłach adres czeka minutę.
- Porty: TCP 7843 (panel), TCP 7800 (telefon), UDP 7399 (SZUKAJ). Jeśli działa `ufw`, instalator otwiera je tylko dla sieci prywatnych.
- **Ustaw w samym radiu limit czasu nadawania (TOT).** Zatrzymanie usługi zwalnia nadajnik, ale gdy serwer straci zasilanie albo wypadnie kabel USB w trakcie nadawania, wyłączy je tylko radio.

**Gdy coś nie działa**
- *Port radia jest zajęty:* często winny jest ModemManager: `sudo systemctl disable --now ModemManager`.
- *Radio nadaje przez chwilę przy łączeniu:* ustaw *USB SEND* na OFF; Linux przy otwieraniu portu na chwilę włącza linie RTS/DTR.
- *WSJT-X przestaje odpowiadać po otwarciu lub opuszczeniu panelu serwera:* zmieniło się radio, więc połączenie zostało celowo zamknięte; kliknij *Test CAT*.

## 10. Obsługiwane radia i ograniczenia

Pasma i funkcje każdego modelu: [tabela radiostacji](RADIOS.md).

- **Yaesu (33):** FTDX10, FT-991A, FT-991, FT-891, FTDX101D, FTDX101MP, FT-710, FTX-1, FTDX3000, FTDX1200, FT-950, FT-2000 / FT-2000D, FTDX5000, FTDX9000 (D/MP/Contest), FT-450D, FT-450, FT-817 / FT-817ND, FT-818ND, FT-857 / FT-857D, FT-897 / FT-897D, FT-847, FT-100 / FT-100D, FT-920, FT-1000MP / MARK-V / Field, FT-1000D, FT-990, FT-900, FT-890, FT-840, FT-747GX, FT-757GXII (i FT-757GX), FT-767GX, FT-736R
- **Icom (73):** IC-7300, IC-7300MK2, IC-7610, IC-7760, IC-7850 / IC-7851, IC-7800, IC-7700, IC-7600, IC-7410, IC-7200, IC-705, IC-905, IC-9700, IC-9100, IC-7100, IC-7000, IC-718, IC-78, IC-703, IC-706, IC-706MkII, IC-706MkIIG, IC-746, IC-746PRO, IC-756, IC-756PRO, IC-756PROII, IC-756PROIII, IC-775, IC-781, IC-765, IC-761, IC-751, IC-738, IC-737, IC-736, IC-735, IC-729, IC-728, IC-726, IC-725, IC-707, IC-910H, IC-970, IC-821H, IC-820H, IC-275, IC-271, IC-375, IC-475, IC-471, IC-575, IC-1275, ID-52A/E (PLUS), ID-51, ID-31, ID-5100, ID-4100, IC-2730, IC-R8600, IC-R9500, IC-R9000, IC-R8500, IC-R7100, IC-R7000, IC-R75, IC-R72, IC-R71, IC-R30, IC-R20, IC-R10, IC-R6, IC-RX7
- **Kenwood (38):** TS-990S, TS-890S, TS-590SG, TS-590S, TS-480HX (200 W), TS-480SAT (100 W), TS-2000, TS-870S, TS-570S, TS-570D, TS-950SDX, TS-950S, TS-940S, TS-930S (z interfejsem), TS-850S, TS-790A/E, TS-711, TS-811, TS-690S, TS-450S, TS-440S, TS-680S, TS-140S, TS-60S, TS-50S, TRC-80, R-5000, TM-D710 / D710G, TM-V71A/E, TM-D700A/E, TM-V7A/E, TH-D75A/E, TH-D74A/E, TH-D72A/E, TH-D7A/E, TH-F7E, TH-F6A, TH-G71A/E

- **Sprawdzone na prawdziwym radiu:** autor używa programu z FT-991A. Pozostałe modele, w tym wszystkie Icom i Kenwood, sprawdzono tylko na symulatorach.
- **Stary binarny CAT Yaesu:** częstotliwość, tryb, PTT, VFO i split oraz to, co ma dany model (S-metr, blokada, skrzynka antenowa, przemiennik); bez poziomów, menu i pamięci.
- **Źródło poleceń:** 91 modeli sprawdzono z instrukcją producenta. Dla 53 nie znaleziono instrukcji poleceń i dane pochodzą z tabel hamlib.
- **FTX-1:** pamięci tylko do odczytu, do czasu sprawdzenia na radiu.
- **Pamięci:** w IC-7610, IC-7800, IC-7000 i części starszych Icomów możliwy jest tylko zapis, bez nazw. W TS-990S tylko odczyt. W IC-705 i IC-905 działają grupy 00–04.
- **Mierniki:** kalibracja PO, SWR, IDD i VDD jest przybliżona.
- **Bez obsługi**, bo używają innych protokołów: morskie Icom IC-M…, IC-PCR…, IC-F8101, IC-92D i ID-1.

## 11. Pliki, budowanie i testy

```
pc/        program (Python) i jego panel WWW
linux/     instalator serwera, usługa systemd, polecenie trxconsole
android/   TRX Remote (Kotlin, Jetpack Compose)
docs/      instrukcje
```

- **Ustawienia:** `%APPDATA%\TRXConsole` na Windows, `~/.trxconsole` na Linuksie, `/var/lib/trxconsole/.trxconsole` na serwerze.
- **Aplikacja na Androida:** otwórz `android` w Android Studio albo uruchom `./gradlew assembleDebug`. Samodzielnie zbudowany APK ma Twój klucz, więc najpierw odinstaluj wydaną wersję.
- **Testy** (bez radia), w katalogu `pc`: `python tests/test_port.py`, `test_formaty.py`, `test_ik.py`, `test_nowy_cat.py`, `test_stary_cat.py`, `test_21.py`, a na Linuksie także `test_server.py`, `test_link.py` i `test_242.py`. GitHub uruchamia je wszystkie po każdej zmianie.
- **Program dla Windows:** `pc\build_exe.bat` albo [zadanie](../.github/workflows/windows.yml), które wykonuje GitHub.
