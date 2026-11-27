@echo off
set "AZ_STUDIO_REPO=%~dp0"
set "PYTHONUTF8=1"
cd /d "%~dp0"
start "" pythonw.exe "%~dp0STORY_STUDIO_APP_V3\story_studio.py"
