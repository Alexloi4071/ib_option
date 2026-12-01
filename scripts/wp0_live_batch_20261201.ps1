$ErrorActionPreference = 'Continue'

$repository = 'D:\option_trading_system'
$timeZone = [TimeZoneInfo]::FindSystemTimeZoneById('China Standard Time')
$easternTimeZone = [TimeZoneInfo]::FindSystemTimeZoneById('Eastern Standard Time')
$targetLocal = [DateTime]::SpecifyKind([DateTime]::Parse('2026-12-01 22:30:00'), [DateTimeKind]::Unspecified)
$targetUtc = [TimeZoneInfo]::ConvertTimeToUtc($targetLocal, $timeZone)
$pythonPath = (Get-Command python -ErrorAction Stop).Source
$logPath = Join-Path $repository 'output/verify/live_rth_batch_20261201.log'
$tickers = @('GOOG', 'NVDA', 'KO', 'META')

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null

function Stop-Batch([string]$reason) {
    Add-Content -LiteralPath $logPath -Value "preflight_failed=true reason=$reason stopped_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
    exit 2
}

if (-not (Test-Path -LiteralPath $repository -PathType Container)) {
    Set-Content -LiteralPath $logPath -Value "preflight_failed=true reason=repository_missing repository=$repository" -Encoding utf8
    exit 2
}

$ibkrEnabled = [Environment]::GetEnvironmentVariable('IBKR_ENABLED')
if ($ibkrEnabled -notin @('true', '1', 'yes', 'TRUE', 'YES')) {
    Set-Content -LiteralPath $logPath -Value "preflight_failed=true reason=IBKR_ENABLED_not_true stopped_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
    exit 2
}

while ([DateTime]::UtcNow -lt $targetUtc) {
    Start-Sleep -Seconds 30
}

$listener = Get-NetTCPConnection -LocalPort 4001 -State Listen -ErrorAction SilentlyContinue
if (-not $listener) {
    $portOpen = $false
    try {
        $portOpen = Test-NetConnection -ComputerName 127.0.0.1 -Port 4001 -InformationLevel Quiet -WarningAction SilentlyContinue
    } catch {
        $portOpen = $false
    }
    if (-not $portOpen) {
        Stop-Batch 'gateway_port_4001_not_listening'
    }
}

$nowEastern = [TimeZoneInfo]::ConvertTime([DateTimeOffset]::UtcNow, $easternTimeZone)
$isWeekday = $nowEastern.DayOfWeek -notin @([DayOfWeek]::Saturday, [DayOfWeek]::Sunday)
$rthStart = $nowEastern.Date.AddHours(9.5)
$rthEnd = $nowEastern.Date.AddHours(16)
if (-not $isWeekday -or $nowEastern.DateTime -lt $rthStart -or $nowEastern.DateTime -ge $rthEnd) {
    Stop-Batch "outside_us_equity_rth eastern=$($nowEastern.ToString('o'))"
}

Set-Content -LiteralPath $logPath -Value "started_at_local=$([DateTimeOffset]::Now.ToString('o'))`nread_only=true`norder_submission=disabled`npreflight_ok=true`npreflight_gateway_port=4001`npreflight_rth_eastern=$($nowEastern.ToString('o'))" -Encoding utf8

foreach ($ticker in $tickers) {
    $rankingPath = "output/cross_ticker_rankings/live_20261201_223000_${ticker}_20261231.json"
    $arguments = @(
        'scripts/run_cross_ticker_rank_scan.py',
        '--tickers', $ticker,
        '--expiration', '2026-12-31',
        '--fallback-to-previous-expiry',
        '--live',
        '--output', $rankingPath,
        '--user-report-dir', 'output'
    )

    Add-Content -LiteralPath $logPath -Value "`npreflight_ok=true ticker=$ticker" -Encoding utf8
    Add-Content -LiteralPath $logPath -Value "start_ticker=$ticker started_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
    & $pythonPath @arguments *>> $logPath
    $exitCode = $LASTEXITCODE
    Add-Content -LiteralPath $logPath -Value "finish_ticker=$ticker exit_code=$exitCode finished_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
}

Add-Content -LiteralPath $logPath -Value "`nbatch_finished_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
