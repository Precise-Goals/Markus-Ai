# Starts Markus from any folder. Files you name are looked up in the folder you are in.

$Markus = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path "$Markus\cli.py") -and $env:MARKUS_HOME) { $Markus = $env:MARKUS_HOME }
if (-not (Test-Path "$Markus\cli.py")) {
    Write-Error "Markus was not found. Run install.bat in the Markus folder first."
    exit 1
}

$Python = "$Markus\.venv\Scripts\python.exe", "$Markus\venv\Scripts\python.exe" |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Python) { $Python = "python" }

& $Python "$Markus\cli.py" @args
exit $LASTEXITCODE
