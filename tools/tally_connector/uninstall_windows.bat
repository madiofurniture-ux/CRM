<# : batch portion (this file is both a Windows batch file and a PowerShell script)
@echo off
setlocal
set "MADIO_SETUP_FILE=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText($env:MADIO_SETUP_FILE))"
exit /b %errorlevel%
#>
# MADIO Tally Connector: stop it and take it out of Startup. The folder with its settings and log stays unless you
# say so. Revoke the key in the CRM (Finance, Tally, New connector key) if this computer is leaving the office.
$Dir = Join-Path $env:LOCALAPPDATA 'MADIO\TallyConnector'
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*madio_tally_connector.py*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$Link = Join-Path ([Environment]::GetFolderPath('Startup')) 'MADIO Tally Connector.lnk'
if (Test-Path $Link) { Remove-Item -Force $Link }
Write-Host 'The connector is stopped and will not start at sign-in.' -ForegroundColor Green
if ((Test-Path $Dir) -and ((Read-Host "Also delete $Dir (settings with the key, and the log)? y/N") -match '^[yY]')) {
    Remove-Item -Recurse -Force $Dir
    Write-Host 'Deleted.'
}
Read-Host 'Press Enter to close' | Out-Null
