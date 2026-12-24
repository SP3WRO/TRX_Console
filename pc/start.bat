@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul || (echo Zainstaluj Pythona 3.11+ z python.org ^(zaznacz "Add to PATH"^). / Install Python 3.11+ from python.org ^(tick "Add to PATH"^). & pause & exit /b 1)
if not exist ".deps_ok" (
  echo Instaluję biblioteki ^(tylko za pierwszym razem^)... / Installing libraries ^(first time only^)...
  py -3 -m pip install -r requirements.txt || (pause & exit /b 1)
  echo ok> .deps_ok
)
start "" pyw -3 trx_console.py
