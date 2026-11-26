$ErrorActionPreference = 'Stop'
$repo = 'D:\option_trading_system'
$sessionDir = Join-Path $repo 'output\rth_evidence_sessions'
$statePath = Join-Path $sessionDir 'launch_nvda_20261118_224700.log'
$consolePath = Join-Path $sessionDir 'console_nvda_20261118_224700.log'
$openingWindow = [DateTimeOffset]::Parse('2026-11-18T22:47:00+08:00')
$closingWindow = [DateTimeOffset]::Parse('2026-11-18T22:55:00+08:00')

# Keep the time window and single-client check outside the scan process.
function Write-RunState([string]$Message) {
    Add-Content -LiteralPath $statePath -Encoding UTF8 -Value ('{0:o} {1}' -f [DateTimeOffset]::Now, $Message)
}

try {
    $now = [DateTimeOffset]::Now
    if ($now -lt $openingWindow -or $now -ge $closingWindow) {
        Write-RunState 'skipped outside configured start window'
        exit 3
    }
    $gatewaySockets = @(Get-NetTCPConnection -LocalPort 4002 -ErrorAction SilentlyContinue)
    $listener = $gatewaySockets | Where-Object { $_.State -eq 'Listen' } | Select-Object -First 1
    if (-not $listener -or (Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue).ProcessName -ne 'ibgateway') {
        Write-RunState 'blocked paper gateway listener unavailable'
        exit 4
    }
    if ($gatewaySockets | Where-Object { $_.State -eq 'Established' }) {
        Write-RunState 'blocked paper port already has an established connection'
        exit 5
    }
    if (Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
            $_.CommandLine -match 'run_(rth_option_evidence_session|cross_ticker_rank_scan|hourly_rth_scan_session|long_call_scan)\.py'
        }) {
        Write-RunState 'blocked another option scan process was found'
        exit 6
    }

    Set-Location -LiteralPath $repo
    $python = Join-Path $repo '.venv3135\Scripts\python.exe'
    Write-RunState 'running nvda expiry 2026-12-31 through one paper session'
    $ErrorActionPreference = 'Continue'
    & $python -X utf8 -u scripts/run_rth_option_evidence_session.py --tickers NVDA --expiration 2026-12-31 --limit 12 --child-timeout 600 *> $consolePath
    $scanExitCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Write-RunState "finished exit_code=$scanExitCode"
    exit $scanExitCode
} catch {
    Write-RunState ('launcher error: ' + $_.Exception.GetType().Name)
    exit 7
}

