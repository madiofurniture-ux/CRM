<# : batch portion (this file is both a Windows batch file and a PowerShell script)
@echo off
setlocal
set "MADIO_SETUP_FILE=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText($env:MADIO_SETUP_FILE))"
exit /b %errorlevel%
#>
# MADIO Tally Connector: one-click setup for the computer that runs Tally.
#
# Double-click. It
#   1. finds Python 3.9+ (installs Python 3.12 for this Windows user with winget when there is none);
#   2. puts the connector in %LOCALAPPDATA%\MADIO\TallyConnector (downloaded from the CRM website, or copied from
#      this folder when madio_tally_connector.py sits next to this file);
#   3. writes tally_connector.ini (the CRM page fills in the address and key when it makes this file; run from the
#      folder, it keeps the settings there or asks);
#   4. tests Tally and the CRM (--check);
#   5. starts the connector in live mode, hidden, and adds it to this user's Startup folder so it starts at every
#      sign-in. No administrator rights needed. Run it again to update; uninstall_windows.bat removes it.
#
# The CRM page that made this file wrote the connector key into it: keep it private, delete it after setup.
$ErrorActionPreference = 'Stop'
$CrmUrl = '__CRM_URL__'
$Key = '__CONNECTOR_KEY__'
$Company = '__COMPANY__'
$Download = '__DOWNLOAD_URL__'
if ($Company -like '__*') { $Company = '' }

$Here = Split-Path -Parent $env:MADIO_SETUP_FILE
$Dir = Join-Path $env:LOCALAPPDATA 'MADIO\TallyConnector'

function Say([string]$t) { Write-Host $t -ForegroundColor Cyan }
function Stop-Setup([string]$t) {
    Write-Host $t -ForegroundColor Red
    Read-Host 'Press Enter to close' | Out-Null
    exit 1
}

function Find-Python {
    $candidates = @()
    foreach ($n in @('py', 'python')) {
        $cmd = Get-Command $n -ErrorAction SilentlyContinue
        if ($cmd) { $candidates += $cmd.Source }
    }
    $candidates += Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Sort-Object -Property FullName -Descending | ForEach-Object { $_.FullName }
    foreach ($p in $candidates) {
        try {
            $pre = @()
            if ((Split-Path -Leaf $p) -ieq 'py.exe') { $pre = @('-3') }
            # The Microsoft Store "python" stub prints nothing useful: only a real 3.9+ answers with its path.
            $exe = & $p @pre -c "import sys; print(sys.executable if sys.version_info >= (3, 9) else '')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path ([string]$exe).Trim())) { return ([string]$exe).Trim() }
        } catch { }
    }
    return $null
}

Say 'MADIO Tally Connector setup'
New-Item -ItemType Directory -Force -Path $Dir | Out-Null

# 1. Python
$Python = Find-Python
if (-not $Python) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say 'Python not found: installing Python 3.12 for this Windows user (a few minutes)...'
        winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Host
        $Python = Find-Python
    }
    if (-not $Python) {
        Start-Process 'https://www.python.org/downloads/windows/'
        Stop-Setup 'Please install Python 3 from python.org (tick "Add python.exe to PATH"), then run this setup again.'
    }
}
$PythonW = Join-Path (Split-Path -Parent $Python) 'pythonw.exe'
if (-not (Test-Path $PythonW)) { $PythonW = $Python }
Say "Python: $Python"

# 2. The connector program
$Script = Join-Path $Dir 'madio_tally_connector.py'
$Beside = Join-Path $Here 'madio_tally_connector.py'
if ((Test-Path $Beside) -and ((Resolve-Path $Beside).Path -ne $Script)) {
    Copy-Item -Force -Path $Beside -Destination $Script
} elseif ($Download -notlike '__*') {
    Say 'Downloading the connector...'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $Tmp = "$Script.download"
    Invoke-WebRequest -UseBasicParsing -Uri $Download -OutFile $Tmp
    $First = Get-Content -LiteralPath $Tmp -TotalCount 1
    if ($First -notlike '*MADIO Tally Connector*') {
        Remove-Item -Force $Tmp
        Stop-Setup "What came from $Download is not the connector. Make this setup file again from the CRM."
    }
    Move-Item -Force -Path $Tmp -Destination $Script
} elseif (-not (Test-Path $Script)) {
    Stop-Setup 'madio_tally_connector.py is missing: keep this file in the connector folder, or make it from the CRM.'
}

