@echo off
setlocal
:: Starts Markus from any folder. Files you name are looked up in the folder you are in.

for %%I in ("%~dp0..") do set "MARKUS=%%~fI"
if not exist "%MARKUS%\cli.py" if defined MARKUS_HOME set "MARKUS=%MARKUS_HOME%"
if not exist "%MARKUS%\cli.py" (
    echo Markus was not found. Run install.bat in the Markus folder first.
    exit /b 1
)

set "PYTHON=python"
if exist "%MARKUS%\venv\Scripts\python.exe" set "PYTHON=%MARKUS%\venv\Scripts\python.exe"
if exist "%MARKUS%\.venv\Scripts\python.exe" set "PYTHON=%MARKUS%\.venv\Scripts\python.exe"

"%PYTHON%" "%MARKUS%\cli.py" %*
