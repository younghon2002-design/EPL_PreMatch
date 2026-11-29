# Shared helpers for infra/aws scripts (dot-sourced). ASCII only: Windows PowerShell 5.1 reads BOM-less files as ANSI.
# Secrets (passwords, API keys) are read from .env.aws / .env and passed on; they are never printed.
# Needs AWS CLI v2 and Learner Lab credentials in ~/.aws/credentials (AWS Details > AWS CLI).

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$env:AWS_DEFAULT_REGION = 'us-east-1'
$env:AWS_PAGER = ''
$env:AWS_CLI_FILE_ENCODING = 'UTF-8'

$LoaderRule = 'epl-load-to-rds'
$LoaderFunction = 'epl-load-to-rds'
# 9-b predict batch (exists only after deploy-app.ps1 built its zip, runbook 1-g)
$PredictRule = 'epl-predict-batch'
$PredictFunction = 'epl-predict-batch'
$ModelSources = '["model-predictions", "model-ratings", "model-simulation", "model-performance"]'
$DbInstanceId = 'epl-prematch-db'
$SessionRuleDescription = 'epl-session'

function Read-KeyValueFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { throw "$Path not found (see infra/runbook.md)" }
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $t = $line.Trim()
        if ($t -eq '' -or $t.StartsWith('#')) { continue }
        $i = $t.IndexOf('=')
        if ($i -lt 1) { continue }
        $values[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim().Trim('"')
    }
    return $values
}

function Read-EnvAws { return Read-KeyValueFile (Join-Path $RepoRoot '.env.aws') }

# Does a key=value file have a line for this key (an empty value or spaces around the key count, a # comment does not)?
# Case-insensitive like the Read-KeyValueFile hashtable.
function Test-KeyLine([string]$Text, [string]$Name) {
    return [regex]::IsMatch($Text, '(?mi)^[ \t]*' + [regex]::Escape($Name) + '[ \t]*=')
}

# Adds NAME=<32 random letters and digits> to a key=value file such as .env.aws (runbook 1-g 2, 9-b review L1). The
# value is never printed. If the file already has a NAME line (an empty one too, e.g. copied from env-aws.example) it
# changes nothing and stops: two lines would make the clipboard step and deploy-app.ps1 read different values. A file
# whose last line has no newline gets one first, so the new line does not run into the last value.
function Add-EnvSecret([string]$Path, [string]$Name) {
    if ($Name -notmatch '^[A-Z][A-Z0-9_]*$') { throw "Bad key name: $Name" }
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "$Path not found (see infra/runbook.md)" }
    $full = (Resolve-Path -LiteralPath $Path).Path
    $bytes = [IO.File]::ReadAllBytes($full)
    $text = (New-Object Text.UTF8Encoding $false).GetString($bytes).TrimStart([char]0xFEFF)
    if (Test-KeyLine $text $Name) {
        throw "$Name is already in $Path (maybe empty): nothing added. If the DB already has that value keep the line; otherwise delete the line and run this again (runbook 1-g 2)"
    }
    $newline = "`n"
    if ($text.Contains("`r`n")) { $newline = "`r`n" }
    $lead = ''
    if ($bytes.Length -gt 0 -and $bytes[$bytes.Length - 1] -ne 10) { $lead = $newline }
    $random = New-Object byte[] 24
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($random) } finally { $rng.Dispose() }
    [IO.File]::AppendAllText($full, ($lead + $Name + '=' + ([Convert]::ToBase64String($random) -replace '[+/=]', 'x') + $newline),
        (New-Object Text.UTF8Encoding $false))
    Write-Host "Added $Name to $Path (32 letters and digits, not shown)"
}

# Puts the value of NAME on the clipboard without printing it (runbook 1-g 4). Reads it with Read-KeyValueFile, the
# reader deploy-app.ps1 uses, and stops unless the file has exactly one NAME line with a value.
function Copy-EnvSecret([string]$Path, [string]$Name) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "$Path not found (see infra/runbook.md)" }
    $lines = @(Get-Content -LiteralPath $Path -Encoding UTF8 | Where-Object { Test-KeyLine $_ $Name })
    if ($lines.Count -ne 1) { throw "$Path has $($lines.Count) $Name lines, needs exactly one: nothing copied (runbook 1-g 2)" }
    $value = (Read-KeyValueFile $Path)[$Name]
    if ([string]::IsNullOrWhiteSpace($value)) { throw "$Name in $Path is empty: nothing copied (runbook 1-g 2)" }
    Set-Clipboard -Value $value
    Write-Host "Copied $Name to the clipboard (not shown). After pasting it twice: Set-Clipboard -Value ' '"
}

function Get-Required($Values, [string]$Name, [string]$File = '.env.aws') {
    if (-not $Values.ContainsKey($Name) -or [string]::IsNullOrWhiteSpace($Values[$Name])) {
        throw "Missing $Name in $File"
    }
    return $Values[$Name]
}

# Runs the AWS CLI and throws on a non-zero exit. The error names only the service and command, never the arguments
# (they can hold a password parameter).
function Invoke-Aws {
    $awsArgs = @($args)
    $out = & aws @awsArgs
    if ($LASTEXITCODE -ne 0) { throw "aws $($awsArgs[0]) $($awsArgs[1]) failed (exit $LASTEXITCODE)" }
    if ($null -eq $out) { return '' }
    return (($out | Out-String).Trim())
}

function Get-StackOutputs([string]$StackName) {
    $json = Invoke-Aws cloudformation describe-stacks --stack-name $StackName --query 'Stacks[0].Outputs' --output json
    $map = @{}
    foreach ($o in ($json | ConvertFrom-Json)) { $map[$o.OutputKey] = $o.OutputValue }
    return $map
}

# State of an EventBridge rule ('ENABLED' or 'DISABLED'), or $null when the rule does not exist (app stack not deployed).
# Any other failure (expired credentials, network) throws: reading it as "no rule" could leave the loader schedule on
# while RDS is stopped. The state comes from stdout only: a CLI warning on stderr must not become part of it.
function Get-RuleState([string]$Name) {
    $r = Invoke-AwsLookup 'ResourceNotFoundException' events describe-rule --name $Name --query State --output text
    if (-not $r.Found) { return $null }
    if (@('ENABLED', 'DISABLED') -notcontains $r.Out) { throw "aws events describe-rule returned an unexpected state" }
    return $r.Out
}

function Get-AccountId { return Invoke-Aws sts get-caller-identity --query Account --output text }

# Hides key-like values in text that is about to be printed (CLI error lines): AWS access key ids and the value after a
# name with password / secret / token / key in it, followed by '=' or ':' (also JSON: "SecretString": "..."). A quoted
# value is hidden up to its closing quote, an unquoted one up to the next , ; & } or the end of the line (spaces
# included). A safety net only: secret values are never passed as arguments of the calls whose errors are printed.
function Protect-SecretText([string]$Text) {
    $t = $Text -replace '(AKIA|ASIA)[A-Z0-9]{16}', '***'
    return ($t -replace '(?i)(\w*(?:password|secret|token|key)\w*"?)(\s*[=:]\s*)("[^"]*"|''[^'']*''|[^,;&}\r\n]+)', '$1$2***')
}

# First non-empty line, key-like values hidden, at most 200 characters (for error messages)
function Get-FirstLine([string]$Text) {
    $line = "$($Text -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 1)".Trim()
    $line = Protect-SecretText $line
    if ($line.Length -gt 200) { $line = $line.Substring(0, 200) }
    return $line
}

