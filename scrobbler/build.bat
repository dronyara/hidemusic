@echo off
rem Builds HideMusicScrobbler.exe into dist\r
python -m pip install -r requirements.txt
pyinstaller --onefile --console --name HideMusicScrobbler hidemusic_scrobbler.py
