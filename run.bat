@echo off
cd /d "%~dp0"
echo HUNAN FLAVOR ATLAS - starting local server...
echo After "Uvicorn running" appears, open http://127.0.0.1:8000 in your browser.
python app.py
pause
