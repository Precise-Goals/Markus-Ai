<#
.SYNOPSIS
    Registers the Markus bin directory into the Windows User PATH environment variable.
.DESCRIPTION
    Dynamically computes the repository's bin directory from the script's location
    and appends it to the User PATH if not already present.
#>

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BinDir = (Resolve-Path $ScriptDir).Path
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")

if ($null -eq $UserPath) {
    $UserPath = ""
}

$Paths = $UserPath -split ";" | Where-Object { $_ -ne "" }

if ($Paths -notcontains $BinDir) {
    $NewPath = ($Paths + $BinDir) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    Write-Host "[SUCCESS] Added '$BinDir' to Windows User PATH environment variable." -ForegroundColor Green
} else {
    Write-Host "[INFO] '$BinDir' is already in Windows User PATH." -ForegroundColor Cyan
}
