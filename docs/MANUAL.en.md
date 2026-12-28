# TRX Console and TRX Remote: manual

[Polska wersja](INSTRUKCJA.pl.md) · [Back to README](../README.md)

1. [Windows: installation](#1-windows-installation)
2. [Connecting the radio](#2-connecting-the-radio)
3. [Main panel](#3-main-panel)
4. [The RADIO window](#4-the-radio-window)
5. [Repeaters](#5-repeaters)
6. [Audio and transmitting](#6-audio-and-transmitting)
7. [WSJT-X, loggers and DX Cluster](#7-wsjt-x-loggers-and-dx-cluster)
8. [Phone: TRX Remote](#8-phone-trx-remote)
9. [Linux server](#9-linux-server)
10. [Supported radios and limitations](#10-supported-radios-and-limitations)
11. [Files, building and tests](#11-files-building-and-tests)

## 1. Windows: installation

Unpack `TRX-Console-2.4.4-Windows-exe.zip` and run `TRX Console by SP3WRO.exe`; Python is not needed. The program is [not signed yet](../CODE_SIGNING.md), so SmartScreen may stop it the first time: *More info → Run anyway*.

To run it from source instead:

1. Install Python 3.11 or newer from [python.org](https://www.python.org/downloads/) and tick *Add to PATH*.
2. Unpack the archive and run `pc\start.bat`. The first start downloads the libraries `pyserial`, `numpy`, `sounddevice` and `pywebview`.
3. Optional: `pc\build_exe.bat` creates a standalone program in `pc\dist\TRX Console by SP3WRO`.

The **EN/PL** button at the top changes the language. To try the program without a radio, choose the port `SIM` in *Settings → Radio* and any model.

## 2. Connecting the radio

![Radio settings](../Screenshots/pc-settings-en.png)

Open *Settings → Radio*, choose the port and the model, then *Connect*. The page shows only the fields and hints for the selected make.

| Radio | Port and settings |
|---|---|
| **Yaesu with ASCII CAT** | Radio with USB: port *Enhanced* (CP2105, usually the higher COM number). Radio with an RS-232 socket (e.g. FTDX1200, FTDX3000, FT-950): a straight RS-232 cable. Model and speed can stay on *Auto*. |
| **Old Yaesu with binary CAT** | Choose the model by hand; these radios do not identify themselves. 4800 bd, 2 stop bits (FT-847: 57600 bd). |
| **Icom** | Leave *CI-V address* empty if you have not changed it in the radio. The speed must match the radio. For the RF spectrum use 115200 bd over USB; on the IC-7300 also set *CI-V USB Port = Unlink*. Set *USB SEND* to OFF. Older models need a CI-V interface (CT-17 or compatible). |
| **Kenwood HF** | The same COM speed as in the radio menu. RS-232 models need a full cable with RTS/CTS; the oldest need an IF-232C interface. |
| **Kenwood TM/TH** | The speed of the PC port as in the radio menu; the TNC must not occupy the port. The program controls band A. |

*Auto* recognises Yaesu with ASCII CAT, Icom and Kenwood. The search can take over ten seconds the first time.

Click the model name at the top to see its protocol, where the command set comes from, and its known limitations.

![Limitations of a model](../Screenshots/pc-limits-en.png)

### If the radio does not connect

Click *Test connection* in *Settings → Radio*. The program tries the speeds and the RTS and DTR lines in turn, then shows what to set. You can copy the test report or send it to the author through GitHub.

The test may switch the radio to transmit for a moment if your interface keys PTT with RTS or DTR. Connect an antenna or a dummy load first.

| Setting | When to change it |
|---|---|
| **RTS line, DTR line** | Leave *auto*. The program starts with both lines off and turns them on only when the radio stays silent. It remembers the working setting for the port and model. Choose *always on* or *always off* only if the interface manual requires it. |
| **Stop bits** | Leave *auto*. The program uses the value that suits the model. |

### PTT (transmit)

| Method | When |
|---|---|
| **by CAT command** | The default, if the radio supports it. |
| **RTS line** or **DTR line** | When the radio has no PTT over CAT, or when the interface (e.g. Digirig) has PTT on that line. |
| **PTT port** | Choose a second COM port if PTT is on a different port than CAT. |

*Test PTT* transmits for about one second. Set low power and connect an antenna or a dummy load.

**Power on/off:** the ⏻ button also works when the program is not yet connected, if the radio supports it.

## 3. Main panel

![Main panel](../Screenshots/pc-ft991a-en.png)

- **Tuning:** turn the mouse wheel over a digit to change that digit, or click the frequency and type it (`7.074`, `14250` or `7.139.970`). On the RF spectrum, click to tune.
- **Bands and modes:** only those the radio has. In phone modes the sideband is set automatically: LSB below 10 MHz, USB above.
- **Levels:** right click on a slider restores the default. On Icom radios the power slider is in percent, because that is how CI-V reports it.
- **M1–M6:** program memories with frequency, mode, name, shift and tone. *STORE* and then a button saves.
- **Station name:** in memory mode the name of the radio channel, in VFO mode the nearest repeater from the list. Set your locator in *Settings → Repeaters*. Click the name to enter your own.
- **PTT:** button, space bar or *PTT HOLD*. Losing window focus releases PTT, and *Settings → Remote access* sets the transmit time limit.
- **High SWR:** when the radio reports SWR 3 or more for over half a second, the program stops transmitting and blocks it until you click *UNBLOCK* here or on the phone. Change the limit or turn the protection off in *Settings → Radio*. It needs a radio that reports SWR over CAT, the reading is approximate, and the program may be unable to stop a transmission started with the hand microphone. ATU tuning is not interrupted.
- **REC:** records reception to WAV (about 86 MB per hour). The files, settings backup and the new version check are in *Settings → Recordings and backup*.

## 4. The RADIO window

Tabs appear only when the radio supports them.

**All functions** – the remaining CAT commands of the model, grouped by topic. Changes take effect at once.

![All functions](../Screenshots/pc-functions-en.png)

**Radio memories** – read all channels, edit them in the table, write back the changed ones. The program reads every written channel again and compares it. CSV import and export uses the CHIRP format.

![Radio memories](../Screenshots/pc-memories-en.png)

**Radio menu** (FTDX10, FT-991, FT-991A, FT-891) – the whole EX menu with search, plus backup and restore. Restore writes only items that differ and never changes the CAT speed.

![Radio menu](../Screenshots/pc-menu-en.png)

**Clock and callsign** – sets the radio clock from the PC where CAT allows it. **Power** – on and off.

## 5. Repeaters

![Repeaters](../Screenshots/pc-repeaters-en.png)

1. *Download from przemienniki.net* (Poland), or *Load a file*: RXF, CHIRP CSV, GPX, KML or JSON.
2. Filter by band, distance from your locator, mode, call or town.
3. **▶ VFO** tunes the radio to a repeater, with shift and tone.
4. Tick repeaters, choose the first channel and click *Send selected to the radio*. The list of overwritten channels is shown for confirmation first.

On Yaesu radios the size of the offset is shared by a whole band (radio menu). The program compares it with what the repeaters need and offers to change it. For radios without memory writing over CAT, export the selection to CHIRP.

## 6. Audio and transmitting

The program looks for the radio's *USB AUDIO CODEC* by itself; you can choose another card in *Settings → Audio*. *AUDIO* starts reception, *MONI* plays it on this computer, *PC MIC* transmits with this computer's microphone.

To transmit audio from the PC or phone, the radio must take its modulation from USB or the rear jack. Click *Settings → Audio → Prepare the radio*: the program shows what it will change and remembers the previous values. *Restore the hand microphone* undoes it.

- **The FT-891 has no USB sound card.** It needs an external audio interface on the DATA jack.
- **Radios without PTT over CAT** (for example the IC-706MkIIG) have no PTT button until you choose RTS or DTR in *Settings → Radio → PTT* and have a matching cable.
- **Voice CQ:** five recordings from the microphone or from WAV/MP3 files, with a repeating beacon. The beacon does not listen for replies; say your callsign in the message.

## 7. WSJT-X, loggers and DX Cluster

**WSJT-X and JTDX** (*Settings → Radio*). The *WSJT-X* tab in the program shows the settings for the connected radio.

| Field | Setting |
|---|---|
| Rig | *Hamlib NET rigctl* |
| Network Server | `127.0.0.1:4532` |
| PTT Method | *CAT*, also when TRX Console keys the radio with RTS or DTR |
| Mode | *Data/Pkt*. If the radio has no data mode over CAT: *USB*; if you turn the data mode on at the radio: *None* |
| Split Operation | *Fake It*. *Rig* works on radios with split over CAT; the program sets VFO-B to the same mode as VFO-A |

WSJT-X 3 shows power and SWR after you tick *Read and display PWR and SWR*, if the radio reports them over CAT.

- **Log4OM and other loggers:** choose *Hamlib NET rigctl* and the same address. All programs share one connection to the radio.
- **FT8/FT4 buttons:** in WSJT-X enable *Reporting → UDP Server* `127.0.0.1`, port 2237, and *Accept UDP requests*.
- **DX Cluster:** enter the host and your callsign in *Settings → DX Cluster*. Clicking a spot tunes the radio and picks the mode.
- **Radio on a Linux server:** see [WSJT-X on the PC, radio on the server](#wsjt-x-on-the-pc-radio-on-the-server).

## 8. Phone: TRX Remote

<p>
<img src="../Screenshots/phone-connect-en.png" width="30%" alt="Connection screen">
<img src="../Screenshots/phone-radio-en.png" width="30%" alt="Radio panel">
<img src="../Screenshots/phone-controls-en.png" width="30%" alt="Controls">
</p>

1. On the PC: *Settings → Remote access* → enable, note the **PIN**, click *Allow in Windows Firewall*.
2. On the phone: install the APK (Android asks for permission to install from this source), press **SEARCH**, enter the PIN, press **CONNECT**.

The display with the frequency and waterfall stays at the top while the controls scroll below. Tune by dragging the frequency, with the arrow buttons, by typing, or by tapping the RF spectrum. **VOL** under *Phone listening volume* sets how loud you hear the radio on this phone, up to 300% with a limiter for strong signals; it changes nothing in the radio or on the PC. Hold **PTT** to transmit; **HOLD** latches it. The first time, the app asks for consent to transmit.

**REC** records reception on the PC or server. An incoming call mutes the radio and releases PTT; listening returns after the call. If another app takes over the sound, tap the blue bar.

**Safety:** the phone needs the PIN and must be in the local network. It cannot change the program's settings, the radio menu or memories. PTT is released 1.5 s after the connection is lost, when you leave the app, and when the time limit runs out. Transmitting from the phone can be disabled on the PC.

## 9. Linux server

Connect the radio over USB to a Linux computer without a monitor, for example a Raspberry Pi, and operate it with the phone or from a browser on any computer in the network. The browser panel is the same as on Windows, with audio and microphone.

**Requirements:** Debian 11+, Ubuntu 22.04+ or Raspberry Pi OS (Bullseye or newer), Python 3.9+, systemd, internet access during installation. The installer was tested on Ubuntu 24.04.

```
tar xzf TRX-Console-2.4.4-Linux.tar.gz
cd TRX-Console-2.4.4-Linux/linux
sudo ./install.sh
```

The installer asks for the administrator password, creates a service that starts at boot, and prints the panel address and the PIN. Run a newer version of the installer to update; settings are kept.

![Login page](../Screenshots/server-login.png)

### Connecting from TRX Console on Windows

![Server settings](../Screenshots/pc-link-en.png)

1. In the Windows program open *Settings → Linux server* and click *Search the network*, or type the server address.
2. The first time, the program shows the certificate fingerprint. Compare it with the one printed by `sudo trxconsole info` and accept it.
3. Enter the administrator password. The server's panel opens in the program window, with this computer's speakers and microphone.

![Server panel in the Windows program](../Screenshots/pc-server-en.png)

The blue bar shows which server you are operating; *Back to this computer* returns to the local radio. A **SERVER** button at the top reconnects to a saved server, and the program can connect to it at every start. The password is not stored: the login is remembered for up to 12 hours. If the server's certificate changes, the program sends nothing, not even the password, and asks again. Leaving the panel releases PTT.

### WSJT-X on the PC, radio on the server

1. The server and the program on the PC must both be version 2.4.4 or newer. With an older server, a recent WSJT-X waits 40 seconds at every mode change.
2. On the PC, in *Settings → Linux server*, tick *While the server panel is open, programs on this computer control the radio on the server*.
3. For WSJT-X audio, install **two different** virtual cables, for example VB-CABLE A and B. Choose the first as *Radio audio to WSJT-X* and as *Input* in WSJT-X. Choose the second as *Output* in WSJT-X and as *WSJT-X audio to the radio*. A logger alone needs no cables.
4. Open the server panel. WSJT-X keeps the address `127.0.0.1:4532`; it reconnects by itself or after *Test CAT*. The blue bar shows whether the programs are connected.

Back on this computer's panel, the programs control the local radio again. If the connection fails or the PC freezes, the server releases PTT after about 2 seconds. Closing the panel ends forwarding after 15 seconds.

### Connecting from a browser

Open `https://ADDRESS:7843/`. The browser warns about an unknown certificate, because the server issued it to itself: choose *Advanced → Proceed*. Then select the port `/dev/serial/by-id/…` and the model in *Settings → Radio*.

| Command | What it does |
|---|---|
| `sudo trxconsole info` | addresses and PIN |
| `sudo trxconsole password` | new administrator password |
| `trxconsole status`, `trxconsole log` | status and log |
| `trxconsole devices` | detected radio ports and sound cards |
| `sudo trxconsole restart` | restart |
| `sudo trxconsole uninstall` | remove the program; settings stay |

**Security**
- The server accepts connections from the local network only. **Do not forward its ports on the router.** From outside, use a VPN to your own network, for example WireGuard.
- After 5 wrong passwords an address waits a minute.
- Ports: TCP 7843 (panel), TCP 7800 (phone), UDP 7399 (search). If `ufw` is active, the installer opens them for private networks only.
- **Set a transmit time limit (TOT) in the radio itself.** Stopping the service releases the transmitter, but if the server loses power or the USB cable falls out during a transmission, only the radio can stop it.

**If something does not work**
- *The radio port is busy:* often ModemManager: `sudo systemctl disable --now ModemManager`.
- *The radio transmits for a moment when connecting:* set *USB SEND* to OFF; Linux briefly raises RTS/DTR when it opens a port.
- *WSJT-X stops answering after you open or leave the server panel:* the radio has changed, so the connection was closed on purpose; click *Test CAT*.

## 10. Supported radios and limitations

Bands and functions of every model: [table of radios](RADIOS.md).

- **Yaesu (33):** FTDX10, FT-991A, FT-991, FT-891, FTDX101D, FTDX101MP, FT-710, FTX-1, FTDX3000, FTDX1200, FT-950, FT-2000 / FT-2000D, FTDX5000, FTDX9000 (D/MP/Contest), FT-450D, FT-450, FT-817 / FT-817ND, FT-818ND, FT-857 / FT-857D, FT-897 / FT-897D, FT-847, FT-100 / FT-100D, FT-920, FT-1000MP / MARK-V / Field, FT-1000D, FT-990, FT-900, FT-890, FT-840, FT-747GX, FT-757GXII (and FT-757GX), FT-767GX, FT-736R
- **Icom (73):** IC-7300, IC-7300MK2, IC-7610, IC-7760, IC-7850 / IC-7851, IC-7800, IC-7700, IC-7600, IC-7410, IC-7200, IC-705, IC-905, IC-9700, IC-9100, IC-7100, IC-7000, IC-718, IC-78, IC-703, IC-706, IC-706MkII, IC-706MkIIG, IC-746, IC-746PRO, IC-756, IC-756PRO, IC-756PROII, IC-756PROIII, IC-775, IC-781, IC-765, IC-761, IC-751, IC-738, IC-737, IC-736, IC-735, IC-729, IC-728, IC-726, IC-725, IC-707, IC-910H, IC-970, IC-821H, IC-820H, IC-275, IC-271, IC-375, IC-475, IC-471, IC-575, IC-1275, ID-52A/E (PLUS), ID-51, ID-31, ID-5100, ID-4100, IC-2730, IC-R8600, IC-R9500, IC-R9000, IC-R8500, IC-R7100, IC-R7000, IC-R75, IC-R72, IC-R71, IC-R30, IC-R20, IC-R10, IC-R6, IC-RX7
- **Kenwood (38):** TS-990S, TS-890S, TS-590SG, TS-590S, TS-480HX (200 W), TS-480SAT (100 W), TS-2000, TS-870S, TS-570S, TS-570D, TS-950SDX, TS-950S, TS-940S, TS-930S (with interface), TS-850S, TS-790A/E, TS-711, TS-811, TS-690S, TS-450S, TS-440S, TS-680S, TS-140S, TS-60S, TS-50S, TRC-80, R-5000, TM-D710 / D710G, TM-V71A/E, TM-D700A/E, TM-V7A/E, TH-D75A/E, TH-D74A/E, TH-D72A/E, TH-D7A/E, TH-F7E, TH-F6A, TH-G71A/E

- **Tested on real radios:** the author operates an FT-991A with this program. Everything else, including all Icom and Kenwood models, has been checked on simulators only.
- **Old binary Yaesu CAT:** frequency, mode, PTT, VFO and split, and the functions the model has (S-meter, lock, antenna tuner, repeater); no levels, menu or memories.
- **Source of the commands:** 91 models were checked against the manufacturer's manual. For 53 no command manual was found and the data comes from hamlib tables.
- **FTX-1:** memories are read-only until writing is verified on a radio.
- **Memories:** the IC-7610, IC-7800, IC-7000 and some older Icoms can only be written, without names. The TS-990S is read-only. On the IC-705 and IC-905 groups 00–04 are supported.
- **Meters:** the calibration of PO, SWR, IDD and VDD is approximate.
- **Not supported**, because they use other protocols: Icom marine IC-M…, IC-PCR…, IC-F8101, IC-92D and ID-1.

## 11. Files, building and tests

```
pc/        the program (Python) and its web panel
linux/     server installer, systemd service, trxconsole command
android/   TRX Remote (Kotlin, Jetpack Compose)
docs/      manuals
```

- **Settings:** `%APPDATA%\TRXConsole` on Windows, `~/.trxconsole` on Linux, `/var/lib/trxconsole/.trxconsole` for the server.
- **Android app:** open `android` in Android Studio, or run `./gradlew assembleDebug`. An APK you build yourself is signed with your own key, so uninstall the released app first.
- **Tests** (no radio needed), in `pc`: `python tests/test_port.py`, `test_formaty.py`, `test_ik.py`, `test_nowy_cat.py`, `test_stary_cat.py`, `test_21.py`, and `test_server.py`, `test_link.py` and `test_242.py` on Linux. GitHub runs all of them after every change.
- **Windows program:** `pc\build_exe.bat`, or the [workflow](../.github/workflows/windows.yml) that GitHub runs.
