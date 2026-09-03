@echo off
setlocal enabledelayedexpansion

:: ==============================================================================
:: PROJECT MARKUS: GLOBAL CLI LAUNCHER (WINDOWS BATCH)
:: ==============================================================================

:: 1. Dynamically locate project root
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "CANDIDATE_DIR=%%~fI"

if exist "!CANDIDATE_DIR!\app.py" (
    set "PROJECT_DIR=!CANDIDATE_DIR!"
) else if defined MARKUS_HOME (
    if exist "%MARKUS_HOME%\app.py" (
        set "PROJECT_DIR=%MARKUS_HOME%"
    )
) else if exist "%USERPROFILE%\.markus_home" (
    set /p STORED_HOME=<"%USERPROFILE%\.markus_home"
    if exist "!STORED_HOME!\app.py" (
        set "PROJECT_DIR=!STORED_HOME!"
    )
)

if not defined PROJECT_DIR (
    echo [ERROR] Project Markus installation directory could not be located.
    echo Please run 'install.bat' from inside the Markus repository.
    exit /b 1
)

:: 2. Locate Python Interpreter (.venv > venv > system python)
if exist "!PROJECT_DIR!\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=!PROJECT_DIR!\.venv\Scripts\python.exe"
) else if exist "!PROJECT_DIR!\venv\Scripts\python.exe" (
    set "PYTHON_EXE=!PROJECT_DIR!\venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

:: 3. Execute app.py inside project root so all relative assets & configs resolve
pushd "!PROJECT_DIR!"
"!PYTHON_EXE!" "!PROJECT_DIR!\app.py" %*
popd

endlocal
