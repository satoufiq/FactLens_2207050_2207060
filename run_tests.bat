@echo off
REM run_tests.bat [unit] [integration] [system]   (no argument: unit and integration)
cd /d "%~dp0"
py testsun_tests.py %*
pause
