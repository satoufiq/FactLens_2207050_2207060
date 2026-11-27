@echo off
REM Stops the PostgreSQL and Redis started by start_infra.bat. Data is kept.
setlocal
set "RT=%~dp0.runtime"
set "REDIS_DIR="
for /d %%D in ("%RT%\redis\Redis-*") do set "REDIS_DIR=%%D"

if defined REDIS_DIR (
    "%REDIS_DIR%\redis-cli.exe" -h 127.0.0.1 -p 6379 shutdown >nul 2>&1 && echo [infra] Redis stopped.
)
if exist "%RT%\pgdata\PG_VERSION" (
    "%RT%\pgsql\bin\pg_ctl.exe" -D "%RT%\pgdata" -m fast stop >nul 2>&1 && echo [infra] PostgreSQL stopped.
)
endlocal
