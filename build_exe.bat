@echo off
rem Builds Luna as a Windows app folder: dist\Luna\Luna.exe
rem Run this from the Luna folder, in a terminal where Python 3.10-3.12 works.
cd /d "%~dp0"

python -m pip install -r requirements.txt -r requirements-build.txt
if errorlevel 1 goto failed

python -m PyInstaller --noconfirm --clean --windowed --name Luna ^
  --add-data "assets;assets" ^
  --collect-all kokoro_onnx --collect-all espeakng_loader --collect-all phonemizer --collect-all onnxruntime ^
  main.py
if errorlevel 1 goto failed

echo.
echo Built: dist\Luna\Luna.exe
echo To see error messages on screen, remove --windowed from the command above and rebuild.
echo To make an installer, open installer\luna.iss in Inno Setup and press Compile.
pause
exit /b 0

:failed
echo.
echo Build failed. Copy the lines above and send them to whoever is helping you.
pause
exit /b 1
