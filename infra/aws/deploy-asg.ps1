# Deploys the web tier (stack epl-asg): jar -> S3 -> launch template version -> instance replacement. ASCII only.
# infra/runbook.md 1-c (first time) and 10 'web deploy and migrations'. Prints no secrets.
#   1 epl-base outputs, default VPC, current epl-asg parameters (if the stack exists). UPDATE_ROLLBACK_FAILED stops
#   2 secret epl/web-db {"username", "password"} from .env.aws RDS_MASTER_PASSWORD: created when missing, replaced only
#     with -UpdateDbSecret. The value goes through a temporary file that is deleted at once; never printed
#   3 bootJar (frontend included) unless -SkipBuild / -JarKey; jar, web-bootstrap.sh, epl-app.service and the RDS CA
#     bundle are uploaded under artifacts/web/<name>-<sha12> (same bytes = same key, skipped when present)
#   4 new Flyway migrations compared with the jar the stack runs now: stops unless -AllowMigration (runbook)
#   5 stack update: a new launch template version only. No instance refresh (Learner Lab denied
#     autoscaling:StartInstanceRefresh on 11-26), so CloudFormation replaces nothing and its rollback only moves the
#     version back. Timeout 15 min -> cancel. -Strategy recreate: the group goes to 0 first (outage, times printed),
#     for breaking migrations only
#   6 a failed update: sizes back, the failure reasons, recovery commands for UPDATE_ROLLBACK_FAILED; exit 1
#   7 the group on the stack's version, then the replacement (Invoke-AsgReplacement in common.ps1): per old instance a
#     new one first, the old one leaves after the new one is healthy in the target group and after draining. No new
#     instance healthy: the old ones stay, the group goes back to their version, exit 1. 0 instances: nothing to do
#     -ReplaceInstances: replace every instance even on the same version (zero-downtime test, new epl/web-db secret)
#   8 healthy targets, versions, ALB readiness
# Roll back to an earlier jar: -JarKey artifacts/web/app-<sha12>.jar (must still be in S3; artifacts/ expire in 30 days)
param(
    [switch]$SkipBuild,
    [string]$JarKey,
    [string]$PredictionModelVersion,      # required on the first deploy (the value of the spare epl-web env file)
    [ValidateSet('t3.micro', 't3.small')][string]$InstanceType,
    [int]$JavaMaxRamPercentage,            # 25-75; default: the stack value, else 50
    [switch]$AllowMigration,
    [ValidateSet('rolling', 'recreate')][string]$Strategy = 'rolling',
    [switch]$UpdateAmi,
    [switch]$UpdateDbSecret,
    [switch]$ReplaceInstances,
    [int]$TimeoutMinutes = 30,             # the whole replacement (step 7)
    [string]$BaseStack = 'epl-base'
)
. (Join-Path $PSScriptRoot 'common.ps1')
$started = Get-Date
if ($JavaMaxRamPercentage -and ($JavaMaxRamPercentage -lt 25 -or $JavaMaxRamPercentage -gt 75)) { throw '-JavaMaxRamPercentage must be 25-75' }

# 1
$cfg = Read-EnvAws
$base = Get-StackOutputs $BaseStack
$baseParams = Get-StackParameters $BaseStack
$bucket = $base['BucketName']
$vpc = Invoke-Aws ec2 describe-vpcs --filters 'Name=isDefault,Values=true' --query 'Vpcs[0].VpcId' --output text
$stackStatus = Get-StackStatus $AsgStack
$current = @{}
if ($stackStatus) {
    if ($stackStatus -match '_IN_PROGRESS$') { throw "$AsgStack is $stackStatus; wait for it to finish" }
    if ($stackStatus -eq 'ROLLBACK_COMPLETE') { throw "$AsgStack failed on create (ROLLBACK_COMPLETE): aws cloudformation delete-stack --stack-name $AsgStack, then run this again" }
    if ($stackStatus -eq 'UPDATE_ROLLBACK_FAILED') { Show-RollbackFailedHelp; throw "$AsgStack is UPDATE_ROLLBACK_FAILED: recover it first (runbook 10)" }
    $current = Get-StackParameters $AsgStack
}
Write-Host "1. $AsgStack is $(if ($stackStatus) { $stackStatus } else { 'not deployed yet' })"

