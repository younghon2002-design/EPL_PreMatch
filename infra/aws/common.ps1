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
# while RDS is stopped.
function Get-RuleState([string]$Name) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'  # PowerShell 5.1 turns redirected stderr into an error under 'Stop'
    try { $out = & aws events describe-rule --name $Name --query State --output text 2>&1 } finally {
        $ErrorActionPreference = $previous
    }
    $code = $LASTEXITCODE
    $text = (@($out) | ForEach-Object { "$_" }) -join "`n"
    if ($code -eq 0) {
        # stdout only: a CLI warning on stderr must not become part of the state
        $state = ((@($out) | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] } |
            ForEach-Object { "$_" }) -join "`n").Trim()
        if (@('ENABLED', 'DISABLED') -notcontains $state) { throw "aws events describe-rule returned an unexpected state" }
        return $state
    }
    if ($text -match 'ResourceNotFoundException') { return $null }
    $first = ($text -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 1)
    throw "aws events describe-rule failed (exit $code): $first"
}

function Get-AccountId { return Invoke-Aws sts get-caller-identity --query Account --output text }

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