# 3. Settings
$Ini = Join-Path $Dir 'tally_connector.ini'
$Write = $false
if ($Key -notlike '__*') {
    $Write = $true
} elseif (Test-Path (Join-Path $Here 'tally_connector.ini')) {
    if ((Resolve-Path (Join-Path $Here 'tally_connector.ini')).Path -ne $Ini) { Copy-Item -Force (Join-Path $Here 'tally_connector.ini') $Ini }
} elseif (Test-Path $Ini) {
    Say 'Keeping the settings already there (tally_connector.ini).'
} else {
    $CrmUrl = Read-Host 'CRM API address (for example https://madio-crm-api.onrender.com)'
    $Key = Read-Host 'Connector key from the CRM: Finance, Tally (starts with mtc_)'
    $Company = Read-Host 'Company name exactly as in Tally (press Enter for the one open in Tally)'
    $Write = $true
}
if ($Write) {
    $Text = @"
; Written by the MADIO Tally Connector setup. Keep this file private: it holds the connector key.
[connector]
crm_url = $CrmUrl
connector_key = $Key
tally_url = http://localhost:9000
company = $Company
days_back = 45
kinds = stock_items,ledgers,sales_vouchers,receipts,vendor_ledgers,purchase_vouchers,cash_bank_ledgers,money_vouchers
debtor_group = Sundry Debtors
creditor_group = Sundry Creditors
live_seconds = 60
live_days = 3
full_minutes = 30
interval_minutes = 15
push_to_tally = no
"@
    [IO.File]::WriteAllText($Ini, $Text, (New-Object System.Text.UTF8Encoding $false))
}

# 4. Stop a copy already running (an update), then test both ends.
Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*madio_tally_connector.py*--live*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Say 'Testing Tally and the CRM...'
Push-Location $Dir
& $Python $Script --check | Out-Host
$CheckOk = ($LASTEXITCODE -eq 0)
Pop-Location
if (-not $CheckOk) {
    Write-Host 'The test found a problem (above). The connector is installed anyway and keeps trying; the CRM shows' -ForegroundColor Yellow
    Write-Host 'Tally as offline until Tally is open with the company loaded and its XML server on port 9000.' -ForegroundColor Yellow
}

# 5. Start at every sign-in, and now.
$Startup = [Environment]::GetFolderPath('Startup')
$Shell = New-Object -ComObject WScript.Shell
$Link = $Shell.CreateShortcut((Join-Path $Startup 'MADIO Tally Connector.lnk'))
$Link.TargetPath = $PythonW
$Link.Arguments = "`"$Script`" --live"
$Link.WorkingDirectory = $Dir
$Link.WindowStyle = 7
$Link.Description = 'Keeps the MADIO CRM in step with Tally'
$Link.Save()
Start-Process -FilePath $PythonW -ArgumentList @("`"$Script`"", '--live') -WorkingDirectory $Dir -WindowStyle Hidden

Write-Host ''
Write-Host 'Done. The connector runs in the background and starts by itself when you sign in.' -ForegroundColor Green
Write-Host 'In the CRM (Finance, Tally) the status turns to Online within a minute or two.' -ForegroundColor Green
Write-Host "Its log: $Dir\tally_connector.log"
if ($Key -notlike '__*' -and $env:MADIO_SETUP_FILE -like "*\Downloads\*") {
    Write-Host 'This setup file holds the connector key: delete it from Downloads now.' -ForegroundColor Yellow
}
Read-Host 'Press Enter to close' | Out-Null
