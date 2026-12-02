@echo off
rem Smart Racing Championship - run from source (needs Python 3.10+).
rem The ready-built game is executable\SmartRacingChampionship.exe (no Python needed).
cd /d "%~dp0"
py -c "import pygame" 2>nul || py -m pip install -r requirements.txt
py main.py
if errorlevel 1 pause
