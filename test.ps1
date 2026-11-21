<#
.SYNOPSIS
    Daily Close Test Runner for Windows PowerShell.
.DESCRIPTION
    Native PowerShell helper for running Docker Compose test suites:
      - Functional test suite with line-by-line coverage
      - Isolated matching engine performance benchmark (<60s threshold)
.EXAMPLE
    .\test.ps1           # Runs functional suite with coverage (excludes slow benchmarks)
    .\test.ps1 -Perf     # Runs isolated matching performance benchmark without coverage
    .\test.ps1 -All      # Runs both functional suite and performance benchmark sequentially
#>
[CmdletBinding()]
param(
    [switch]$Perf,
    [switch]$All
)

$composeBase = "docker compose -f docker-compose.test.yml"

if ($All) {
    Write-Host "`n========================================================" -ForegroundColor Cyan
    Write-Host "  [1/2] RUNNING FUNCTIONAL TEST SUITE WITH COVERAGE" -ForegroundColor Cyan
    Write-Host "========================================================" -ForegroundColor Cyan
    & docker compose -f docker-compose.test.yml run --rm test
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`n[ERROR] Functional test suite failed." -ForegroundColor Red
        exit $LASTEXITCODE
    }

    Write-Host "`n========================================================" -ForegroundColor Cyan
    Write-Host "  [2/2] RUNNING MATCHING PERFORMANCE BENCHMARK (< 60s)" -ForegroundColor Cyan
    Write-Host "========================================================" -ForegroundColor Cyan
    & docker compose -f docker-compose.test.yml run --rm test pytest tests/matching/test_matching_rules.py -k test_matching_performance -v -s --no-cov
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`n[ERROR] Performance benchmark failed." -ForegroundColor Red
        exit $LASTEXITCODE
    }

    Write-Host "`n[SUCCESS] All functional tests and performance benchmarks passed!" -ForegroundColor Green
    exit 0
}
elseif ($Perf) {
    Write-Host "`n========================================================" -ForegroundColor Cyan
    Write-Host "  RUNNING MATCHING PERFORMANCE BENCHMARK (< 60s)" -ForegroundColor Cyan
    Write-Host "========================================================" -ForegroundColor Cyan
    & docker compose -f docker-compose.test.yml run --rm test pytest tests/matching/test_matching_rules.py -k test_matching_performance -v -s --no-cov
    exit $LASTEXITCODE
}
else {
    Write-Host "`n========================================================" -ForegroundColor Cyan
    Write-Host "  RUNNING FUNCTIONAL TEST SUITE WITH COVERAGE" -ForegroundColor Cyan
    Write-Host "========================================================" -ForegroundColor Cyan
    & docker compose -f docker-compose.test.yml run --rm test
    exit $LASTEXITCODE
}
