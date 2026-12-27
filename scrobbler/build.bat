@echo off
rem Builds HideMusicScrobbler.exe into dist\r
python -m pip install -r requirements.txt
pyinstaller --onefile --windowed --hidden-import pystray._win32 --collect-all customtkinter --collect-submodules winrt --name HideMusicScrobbler hidemusic_scrobbler.py
