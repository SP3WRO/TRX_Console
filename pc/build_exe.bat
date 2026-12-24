@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -m pip install -r requirements.txt pyinstaller || (pause & exit /b 1)
py -3 -m PyInstaller --noconfirm --windowed --name "TRX Console by SP3WRO" --add-data "web;web" --add-data "trx\defs;trx\defs" --hidden-import trx.oldcat --hidden-import trx.oldsim --hidden-import trx.oldcat_defs --hidden-import trx.rigs_ik --hidden-import trx.ikbase --hidden-import trx.civ --hidden-import trx.kenwood --hidden-import trx.kenth --hidden-import trx.iktools --hidden-import trx.iksim trx_console.py
echo.
echo Gotowe / Done: dist\TRX Console by SP3WRO\TRX Console by SP3WRO.exe
pause
