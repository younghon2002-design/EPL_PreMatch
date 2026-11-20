# Learner Lab session start (infra/runbook.md section 2). Order:
#   1 credentials check  2 credit reminder  3 EC2 start + SSH/8080 only from this PC's IP  4 RDS start
#   5 catch-up collection (sync invokes, one at a time)  6 pending load until nothing is left
#   6b teammate model outputs: fetch branch model-outputs, upload new files, load the model sources
#      (upload-model-outputs.ps1; after 6 so new matches are there for the team-pair lookup; a failure is only a warning)
#   7 enable the loader schedule (after the manual load: reserved concurrency 1 would throttle an overlap)  8 checks
# Do not run collectors locally on the same UTC day (API-Football 100 calls/day).
# Before the app stack exists (no loader rule, as on the 8-a2 day) steps 5-7 are skipped: EC2 and RDS only.
param(
    [switch]$Backfill,          # days were missed: collect_match_stats with limit 40 / estimateLimit 30
    [int]$MatchStatsLimit = 40, # lower it on a match day to leave calls for collect_lineups
    [int[]]$HistoryRounds,      # e.g. -HistoryRounds 11,12 when finished rounds were missed
    [int]$LoaderDays = 8,
    [switch]$SkipCollect,
    [switch]$SkipModelOutputs,  # skip 6b (the 9-a deploy day: the old loader rejects the pending "sources" field)
    [switch]$RemoveOpenRules    # also revoke 0.0.0.0/0 rules on ports 22/8080 of the backend security group
)
. (Join-Path $PSScriptRoot 'common.ps1')
$cfg = Read-EnvAws
$instanceId = Get-Required $cfg 'BACKEND_INSTANCE_ID'

# 1
$account = Get-AccountId
Write-Host "1. Credentials OK (account ...$($account.Substring($account.Length - 4)))"
# 2
Write-Host '2. Write the Learner Lab credit amount into the runbook credit table now (it lags 8-12 hours).'

