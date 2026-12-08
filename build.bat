@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe call run.bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name NeuralLiteFast app.py
if not exist dist\NeuralLiteFast\engine mkdir dist\NeuralLiteFast\engine
copy /y engine\README.txt dist\NeuralLiteFast\engine\ >nul
echo.
echo Listo: dist\NeuralLiteFast\NeuralLiteFast.exe
echo Copia video2dlssnr.exe + nvngx_dlssnr.dll en dist\NeuralLiteFast\engine\
pause