# Last non-empty line, the same way (hidden values, at most 200 characters)
function Get-LastLine([string]$Text) {
    $line = "$($Text -split "`n" | Where-Object { $_.Trim() } | Select-Object -Last 1)".Trim()
    $line = Protect-SecretText $line
    if ($line.Length -gt 200) { $line = $line.Substring(0, 200) }
    return $line
}

# First and last lines of an error message (9-b review L2): a predict batch failure says on its first line which step
# failed and what was saved, and ends with the exception the model raised (e.g. an AssertionError from a model check)
function Get-ErrorSummary([string]$Text) {
    $first = Get-FirstLine $Text
    $last = Get-LastLine $Text
    if ($last -eq $first) { return $first }
    return "$first ... $last"
}

# Does the Lambda function exist (epl-collect-news before deploy-app.ps1 with collect_news)? Other failures throw.
function Test-LambdaExists([string]$Name) {
    return (Invoke-AwsLookup 'ResourceNotFoundException' lambda get-function --function-name $Name --query 'Configuration.FunctionName' --output text).Found
}

# Is there an S3 object with exactly this key (not a prefix match like 'aws s3 ls')? 404 = no; 403 and others throw.
function Test-S3Key([string]$Bucket, [string]$Key) {
    return (Invoke-AwsLookup '\(404\)|Not Found|NoSuchKey' s3api head-object --bucket $Bucket --key $Key --query ContentLength --output text).Found
}

# Runs the AWS CLI and returns @{ Code; Out; Err } instead of throwing (for "does not exist" answers). stdout and
# stderr are kept apart; nothing is printed. Use only for calls without secret arguments.
function Invoke-AwsCapture {
    $awsArgs = @($args)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'  # PowerShell 5.1 turns redirected stderr into an error under 'Stop'
    try { $all = & aws @awsArgs 2>&1 } finally { $ErrorActionPreference = $previous }
    $code = $LASTEXITCODE
    $out = (@($all) | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] } | ForEach-Object { "$_" }) -join "`n"
    $err = (@($all) | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] } | ForEach-Object { "$_" }) -join "`n"
    return @{ Code = $code; Out = $out.Trim(); Err = $err.Trim() }
}

# The one place that asks AWS whether something exists (a stack, a rule, a function, a secret, an S3 key):
#   Invoke-AwsLookup <not-found pattern> <aws arguments...>
# Returns @{ Found = $true; Out = <stdout> }, or @{ Found = $false; Out = '' } when the call failed and its stderr
# matches the pattern. Any other failure (expired credentials, access denied, network) throws with the exit code and
# the first stderr line, so a broken session is never read as "not there".
# Never call aws with 2>$null for this: Windows PowerShell 5.1 under 'Stop' turns redirected native stderr into a
# terminating NativeCommandError (11-26 session-start step 5). Invoke-AwsCapture lowers the preference around the call.
# Read calls without secret arguments only: the error names the service and command, never the arguments.
function Invoke-AwsLookup {
    $notFound = [string]$args[0]
    $awsArgs = @($args | Select-Object -Skip 1)
    $r = Invoke-AwsCapture @awsArgs
    if ($r.Code -eq 0) { return @{ Found = $true; Out = $r.Out } }
    if ($notFound -and $r.Err -match $notFound) { return @{ Found = $false; Out = '' } }
    throw "aws $($awsArgs[0]) $($awsArgs[1]) failed (exit $($r.Code)): $(Get-FirstLine $r.Err)"
}

# ---------- 8-b web tier: stacks epl-asg (security groups, target group, launch template, ASG) and epl-alb ----------
$AsgStack = 'epl-asg'
$AlbStack = 'epl-alb'
$AsgName = 'epl-asg'
$AsgAutoStopAction = 'epl-asg-autostop'
$WebSecretId = 'epl/web-db'
$DashboardUrl = 'https://us-east-1.console.aws.amazon.com/cloudwatch/home?region=us-east-1#dashboards/dashboard/epl-demo'

# Stack status, or $null when the stack does not exist. Other failures throw.
function Get-StackStatus([string]$Name) {
    $r = Invoke-AwsLookup 'does not exist' cloudformation describe-stacks --stack-name $Name --query 'Stacks[0].StackStatus' --output text
    if ($r.Found) { return $r.Out }
    return $null
}

function Get-StackParameters([string]$StackName) {
    $json = Invoke-Aws cloudformation describe-stacks --stack-name $StackName --query 'Stacks[0].Parameters' --output json
    $map = @{}
    foreach ($p in ($json | ConvertFrom-Json)) { $map[$p.ParameterKey] = $p.ParameterValue }
    return $map
}

# create-stack / update-stack with the parameters in a temporary JSON file (PowerShell 5.1 strips double quotes from
# native arguments; list values such as SubnetIds hold commas). Returns $false when there is nothing to update.
# The parameters of epl-asg and epl-alb hold no secrets.
function Start-StackChange([string]$StackName, [string]$TemplatePath, [hashtable]$Parameters, [switch]$Create) {
    $file = [IO.Path]::GetTempFileName()
    try {
        $list = @($Parameters.Keys | Sort-Object | ForEach-Object { [ordered]@{ ParameterKey = $_; ParameterValue = "$($Parameters[$_])" } })
        [IO.File]::WriteAllText($file, (ConvertTo-Json -InputObject $list -Depth 3), (New-Object Text.UTF8Encoding $false))
        $verb = 'update-stack'
        if ($Create) { $verb = 'create-stack' }
        $r = Invoke-AwsCapture cloudformation $verb --stack-name $StackName --template-body "file://$TemplatePath" --parameters "file://$file"
        if ($r.Code -eq 0) { return $true }
        if (-not $Create -and $r.Err -match 'No updates are to be performed') { return $false }
        throw "aws cloudformation $verb $StackName failed (exit $($r.Code)): $(Get-FirstLine $r.Err)"
    } finally {
        Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
    }
}

# Polls until the stack is no longer *_IN_PROGRESS. Returns the final status, 'DELETED' when it is gone, or 'TIMEOUT'.
# $Progress (optional) runs on every poll, e.g. to print the instance refresh percentage.
function Wait-StackStable([string]$StackName, [int]$TimeoutMinutes = 30, [scriptblock]$Progress) {
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    while ($true) {
        $status = Get-StackStatus $StackName
        if ($null -eq $status) { return 'DELETED' }
        if ($status -notmatch '_IN_PROGRESS$') { return $status }
        if ((Get-Date) -gt $deadline) { return 'TIMEOUT' }
        if ($Progress) { & $Progress $status }
        Start-Sleep -Seconds 20
    }
}

# The reasons CloudFormation gave for failed resources (no secrets: these stacks have no secret parameters)
function Show-StackFailures([string]$StackName, [int]$Count = 5) {
    $r = Invoke-AwsCapture cloudformation describe-stack-events --stack-name $StackName --output json
    if ($r.Code -ne 0) { return }
    $events = ($r.Out | ConvertFrom-Json).StackEvents | Where-Object { $_.ResourceStatus -match 'FAILED' } | Select-Object -First $Count
    foreach ($e in $events) {
        $reason = "$($e.ResourceStatusReason)"
        if ($reason.Length -gt 200) { $reason = $reason.Substring(0, 200) }
        Write-Host "   $($e.LogicalResourceId) $($e.ResourceStatus): $reason"
    }
}

# @{ Min; Desired; Max; LaunchTemplateId; LaunchTemplateVersion (what new instances launch with);
#    Instances = @(@{ Id; State; Health; Version; Az; Protected (scale-in protection) }) }, or $null when the group does
#    not exist
function Get-AsgState {
    $json = Invoke-Aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names $AsgName --output json
    $groups = @(($json | ConvertFrom-Json).AutoScalingGroups)
    if ($groups.Count -eq 0) { return $null }
    $g = $groups[0]
    $instances = @($g.Instances | Where-Object { $_ } | ForEach-Object {
        @{ Id = $_.InstanceId; State = $_.LifecycleState; Health = $_.HealthStatus; Version = "$($_.LaunchTemplate.Version)"
           Az = $_.AvailabilityZone; Protected = [bool]$_.ProtectedFromScaleIn }
    })
    return @{ Min = [int]$g.MinSize; Desired = [int]$g.DesiredCapacity; Max = [int]$g.MaxSize
              LaunchTemplateId = "$($g.LaunchTemplate.LaunchTemplateId)"; LaunchTemplateVersion = "$($g.LaunchTemplate.Version)"
              Instances = $instances }
}

