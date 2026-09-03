<#
.SYNOPSIS
    Project Markus: Global CLI Launcher (PowerShell)
.DESCRIPTION
    Dynamically locates Project Markus via script relative location,
    $env:MARKUS_HOME, or ~/.markus_home, ensuring it works universally.
#>

# 1. Dynamically locate project root
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$CandidateDir = (Resolve-Path "$ScriptDir\.." -ErrorAction SilentlyContinue).Path

$ProjectDir = $null
if ($CandidateDir -and (Test-Path "$CandidateDir\app.py")) {
    $ProjectDir = $CandidateDir
} elseif ($env:MARKUS_HOME -and (Test-Path "$env:MARKUS_HOME\app.py")) {
    $ProjectDir = $env:MARKUS_HOME
} else {
    $ConfigFile = Join-Path $env:USERPROFILE ".markus_home"
    if (Test-Path $ConfigFile) {
        $Stored = (Get-Content $ConfigFile -Raw).Trim()
        if (Test-Path "$Stored\app.py") {
            $ProjectDir = $Stored
        }
    }
}

if (-not $ProjectDir) {
    Write-Error "[ERROR] Could not locate Project Markus installation directory. Please run 'install.bat'."
    exit 1
}

# 2. Detect Python Interpreter (.venv > venv > system python)
$VenvPythonWin = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$VenvPythonUnix = Join-Path $ProjectDir ".venv/bin/python"
$VenvAltWin = Join-Path $ProjectDir "venv\Scripts\python.exe"
$VenvAltUnix = Join-Path $ProjectDir "venv/bin/python"

if (Test-Path $VenvPythonWin) {
    $PythonExe = $VenvPythonWin
} elseif (Test-Path $VenvPythonUnix) {
    $PythonExe = $VenvPythonUnix
} elseif (Test-Path $VenvAltWin) {
    $PythonExe = $VenvAltWin
} elseif (Test-Path $VenvAltUnix) {
    $PythonExe = $VenvAltUnix
} else {
    $PythonExe = "python"
}

# 3. Execute app.py inside project root so all relative assets & configs resolve
Push-Location $ProjectDir
try {
    & $PythonExe "$ProjectDir\app.py" @args
} finally {
    Pop-Location
}
