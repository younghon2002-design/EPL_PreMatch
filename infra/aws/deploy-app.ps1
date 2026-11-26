# Builds the Lambda zips, uploads them to s3://<bucket>/artifacts/ and creates or updates stack epl-app.
# infra/runbook.md section 1. Reads RDS_LOADER_PASSWORD (and ALARM_EMAIL) from .env.aws; with -ApiKeySource env also
# FOOTBALL_DATA_TOKEN, APIFOOTBALL_KEY and GEMINI_API_KEY from .env (runbook section 7: fallback when Secrets Manager
# fails). -GeminiModel sets collect_news GEMINI_MODEL (template default gemini-3.5-flash-lite). Prints no secrets.
# -NewsThumbnails off: news loads write no picture and clear the stored ones (load_to_rds NEWS_THUMBNAILS, runbook 1-d);
# on turns them back on. Left out, the stack keeps its current value (cloudformation deploy reuses parameters not given).
param(
    [ValidateSet('secrets', 'env')][string]$ApiKeySource = 'secrets',
    [string]$GeminiModel,
    [ValidateSet('on', 'off')][string]$NewsThumbnails,
    [switch]$SkipBuild,
    [switch]$BundleBoto3,
    [string]$StackName = 'epl-app',
    [string]$BaseStack = 'epl-base'
)
. (Join-Path $PSScriptRoot 'common.ps1')

$cfg = Read-EnvAws
$loaderPassword = Get-Required $cfg 'RDS_LOADER_PASSWORD'
$base = Get-StackOutputs $BaseStack
$bucket = $base['BucketName']
$account = Get-AccountId

$python = Join-Path $RepoRoot 'lambdas\.venv\Scripts\python.exe'
$buildDir = Join-Path $RepoRoot 'lambdas\build\lambda'
if (-not $SkipBuild) {
    $buildArgs = @((Join-Path $RepoRoot 'lambdas\build_zips.py'))
    if ($BundleBoto3) { $buildArgs += '--bundle-boto3' }
    & $python @buildArgs
    if ($LASTEXITCODE -ne 0) { throw 'build_zips.py failed' }
}
$manifest = Get-Content -LiteralPath (Join-Path $buildDir 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json

$paramNames = [ordered]@{
    collect_football_data    = 'CodeKeyCollectFootballData'
    collect_fpl              = 'CodeKeyCollectFpl'
    collect_football_data_uk = 'CodeKeyCollectFootballDataUk'
    collect_fpl_history      = 'CodeKeyCollectFplHistory'
    collect_match_stats      = 'CodeKeyCollectMatchStats'
    collect_lineups          = 'CodeKeyCollectLineups'
    collect_news             = 'CodeKeyCollectNews'
    load_to_rds              = 'CodeKeyLoadToRds'
}
$overrides = @()
foreach ($fn in $paramNames.Keys) {
    $info = $manifest.functions.$fn
    if (-not $info) { throw "manifest.json has no $fn; build all functions" }
    $key = "artifacts/$fn-$($info.sha256.Substring(0, 12)).zip"
    if (-not (Test-S3Key $bucket $key)) {
        Invoke-Aws s3 cp (Join-Path $buildDir $info.zip) "s3://$bucket/$key" --only-show-errors | Out-Null
        Write-Host "uploaded $key"
    } else {
        Write-Host "unchanged $key"
    }
    $overrides += "$($paramNames[$fn])=$key"
}

# Keep the loader schedule as it is now (session-start.ps1 / session-end.ps1 switch it); new stacks start DISABLED
# Get-RuleState throws on errors other than "not found", so a credentials problem stops here instead of deploying DISABLED
$loaderState = Get-RuleState $LoaderRule
if ($null -eq $loaderState) { $loaderState = 'DISABLED' }

$overrides += @(
    "LabRoleArn=arn:aws:iam::${account}:role/LabRole", "BucketName=$bucket", "SubnetIds=$($base['SubnetIds'])",
    "LoaderSecurityGroupId=$($base['LoaderSecurityGroupId'])", "DbEndpoint=$($base['DbEndpoint'])",
    "DbPassword=$loaderPassword", "ApiKeySource=$ApiKeySource", "LoaderScheduleState=$loaderState")
if ($cfg.ContainsKey('ALARM_EMAIL') -and $cfg['ALARM_EMAIL']) { $overrides += "AlarmEmail=$($cfg['ALARM_EMAIL'])" }
if ($ApiKeySource -eq 'env') {
    $dotenv = Read-KeyValueFile (Join-Path $RepoRoot '.env')
    $overrides += "FootballDataToken=$(Get-Required $dotenv 'FOOTBALL_DATA_TOKEN' '.env')"
    $overrides += "ApiFootballKey=$(Get-Required $dotenv 'APIFOOTBALL_KEY' '.env')"
    $overrides += "GeminiApiKey=$(Get-Required $dotenv 'GEMINI_API_KEY' '.env')"
}
if ($GeminiModel) { $overrides += "GeminiModel=$GeminiModel" }
if ($NewsThumbnails) { $overrides += "NewsThumbnails=$NewsThumbnails" }

Write-Host "Deploying $StackName (API keys from $ApiKeySource, loader schedule $loaderState$(if ($NewsThumbnails) { ", news thumbnails $NewsThumbnails" }))..."
Invoke-Aws cloudformation deploy --stack-name $StackName --template-file (Join-Path $PSScriptRoot 'app.yaml') `
    --no-fail-on-empty-changeset --parameter-overrides @overrides | Out-Null
Write-Host 'Done. First check: aws lambda invoke the loader with {"source": "__probe__"} (lambdas/README.md, boto3 version)'
