@echo off
rem Starts Luna WITH a console so you can see what she hears and any errors.
cd /d "%~dp0"
python main.py --debug
pause