# 3
$ec2State = Invoke-Aws ec2 describe-instances --instance-ids $instanceId --query 'Reservations[0].Instances[0].State.Name' --output text
if ($ec2State -ne 'running') {
    Invoke-Aws ec2 start-instances --instance-ids $instanceId | Out-Null
    Invoke-Aws ec2 wait instance-running --instance-ids $instanceId | Out-Null
}
$ec2Ip = Invoke-Aws ec2 describe-instances --instance-ids $instanceId --query 'Reservations[0].Instances[0].PublicIpAddress' --output text
$sg = Invoke-Aws ec2 describe-instances --instance-ids $instanceId --query 'Reservations[0].Instances[0].SecurityGroups[0].GroupId' --output text
$myIp = (Invoke-RestMethod -Uri 'https://checkip.amazonaws.com' -TimeoutSec 10).ToString().Trim()
if ($myIp -notmatch '^\d{1,3}(\.\d{1,3}){3}$') { throw 'Could not read this PC''s public IPv4' }
$rules = Invoke-Aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$sg" --output json | ConvertFrom-Json
foreach ($rule in $rules.SecurityGroupRules) {
    if ($rule.IsEgress) { continue }
    $isSession = $rule.Description -eq $SessionRuleDescription
    $isOpen = $rule.CidrIpv4 -eq '0.0.0.0/0' -and @(22, 8080) -contains $rule.FromPort
    if ($isSession -or ($isOpen -and $RemoveOpenRules)) {
        Invoke-Aws ec2 revoke-security-group-ingress --group-id $sg --security-group-rule-ids $rule.SecurityGroupRuleId | Out-Null
    } elseif ($isOpen) {
        Write-Warning "Port $($rule.FromPort) of $sg is open to 0.0.0.0/0; run again with -RemoveOpenRules to close it"
    }
}
foreach ($port in 22, 8080) {
    Invoke-Aws ec2 authorize-security-group-ingress --group-id $sg --ip-permissions `
        "IpProtocol=tcp,FromPort=$port,ToPort=$port,IpRanges=[{CidrIp=$myIp/32,Description=$SessionRuleDescription}]" | Out-Null
}
Write-Host "3. EC2 running at $ec2Ip; ports 22 and 8080 open to $myIp/32 only"

# 4
$dbState = Invoke-Aws rds describe-db-instances --db-instance-identifier $DbInstanceId --query 'DBInstances[0].DBInstanceStatus' --output text
if ($dbState -eq 'stopped') { Invoke-Aws rds start-db-instance --db-instance-identifier $DbInstanceId | Out-Null }
Write-Host "4. Waiting for RDS ($dbState) ..."
Invoke-Aws rds wait db-instance-available --db-instance-identifier $DbInstanceId | Out-Null

# 5
function Show-Result([string]$Name, $Result) {
    $b = $Result.Body
    if ($Result.FunctionError) {
        Write-Warning "$Name raised $($Result.FunctionError): $($b.errorType): $($b.errorMessage)"
        return
    }
    $skipped = @()
    if ($b.skipped) { $skipped = @($b.skipped.PSObject.Properties | ForEach-Object { $_.Name }) }
    Write-Host ("   {0,-28} status {1}{2}" -f $Name, $b.status, $(if ($skipped) { "  skipped: $($skipped -join ', ')" } else { '' }))
    # Failed calls (collectors return them instead of raising): source / path / fixture id and the first 120 characters
    foreach ($f in @($b.failed)) {
        if ($null -eq $f) { continue }
        $what = $f.source
        if (-not $what) { $what = $f.path }
        if (-not $what) { $what = $f.id }
        if (-not $what) { $what = $f.date }
        $err = "$($f.error)"
        if ($err.Length -gt 120) { $err = $err.Substring(0, 120) }
        Write-Host "      failed $what : $err"
    }
}
$appDeployed = $null -ne (Get-RuleState $LoaderRule)
if (-not $appDeployed) {
    Write-Host '5-7. No loader rule (app stack not deployed yet): collection, loading and the loader schedule skipped'
}
if ($appDeployed -and -not $SkipCollect) {
    Write-Host '5. Catch-up collection'
    $history = '{}'
    if ($HistoryRounds) { $history = '{"rounds": [' + ($HistoryRounds -join ', ') + ']}' }
    $stats = '{}'
    if ($Backfill) { $stats = '{"limit": ' + $MatchStatsLimit + ', "estimateLimit": 30}' }
    foreach ($step in @(@('epl-collect-football-data', '{}'), @('epl-collect-fpl', '{}'),
                        @('epl-collect-fpl-history', $history), @('epl-collect-football-data-uk', '{}'),
                        @('epl-collect-match-stats', $stats))) {
        Show-Result $step[0] (Invoke-Fn $step[0] $step[1])
    }
}

# 6
if ($appDeployed) { Write-Host "6. Loading pending raw files of the last $LoaderDays days" }
for ($round = 1; $appDeployed -and $round -le 6; $round++) {
    try {
        $r = Invoke-Fn $LoaderFunction ('{"mode": "pending", "days": ' + $LoaderDays + ', "entryPoint": "session-start"}')
    } catch {
        Write-Warning "Loader invoke failed ($($_.Exception.Message)); if another load is running, waiting 60s"
        Start-Sleep -Seconds 60
        continue
    }
    if ($r.FunctionError) { throw "Loader raised $($r.FunctionError): $($r.Body.errorType): $($r.Body.errorMessage)" }
    $b = $r.Body
    Write-Host ("   loaded {0} (failed {1}, gave up {2}, left {3}, stale running {4})" -f $b.loaded, $b.failed, $b.gaveUp, $b.pendingLeft, $b.staleRunning)
    if ($b.pendingLeft -eq 0) { break }
}

# 6b
if ($appDeployed -and -not $SkipModelOutputs) {
    Write-Host '6b. Teammate model outputs (upload-model-outputs.ps1)'
    try {
        & (Join-Path $PSScriptRoot 'upload-model-outputs.ps1') -EntryPoint 'session-start'
        if ($LASTEXITCODE -ne 0) { Write-Warning '6b: a conflict or an invalid file (see the warnings above)' }
    } catch {
        Write-Warning "6b failed: $($_.Exception.Message). Session start goes on; run .\infra\aws\upload-model-outputs.ps1 later"
    }
}

# 7
if ($appDeployed) {
    Invoke-Aws events enable-rule --name $LoaderRule | Out-Null
    Write-Host '7. Loader schedule enabled (every 10 minutes)'
}

# 8
Write-Host '8. Checks'
try {
    $fresh = Invoke-RestMethod -Uri "http://${ec2Ip}:8080/api/meta/freshness" -TimeoutSec 15
    $fresh | ConvertTo-Json -Depth 6 | Write-Host
} catch {
    Write-Warning "freshness not reachable yet: $($_.Exception.Message)"
}
Invoke-Aws cloudwatch describe-alarms --alarm-names epl-failed-runs epl-lambda-errors --query 'MetricAlarms[].[AlarmName,StateValue]' --output text | Write-Host
Write-Host 'Stale running rows (on EC2, psql): see infra/runbook.md section 5'