# Minimum and desired size in one call (update-auto-scaling-group: the API the session scripts used on 11-26)
function Set-AsgSize([int]$Min, [int]$Desired) {
    Invoke-Aws autoscaling update-auto-scaling-group --auto-scaling-group-name $AsgName --min-size $Min --desired-capacity $Desired | Out-Null
}

# The launch template version new instances of the group launch with (also update-auto-scaling-group)
function Set-AsgLaunchTemplateVersion([string]$TemplateId, [string]$Version) {
    Invoke-Aws autoscaling update-auto-scaling-group --auto-scaling-group-name $AsgName `
        --launch-template "LaunchTemplateId=$TemplateId,Version=$Version" | Out-Null
}

# Minimum size only: the desired size stays what it is now (a scale-out in between is kept)
function Set-AsgMin([int]$Min) {
    Invoke-Aws autoscaling update-auto-scaling-group --auto-scaling-group-name $AsgName --min-size $Min | Out-Null
}

# Scale-in protection on or off for these instances of the group. A protected instance is never chosen when the
# desired size goes down (scale-in alarm, update-auto-scaling-group); health replacement still replaces it.
function Set-AsgProtection([string[]]$Ids, [bool]$Protected) {
    $ids = @($Ids | Where-Object { $_ })
    if ($ids.Count -eq 0) { return }
    $flag = '--no-protected-from-scale-in'
    if ($Protected) { $flag = '--protected-from-scale-in' }
    Invoke-Aws autoscaling set-instance-protection --auto-scaling-group-name $AsgName --instance-ids @ids $flag | Out-Null
}

# Is autoscaling:SetInstanceProtection allowed? Asks with an instance id that is not in the group, so nothing changes:
# allowed -> ValidationError (not part of the group), not allowed -> AccessDenied. Other failures throw.
function Test-AsgProtectionAllowed {
    $r = Invoke-AwsCapture autoscaling set-instance-protection --auto-scaling-group-name $AsgName `
        --instance-ids i-0000000000000000f --protected-from-scale-in
    if ($r.Err -match 'AccessDenied|not authorized') { return $false }
    if ($r.Code -eq 0 -or $r.Err -match 'ValidationError') { return $true }
    throw "aws autoscaling set-instance-protection (permission check) failed (exit $($r.Code)): $(Get-FirstLine $r.Err)"
}

# Target id -> state (initial, healthy, unhealthy, draining, unused) of the target group
function Get-TargetStates([string]$TargetGroupArn) {
    $text = Invoke-Aws elbv2 describe-target-health --target-group-arn $TargetGroupArn `
        --query 'TargetHealthDescriptions[].[Target.Id,TargetHealth.State]' --output text
    $map = @{}
    foreach ($line in ($text -split "`r?`n")) {
        $parts = $line.Trim() -split '\s+'
        if ($parts.Count -ge 2) { $map[$parts[0]] = $parts[1] }
    }
    return $map
}

# Messages of scaling activities that failed at or after $Since (a launch that cannot start: capacity, template).
# Empty when there are none or when the call is not allowed (it only makes a failure show up sooner).
function Get-FailedLaunches([datetime]$Since) {
    $r = Invoke-AwsCapture autoscaling describe-scaling-activities --auto-scaling-group-name $AsgName --max-items 10 `
        --query 'Activities[].[StartTime,StatusCode,StatusMessage]' --output json
    if ($r.Code -ne 0 -or -not $r.Out) { return @() }
    $failed = @()
    $list = $r.Out | ConvertFrom-Json  # not @(...): PowerShell 5.1 would wrap the whole array as one item
    foreach ($a in $list) {
        if ($a.Count -ge 2 -and $a[1] -eq 'Failed' -and ([datetime]$a[0]).ToUniversalTime() -ge $Since) {
            $failed += (Get-FirstLine "$($a[2])")
        }
    }
    return $failed
}

# Clock and wait used by the instance replacement (the Pester simulator replaces both)
function Get-UtcNow { return (Get-Date).ToUniversalTime() }
function Wait-Poll([int]$Seconds) { Start-Sleep -Seconds $Seconds }

# Waits until the group has no instances at all (terminated ones leave the list). Returns $false on timeout.
function Wait-AsgEmpty([int]$TimeoutMinutes = 10) {
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    while ((Get-Date) -lt $deadline) {
        $state = Get-AsgState
        if ($null -eq $state -or $state.Instances.Count -eq 0) { return $true }
        Start-Sleep -Seconds 15
    }
    return $false
}

# Waits until at least $Count targets of the group are healthy. Returns $false on timeout.
function Wait-TargetsHealthy([string]$TargetGroupArn, [int]$Count, [int]$TimeoutMinutes = 12) {
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    while ($true) {
        $states = Invoke-Aws elbv2 describe-target-health --target-group-arn $TargetGroupArn --query 'TargetHealthDescriptions[].TargetHealth.State' --output text
        $healthy = @(($states -split '\s+') | Where-Object { $_ -eq 'healthy' }).Count
        if ($healthy -ge $Count) { return $true }
        if ((Get-Date) -gt $deadline) { return $false }
        Start-Sleep -Seconds 15
    }
}

# One-shot scheduled action that sets the group to 0 if the session ends by itself (Learner Lab stops EC2 at the end,
# and the ASG would replace the stopped instances). session-end.ps1 removes it. Run again with more minutes when the
# Learner Lab timer was extended.
function Set-AsgAutoStop([int]$Minutes = 220) {
    $at = (Get-Date).ToUniversalTime().AddMinutes($Minutes)
    Invoke-Aws autoscaling put-scheduled-update-group-action --auto-scaling-group-name $AsgName `
        --scheduled-action-name $AsgAutoStopAction --start-time $at.ToString('yyyy-MM-ddTHH:mm:ssZ') `
        --min-size 0 --desired-capacity 0 | Out-Null
    return $at.AddHours(9).ToString('HH:mm') + ' KST'
}

function Remove-AsgAutoStop {
    $n = Invoke-Aws autoscaling describe-scheduled-actions --auto-scaling-group-name $AsgName `
        --scheduled-action-names $AsgAutoStopAction --query 'length(ScheduledUpdateGroupActions)' --output text
    if ([int]$n -gt 0) {
        Invoke-Aws autoscaling delete-scheduled-action --auto-scaling-group-name $AsgName --scheduled-action-name $AsgAutoStopAction | Out-Null
        return $true
    }
    return $false
}

# ---------- deploy-asg.ps1 instance replacement (no StartInstanceRefresh: Learner Lab denied it on 11-26) ----------
# What a running replacement must remember if it is cut off (window closed, Ctrl+C, network): the min before it, the min
# it raised, the version to go back to. data/ is not committed. Restore-AsgDeploy reads it; session-start/end remove it.
$DeployStatePath = Join-Path $RepoRoot 'data\deploy-asg-state.json'

function Write-AsgDeployState($State) {
    $dir = Split-Path -Parent $DeployStatePath
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    [IO.File]::WriteAllText($DeployStatePath, (ConvertTo-Json -InputObject $State -Depth 3), (New-Object Text.UTF8Encoding $false))
}

function Read-AsgDeployState {
    if (-not (Test-Path -LiteralPath $DeployStatePath)) { return $null }
    return (Get-Content -LiteralPath $DeployStatePath -Raw -Encoding UTF8 | ConvertFrom-Json)
}

function Remove-AsgDeployState {
    if (Test-Path -LiteralPath $DeployStatePath) { Remove-Item -LiteralPath $DeployStatePath }
}

# Only update-auto-scaling-group (min, desired, launch template version), set-instance-protection and read calls
# (no terminate-instance-in-auto-scaling-group). infra/tests/infra-aws.Tests.ps1 runs it on a simulator.

function Test-AsgLive($Instance) { return "$($Instance.State)" -notmatch '^(Terminat|Detach)' }

# The old instance to remove next: one the target group does not see as healthy first (it serves nothing), then the
# AZ with the most live instances (keeps the two AZs even), then by id
function Select-AsgOldInstance($Old, $All, $Targets = @{}) {
    $perAz = @{}
    foreach ($i in @($All)) { if (Test-AsgLive $i) { $perAz["$($i.Az)"] = 1 + [int]$perAz["$($i.Az)"] } }
    return @($Old | Sort-Object @{ Expression = { [int]($Targets["$($_.Id)"] -eq 'healthy') } },
                                @{ Expression = { -[int]$perAz["$($_.Az)"] } }, @{ Expression = { $_.Id } })[0]
}

# epl-asg-autostop time (UTC), or $null when there is none
function Get-AsgAutoStopTime {
    $t = Invoke-Aws autoscaling describe-scheduled-actions --auto-scaling-group-name $AsgName `
        --scheduled-action-names $AsgAutoStopAction --query 'ScheduledUpdateGroupActions[0].StartTime' --output text
    if (-not (Test-Present $t)) { return $null }
    return ([datetime]$t).ToUniversalTime()
}

