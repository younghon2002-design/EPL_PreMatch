# Teammate model outputs (stage 9-a): branch model-outputs -> raw store -> load. ASCII only (PowerShell 5.1).
# infra/runbook.md 1-b and section 2 (session-start.ps1 runs this as step 6b), lambdas/README 'model outputs'.
#   1 git fetch <Remote> <Branch>. Only this script fetches (Claude Code never runs fetch/pull/push)
#   2 lambdas/tools/upload_model_outputs.py checks every file with the loader parsers and uploads the new ones.
#     The same file always gets the same key; a key that already holds other bytes is a conflict and is never
#     overwritten (two batches in one minute). Bytes come from the git blobs, not from a checkout.
#   3 pending load of the four model sources over the window that covers the oldest file on the branch
#     (AWS: Lambda invoke until pendingLeft is 0. -Local: run_local.py against the DB in .env)
# Exit code 1 when a file was a conflict or invalid (the other files are still uploaded and loaded).
param(
    [string]$Remote = 'origin',
    [string]$Branch = 'model-outputs',
    [switch]$Local,      # data/raw + run_local (local dev DB from .env) instead of S3 + Lambda
    [switch]$NoFetch,    # use $Remote/$Branch as it is (already fetched)
    [switch]$NoLoad,     # upload only
    [switch]$DryRun,     # check and compare only: nothing is uploaded or loaded
    [ValidateSet('manual', 'session-start')][string]$EntryPoint = 'manual'
)
. (Join-Path $PSScriptRoot 'common.ps1')
$python = Join-Path $RepoRoot 'lambdas\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'lambdas\.venv not found (lambdas/README, local run)' }
$ref = "$Remote/$Branch"

# 1
if (-not $NoFetch) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'  # git writes progress to stderr; PowerShell 5.1 turns it into an error under 'Stop'
    try { $fetchOut = & git -C $RepoRoot fetch $Remote $Branch 2>&1 } finally { $ErrorActionPreference = $previous }
    $fetchCode = $LASTEXITCODE
    $text = (@($fetchOut) | ForEach-Object { "$_" }) -join "`n"
    if ($fetchCode -ne 0) {
        if ($text -match "couldn't find remote ref") {
            Write-Warning "Branch $Branch is not on $Remote yet: nothing to upload"
            exit 0
        }
        $first = ($text -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 1)
        throw "git fetch $Remote $Branch failed (exit $fetchCode): $first"
    }
    Write-Host "1. Fetched $ref"
} else {
    Write-Host "1. Not fetching; using $ref as it is"
}

# 2
$toolArgs = @((Join-Path $RepoRoot 'lambdas\tools\upload_model_outputs.py'), '--ref', $ref)
if ($Local) {
    $toolArgs += @('--storage', 'local')
} else {
    $bucket = (Get-StackOutputs 'epl-base')['BucketName']
    $toolArgs += @('--storage', 's3', '--bucket', $bucket)
}
if ($DryRun) { $toolArgs += '--dry-run' }
$previousEncoding = [Console]::OutputEncoding
$env:PYTHONIOENCODING = 'utf-8'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
try { $json = & $python @toolArgs } finally { [Console]::OutputEncoding = $previousEncoding }
$toolCode = $LASTEXITCODE
if (-not $json) { throw "upload_model_outputs.py failed (exit $toolCode) before printing a result" }
$result = ($json | Out-String) | ConvertFrom-Json
$verb = 'uploaded'
if ($DryRun) { $verb = 'would upload' }
Write-Host ("2. {0} {1}, unchanged {2}, conflicts {3}, invalid {4}, ignored {5}" -f $verb, @($result.uploaded).Count,
    @($result.unchanged).Count, @($result.conflicts).Count, @($result.invalid).Count, @($result.ignored).Count)
foreach ($u in @($result.uploaded)) { if ($u) { Write-Host "   $verb $($u.key)  ($($u.path))" } }
foreach ($c in @($result.conflicts)) { if ($c) { Write-Warning "conflict $($c.path) -> $($c.key): $($c.error)" } }
foreach ($i in @($result.invalid)) { if ($i) { Write-Warning "invalid $($i.path): $($i.error)" } }

# 3
if ($DryRun -or $NoLoad -or $null -eq $result.days) {
    Write-Host '3. Not loading'
    if ($toolCode -ne 0) { exit 1 }
    exit 0
}
$pendingEvent = @{ mode = 'pending'; days = [int]$result.days; entryPoint = $EntryPoint; sources = @($result.sources) } |
    ConvertTo-Json -Compress
Write-Host "3. Loading the model sources of the last $($result.days) days"
if ($Local) {
    $tmp = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($tmp, $pendingEvent, (New-Object Text.UTF8Encoding $false))
        & $python (Join-Path $RepoRoot 'lambdas\run_local.py') load_to_rds --event-file $tmp
        if ($LASTEXITCODE -ne 0) { throw "run_local.py load_to_rds failed (exit $LASTEXITCODE)" }
    } finally {
        Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
    }
} else {
    for ($round = 1; $round -le 6; $round++) {
        try {
            $r = Invoke-Fn $LoaderFunction $pendingEvent
        } catch {
            Write-Warning "Loader invoke failed ($($_.Exception.Message)); if another load is running, waiting 60s"
            Start-Sleep -Seconds 60
            continue
        }
        if ($r.FunctionError) { throw "Loader raised $($r.FunctionError): $($r.Body.errorType): $($r.Body.errorMessage)" }
        $b = $r.Body
        Write-Host ("   loaded {0} (success {1}, partial {2}, failed {3}, gave up {4}, left {5})" -f $b.loaded, $b.success,
            $b.partial, $b.failed, $b.gaveUp, $b.pendingLeft)
        foreach ($x in @($b.results)) { if ($x -and $x.status -ne 'success') { Write-Warning "$($x.key): $($x.status)" } }
        foreach ($k in @($b.failedKeys)) { if ($k) { Write-Warning "load failed: $k (collection_runs.error, runbook section 5)" } }
        foreach ($k in @($b.gaveUpKeys)) { if ($k) { Write-Warning "gave up after 3 attempts: $k" } }
        if ($b.pendingLeft -eq 0) { break }
    }
}
if ($toolCode -ne 0) { exit 1 }
exit 0
