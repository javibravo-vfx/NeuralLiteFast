@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe call run.bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name NeuralLiteFast --icon assets/NeuralLiteFast.ico --add-data "assets;assets" app.py
if not exist dist\NeuralLiteFast\engine mkdir dist\NeuralLiteFast\engine
copy /y engine\README.txt dist\NeuralLiteFast\engine\ >nul
echo.
echo Done: dist\NeuralLiteFast\NeuralLiteFast.exe
echo Copy video2dlssnr.exe + nvngx_dlssnr.dll into dist\NeuralLiteFast\engine\
pause
