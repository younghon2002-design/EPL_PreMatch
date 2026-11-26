# Deploys the web tier (stack epl-asg): jar -> S3 -> launch template version -> instance replacement. ASCII only.
# infra/runbook.md 1-c (first time) and 10 'web deploy and migrations'. Prints no secrets.
#   1 epl-base outputs, default VPC, current epl-asg parameters (if the stack exists). UPDATE_ROLLBACK_FAILED stops.
#     What an interrupted replacement left is undone first (Restore-AsgDeploy: protection, raised min, version). Then,
#     before anything changes, with instances running: epl-alb there, epl-asg-autostop not due within the deploy, and
#     for rolling scale-in protection allowed and room for one more instance (Assert-AsgDeployReady); else exit 1
#   2 secret epl/web-db {"username", "password"} from .env.aws RDS_MASTER_PASSWORD: created when missing, replaced only
#     with -UpdateDbSecret. The value goes through a temporary file that is deleted at once; never printed
#   3 bootJar (frontend included) unless -SkipBuild / -JarKey; jar, web-bootstrap.sh, epl-app.service and the RDS CA
#     bundle are uploaded under artifacts/web/<name>-<sha12> (same bytes = same key, skipped when present)
#   4 new Flyway migrations compared with the jar the stack runs now: stops unless -AllowMigration (runbook)
#   5 stack update: a new launch template version only. No instance refresh (Learner Lab denied
#     autoscaling:StartInstanceRefresh on 11-26), so CloudFormation replaces nothing and its rollback only moves the
#     version back. Timeout 15 min -> cancel. -Strategy recreate: the group goes to 0 first (outage, times printed),
#     for breaking migrations only
#   6 a failed update: sizes and launch template version back, the failure reasons, recovery commands for
#     UPDATE_ROLLBACK_FAILED; exit 1
#   7 the group on the stack's version (sizes back only after recreate), then the replacement (Invoke-AsgReplacement in
#     common.ps1): the serving instances are protected from scale-in, per old instance a new one first, the old one
#     leaves after the new one is healthy in the target group and after draining. No new instance healthy: the old ones
#     stay, the group goes back to their version, exit 1. 0 instances: nothing to do
#     -ReplaceInstances: replace every instance even on the same version (zero-downtime test, new epl/web-db secret)
#   8 healthy targets (the group's desired size then), versions, ALB readiness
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
if ($stackStatus -and (Restore-AsgDeploy)) { Write-Host '1. What an interrupted replacement left was undone (above)' }
if ($stackStatus) { Assert-AsgDeployReady -Strategy $Strategy -TimeoutMinutes $TimeoutMinutes }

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

# 5-8 stack update, a failed update, the group on the stack's version and the replacement, checks (common.ps1)
$target = Invoke-AsgDeploy -StackStatus $stackStatus -TemplatePath (Join-Path $PSScriptRoot 'asg.yaml') -Parameters $params `
    -Strategy $Strategy -ReplaceInstances:$ReplaceInstances -TimeoutMinutes $TimeoutMinutes
Write-Host "Done in $([int]((Get-Date) - $started).TotalMinutes) min: $($artifacts.Jar.Key), launch template version $target"
if ($current.ContainsKey('JarKey') -and $current['JarKey'] -ne $artifacts.Jar.Key) {
    Write-Host "Roll back with: .\infra\aws\deploy-asg.ps1 -JarKey $($current['JarKey'])"
}
