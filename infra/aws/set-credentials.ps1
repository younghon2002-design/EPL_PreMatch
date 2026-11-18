# Learner Lab credentials -> ~/.aws/credentials [default] (infra/runbook.md section 0). ASCII only (PowerShell 5.1).
# 1. Learner Lab > AWS Details > AWS CLI > Show, copy the whole block.  2. .\infra\aws\set-credentials.ps1
# The text is trimmed, a missing or different [section] header becomes [default], and exactly one each of
# aws_access_key_id / aws_secret_access_key / aws_session_token must be there. Errors name line numbers only, never the
# line (it may be a secret). Other profiles in the file are kept. The new file is checked with sts get-caller-identity
# before it replaces the old one; key values are never printed. The clipboard is cleared at the end (-KeepClipboard
# keeps it); Windows clipboard history (Win+V) or cloud sync may still hold a copy.
param(
    [string]$FromFile,                                               # read the block from a file instead (tests)
    [string]$CredentialsPath = (Join-Path $HOME '.aws\credentials'),
    [switch]$SkipCheck,                                              # no sts call (tests)
    [switch]$KeepClipboard
)
$ErrorActionPreference = 'Stop'
$env:AWS_DEFAULT_REGION = 'us-east-1'
$env:AWS_PAGER = ''
$Required = @('aws_access_key_id', 'aws_secret_access_key', 'aws_session_token')
$EnvOverrides = @('AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN', 'AWS_PROFILE')

function Get-BlockText {
    if ($FromFile) { return [IO.File]::ReadAllText($FromFile) }
    $text = Get-Clipboard -Raw
    if ($null -eq $text) {
        throw 'The clipboard holds no text. Copy the AWS CLI block from Learner Lab (AWS Details > AWS CLI > Show) and run again'
    }
    return [string]$text
}

# Returns the [default] section lines. Line numbers in errors are the line numbers of the pasted text.
function ConvertTo-DefaultSection([string]$Text) {
    $raw = @($Text -split "`r?`n")
    $entries = @()
    for ($i = 0; $i -lt $raw.Count; $i++) {
        $line = $raw[$i].Trim()
        if ($line -eq '') { continue }
        foreach ($ch in $line.ToCharArray()) {
            if ([int]$ch -lt 32 -or [int]$ch -gt 126) { throw "Line $($i + 1) has a character outside ASCII; copy the block again" }
        }
        $entries += , @(($i + 1), $line)
    }
    if ($entries.Count -eq 0) { throw 'No credentials text; copy the AWS CLI block from Learner Lab and run again' }
    if ($entries[0][1] -match '^\[.*\]$') { $entries = @($entries | Select-Object -Skip 1) }
    $values = @{}
    foreach ($entry in $entries) {
        $number = $entry[0]
        if ($entry[1] -notmatch '^([A-Za-z_]+)\s*=\s*(\S+)$') { throw "Line $number is not name=value" }
        $name = $Matches[1].ToLowerInvariant()
        $value = $Matches[2]
        if ($Required -notcontains $name) { throw "Line $number is not one of $($Required -join ', ')" }
        if ($values.ContainsKey($name)) { throw "Line $number repeats $name" }
        $values[$name] = $value
    }
    foreach ($name in $Required) {
        if (-not $values.ContainsKey($name)) { throw "Missing $name; copy the whole AWS CLI block and run again" }
    }
    return @('[default]') + @($Required | ForEach-Object { "$_=$($values[$_])" })
}

# The new file text: the new [default] first, then every other profile of the existing file unchanged.
function Merge-Credentials([string]$Path, [string[]]$Default) {
    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($l in $Default) { $lines.Add($l) }
    if (Test-Path -LiteralPath $Path) {
        $others = New-Object System.Collections.Generic.List[string]
        $keep = $false  # lines before the first header belong to no profile
        foreach ($line in [IO.File]::ReadAllLines($Path)) {
            if ($line.Trim() -match '^\[(.+)\]$') { $keep = $Matches[1].Trim() -ne 'default' }
            if ($keep) { $others.Add($line) }
        }
        foreach ($l in $others) {
            foreach ($ch in $l.ToCharArray()) {
                if ([int]$ch -gt 126) { throw "$Path has a non-ASCII character in another profile; fix it first" }
            }
        }
        if ($others.Count) {
            $lines.Add('')
            foreach ($l in $others) { $lines.Add($l) }
        }
    }
    return (($lines -join "`n").TrimEnd() + "`n")
}

$tmp = $null
try {
    $content = Merge-Credentials $CredentialsPath (ConvertTo-DefaultSection (Get-BlockText))
    $dir = Split-Path -Parent $CredentialsPath
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    $tmp = Join-Path $dir ('credentials.tmp-' + [guid]::NewGuid().ToString('N'))
    [IO.File]::WriteAllText($tmp, $content, [Text.Encoding]::ASCII)

    $account = $null
    if (-not $SkipCheck) {
        # Check the NEW file only: environment credentials would win over the file and hide a broken paste
        $saved = @{}
        foreach ($n in $EnvOverrides + 'AWS_SHARED_CREDENTIALS_FILE') { $saved[$n] = [Environment]::GetEnvironmentVariable($n, 'Process') }
        try {
            foreach ($n in $EnvOverrides) { Remove-Item "env:$n" -ErrorAction SilentlyContinue }
            $env:AWS_SHARED_CREDENTIALS_FILE = $tmp
            $account = (& aws sts get-caller-identity --query Account --output text | Out-String).Trim()
            $code = $LASTEXITCODE
        } finally {
            foreach ($n in $saved.Keys) {
                if ($null -eq $saved[$n]) { Remove-Item "env:$n" -ErrorAction SilentlyContinue } else { Set-Item "env:$n" $saved[$n] }
            }
        }
        if ($code -ne 0 -or $account -notmatch '^\d{12}$') {
            throw "sts get-caller-identity failed with the new credentials (exit $code); $CredentialsPath was not changed. Copy the block again (the lab session may have ended)"
        }
    }
    [IO.File]::Copy($tmp, $CredentialsPath, $true)
    if ($account) {
        Write-Host "Credentials written to $CredentialsPath [default]; account ...$($account.Substring(8))"
    } else {
        Write-Host "Credentials written to $CredentialsPath [default] (not checked)"
    }
} finally {
    if ($tmp -and (Test-Path -LiteralPath $tmp)) { Remove-Item -LiteralPath $tmp -Force }
    if (-not $FromFile -and -not $KeepClipboard) { Set-Clipboard -Value ' ' }
}
