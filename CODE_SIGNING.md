# Code signing policy

**Status:** the project is preparing an application to the SignPath Foundation. Until it is accepted, the Windows program is **not signed**, and Windows SmartScreen may show "Windows protected your PC". Releases up to and including 2.4.2 are unsigned.

After acceptance: *Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org).* The publisher shown by Windows will then be "SignPath Foundation".

- **What is signed:** only `TRX Console by SP3WRO.exe`, built by [GitHub Actions](.github/workflows/windows.yml) from the source code in this repository.
- **Every signature is approved by hand** by the approver below.

| Role | Person |
|---|---|
| Author (committer) | [SP3WRO](https://github.com/SP3WRO) |
| Reviewer of outside contributions | [SP3WRO](https://github.com/SP3WRO) |
| Approver | [SP3WRO](https://github.com/SP3WRO) |

## Privacy

TRX Console and TRX Remote have no accounts, advertising, analytics or telemetry. The author receives no data. The program connects to other networked systems only for these functions:

| Connection | When | What is sent | How to turn it off |
|---|---|---|---|
| `api.github.com` | at start and once a day | a request for the latest version number, with this program's version | *Settings → Recordings and backup → New version* |
| `przemienniki.net` | every 7 days once a list has been downloaded, and when you click *Download* | a request for the public repeater list | *Settings → Repeaters* |
| DX Cluster chosen by you | only if you turn it on | your callsign | *Settings → DX Cluster* |
| Your phone or Linux server | only if you turn on remote access | radio control and audio, inside your local network | *Settings → Remote access* |

As with any internet connection, these services see your IP address: see the privacy policies of [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) and [przemienniki.net](https://przemienniki.net).

## Changes to the system, and uninstalling

- The packaged Windows program needs no installer. To remove it, delete its folder. Settings are in `%APPDATA%\TRXConsole`, recordings in `Music\TRX Console`.
- The only system change is made when you click *Allow in Windows Firewall*, after the Windows administrator prompt: rules for the local subnet, TCP 7800 and UDP 7399. To remove them, delete the rules named *TRX Console* in Windows Defender Firewall.
- Linux server: `sudo trxconsole uninstall`.

---

# Po polsku

**Stan:** projekt przygotowuje wniosek do SignPath Foundation, która bezpłatnie podpisuje programy open source. Do czasu przyjęcia program dla Windows **nie jest podpisany**, a SmartScreen może pokazać okno „System Windows ochronił ten komputer”. Po przyjęciu wydawcą widocznym w Windows będzie „SignPath Foundation”, a każde podpisanie zatwierdzi ręcznie autor, SP3WRO.

**Prywatność:** bez kont, reklam, statystyk i telemetrii; autor nie dostaje żadnych danych. Program łączy się z GitHubem (raz dziennie, tylko numer najnowszej wersji), z przemienniki.net (lista co 7 dni), z wybranym przez Ciebie DX Clusterem oraz z Twoim telefonem lub serwerem w sieci lokalnej. Każde z tych połączeń można wyłączyć w Ustawieniach.

**Usuwanie:** skasuj folder programu. Ustawienia są w `%APPDATA%\TRXConsole`, nagrania w `Muzyka\TRX Console`. Reguły Zapory, dodawane dopiero po kliknięciu *Zezwól w Zaporze Windows*, mają w nazwie *TRX Console*.