# What to run when the stack is UPDATE_ROLLBACK_FAILED (runbook 10). The script never skips resources by itself.
function Show-RollbackFailedHelp {
    Write-Host "   $AsgStack is UPDATE_ROLLBACK_FAILED. CloudFormation does not replace instances, so the running ones are untouched."
    Write-Host '   Recover (runbook 10, "UPDATE_ROLLBACK_FAILED"):'
    Write-Host "     aws cloudformation describe-stack-events --stack-name $AsgStack --max-items 20 --query `"StackEvents[].[Timestamp,LogicalResourceId,ResourceStatus,ResourceStatusReason]`" --output text"
    Write-Host "     aws cloudformation continue-update-rollback --stack-name $AsgStack --resources-to-skip AutoScalingGroup"
    Write-Host '     then the launch template check of runbook 10, and deploy-asg.ps1 again (step 7 puts the group on the stack version)'
}

# Replaces the live instances that do not run launch template version $Version (or, with -ReplaceIds, exactly those
# instances) without a gap. Scale-in protection decides which instance the group may terminate, so no reading of the
# termination policy (OldestLaunchTemplate) matters. One round:
#   1 every InService instance (the old ones and the new ones of earlier rounds) is protected from scale-in, then
#     min = desired = desired + 1. Min goes up too so that the scale-in alarm (already in ALARM at low traffic) does not
#     take the desired size back while the new instance boots
#   2 wait until an instance this round launched is healthy in the target group on -HealthyPolls polls in a row
#     (-HealthyMinutes, shorter than the group's health check grace period of 600 s so that no health replacement starts
#     meanwhile; a Failed scaling activity stops the wait at once)
#   3 every live InService instance but one old one is protected and that old one is not (an old one the target group
#     does not see as healthy first, then the AZ with the most instances, then id); then min goes back and desired goes
#     down by one in one call, from the values just read: the group can only terminate that old one. It deregisters it
#     and waits the 30-second draining; wait until it has left the target group and the group
# No new instance healthy: the protected instances are not touched. Desired goes back to the number of protected ones
# (one call with min), so the group removes only unprotected instances: this round's new ones, health replacements
# included. On every way out that is not a success, the group goes back to the old instances' launch template version
# when no new-version instance got healthy in this run.
# A round never starts when desired + 1 would pass the maximum or when epl-asg-autostop is due before the round can end.
# Returns @{ Ok; Reason; Replaced }. On the way out (finally) protection comes off and min goes back, except when it is
# cut off while a new instance is not healthy yet (error, Ctrl+C): then min stays raised and the serving instances stay
# protected, so nothing can take them, data/deploy-asg-state.json keeps the old min, and Restore-AsgDeploy (or the next
# deploy-asg.ps1) undoes it. A closed window leaves the same state without the finally.
function Invoke-AsgReplacement {
    param([string]$TargetGroupArn, [string]$Version, [string[]]$ReplaceIds = @(), [int]$HealthyMinutes = 9,
          [int]$DrainMinutes = 5, [int]$TimeoutMinutes = 30, [int]$PollSeconds = 15, [int]$HealthyPolls = 2)
    $start = Get-AsgState
    if ($null -eq $start) { return @{ Ok = $false; Reason = "group $AsgName not found"; Replaced = 0 } }
    $byId = @($ReplaceIds | Where-Object { $_ })
    $isOld = { param($i) if ($byId.Count -gt 0) { $byId -contains $i.Id } else { "$($i.Version)" -ne $Version } }
    $initialOld = @($start.Instances | Where-Object { (Test-AsgLive $_) -and (& $isOld $_) })
    if ($initialOld.Count -eq 0) { return @{ Ok = $true; Reason = 'nothing to replace'; Replaced = 0 } }
    $origMin = $start.Min
    $oldVersion = "$(($initialOld | Group-Object { "$($_.Version)" } | Sort-Object Count -Descending | Select-Object -First 1).Name)"
    $mayRevert = $byId.Count -eq 0 -and $oldVersion -and $oldVersion -ne $Version
    $deadline = (Get-UtcNow).AddMinutes($TimeoutMinutes)
    $replaced = 0
    $everHealthy = $false
    $protectedIds = @{}
    $phase = 'between'   # waiting / failing: a new instance is not healthy yet; swap: one is
    $runStarted = (Get-UtcNow).ToString('o')
    try {
        for ($round = 1; $round -le $initialOld.Count + 2; $round++) {
            $s = Get-AsgState
            $live = @($s.Instances | Where-Object { Test-AsgLive $_ })
            $old = @($live | Where-Object { & $isOld $_ })
            if ($old.Count -eq 0) { return @{ Ok = $true; Reason = 'done'; Replaced = $replaced } }
            if ((Get-UtcNow) -gt $deadline) {
                return @{ Ok = $false; Reason = "timeout ($TimeoutMinutes min) with $($old.Count) old instance(s) left"; Replaced = $replaced }
            }
            # a scale-in the protection holds back can leave desired below the live count: count the live ones
            $d = [Math]::Max($s.Desired, $live.Count)
            if ($d + 1 -gt $s.Max) {
                return @{ Ok = $false; Reason = "the group is at its maximum ($d of $($s.Max)): no room for a new instance first; run again after scale-in"; Replaced = $replaced }
            }
            $stopAt = Get-AsgAutoStopTime
            if ($stopAt -and $stopAt -lt (Get-UtcNow).AddMinutes($HealthyMinutes + $DrainMinutes + 2)) {
                return @{ Ok = $false; Reason = "$AsgAutoStopAction sets the group to 0 at $($stopAt.AddHours(9).ToString('HH:mm')) KST, before this round can end: extend it (. .\infra\aws\common.ps1; Set-AsgAutoStop <minutes>) and run again"; Replaced = $replaced }
            }
            # 1 the serving instances are protected, then one more instance
            $serving = @($live | Where-Object { $_.State -eq 'InService' } | ForEach-Object { $_.Id })
            Set-AsgProtection $serving $true
            foreach ($id in $serving) { $protectedIds[$id] = $true }
            $before = @{}
            foreach ($i in $s.Instances) { $before[$i.Id] = $true }
            Write-AsgDeployState ([ordered]@{ group = $AsgName; origMin = $origMin; raisedMin = $d + 1; startedAt = $runStarted
                revertVersion = $(if ($mayRevert -and -not $everHealthy) { $oldVersion } else { '' }); protected = @($protectedIds.Keys) })
            $roundStart = Get-UtcNow
            Write-Host "   $(Get-Date -Format HH:mm:ss) round $($round): min/desired $($d + 1), protected $($serving -join ', '), old $(($old | ForEach-Object { "$($_.Id) (v$($_.Version))" }) -join ', ')"
            $phase = 'waiting'
            Set-AsgSize ($d + 1) ($d + 1)
            # 2 wait for a new instance that is healthy on $HealthyPolls polls in a row
            $roundDeadline = $roundStart.AddMinutes($HealthyMinutes)
            if ($roundDeadline -gt $deadline) { $roundDeadline = $deadline }
            $healthy = $null
            $why = $null
            $shown = ''
            $streak = @{}
            while ($true) {
                Wait-Poll $PollSeconds
                $now = Get-AsgState
                $targets = Get-TargetStates $TargetGroupArn
                $new = @($now.Instances | Where-Object {
                    -not $before[$_.Id] -and (Test-AsgLive $_) -and ($byId.Count -gt 0 -or "$($_.Version)" -eq $Version) })
                foreach ($n in $new) {
                    if ($targets[$n.Id] -eq 'healthy') { $streak[$n.Id] = 1 + [int]$streak[$n.Id] } else { $streak[$n.Id] = 0 }
                }
                $healthy = @($new | Where-Object { [int]$streak[$_.Id] -ge $HealthyPolls })[0]
                if ($healthy) { break }
                $failedLaunches = @(Get-FailedLaunches $roundStart)
                if ($failedLaunches.Count -gt 0) { $why = "launch failed: $($failedLaunches[0])"; break }
                if ((Get-UtcNow) -gt $roundDeadline) {
                    if ($roundDeadline -eq $deadline) {
                        $why = "timeout ($TimeoutMinutes min) while waiting for a new instance"
                    } else {
                        $why = "no new instance became healthy within $HealthyMinutes min (boot log: aws ec2 get-console-output --instance-id <id> --latest --output text)"
                    }
                    break
                }
                $line = ($new | ForEach-Object { "$($_.Id) $($_.State)/$(if ($targets[$_.Id]) { $targets[$_.Id] } else { 'not registered' })" }) -join ', '
                if (-not $line) { $line = 'waiting for the launch' }
                if ($line -ne $shown) { Write-Host "   $(Get-Date -Format HH:mm:ss) new: $line"; $shown = $line }
            }
            if (-not $healthy) {
                # the protected (serving) instances stay; desired back to their number removes only unprotected ones
                $phase = 'failing'
                Write-Warning "Round $round failed: $why. The protected (serving) instances are not touched"
                $cur = Get-AsgState
                $keep = [Math]::Max($origMin, @($cur.Instances | Where-Object { (Test-AsgLive $_) -and $_.Protected }).Count)
                Set-AsgSize $origMin $keep
                $cleanDeadline = (Get-UtcNow).AddMinutes($DrainMinutes)
                while (@((Get-AsgState).Instances | Where-Object { (Test-AsgLive $_) -and -not $_.Protected }).Count -gt 0) {
                    if ((Get-UtcNow) -gt $cleanDeadline) {
                        Write-Warning "This round's new instance(s) are still leaving after $DrainMinutes min (the group terminates them; nothing to do)"
                        break
                    }
                    Wait-Poll $PollSeconds
                }
                $phase = 'between'
                return @{ Ok = $false; Reason = $why; Replaced = $replaced }
            }
            $everHealthy = $true
            $phase = 'swap'
            # 3 only one old instance stays unprotected, then desired - 1
            $cur = Get-AsgState
            $targets = Get-TargetStates $TargetGroupArn
            $liveNow = @($cur.Instances | Where-Object { Test-AsgLive $_ })
            $oldNow = @($liveNow | Where-Object { & $isOld $_ })
            if ($oldNow.Count -eq 0) { continue }
            $victim = Select-AsgOldInstance $oldNow $liveNow $targets
            $keepIds = @($liveNow | Where-Object { $_.Id -ne $victim.Id -and $_.State -eq 'InService' -and -not $_.Protected } | ForEach-Object { $_.Id })
            Set-AsgProtection $keepIds $true
            foreach ($id in $keepIds) { $protectedIds[$id] = $true }
            Set-AsgProtection @($victim.Id) $false
            $cur = Get-AsgState
            # one less than the live count; a lower desired the protection held back (scale-in alarm) already takes it
            $liveCount = @($cur.Instances | Where-Object { Test-AsgLive $_ }).Count
            $desiredAfter = [Math]::Max($origMin, [Math]::Min($cur.Desired, $liveCount - 1))
            Write-Host "   $(Get-Date -Format HH:mm:ss) $($healthy.Id) healthy; removing $($victim.Id) ($($victim.Az), v$($victim.Version)) after draining (min $origMin, desired $desiredAfter)"
            Set-AsgSize $origMin $desiredAfter
            $drainDeadline = (Get-UtcNow).AddMinutes($DrainMinutes)
            if ($drainDeadline -gt $deadline) { $drainDeadline = $deadline }
            $left = $false
            while ($true) {
                Wait-Poll $PollSeconds
                $targets = Get-TargetStates $TargetGroupArn
                $now = Get-AsgState
                $ids = @($now.Instances | ForEach-Object { $_.Id })
                if (-not $targets.ContainsKey($victim.Id) -and $ids -notcontains $victim.Id) { $left = $true; break }
                $victimNow = @($now.Instances | Where-Object { $_.Id -eq $victim.Id })[0]
                $liveCount = @($now.Instances | Where-Object { Test-AsgLive $_ }).Count
                if ($victimNow -and (Test-AsgLive $victimNow) -and $liveCount -le $desiredAfter) {
                    # the group took another unprotected instance (one that was not in service yet) instead
                    Write-Warning "The group removed another instance instead of $($victim.Id); the next round tries again"
                    break
                }
                if ((Get-UtcNow) -gt $drainDeadline) {
                    return @{ Ok = $false; Reason = "$($victim.Id) did not leave in time (draining or terminating; it still goes)"; Replaced = $replaced }
                }
            }
            if ($left) {
                $replaced++
                Write-Host "   $(Get-Date -Format HH:mm:ss) $($victim.Id) gone ($replaced replaced)"
            }
            $phase = 'between'
        }
        return @{ Ok = $false; Reason = "stopped after $($initialOld.Count + 2) rounds"; Replaced = $replaced }
    } finally {
        # never let an error here hide the one that brought us here
        try {
            $s = Get-AsgState
            if ($mayRevert -and -not $everHealthy -and $s -and $s.LaunchTemplateVersion -ne $oldVersion) {
                Set-AsgLaunchTemplateVersion $s.LaunchTemplateId $oldVersion
                Write-Host "   group back on launch template version $oldVersion (what the old instances run; the new version never got healthy)"
            }
            if ($phase -eq 'waiting' -or $phase -eq 'failing') {
                # cut off before a new instance was healthy: lowering min now would let the scale-in alarm act while
                # the serving instances are the only healthy ones. Leave it all for Restore-AsgDeploy
                Write-Warning "Stopped before a new instance was healthy: min stays $($s.Min) and the serving instance(s) stay protected (nothing can take them). Undo it with: . .\infra\aws\common.ps1; Restore-AsgDeploy   (deploy-asg.ps1 does that first when run again)"
            } else {
                $still = @($s.Instances | Where-Object { $_.Protected -and $protectedIds[$_.Id] -and (Test-AsgLive $_) } | ForEach-Object { $_.Id })
                if ($still.Count -gt 0) { Set-AsgProtection $still $false }
                if ($s -and $s.Min -gt $origMin) { Set-AsgMin $origMin }
                Remove-AsgDeployState
            }
        } catch {
            Write-Warning "Cleanup after the replacement failed ($(Get-FirstLine "$_")). Undo it with: . .\infra\aws\common.ps1; Restore-AsgDeploy   (min before the deploy: $origMin)"
        }
    }
}

# session-start.ps1 / session-end.ps1 first: scale-in protection that a cut-off deploy left (see Restore-AsgDeploy)
# keeps instances through any lower desired size, 0 included. Takes it off and removes data/deploy-asg-state.json (the
# session scripts set min and desired themselves). $true when nothing is protected afterwards; when it cannot take it
# off, a loud warning with the command to run by hand (and $false), never an error that stops the session script.
function Clear-AsgProtection {
    Remove-AsgDeployState
    $s = Get-AsgState
    if ($null -eq $s) { return $true }
    $ids = @($s.Instances | Where-Object { (Test-AsgLive $_) -and $_.Protected } | ForEach-Object { $_.Id })
    if ($ids.Count -eq 0) { return $true }
    try {
        Set-AsgProtection $ids $false
        Write-Host "   scale-in protection taken off $($ids -join ', ') (left by an interrupted deploy-asg.ps1)"
        return $true
    } catch {
        Write-Warning ("!!! $AsgName instance(s) $($ids -join ', ') are still protected from scale-in ($(Get-FirstLine "$_")): " +
            "a lower desired size, 0 included, does NOT remove them. By hand: aws autoscaling set-instance-protection " +
            "--auto-scaling-group-name $AsgName --instance-ids $($ids -join ' ') --no-protected-from-scale-in")
        return $false
    }
}

# Undoes what a cut-off replacement left (deploy-asg.ps1 runs it first; it also works by hand): the protected instances
# stay and serve, the unprotected ones the replacement launched leave (desired back to the protected count), protection
# comes off, min goes back to the value before the deploy and the group to the old launch template version when the new
# one never got healthy (both from data/deploy-asg-state.json, used only when its raised min is the group's min now and
# it is less than 12 hours old). Returns $true when there was something to undo.
function Restore-AsgDeploy([int]$WaitMinutes = 10, [int]$PollSeconds = 15) {
    $state = Read-AsgDeployState
    $s = Get-AsgState
    if ($null -eq $s) { Remove-AsgDeployState; return $false }
    $protected = @($s.Instances | Where-Object { (Test-AsgLive $_) -and $_.Protected })
    if ($protected.Count -eq 0 -and $null -eq $state) { return $false }
    Write-Host "   undoing an interrupted replacement: protected $(@($protected | ForEach-Object { $_.Id }) -join ', '), min $($s.Min), desired $($s.Desired)"
    $origMin = $s.Min
    if ($state) {
        $age = ((Get-UtcNow) - [datetime]::Parse("$($state.startedAt)", $null, [Globalization.DateTimeStyles]::RoundtripKind)).TotalHours
        if ("$($state.group)" -ne $AsgName -or [int]$state.raisedMin -ne $s.Min -or $age -gt 12) {
            Write-Warning "$DeployStatePath does not fit the group now (min $($s.Min), raised $($state.raisedMin), $([int]$age) h old): min and version stay as they are"
            $state = $null
        } else {
            $origMin = [int]$state.origMin
            if ("$($state.revertVersion)" -and $s.LaunchTemplateVersion -ne "$($state.revertVersion)") {
                Set-AsgLaunchTemplateVersion $s.LaunchTemplateId "$($state.revertVersion)"
                Write-Host "   group back on launch template version $($state.revertVersion)"
            }
        }
    }
    if ($protected.Count -gt 0) {
        $keep = [Math]::Max($origMin, $protected.Count)
        if (@($s.Instances | Where-Object { (Test-AsgLive $_) -and -not $_.Protected }).Count -gt 0 -or $s.Desired -ne $keep) {
            Set-AsgSize $origMin $keep
            $until = (Get-UtcNow).AddMinutes($WaitMinutes)
            while (@((Get-AsgState).Instances | Where-Object { (Test-AsgLive $_) -and -not $_.Protected }).Count -gt 0) {
                if ((Get-UtcNow) -gt $until) { Write-Warning "Unprotected instance(s) still leaving after $WaitMinutes min"; break }
                Wait-Poll $PollSeconds
            }
        }
        Set-AsgProtection @($protected | ForEach-Object { $_.Id }) $false
    }
    if ((Get-AsgState).Min -gt $origMin) { Set-AsgMin $origMin }
    Remove-AsgDeployState
    Write-Host "   done: min $origMin, protection off"
    return $true
}

# deploy-asg.ps1 step 1: what must hold before anything changes (no secret, upload or stack update yet). With instances
# running: epl-alb is there (the replacement reads the target group health) and epl-asg-autostop is not due within the
# deploy (15 min stack + -TimeoutMinutes + 5); rolling also needs scale-in protection to be allowed (asked without
# changing anything) and room for one more instance. Throws with what to do; changes nothing.
function Assert-AsgDeployReady([string]$Strategy = 'rolling', [int]$TimeoutMinutes = 30) {
    $s = Get-AsgState
    if ($null -eq $s) { return }
    $running = @($s.Instances | Where-Object { Test-AsgLive $_ }).Count
    if ($running -eq 0) { return }
    if (-not (Get-StackStatus $AlbStack)) {
        throw "$running instance(s) run but $AlbStack is missing: the replacement needs the target group health. Run session-start.ps1 -Web asg or set the group to 0 first"
    }
    $minutes = 15 + $TimeoutMinutes + 5
    $stopAt = Get-AsgAutoStopTime
    if ($stopAt -and $stopAt -lt (Get-UtcNow).AddMinutes($minutes)) {
        throw "$AsgAutoStopAction sets the group to 0 at $($stopAt.AddHours(9).ToString('HH:mm')) KST, within this deploy (up to $minutes min). Nothing was changed. Extend it first: . .\infra\aws\common.ps1; Set-AsgAutoStop <minutes>"
    }
    if ($Strategy -eq 'recreate') { return }
    if (-not (Test-AsgProtectionAllowed)) {
        throw "autoscaling:SetInstanceProtection is not allowed in this session, and the zero-downtime replacement needs it. Nothing was changed. Deploy while $AsgName is at 0 (between sessions), or with -Strategy recreate (3-5 min outage), runbook 10"
    }
    $d = [Math]::Max($s.Desired, $running)
    if ($d + 1 -gt $s.Max) {
        throw "$AsgName is at its maximum ($d of $($s.Max)): no room for a new instance first. Nothing was changed; run again after scale-in"
    }
}

# deploy-asg.ps1 steps 5-8 (a function so that infra/tests/infra-aws.Tests.ps1 runs them on the simulator):
#   5 stack update (a new launch template version only), 6 a failed update, 7 the group on the stack's version and the
#   replacement, 8 checks. Returns the launch template version the group is on.
function Invoke-AsgDeploy {
    param([string]$StackStatus, [string]$TemplatePath, [hashtable]$Parameters, [string]$Strategy = 'rolling',
          [switch]$ReplaceInstances, [int]$TimeoutMinutes = 30)
    # 5 stack update: the launch template version only (CloudFormation replaces no instance, asg.yaml)
    $before = Get-AsgState
    $running = 0
    if ($before) { $running = @($before.Instances | Where-Object { Test-AsgLive $_ }).Count }
    # (epl-alb present, epl-asg-autostop, protection allowed, room for one more: Assert-AsgDeployReady in step 1)
    if ($Strategy -eq 'recreate' -and $running -gt 0) {
        Write-Host "5. recreate: group to 0 at $(Get-Date -Format HH:mm:ss) (outage starts)"
        Set-AsgSize 0 0
        if (-not (Wait-AsgEmpty 10)) { throw 'Instances did not terminate within 10 minutes' }
    }
    $progress = { param($status) Write-Host "   $(Get-Date -Format HH:mm:ss) $status" }
    if (-not $StackStatus) {
        Write-Host "5. Creating $AsgStack (no instances yet)"
        Start-StackChange $AsgStack $TemplatePath $Parameters -Create | Out-Null
        $final = Wait-StackStable $AsgStack 15 $progress
    } else {
        Write-Host "5. Updating $AsgStack (launch template version only; step 7 replaces the instances)"
        if (Start-StackChange $AsgStack $TemplatePath $Parameters) {
            $final = Wait-StackStable $AsgStack 15 $progress
            if ($final -eq 'TIMEOUT') {
                Write-Warning 'No result after 15 minutes: cancelling (CloudFormation rolls back)'
                Invoke-Aws cloudformation cancel-update-stack --stack-name $AsgStack | Out-Null
                $final = Wait-StackStable $AsgStack 30 $progress
            }
        } else {
            $final = 'UNCHANGED'
            Write-Host '   nothing to update (same jar, files and settings)'
        }
    }

    # 6 stack result. A failed update or its rollback replaces no instance (there is no instance refresh in the
    #   template), but a rollback can reset MinSize to the template's 0 (IgnoreUnmodifiedGroupSizeProperties does not
    #   apply to rollbacks) and an UPDATE_ROLLBACK_FAILED can leave the group on the new launch template version: both
    #   go back to what they were before
    $ok = @('CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UNCHANGED') -contains $final
    if (-not $ok) {
        $after = Get-AsgState
        if ($before -and $after -and ($after.Min -ne $before.Min -or $after.Desired -ne $before.Desired)) {
            Set-AsgSize $before.Min $before.Desired
            Write-Host "6. Group size put back to min $($before.Min) / desired $($before.Desired)"
        }
        if ($before -and $after -and $after.LaunchTemplateVersion -ne $before.LaunchTemplateVersion) {
            Set-AsgLaunchTemplateVersion $after.LaunchTemplateId $before.LaunchTemplateVersion
            Write-Host "6. Group back on launch template version $($before.LaunchTemplateVersion) (it was moved to $($after.LaunchTemplateVersion))"
        }
        Show-StackFailures $AsgStack
        if ($final -eq 'UPDATE_ROLLBACK_FAILED') {
            Show-RollbackFailedHelp
            throw "$AsgStack is UPDATE_ROLLBACK_FAILED (the running instances were not touched)"
        }
        if ($final -eq 'UPDATE_ROLLBACK_COMPLETE') {
            throw 'Stack update failed and was rolled back. No instance was replaced: they run the previous version'
        }
        throw "$AsgStack ended as $final"
    }

    # 7 the group on the stack's launch template version (also fixes a group left on another version, e.g. after
    #   continue-update-rollback --resources-to-skip AutoScalingGroup on 11-26), sizes back after recreate (only then: a
    #   rolling update leaves the sizes alone, and a scale-out meanwhile must stay), then the replacement
    $asgOut = Get-StackOutputs $AsgStack
    $target = $asgOut['LaunchTemplateVersion']
    $state = Get-AsgState
    if ($state.LaunchTemplateVersion -ne $target) {
        Write-Host "7. The group launched version $($state.LaunchTemplateVersion); setting it to the stack's version $target"
        Set-AsgLaunchTemplateVersion $asgOut['LaunchTemplateId'] $target
    }
    if ($Strategy -eq 'recreate' -and $before -and ($state.Min -ne $before.Min -or $state.Desired -ne $before.Desired)) {
        Set-AsgSize $before.Min $before.Desired
        Write-Host "7. Group size put back to min $($before.Min) / desired $($before.Desired)"
    }
    $live = @((Get-AsgState).Instances | Where-Object { Test-AsgLive $_ })
    if ($live.Count -eq 0) {
        Write-Host "7. 0 instances: nothing to replace; the next session-start.ps1 -Web asg launches version $target"
    } else {
        $ids = @()
        $what = "the instance(s) not on version $target"
        if ($ReplaceInstances -and $Strategy -ne 'recreate') {
            $ids = @($live | ForEach-Object { $_.Id })
            $what = "all $($live.Count) instance(s) (-ReplaceInstances)"
        }
        Write-Host "7. Replacing $what at $(Get-Date -Format HH:mm:ss): a new one first, the old one leaves after draining"
        $r = Invoke-AsgReplacement -TargetGroupArn $asgOut['TargetGroupArn'] -Version $target -ReplaceIds $ids -TimeoutMinutes $TimeoutMinutes
        if (-not $r.Ok) {
            throw "Replacement stopped after $($r.Replaced) replaced: $($r.Reason). Instances that were not replaced keep serving. Run deploy-asg.ps1 again to go on (same jar: only the replacement runs)"
        }
        Write-Host "   $($r.Replaced) instance(s) replaced"
    }

    # 8 checks against the group's desired size now (a scale-in or scale-out during the deploy is not a failure)
    $want = 0
    $now = Get-AsgState
    if ($now) { $want = $now.Desired }
    if ($want -gt 0) {
        if (-not (Wait-TargetsHealthy $asgOut['TargetGroupArn'] $want 15)) { throw "Fewer than $want healthy targets after 15 minutes" }
        $state = Get-AsgState
        $old = @($state.Instances | Where-Object { (Test-AsgLive $_) -and $_.Version -ne $target })
        if ($old.Count -gt 0) { Write-Warning "$($old.Count) instance(s) still on an older launch template version" }
        $dns = (Get-StackOutputs $AlbStack)['DnsName']
        $code = (Invoke-WebRequest -Uri "http://$dns/actuator/health/readiness" -UseBasicParsing -TimeoutSec 10).StatusCode
        Write-Host "8. $want healthy target(s), ALB readiness $code. http://$dns"
        if ($Strategy -eq 'recreate') { Write-Host "   outage ended by $(Get-Date -Format HH:mm:ss)" }
    } else {
        Write-Host '8. No instances running: the next session-start -Web asg launches this version'
    }
    return $target
}

# ---------- deploy-asg.ps1 pieces without AWS calls (infra/tests/infra-aws.Tests.ps1) ----------

function Get-Sha256Hex([string]$Path) { return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLower() }

# artifacts/web/<name>-<first 12 hex of sha256>.<extension>. The same bytes always get the same key.
function Get-ArtifactKey([string]$Name, [string]$Sha256, [string]$Extension) {
    if ($Sha256 -notmatch '^[0-9a-f]{64}$') { throw "Not a sha256: $Sha256" }
    return "artifacts/web/$Name-$($Sha256.Substring(0, 12)).$Extension"
}

# Flyway migration file names inside a Spring Boot jar, in version order (V10 after V9)
function Get-JarMigrations([string]$JarPath) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($JarPath)
    try {
        $names = @($zip.Entries | ForEach-Object { $_.FullName } |
            Where-Object { $_ -match '^BOOT-INF/classes/db/migration/(V\d+__[^/]+\.sql)$' } |
            ForEach-Object { $_.Substring('BOOT-INF/classes/db/migration/'.Length) })
    } finally {
        $zip.Dispose()
    }
    return @($names | Sort-Object { [int]($_ -replace '^V(\d+)__.*$', '$1') })
}

# Migrations in $New that $Old does not have
function Compare-Migrations([string[]]$Old, [string[]]$New) {
    return @($New | Where-Object { @($Old) -notcontains $_ })
}

function Test-NoCarriageReturn([string]$Path) {
    return -not ([IO.File]::ReadAllBytes($Path) -contains 13)
}

# Parameters of stack epl-asg. Only names, keys, sha256 values and settings: the password stays in Secrets Manager.
function New-AsgStackParameters($Base, [string]$VpcId, [string]$ImageId, $Artifacts, [string]$ModelVersion,
                                [string]$InstanceType, [int]$JavaMaxRamPercentage) {
    return @{
        VpcId = $VpcId; SubnetIds = $Base['SubnetIds']; RdsSecurityGroupId = $Base['RdsSecurityGroupId']
        BucketName = $Base['BucketName']; DbEndpoint = $Base['DbEndpoint']; DbSecretId = $WebSecretId
        ImageId = $ImageId; InstanceType = $InstanceType; JavaMaxRamPercentage = $JavaMaxRamPercentage
        PredictionModelVersion = $ModelVersion
        JarKey = $Artifacts.Jar.Key; JarSha256 = $Artifacts.Jar.Sha
        BootstrapKey = $Artifacts.Bootstrap.Key; BootstrapSha256 = $Artifacts.Bootstrap.Sha
        UnitKey = $Artifacts.Unit.Key; UnitSha256 = $Artifacts.Unit.Sha
        CaKey = $Artifacts.Ca.Key; CaSha256 = $Artifacts.Ca.Sha
    }
}

# ---------- billed leftovers (session-end.ps1, check-leftovers.ps1) ----------

# Reads what can still cost money while the lab is off. Read-only calls.
function Get-LeftoverData {
    $lbs = Invoke-Aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName' --output text
    $running = Invoke-Aws ec2 describe-instances --filters 'Name=instance-state-name,Values=pending,running,stopping,shutting-down' `
        --query 'Reservations[].Instances[].[InstanceId,State.Name]' --output text
    $publicIps = Invoke-Aws ec2 describe-network-interfaces --query 'NetworkInterfaces[?Association.PublicIp!=null].[NetworkInterfaceId,InterfaceType]' --output text
    $eips = Invoke-Aws ec2 describe-addresses --query 'Addresses[].PublicIp' --output text
    $nats = Invoke-Aws ec2 describe-nat-gateways --filter 'Name=state,Values=pending,available' --query 'NatGateways[].NatGatewayId' --output text
    $volumes = Invoke-Aws ec2 describe-volumes --filters 'Name=status,Values=available' --query 'Volumes[].VolumeId' --output text
    $rds = Invoke-Aws rds describe-db-instances --db-instance-identifier $DbInstanceId --query 'DBInstances[0].DBInstanceStatus' --output text
    $asg = Get-AsgState
    return @{
        LoadBalancers = $lbs; AlbStack = (Get-StackStatus $AlbStack); RunningInstances = $running; PublicIps = $publicIps
        ElasticIps = $eips; NatGateways = $nats; FreeVolumes = $volumes; RdsStatus = $rds
        AsgDesired = $(if ($asg) { $asg.Desired } else { 0 }); AsgInstances = $(if ($asg) { $asg.Instances.Count } else { 0 })
    }
}

