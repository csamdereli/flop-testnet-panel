@echo off
cd /d "%~dp0"
if exist flop_server.pid (
  set /p PID=<flop_server.pid
  taskkill /PID %PID% /F >nul 2>&1
  del /f /q flop_server.pid >nul 2>&1
  echo FLOP arka plan sunucusu durduruldu.
) else (
  echo Calisan flop_server.pid bulunamadi.
)
pause
