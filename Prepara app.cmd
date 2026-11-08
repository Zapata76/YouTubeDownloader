@echo off
cd /d "%~dp0"
python -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
python scripts\prepare.py
if errorlevel 1 goto fail
echo App pronta. Apri "Youtube Downloader.exe".
pause
exit /b 0
:fail
echo Preparazione non riuscita. Leggi il messaggio precedente.
pause
exit /b 1
