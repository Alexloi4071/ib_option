param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('live', 'paper')]
    [string]$Mode,
    [int]$Port
)

$ErrorActionPreference = 'Continue'

if ($Port -le 0) {
    if ($Mode -eq 'live') {
        $Port = if ($env:IBKR_PORT_LIVE) { [int]$env:IBKR_PORT_LIVE } else { 4001 }
    } else {
        $Port = if ($env:IBKR_PORT_PAPER) { [int]$env:IBKR_PORT_PAPER } else { 4002 }
    }
}

$repository = 'D:\option_trading_system'
$tickers = @('GOOG', 'NVDA', 'KO', 'META')
$repositoryExists = Test-Path -LiteralPath $repository -PathType Container
$logDirectory = if ($repositoryExists) {
    Join-Path $repository 'output/verify'
} else {
    [IO.Path]::GetTempPath()
}
$logPath = Join-Path $logDirectory 'live_rth_batch_20261201.log'
New-Item -ItemType Directory -Force -Path $logDirectory -ErrorAction Stop | Out-Null

function Stop-Batch([string]$Reason, [string[]]$AffectedTickers) {
    foreach ($affectedTicker in $AffectedTickers) {
        $checkedAt = [DateTimeOffset]::Now.ToString('o')
        Add-Content -LiteralPath $logPath -Value "preflight_ok=false ticker=$affectedTicker reason=$Reason checked_at_local=$checkedAt" -Encoding utf8 -ErrorAction Stop
    }
    Write-Warning "Batch preflight stopped ($Reason). Log: $logPath"
    exit 2
}

Add-Content -LiteralPath $logPath -Value "started_at_local=$([DateTimeOffset]::Now.ToString('o')) ibkr_mode=$Mode gateway_port=$Port read_only=true order_submission=disabled" -Encoding utf8 -ErrorAction Stop
if (-not $repositoryExists) {
    Stop-Batch -Reason 'repository_missing' -AffectedTickers $tickers
}

$python = Get-Command python -CommandType Application -ErrorAction SilentlyContinue
if (-not $python) {
    Stop-Batch -Reason 'python_unavailable' -AffectedTickers $tickers
}
$pythonPath = $python.Source

$calendarProbe = @'
from datetime import datetime
import sys
from scripts.run_hourly_rth_scan_session import EASTERN, NYSE_CALENDAR, classify_rth

if NYSE_CALENDAR is None:
    raise SystemExit(2)
now = datetime.fromisoformat(sys.argv[1]).astimezone(EASTERN)
raise SystemExit(0 if classify_rth(now) == 'open' else 3)
'@

Push-Location -LiteralPath $repository -ErrorAction Stop
try {
    foreach ($ticker in $tickers) {
        $listener = Get-NetTCPConnection -LocalAddress '127.0.0.1', '0.0.0.0' -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        if (-not $listener) {
            Stop-Batch -Reason "gateway_port_${Port}_not_listening" -AffectedTickers $ticker
        }

        $checkedAt = [DateTimeOffset]::Now.ToString('o')
        $calendarProbe | & $pythonPath - $checkedAt 2>&1 | Out-Null
        $calendarExitCode = $LASTEXITCODE
        if ($calendarExitCode -eq 3) {
            Stop-Batch -Reason 'outside_us_equity_rth' -AffectedTickers $ticker
        }
        if ($calendarExitCode -ne 0) {
            Stop-Batch -Reason 'nyse_calendar_unavailable' -AffectedTickers $ticker
        }

        Add-Content -LiteralPath $logPath -Value "preflight_ok=true ticker=$ticker ibkr_mode=$Mode gateway_port=$Port calendar=NYSE checked_at_local=$checkedAt" -Encoding utf8 -ErrorAction Stop
        $rankingPath = 'output/cross_ticker_rankings/live_20261201_223000_{0}_20261231.json' -f $ticker
        $arguments = @(
            'scripts/run_cross_ticker_rank_scan.py',
            '--tickers', $ticker,
            '--expiration', '2026-12-31',
            '--fallback-to-previous-expiry',
            "--$Mode",
            '--ibkr-port', [string]$Port,
            '--output', $rankingPath,
            '--user-report-dir', 'output'
        )

        Add-Content -LiteralPath $logPath -Value "start_ticker=$ticker started_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8 -ErrorAction Stop
        & $pythonPath @arguments *>&1 | Out-File -LiteralPath $logPath -Append -Encoding utf8 -ErrorAction Stop
        $exitCode = $LASTEXITCODE
        Add-Content -LiteralPath $logPath -Value "finish_ticker=$ticker exit_code=$exitCode finished_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8 -ErrorAction Stop
    }
    Add-Content -LiteralPath $logPath -Value "batch_finished_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8 -ErrorAction Stop
} finally {
    Pop-Location
}
