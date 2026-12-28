@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "rc=2"
set "CD="
set "ERRORLEVEL="
cd /d "%~dp0" || goto incomplete
if not exist "careerkit\setup.py" goto incomplete
if not exist "careerkit\__init__.py" goto incomplete

rem Probe installed interpreters only. Do not request automatic downloads.
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=0"
set "ck_python="
call :probe py.exe -3
if not defined ck_python call :probe python.exe
if not defined ck_python call :probe python3.exe
if not defined ck_python goto missing
"%ck_python%" %ck_option% -B -E -s -X utf8 -m careerkit.setup
set "rc=%ERRORLEVEL%"
goto finish

:probe
rem Search PATH instead of running a stray executable beside this script.
set "candidate=%~$PATH:1"
if not defined candidate exit /b
if /i "%candidate%"=="%CD%\%~1" exit /b
if /i "%candidate%"=="%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" exit /b
if /i "%candidate%"=="%LOCALAPPDATA%\Microsoft\WindowsApps\python3.exe" exit /b
"%candidate%" %~2 -B -I -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if not "%ERRORLEVEL%"=="0" exit /b
set "ck_python=%candidate%"
set "ck_option=%~2"
exit /b

:missing
echo CareerKit needs Python 3.11 or newer. Install it from:
echo https://www.python.org/downloads/windows/
echo Enable the Python launcher or add Python to PATH, then reopen Start Here.cmd.
goto finish

:incomplete
echo Use Extract All on the CareerKit ZIP, then open Start Here.cmd inside it.

:finish
set /p "ck_wait=Press Enter to close..."
exit /b %rc%
