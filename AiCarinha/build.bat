@echo off
cd /d "%~dp0"
taskkill /im AiCarinha.exe /f >nul 2>&1
set ADD=
if exist assets\logo.png set ADD=--add-data "%~dp0assets\logo.png;assets"
set WORK=%TEMP%\AiCarinha_build
set VENV=%LOCALAPPDATA%\AiCarinha_venv
rem Ambiente limpo: so as dependencias do app entram no .exe
if not exist "%VENV%" python -m venv "%VENV%"
call "%VENV%\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
pyinstaller --noconfirm --clean --noconsole --onefile --name AiCarinha ^
  --distpath "%~dp0." --workpath "%WORK%" --specpath "%WORK%" ^
  --collect-all ctranslate2 ^
  --collect-all faster_whisper ^
  --collect-all uiautomation ^
  --hidden-import pystray._win32 ^
  %ADD% ^
  --exclude-module onnxruntime ^
  --exclude-module tensorflow ^
  --exclude-module torch ^
  --exclude-module pandas ^
  --exclude-module scipy ^
  --exclude-module matplotlib ^
  --exclude-module sympy ^
  --exclude-module IPython ^
  --exclude-module notebook ^
  --exclude-module pytest ^
  --exclude-module lxml ^
  main.py
echo.
echo Pronto: AiCarinha.exe nesta pasta
pause
