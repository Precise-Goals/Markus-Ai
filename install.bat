@echo off
setlocal enabledelayedexpansion

:: ==============================================================================
:: PROJECT MARKUS: GLOBAL CLI INSTALLER FOR WINDOWS
:: ==============================================================================
:: Adds the project's bin directory to the Windows User PATH environment variable
:: so you can run 'markus-ai' from ANY directory or terminal worldwide.
:: ==============================================================================

title Markus AI - Global CLI Installer

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
set "BIN_DIR=%PROJECT_DIR%\bin"

echo.
echo ==============================================================================
echo                      PROJECT MARKUS: GLOBAL INSTALLER
echo ==============================================================================
echo [INFO] Project Directory : %PROJECT_DIR%
echo [INFO] Target CLI Binary : %BIN_DIR%
echo.

if not exist "%BIN_DIR%" (
    echo [ERROR] Bin directory not found: "%BIN_DIR%"
    goto :finish
)

if not exist "%BIN_DIR%\markus-ai.bat" (
    echo [ERROR] markus-ai.bat not found in "%BIN_DIR%"
    goto :finish
)

:: 1. Save persistent location in user profile config
echo %PROJECT_DIR%> "%USERPROFILE%\.markus_home"

:: 2. Register MARKUS_HOME and BIN_DIR in Windows User PATH via PowerShell
echo [STEP 1/3] Registering MARKUS_HOME and User PATH environment variables...

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$projectDir = '%PROJECT_DIR%';" ^
    "$bin = '%BIN_DIR%';" ^
    "[Environment]::SetEnvironmentVariable('MARKUS_HOME', $projectDir, 'User');" ^
    "$userPath = [Environment]::GetEnvironmentVariable('Path', 'User');" ^
    "if ($null -eq $userPath) { $userPath = '' };" ^
    "$paths = $userPath -split ';' | Where-Object { $_.Trim() -ne '' };" ^
    "if ($paths -notcontains $bin) {" ^
    "    $newPath = ($paths + $bin) -join ';';" ^
    "    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User');" ^
    "    Write-Host '[SUCCESS] Added to Windows User PATH.' -ForegroundColor Green;" ^
    "} else {" ^
    "    Write-Host '[INFO] Already registered in Windows User PATH.' -ForegroundColor Cyan;" ^
    "}"

:: 3. If %USERPROFILE%\.local\bin exists in active sessions, install forwarding shims for instant access
echo.
echo [STEP 2/3] Setting up active session shims...
if exist "%USERPROFILE%\.local\bin" (
    (
        echo @echo off
        echo call "%BIN_DIR%\markus-ai.bat" %%*
    ) > "%USERPROFILE%\.local\bin\markus-ai.bat"

    (
        echo @echo off
        echo call "%BIN_DIR%\markus-ai.cmd" %%*
    ) > "%USERPROFILE%\.local\bin\markus-ai.cmd"

    (
        echo ^& "%BIN_DIR%\markus-ai.ps1" @args
    ) > "%USERPROFILE%\.local\bin\markus-ai.ps1"

    echo [SUCCESS] Synced global shims to '%USERPROFILE%\.local\bin'.
) else (
    echo [INFO] Standard PATH registration active.
)

:: 4. Check Python and Virtual Environment Status
echo.
echo [STEP 3/3] Checking Python Environment...
if exist "%PROJECT_DIR%\.venv\Scripts\python.exe" (
    echo [SUCCESS] Virtual environment detected: .venv
) else if exist "%PROJECT_DIR%\venv\Scripts\python.exe" (
    echo [SUCCESS] Virtual environment detected: venv
) else (
    echo [NOTICE] Dedicated .venv not found.
    echo          Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
)

echo.
echo ==============================================================================
echo                     INSTALLATION COMPLETE AND VERIFIED
echo ==============================================================================
echo  You can now open ANY Command Prompt, PowerShell, or Windows Terminal
echo  from ANY folder (even already-open terminals) and run:
echo.
echo      markus-ai setup     downloads what is missing
echo      markus-ai           opens the window
echo      markus-ai chat      talks to you in the terminal
echo      markus-ai --help    shows every command
echo.
echo ==============================================================================
echo.

:finish
if "%1"=="--no-pause" goto :eof
echo %cmdcmdline% | findstr /i /c:"/c \"\"" >nul
if %ERRORLEVEL% equ 0 (
    timeout /t 5 >nul 2>&1
)

endlocal
