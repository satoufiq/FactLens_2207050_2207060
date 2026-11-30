@echo off
REM ===========================================================================
REM Starts the local PostgreSQL 16 and Redis that FactLens expects, from the
REM portable builds in .runtime\ (no installer, no admin rights, no Docker).
REM
REM   PostgreSQL  127.0.0.1:5432  db factlens_db, user factlens_admin
REM   Redis       127.0.0.1:6379
REM
REM Both bind to localhost only. Safe to run repeatedly: anything already
REM running is left alone. The first run creates the database cluster in
REM .runtime\pgdata. Stop both with stop_infra.bat.
REM
REM The user/password match the services' built-in DATABASE_URL default, so
REM no environment variables are needed. Development credentials only.
REM ===========================================================================
setlocal
set "RT=%~dp0.runtime"
set "PGBIN=%RT%\pgsql\bin"
set "PGDATA=%RT%\pgdata"
set "PGUSER=factlens_admin"
set "PGPASSWORD=factlens_secure_password_2026"
set "PGHOST=127.0.0.1"
set "PGPORT=5432"

set "REDIS_DIR="
for /d %%D in ("%RT%\redis\Redis-*") do set "REDIS_DIR=%%D"

if not exist "%PGBIN%\pg_ctl.exe" (
    echo [infra] PostgreSQL binaries not found in %PGBIN%. Skipping PostgreSQL.
    goto :redis
)

REM --- PostgreSQL: first-time cluster ----------------------------------------
if not exist "%PGDATA%\PG_VERSION" (
    echo [infra] Creating PostgreSQL cluster in %PGDATA% ...
    >"%RT%\pwfile.tmp" echo %PGPASSWORD%
    "%PGBIN%\initdb.exe" -D "%PGDATA%" -U %PGUSER% --pwfile="%RT%\pwfile.tmp" -A scram-sha-256 -E UTF8 --no-locale >"%RT%\initdb.log" 2>&1
    del "%RT%\pwfile.tmp" >nul 2>&1
    if not exist "%PGDATA%\PG_VERSION" (
        echo [infra] initdb failed. See %RT%\initdb.log
        goto :redis
    )
    >>"%PGDATA%\postgresql.conf" echo listen_addresses = '127.0.0.1'
    >>"%PGDATA%\postgresql.conf" echo port = %PGPORT%
    REM Small-footprint settings for a shared 11 GB development PC.
    >>"%PGDATA%\postgresql.conf" echo shared_buffers = 64MB
    >>"%PGDATA%\postgresql.conf" echo max_connections = 60
)

REM --- PostgreSQL: start ------------------------------------------------------
"%PGBIN%\pg_isready.exe" -q -h %PGHOST% -p %PGPORT%
if not errorlevel 1 (
    echo [infra] PostgreSQL already running on %PGPORT%.
) else (
    echo [infra] Starting PostgreSQL on %PGPORT% ...
    "%PGBIN%\pg_ctl.exe" -D "%PGDATA%" -l "%RT%\postgres.log" -w -t 60 start >nul
    if errorlevel 1 (
        echo [infra] PostgreSQL failed to start. See %RT%\postgres.log
        goto :redis
    )
    echo [infra] PostgreSQL ready.
)

REM --- PostgreSQL: database and extensions (idempotent) -----------------------
"%PGBIN%\psql.exe" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='factlens_db'" | findstr /x 1 >nul
if errorlevel 1 (
    echo [infra] Creating database factlens_db ...
    "%PGBIN%\createdb.exe" factlens_db
)
"%PGBIN%\psql.exe" -q -d factlens_db -c "SET client_min_messages = warning; CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS pg_trgm;" >nul

:redis
REM --- Redis ------------------------------------------------------------------
if not defined REDIS_DIR (
    echo [infra] Redis binaries not found in %RT%\redis. Skipping Redis.
    goto :done
)
"%REDIS_DIR%\redis-cli.exe" -h 127.0.0.1 -p 6379 ping >nul 2>&1
if not errorlevel 1 (
    echo [infra] Redis already running on 6379.
    goto :done
)
if not exist "%RT%\redis-data" mkdir "%RT%\redis-data"
echo [infra] Starting Redis on 6379 ...
REM noeviction: Redis is also the Celery broker; queued scans must never be evicted.
start "Redis (6379)" /min /d "%RT%\redis-data" "%REDIS_DIR%\redis-server.exe" --bind 127.0.0.1 --port 6379 --dir . --appendonly yes --maxmemory 256mb --maxmemory-policy noeviction
set /a TRIES=0
:wait_redis
"%REDIS_DIR%\redis-cli.exe" -h 127.0.0.1 -p 6379 ping >nul 2>&1
if not errorlevel 1 (
    echo [infra] Redis ready.
    goto :done
)
set /a TRIES+=1
if %TRIES% geq 20 (
    echo [infra] Redis did not answer within 10 s.
    goto :done
)
ping -n 2 127.0.0.1 >nul
goto :wait_redis

:done
endlocal
exit /b 0
