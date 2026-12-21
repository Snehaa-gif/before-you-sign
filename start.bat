@echo off
cd /d "%~dp0"
echo Open http://127.0.0.1:8020 in your browser. Press Ctrl+C here to stop.
python -W ignore -m uvicorn app.server:app --port 8020 --no-access-log
