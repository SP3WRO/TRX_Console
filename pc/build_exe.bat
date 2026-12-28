@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -m pip install -r requirements.txt pyinstaller || (pause & exit /b 1)
py -3 -m PyInstaller --noconfirm trxconsole.spec || (pause & exit /b 1)
echo.
echo Gotowe / Done: dist\TRX Console by SP3WRO\TRX Console by SP3WRO.exe
pause
