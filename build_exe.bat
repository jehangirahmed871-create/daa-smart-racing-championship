@echo off
rem Rebuild executable\SmartRacingChampionship.exe (needs: py -m pip install pyinstaller pygame-ce)
cd /d "%~dp0"
py -m PyInstaller --noconfirm --onefile --windowed --name SmartRacingChampionship --add-data "%~dp0data;data" --exclude-module matplotlib --exclude-module numpy --distpath executable --workpath build\pyinstaller --specpath build\pyinstaller main.py