function Test-Present($Text) { return -not [string]::IsNullOrWhiteSpace("$Text") -and "$Text".Trim() -ne 'None' }

# Turns Get-LeftoverData output into findings @{ Item; Detail; Fix }. Empty when nothing is left.
function Get-LeftoverFindings($Data) {
    $findings = @()
    if (Test-Present $Data.LoadBalancers) {
        $findings += @{ Item = 'load balancer'; Detail = "$($Data.LoadBalancers)"; Fix = "aws cloudformation delete-stack --stack-name $AlbStack" }
    }
    if ($Data.AlbStack) {
        $findings += @{ Item = "stack $AlbStack"; Detail = "$($Data.AlbStack)"; Fix = "aws cloudformation delete-stack --stack-name $AlbStack" }
    }
    if ($Data.AsgDesired -gt 0 -or $Data.AsgInstances -gt 0) {
        $findings += @{ Item = "ASG $AsgName"; Detail = "desired $($Data.AsgDesired), instances $($Data.AsgInstances)"
            Fix = "aws autoscaling update-auto-scaling-group --auto-scaling-group-name $AsgName --min-size 0 --desired-capacity 0" }
    }
    if (Test-Present $Data.RunningInstances) {
        $findings += @{ Item = 'EC2 not stopped'; Detail = (("$($Data.RunningInstances)" -split "`r?`n") -join '; ')
            Fix = 'stop it (spare epl-web: aws ec2 stop-instances) or set the ASG to 0' }
    }
    if (Test-Present $Data.PublicIps) {
        $findings += @{ Item = 'public IPv4 in use'; Detail = (("$($Data.PublicIps)" -split "`r?`n") -join '; ')
            Fix = 'it goes away with the instance / ALB that holds it' }
    }
    if (Test-Present $Data.ElasticIps) {
        $findings += @{ Item = 'elastic IP'; Detail = "$($Data.ElasticIps)"; Fix = 'release it in the EC2 console after checking what it is' }
    }
    if (Test-Present $Data.NatGateways) {
        $findings += @{ Item = 'NAT gateway'; Detail = "$($Data.NatGateways)"; Fix = 'delete it in the VPC console (this project never makes one)' }
    }
    if (Test-Present $Data.FreeVolumes) {
        $findings += @{ Item = 'unattached EBS volume'; Detail = "$($Data.FreeVolumes)"; Fix = 'check it in the EC2 console, then delete it' }
    }
    if (@('stopped', 'stopping') -notcontains "$($Data.RdsStatus)".Trim()) {
        $findings += @{ Item = 'RDS not stopped'; Detail = "$($Data.RdsStatus)"; Fix = "aws rds stop-db-instance --db-instance-identifier $DbInstanceId" }
    }
    return $findings
}