# 2
$secretExists = (Invoke-AwsLookup 'ResourceNotFoundException' secretsmanager describe-secret --secret-id $WebSecretId --query Name --output text).Found
if (-not $secretExists -or $UpdateDbSecret) {
    $tmp = [IO.Path]::GetTempFileName()
    try {
        $value = [ordered]@{ username = $baseParams['DbMasterUsername']; password = (Get-Required $cfg 'RDS_MASTER_PASSWORD') }
        [IO.File]::WriteAllText($tmp, (ConvertTo-Json -InputObject $value -Compress), (New-Object Text.UTF8Encoding $false))
        if ($secretExists) {
            Invoke-Aws secretsmanager put-secret-value --secret-id $WebSecretId --secret-string "file://$tmp" | Out-Null
            Write-Host "2. Secret $WebSecretId replaced (from .env.aws)"
        } else {
            Invoke-Aws secretsmanager create-secret --name $WebSecretId --description 'epl-asg web servers: RDS master user (deploy-asg.ps1)' `
                --secret-string "file://$tmp" | Out-Null
            Write-Host "2. Secret $WebSecretId created (from .env.aws)"
        }
    } finally {
        Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "2. Secret $WebSecretId exists (unchanged; -UpdateDbSecret replaces it)"
}

# 3
function Send-Artifact([string]$Path, [string]$Key) {
    if (-not (Test-S3Key $bucket $Key)) {
        Invoke-Aws s3 cp $Path "s3://$bucket/$Key" --only-show-errors | Out-Null
        Write-Host "   uploaded $Key"
    } else {
        Write-Host "   unchanged $Key"
    }
}
function Read-S3Json([string]$Key) {
    $tmp = [IO.Path]::GetTempFileName()
    try {
        # $null only when the object is not there (30-day expiry); other failures throw
        $r = Invoke-AwsLookup '\(404\)|does not exist|NoSuchKey' s3 cp "s3://$bucket/$Key" $tmp --only-show-errors
        if (-not $r.Found) { return $null }
        return (Get-Content -LiteralPath $tmp -Raw -Encoding UTF8 | ConvertFrom-Json)
    } finally {
        Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
    }
}

Write-Host '3. Artifacts'
$artifacts = @{}
if ($JarKey) {
    if ($JarKey -notmatch '^artifacts/web/app-[0-9a-f]{12}\.jar$') { throw "-JarKey must look like artifacts/web/app-<sha12>.jar" }
    $manifest = Read-S3Json ($JarKey -replace '\.jar$', '.json')
    if (-not $manifest) { throw "$JarKey has no manifest in S3 (expired after 30 days, or never deployed)" }
    $artifacts.Jar = @{ Key = $JarKey; Sha = $manifest.jarSha256 }
    $newMigrations = @($manifest.migrations)
    Write-Host "   jar $JarKey (from S3, commit $($manifest.commit))"
} else {
    $jar = Join-Path $RepoRoot 'backend\build\libs\app.jar'
    if (-not $SkipBuild) {
        & (Join-Path $RepoRoot 'backend\gradlew.bat') -p (Join-Path $RepoRoot 'backend') bootJar
        if ($LASTEXITCODE -ne 0) { throw 'bootJar failed' }
    }
    if (-not (Test-Path -LiteralPath $jar)) { throw "$jar not found (run without -SkipBuild)" }
    $jarSha = Get-Sha256Hex $jar
    $artifacts.Jar = @{ Key = (Get-ArtifactKey 'app' $jarSha 'jar'); Sha = $jarSha }
    $newMigrations = Get-JarMigrations $jar
    $commit = (& git -C $RepoRoot rev-parse --short=12 HEAD).Trim()
    $dirty = [bool](& git -C $RepoRoot status --porcelain -- backend frontend)
    $manifestPath = Join-Path $env:TEMP "epl-app-$($jarSha.Substring(0, 12)).json"
    $manifestBody = [ordered]@{ jarSha256 = $jarSha; commit = $commit; dirty = $dirty; builtAt = (Get-Date).ToUniversalTime().ToString('o'); migrations = @($newMigrations) }
    [IO.File]::WriteAllText($manifestPath, (ConvertTo-Json -InputObject $manifestBody -Depth 3), (New-Object Text.UTF8Encoding $false))
    try {
        Send-Artifact $jar $artifacts.Jar.Key
        Send-Artifact $manifestPath ($artifacts.Jar.Key -replace '\.jar$', '.json')
    } finally {
        Remove-Item -LiteralPath $manifestPath -ErrorAction SilentlyContinue
    }
    if ($dirty) { Write-Warning "backend/ or frontend/ has uncommitted changes; the manifest says commit $commit + local changes" }
}
$files = [ordered]@{
    Bootstrap = @{ Path = (Join-Path $PSScriptRoot 'web-bootstrap.sh'); Name = 'web-bootstrap'; Ext = 'sh' }
    Unit      = @{ Path = (Join-Path $RepoRoot 'infra\epl-app.service'); Name = 'epl-app'; Ext = 'service' }
    Ca        = @{ Path = (Join-Path $RepoRoot 'infra\certs\global-bundle.pem'); Name = 'global-bundle'; Ext = 'pem' }
}
foreach ($name in $files.Keys) {
    $f = $files[$name]
    if (-not (Test-Path -LiteralPath $f.Path)) { throw "$($f.Path) not found (runbook section 0)" }
    if ($f.Ext -ne 'pem' -and -not (Test-NoCarriageReturn $f.Path)) { throw "$($f.Path) has CR line endings (bash/systemd need LF)" }
    if ($f.Ext -eq 'pem') {
        $text = [IO.File]::ReadAllText($f.Path)
        if ($text -notmatch 'BEGIN CERTIFICATE' -or $text -match 'PRIVATE KEY') { throw "$($f.Path) is not a certificate bundle" }
    }
    $sha = Get-Sha256Hex $f.Path
    $artifacts[$name] = @{ Key = (Get-ArtifactKey $f.Name $sha $f.Ext); Sha = $sha }
    Send-Artifact $f.Path $artifacts[$name].Key
}

# 4
Write-Host "4. Flyway migrations in the jar: $(@($newMigrations).Count) (last $(@($newMigrations)[-1]))"
if ($current.ContainsKey('JarKey')) {
    $oldManifest = Read-S3Json ($current['JarKey'] -replace '\.jar$', '.json')
    if (-not $oldManifest) {
        if (-not $AllowMigration) { throw "The running jar's manifest is gone (30-day expiry): compare flyway_schema_history yourself, then run with -AllowMigration" }
        Write-Warning 'Running jar manifest not found; -AllowMigration given'
    } else {
        $added = @(Compare-Migrations @($oldManifest.migrations) $newMigrations)
        if ($added.Count -gt 0) {
            Write-Host "   new: $($added -join ', ')"
            if (-not $AllowMigration) {
                throw 'New migrations: add-only -> -AllowMigration (rolling); rename/drop -> split it, or -AllowMigration -Strategy recreate (runbook)'
            }
        }
    }
} else {
    Write-Host '   first deploy: the instances apply whatever the DB lacks (the spare epl-web already applied its jar)'
}

# parameters
$imageId = $current['ImageId']
if (-not $imageId -or $UpdateAmi) {
    $imageId = Invoke-Aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 --query Parameter.Value --output text
    Write-Host "   AMI $imageId (Amazon Linux 2023, pinned in the stack)"
}
$model = $PredictionModelVersion
if (-not $model) { $model = $current['PredictionModelVersion'] }
if (-not $model) { throw 'First deploy: pass -PredictionModelVersion (the spare epl-web value, runbook 1-c)' }
$type = $InstanceType
if (-not $type) { $type = $current['InstanceType'] }
if (-not $type) { $type = 't3.micro' }
$ram = $JavaMaxRamPercentage
if ($ram -eq 0 -and $current['JavaMaxRamPercentage']) { $ram = [int]$current['JavaMaxRamPercentage'] }
if ($ram -eq 0) { $ram = 50 }
$params = New-AsgStackParameters $base $vpc $imageId $artifacts $model $type $ram

# 5 stack update: the launch template version only (CloudFormation replaces no instance, asg.yaml)
$before = Get-AsgState
$running = 0
if ($before) { $running = @($before.Instances | Where-Object { Test-AsgLive $_ }).Count }
if ($running -gt 0 -and -not (Get-StackStatus $AlbStack)) {
    throw "$running instance(s) run but $AlbStack is missing: the replacement needs the target group health. Run session-start.ps1 -Web asg or set the group to 0 first"
}
if ($running -gt 0) {
    $stopAt = Get-AsgAutoStopTime
    if ($stopAt -and $stopAt -lt (Get-UtcNow).AddMinutes($TimeoutMinutes + 15)) {
        Write-Warning "$AsgAutoStopAction sets the group to 0 at $($stopAt.AddHours(9).ToString('HH:mm')) KST, inside this deploy. Extend it first: . .\infra\aws\common.ps1; Set-AsgAutoStop <minutes>"
    }
}
if ($Strategy -eq 'recreate' -and $running -gt 0) {
    Write-Host "5. recreate: group to 0 at $(Get-Date -Format HH:mm:ss) (outage starts)"
    Set-AsgSize 0 0
    if (-not (Wait-AsgEmpty 10)) { throw 'Instances did not terminate within 10 minutes' }
}
$template = Join-Path $PSScriptRoot 'asg.yaml'
$progress = { param($status) Write-Host "   $(Get-Date -Format HH:mm:ss) $status" }
if (-not $stackStatus) {
    Write-Host "5. Creating $AsgStack (no instances yet)"
    Start-StackChange $AsgStack $template $params -Create | Out-Null
    $final = Wait-StackStable $AsgStack 15 $progress
} else {
    Write-Host "5. Updating $AsgStack (launch template version only; step 7 replaces the instances)"
    if (Start-StackChange $AsgStack $template $params) {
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

# 6 stack result. A failed update or its rollback never touches the instances (no replacement in the template)
$ok = @('CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UNCHANGED') -contains $final
if (-not $ok) {
    $after = Get-AsgState
    if ($before -and $after -and ($after.Min -ne $before.Min -or $after.Desired -ne $before.Desired)) {
        Set-AsgSize $before.Min $before.Desired
        Write-Host "6. Group size put back to min $($before.Min) / desired $($before.Desired)"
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
#   continue-update-rollback --resources-to-skip AutoScalingGroup on 11-26), sizes back (recreate), then the replacement
$asgOut = Get-StackOutputs $AsgStack
$target = $asgOut['LaunchTemplateVersion']
$state = Get-AsgState
if ($state.LaunchTemplateVersion -ne $target) {
    Write-Host "7. The group launched version $($state.LaunchTemplateVersion); setting it to the stack's version $target"
    Set-AsgLaunchTemplateVersion $asgOut['LaunchTemplateId'] $target
}
if ($before -and ($state.Min -ne $before.Min -or $state.Desired -ne $before.Desired)) {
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

# 8 checks
$want = 0
if ($before) { $want = $before.Desired }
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
Write-Host "Done in $([int]((Get-Date) - $started).TotalMinutes) min: $($artifacts.Jar.Key), launch template version $target"
if ($current.ContainsKey('JarKey') -and $current['JarKey'] -ne $artifacts.Jar.Key) {
    Write-Host "Roll back with: .\infra\aws\deploy-asg.ps1 -JarKey $($current['JarKey'])"
}
