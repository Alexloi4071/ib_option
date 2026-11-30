$ErrorActionPreference = 'Continue'

$repository = 'D:\option_trading_system'
$timeZone = [TimeZoneInfo]::FindSystemTimeZoneById('China Standard Time')
$targetLocal = [DateTime]::SpecifyKind([DateTime]::Parse('2026-12-01 22:30:00'), [DateTimeKind]::Unspecified)
$targetUtc = [TimeZoneInfo]::ConvertTimeToUtc($targetLocal, $timeZone)
$pythonPath = (Get-Command python -ErrorAction Stop).Source
$logPath = Join-Path $repository 'output/verify/live_rth_batch_20261201.log'
$tickers = @('GOOG', 'NVDA', 'KO', 'META')

while ([DateTime]::UtcNow -lt $targetUtc) {
    Start-Sleep -Seconds 30
}

Set-Content -LiteralPath $logPath -Value "started_at_local=$([DateTimeOffset]::Now.ToString('o'))`nread_only=true`norder_submission=disabled" -Encoding utf8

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

    Add-Content -LiteralPath $logPath -Value "`nstart_ticker=$ticker started_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
    & $pythonPath @arguments *>> $logPath
    $exitCode = $LASTEXITCODE
    Add-Content -LiteralPath $logPath -Value "finish_ticker=$ticker exit_code=$exitCode finished_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
}

Add-Content -LiteralPath $logPath -Value "`nbatch_finished_at_local=$([DateTimeOffset]::Now.ToString('o'))" -Encoding utf8
