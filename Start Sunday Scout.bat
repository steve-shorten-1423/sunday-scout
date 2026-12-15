@echo off
cd /d "%~dp0"
title Sunday Scout
echo Starting Sunday Scout at http://127.0.0.1:8000
echo Leave this window open while you use the dashboard.
echo Press Ctrl+C here to stop the server.
echo.
start "" powershell -NoProfile -WindowStyle Hidden -Command "$deadline=(Get-Date).AddSeconds(40); do { try { $r=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/' -TimeoutSec 2; if ($r.StatusCode -ge 200) { Start-Process 'http://127.0.0.1:8000/'; exit 0 } } catch {}; Start-Sleep -Milliseconds 500 } while ((Get-Date) -lt $deadline)"
where py >nul 2>&1 && (
  py -3 server.py --no-browser
) || (
  python server.py --no-browser
)