# Prints the result. $true when nothing billed by the hour is left (RDS storage, S3 and the secret are daily costs).
function Test-BilledLeftovers {
    $findings = @(Get-LeftoverFindings (Get-LeftoverData))
    if ($findings.Count -eq 0) {
        Write-Host '   No ALB, ASG instance, running EC2, public IPv4, elastic IP, NAT gateway or free EBS volume left; RDS stopping/stopped'
        return $true
    }
    foreach ($f in $findings) {
        Write-Warning "Left: $($f.Item) ($($f.Detail)). Fix: $($f.Fix)"
    }
    return $false
}

# Synchronous Lambda invoke. Returns @{ FunctionError; Body }. Payload goes through a temp file (PowerShell 5.1 strips
# double quotes from native arguments).
function Invoke-Fn([string]$Name, [string]$PayloadJson) {
    $in = [IO.Path]::GetTempFileName()
    $out = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($in, $PayloadJson, (New-Object Text.UTF8Encoding $false))
        $meta = Invoke-Aws lambda invoke --function-name $Name --payload "fileb://$in" --cli-read-timeout 900 `
            --query '{fe: FunctionError, code: StatusCode}' --output json $out | ConvertFrom-Json
        $raw = Get-Content -LiteralPath $out -Raw -Encoding UTF8
        $body = $null
        if ($raw) { $body = $raw | ConvertFrom-Json }
        return @{ FunctionError = $meta.fe; Body = $body }
    } finally {
        Remove-Item -LiteralPath $in, $out -ErrorAction SilentlyContinue
    }
}

# True when the aws CLI error text says the function is busy: its reserved concurrency (1 for epl-collect-news,
# 7-1 review M6) is taken by a run that has not finished. The CLI has already retried the throttle by then.
function Test-LambdaThrottled([string]$ErrText) {
    return ($ErrText -match 'TooManyRequestsException|Rate Exceeded')
}

# Like Invoke-Fn, but a throttled call (the function is already running) returns @{ Busy = $true } instead of throwing.
# Other failures throw with the first 200 characters of the CLI error (the payload is in a file, never in the text).
function Invoke-FnUnlessBusy([string]$Name, [string]$PayloadJson) {
    $in = [IO.Path]::GetTempFileName()
    $out = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($in, $PayloadJson, (New-Object Text.UTF8Encoding $false))
        $r = Invoke-AwsCapture lambda invoke --function-name $Name --payload "fileb://$in" --cli-read-timeout 900 `
            --query '{fe: FunctionError, code: StatusCode}' --output json $out
        if ($r.Code -ne 0) {
            if (Test-LambdaThrottled $r.Err) { return @{ Busy = $true } }
            $err = "$($r.Err)"
            if ($err.Length -gt 200) { $err = $err.Substring(0, 200) }
            throw "aws lambda invoke $Name failed (exit $($r.Code)): $err"
        }
        $meta = $r.Out | ConvertFrom-Json
        $raw = Get-Content -LiteralPath $out -Raw -Encoding UTF8
        $body = $null
        if ($raw) { $body = $raw | ConvertFrom-Json }
        return @{ Busy = $false; FunctionError = $meta.fe; Body = $body }
    } finally {
        Remove-Item -LiteralPath $in, $out -ErrorAction SilentlyContinue
    }
}
