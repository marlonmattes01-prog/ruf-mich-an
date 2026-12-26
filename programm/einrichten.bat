@echo off
setlocal
set "ZIEL=%USERPROFILE%\ClaudeAnruf"
if not exist "%~dp0einrichten.py" (
  echo Bitte zuerst die ZIP-Datei entpacken: Rechtsklick, Alle extrahieren.
  echo Danach einrichten.bat im entpackten Ordner starten.
  pause
  exit /b 1
)
if /i "%~dp0"=="%ZIEL%\" goto kopiert
if not exist "%ZIEL%" mkdir "%ZIEL%" || goto fehler
for %%F in (anruf.py sip.py medien.py sprache.py denker.py elevenlabs_stimme.py gedaechtnis.py einrichten.py requirements.txt einrichten.bat einstellungen.bat) do copy /y "%~dp0%%F" "%ZIEL%\" >nul || goto fehler
:kopiert
cd /d "%ZIEL%" || goto fehler
set "PY="
py -3.12 -c "1" >nul 2>nul && set "PY=py -3.12"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY (
  echo Python 3.12 wird installiert ...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv || goto fehler
if not exist "%SystemRoot%\System32\msvcp140_1.dll" (
  echo Ein Baustein von Microsoft fehlt und wird installiert. Bitte die Windows-Abfrage bestaetigen.
  winget install -e --id Microsoft.VCRedist.2015+.x64 --accept-package-agreements --accept-source-agreements
)
echo Benoetigte Teile werden geladen, das dauert ein paar Minuten ...
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto fehler
".venv\Scripts\python.exe" -c "import faster_whisper, piper_tts, av, sherpa_onnx" || (
  echo Bitte dieses Programm von Microsoft installieren und einrichten.bat erneut starten:
  echo https://aka.ms/vs/17/release/vc_redist.x64.exe
  goto fehler
)
".venv\Scripts\python.exe" einrichten.py
pause
exit /b
:fehler
echo.
echo Die Einrichtung hat nicht geklappt. Bitte schick Claude die Meldungen von oben.
pause
exit /b 1
