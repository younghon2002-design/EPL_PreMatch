# Learner Lab session start (infra/runbook.md section 2). Order:
#   1 credentials check  2 credit reminder
#   3 -Web ec2 (default): spare EC2 epl-web start + SSH/8080 only from this PC's IP
#   3 -Web asg (8-b): leftovers from the last session (scale-in protection an interrupted deploy-asg.ps1 left is
#     taken off), the stack's S3 artifacts still there (30-day expiry),
#     epl-alb creation started (it builds while RDS starts)
#   4 RDS start
#   4w -Web asg: wait for epl-alb, then epl-asg min/desired = -MinSize (only now: an instance that boots without the
#      DB keeps failing), and the one-shot epl-asg-autostop action (0 instances after -AutoStopMinutes)
#   5 catch-up collection (sync invokes, one at a time; 12-1 player info: football-data squads once and the
#     Wikipedia transfers check, which calls only inside a transfer window)  6 pending load until nothing is left
#   6b teammate model outputs: fetch branch model-outputs, upload new files, load the model sources
#      (upload-model-outputs.ps1; after 6 so new matches are there for the team-pair lookup; a failure is only a warning)
#   6c 9-b predict batch (if epl-predict-batch exists): one run on the RDS just loaded, then the model sources are
#      loaded (after 6b, so its results are the latest of the day; a failure is only a warning, the PC batch is the
#      backup)
#   7 enable the loader schedule (after the manual load: reserved concurrency 1 would throttle an overlap) and the
#     predict batch schedule (06:00 UTC). Both stay off on a day with only Start Lab, when RDS is stopped
#   8 checks (-Web asg: healthy targets, then the ALB address)
# Do not run collectors locally on the same UTC day (API-Football 100 calls/day).
# Before the app stack exists (no loader rule, as on the 8-a2 day) steps 5-7 are skipped: EC2 and RDS only.
param(
    [switch]$Backfill,          # days were missed: collect_match_stats with limit 40 / estimateLimit 30
    [int]$MatchStatsLimit = 40, # lower it on a match day to leave calls for collect_lineups
    [int[]]$HistoryRounds,      # e.g. -HistoryRounds 11,12 when finished rounds were missed
    [int]$LoaderDays = 8,
    [switch]$SkipCollect,
    [switch]$SkipModelOutputs,  # skip 6b (the 9-a deploy day: the old loader rejects the pending "sources" field)
    [switch]$SkipPredict,       # skip 6c and do not turn the predict batch schedule on (one left ENABLED stays so; runbook 1-g)
    [switch]$RemoveOpenRules,   # also revoke 0.0.0.0/0 rules on ports 22/8080 of the backend security group
    [ValidateSet('ec2', 'asg')][string]$Web = 'ec2',   # asg: ALB + Auto Scaling (8-b) instead of the spare epl-web
    [ValidateRange(1, 2)][int]$MinSize = 1,            # 2 on recording / presentation days (one per AZ)
    [ValidateRange(30, 240)][int]$AutoStopMinutes = 220 # the Learner Lab session is 4 hours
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
if ($Web -eq 'asg') {
    if (-not (Get-StackStatus $AsgStack)) { throw "$AsgStack is not deployed: run .\infra\aws\deploy-asg.ps1 first (runbook 1-c), or use -Web ec2" }
    $asgOut = Get-StackOutputs $AsgStack
    $asgParams = Get-StackParameters $AsgStack
    $bucket = $asgParams['BucketName']
    foreach ($k in 'JarKey', 'BootstrapKey', 'UnitKey', 'CaKey') {
        if (-not (Test-S3Key $bucket $asgParams[$k])) {
            throw "$($asgParams[$k]) is gone from S3 (artifacts/ expire after 30 days): run .\infra\aws\deploy-asg.ps1 to upload it again"
        }
    }
    Clear-AsgProtection | Out-Null
    $state = Get-AsgState
    if ($state.Desired -gt 0 -or $state.Instances.Count -gt 0) {
        Write-Warning "$AsgName already has $($state.Instances.Count) instance(s) (desired $($state.Desired)): the last session-end.ps1 was skipped?"
    }
    $ec2State = Invoke-Aws ec2 describe-instances --instance-ids $instanceId --query 'Reservations[0].Instances[0].State.Name' --output text
    if ($ec2State -ne 'stopped') { Write-Warning "Spare EC2 epl-web is $ec2State (not needed with -Web asg; session-end.ps1 stops it)" }
    $albStatus = Get-StackStatus $AlbStack
    if ($albStatus -match 'FAILED$|^ROLLBACK_COMPLETE$|^DELETE_') {
        throw "$AlbStack is $($albStatus): aws cloudformation delete-stack --stack-name $AlbStack, wait, then run this again"
    }
    if ($albStatus) {
        Write-Warning "$AlbStack is left from an earlier session ($albStatus): reusing it (it was billed while the lab was off)"
    } else {
        $albParams = @{ SubnetIds = $asgOut['SubnetIds']; AlbSecurityGroupId = $asgOut['AlbSecurityGroupId']
                        TargetGroupArn = $asgOut['TargetGroupArn']; TargetGroupFullName = $asgOut['TargetGroupFullName']; AsgName = $AsgName }
        Start-StackChange $AlbStack (Join-Path $PSScriptRoot 'alb.yaml') $albParams -Create | Out-Null
    }
    Write-Host "3. Web: $AlbStack $(if ($albStatus) { 'exists' } else { 'creation started (3-5 min, while RDS starts)' }); artifacts in S3; epl-web left as it is"
} else {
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
    $webBase = "http://${ec2Ip}:8080"
}

# 4
$dbState = Invoke-Aws rds describe-db-instances --db-instance-identifier $DbInstanceId --query 'DBInstances[0].DBInstanceStatus' --output text
if ($dbState -eq 'stopped') { Invoke-Aws rds start-db-instance --db-instance-identifier $DbInstanceId | Out-Null }
Write-Host "4. Waiting for RDS ($dbState) ..."
Invoke-Aws rds wait db-instance-available --db-instance-identifier $DbInstanceId | Out-Null

# 4w (after RDS is available, never before)
if ($Web -eq 'asg') {
    $albFinal = Wait-StackStable $AlbStack 15
    if (@('CREATE_COMPLETE', 'UPDATE_COMPLETE') -notcontains $albFinal) {
        Show-StackFailures $AlbStack
        throw "$AlbStack ended as $albFinal (RDS is up; run session-end.ps1 before stopping)"
    }
    $webBase = "http://$((Get-StackOutputs $AlbStack)['DnsName'])"
    Set-AsgSize $MinSize $MinSize
    $stopAt = Set-AsgAutoStop $AutoStopMinutes
    Write-Host "4w. $AlbStack ready; $AsgName min/desired $MinSize (booting about 3 min); autostop to 0 at $stopAt"
}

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
        if (-not $what) { $what = $f.feed }
        $err = "$($f.error)"
        if ($err.Length -gt 120) { $err = $err.Substring(0, 120) }
        Write-Host "      failed $what : $err"
    }
    # collect-news: partial/failed reason in one line (failed feeds with their consecutive runs, summaries stopped by)
    if ($b.problem) { Write-Host "      problem: $($b.problem)" }
    # collect-fpl-history: best XI step (its error, failed calls, rounds given up after 3 failures; runbook 1-j)
    $x = $b.bestXi
    if ($x) {
        if ($x.status -ne 'success') { Write-Host "      bestXi status $($x.status)" }
        if ($x.error) { Write-Host "      bestXi error: $($x.error)" }
        foreach ($f in @($x.failed)) {
            if ($null -eq $f) { continue }
            $err = "$($f.error)"
            if ($err.Length -gt 120) { $err = $err.Substring(0, 120) }
            Write-Host "      bestXi failed $($f.path) : $err"
        }
        $gaveUp = @(@($x.gaveUp) | Where-Object { $null -ne $_ })
        if ($gaveUp.Count -gt 0) {
            Write-Host "      bestXi gave up rounds $($gaveUp -join ', ') (call once more: {`"bestXiRetry`": [round]})"
        }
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
    # 7-1 news: exists only after deploy-app.ps1 with collect_news (runbook 1-d). Up to ~4 min, summaries included.
    # Test-LambdaExists (common.ps1): 'not found' only for ResourceNotFoundException; other errors stop here
    # Reserved concurrency 1 (7-1 review M6): if the :20 run is still going, this call is throttled; skip it and go on
    if (Test-LambdaExists 'epl-collect-news') {
        $news = Invoke-FnUnlessBusy 'epl-collect-news' '{}'
        if ($news.Busy) {
            Write-Host '   epl-collect-news             skipped: already running (that run collects the same news)'
        } else {
            Show-Result 'epl-collect-news' $news
        }
    } else {
        Write-Host '   epl-collect-news             not deployed yet (deploy-app.ps1, runbook 1-d)'
    }
    # 12-1 player info (runbook 1-i): football-data squads (1 call) every session, then the Wikipedia transfers check
    # (no call outside a transfer window or when today's page is already saved). API-Football squads and Wikidata are
    # manual only.
    # Reserved concurrency 1: if a manual run is still going, the call is throttled; skip it and go on
    if (Test-LambdaExists 'epl-collect-player-info') {
        foreach ($mode in @('fd-squads', 'wiki-transfers')) {
            $info = Invoke-FnUnlessBusy 'epl-collect-player-info' ('{"mode": "' + $mode + '"}')
            if ($info.Busy) {
                Write-Host "   epl-collect-player-info $mode skipped: already running (a manual run)"
            } else {
                Show-Result "player-info $mode" $info
            }
        }
    } else {
        Write-Host '   epl-collect-player-info      not deployed yet (deploy-app.ps1, runbook 1-i)'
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

# 6c
# The existence check is inside try too (9-b review L10): an error other than "not found" (expired credentials, no
# permission) must not stop the session start before step 7. Then 6c is skipped and step 7 leaves the predict schedule
# as it is.
$predictDeployed = $false
if ($appDeployed) {
    try {
        $predictDeployed = Test-LambdaExists $PredictFunction
        if (-not $predictDeployed) { Write-Host '6c. No epl-predict-batch yet (runbook 1-g); skipped' }
    } catch {
        Write-Warning "6c: could not check whether $PredictFunction exists ($(Get-FirstLine $_.Exception.Message)); skipped, and step 7 leaves its schedule as it is. Session start goes on"
    }
}
if ($predictDeployed -and $SkipPredict) { Write-Host '6c. Predict batch skipped (-SkipPredict); step 7 does not turn its schedule on (if it is already on, it stays on)' }
if ($predictDeployed -and -not $SkipPredict) {
    Write-Host '6c. Predict batch (epl-predict-batch), then the loader for the model sources'
    try {
        $p = Invoke-Fn $PredictFunction '{"entryPoint": "session-start"}'
        if ($p.FunctionError) {
            Write-Warning "6c: the predict batch failed ($($p.Body.errorType): $(Get-ErrorSummary $p.Body.errorMessage)). Session start goes on (the teammate PC batch is the backup); runbook 1-g, section 5"
            if ($p.Body.errorType -eq 'ExportFailed') {
                Write-Host '   Only the export failed: the predictions were saved, and the loader schedule (step 7) loads them'
            }
        } else {
            $b = $p.Body
            Write-Host ("   at {0}: {1} predictions, after round {2}, {3}s" -f $b.at, $b.predictions, $b.afterRound, $b.durations.total)
            $l = Invoke-Fn $LoaderFunction ('{"mode": "pending", "days": 2, "entryPoint": "session-start", "sources": ' + $ModelSources + '}')
            if ($l.FunctionError) {
                Write-Warning "6c: loading the model sources raised $($l.Body.errorType); the loader schedule takes them later"
            } else {
                Write-Host ("   loaded {0} (failed {1})" -f $l.Body.loaded, $l.Body.failed)
            }
        }
    } catch {
        Write-Warning "6c failed: $($_.Exception.Message). Session start goes on; run it again by hand (runbook 1-g)"
    }
}

# 7
if ($appDeployed) {
    Invoke-Aws events enable-rule --name $LoaderRule | Out-Null
    Write-Host '7. Loader schedule enabled (every 5 minutes)'
    if ($predictDeployed -and -not $SkipPredict) {
        Invoke-Aws events enable-rule --name $PredictRule | Out-Null
        Write-Host '   Predict batch schedule enabled (06:00 UTC = 15:00 KST)'
    }
}

# 8
Write-Host '8. Checks'
if ($Web -eq 'asg') {
    if (Wait-TargetsHealthy $asgOut['TargetGroupArn'] $MinSize 12) {
        try {
            $health = Invoke-RestMethod -Uri "$webBase/actuator/health" -TimeoutSec 15
            Write-Host "   $MinSize healthy target(s); $webBase/actuator/health $($health.status)"
        } catch {
            Write-Warning "ALB health not reachable yet: $($_.Exception.Message)"
        }
    } else {
        Write-Warning "Fewer than $MinSize healthy target(s) after 12 min. Boot log: aws ec2 get-console-output --instance-id <id> --latest --output text (runbook section 5)"
    }
    Write-Host "   Site: $webBase   Dashboard: $DashboardUrl"
    Write-Host "   Session longer than $AutoStopMinutes min (lab timer extended)? . .\infra\aws\common.ps1; Set-AsgAutoStop <minutes>"
}
try {
    $fresh = Invoke-RestMethod -Uri "$webBase/api/meta/freshness" -TimeoutSec 15
    $fresh | ConvertTo-Json -Depth 6 | Write-Host
} catch {
    Write-Warning "freshness not reachable yet: $($_.Exception.Message)"
}
Invoke-Aws cloudwatch describe-alarms --alarm-names epl-failed-runs epl-lambda-errors epl-lambda-errors-2 --query 'MetricAlarms[].[AlarmName,StateValue]' --output text | Write-Host
Write-Host 'Stale running rows (on EC2, psql): see infra/runbook.md section 5'
