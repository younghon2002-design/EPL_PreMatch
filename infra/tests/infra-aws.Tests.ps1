# Pester 3.4 (built into Windows PowerShell 5.1): Invoke-Pester infra\tests
# No AWS calls: only the script files and the helpers in infra/aws/common.ps1 that take plain input.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$awsDir = Join-Path (Split-Path -Parent $here) 'aws'
. (Join-Path $awsDir 'common.ps1')
$ErrorActionPreference = 'Continue'

Describe 'infra/aws scripts' {
    $scripts = Get-ChildItem -LiteralPath $awsDir -Filter *.ps1
    It 'has the scripts' { $scripts.Count | Should BeGreaterThan 5 }
    foreach ($s in $scripts) {
        It "$($s.Name) parses" {
            $tokens = $null; $errors = $null
            [System.Management.Automation.Language.Parser]::ParseFile($s.FullName, [ref]$tokens, [ref]$errors) | Out-Null
            @($errors).Count | Should Be 0
        }
        It "$($s.Name) is ASCII (Windows PowerShell 5.1 reads BOM-less files as ANSI)" {
            @([IO.File]::ReadAllBytes($s.FullName) | Where-Object { $_ -gt 127 }).Count | Should Be 0
        }
    }
}

Describe 'session order (no web server boots without the DB)' {
    $start = Get-Content -LiteralPath (Join-Path $awsDir 'session-start.ps1') -Raw
    $end = Get-Content -LiteralPath (Join-Path $awsDir 'session-end.ps1') -Raw
    It 'session-start scales epl-asg up only after RDS is available' {
        $start.IndexOf('wait db-instance-available') | Should BeGreaterThan 0
        $start.IndexOf('Set-AsgSize $MinSize') | Should BeGreaterThan $start.IndexOf('wait db-instance-available')
        $start.IndexOf('Set-AsgAutoStop') | Should BeGreaterThan $start.IndexOf('Set-AsgSize $MinSize')
    }
    It 'session-start starts the ALB before waiting for RDS (it builds meanwhile)' {
        $start.IndexOf('Start-StackChange $AlbStack') | Should BeLessThan $start.IndexOf('wait db-instance-available')
    }
    It 'session-end empties epl-asg and deletes epl-alb before stopping RDS' {
        $stopDb = $end.IndexOf('stop-db-instance')
        $end.IndexOf('Set-AsgSize 0 0') | Should BeLessThan $stopDb
        $end.IndexOf('Wait-AsgEmpty') | Should BeLessThan $stopDb
        $end.IndexOf('delete-stack --stack-name $AlbStack') | Should BeLessThan $stopDb
        $end.IndexOf('Remove-AsgAutoStop') | Should BeLessThan $stopDb
    }
    It 'session-end ends with the leftover check and fails when something is left' {
        $end.IndexOf('Test-BilledLeftovers') | Should BeGreaterThan $end.IndexOf('wait instance-stopped')
        $end | Should Match 'if \(-not \$clean\) \{ exit 1 \}'
    }
}

Describe 'Get-ArtifactKey' {
    $sha = '0123456789abcdef' * 4
    It 'uses the first 12 hex characters' { Get-ArtifactKey 'app' $sha 'jar' | Should Be 'artifacts/web/app-0123456789ab.jar' }
    It 'matches the key pattern of asg.yaml' { Get-ArtifactKey 'web-bootstrap' $sha 'sh' | Should Match '^artifacts/web/[A-Za-z0-9._-]+$' }
    It 'refuses something that is not a sha256' { { Get-ArtifactKey 'app' 'abc' 'jar' } | Should Throw }
}

Describe 'Get-JarMigrations and Compare-Migrations' {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $jar = Join-Path $env:TEMP "epl-pester-$([guid]::NewGuid()).jar"
    $zip = [IO.Compression.ZipFile]::Open($jar, 'Create')
    try {
        foreach ($name in 'BOOT-INF/classes/db/migration/V10__ten.sql', 'BOOT-INF/classes/db/migration/V2__two.sql',
                          'BOOT-INF/classes/db/migration/V1__init.sql', 'BOOT-INF/classes/application.properties',
                          'BOOT-INF/classes/static/V3__not_a_migration.sql') {
            $zip.CreateEntry($name) | Out-Null
        }
    } finally { $zip.Dispose() }
    $found = Get-JarMigrations $jar
    Remove-Item -LiteralPath $jar

    It 'lists only db/migration files, in version order' {
        ($found -join ',') | Should Be 'V1__init.sql,V2__two.sql,V10__ten.sql'
    }
    It 'finds the new ones' {
        (Compare-Migrations @('V1__init.sql', 'V2__two.sql') $found) -join ',' | Should Be 'V10__ten.sql'
    }
    It 'finds none when nothing was added' {
        @(Compare-Migrations $found $found).Count | Should Be 0
    }
}

Describe 'Test-LambdaThrottled (7-1 review M6: epl-collect-news has reserved concurrency 1)' {
    $throttled = 'An error occurred (TooManyRequestsException) when calling the Invoke operation (reached max retries: 2): Rate Exceeded.'
    It 'sees a throttled invoke' { Test-LambdaThrottled $throttled | Should Be $true }
    It 'sees the short form' { Test-LambdaThrottled 'Rate Exceeded.' | Should Be $true }
    It 'does not take other errors for busy' {
        Test-LambdaThrottled 'An error occurred (ResourceNotFoundException) when calling the Invoke operation' | Should Be $false
        Test-LambdaThrottled 'Unable to locate credentials' | Should Be $false
        Test-LambdaThrottled '' | Should Be $false
    }
}

Describe 'session-start news step' {
    $start = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'session-start.ps1')
    It 'calls epl-collect-news through Invoke-FnUnlessBusy and goes on when it is busy' {
        $start | Should Match "Invoke-FnUnlessBusy 'epl-collect-news'"
        $start | Should Match 'skipped: already running'
        $start | Should Not Match "Invoke-Fn 'epl-collect-news'"
    }
}

Describe 'Invoke-AwsLookup (the one place that asks whether something exists)' {
    $missing = 'An error occurred (ResourceNotFoundException) when calling the GetFunction operation: Function not found: x'
    It 'returns stdout when the call works' {
        Mock Invoke-AwsCapture { @{ Code = 0; Out = 'epl-collect-news'; Err = '' } }
        $r = Invoke-AwsLookup 'ResourceNotFoundException' lambda get-function --function-name epl-collect-news
        $r.Found | Should Be $true
        $r.Out | Should Be 'epl-collect-news'
    }
    It 'passes the aws arguments on without the pattern' {
        Mock Invoke-AwsCapture { @{ Code = 0; Out = ($args -join '|'); Err = '' } }
        (Invoke-AwsLookup 'x' events describe-rule --name 'a b').Out | Should Be 'events|describe-rule|--name|a b'
    }
    It 'reads a matching error as not found' {
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = $missing } }
        (Invoke-AwsLookup 'ResourceNotFoundException' lambda get-function --function-name x).Found | Should Be $false
    }
    It 'throws on any other failure, naming only the service and command' {
        Mock Invoke-AwsCapture { @{ Code = 255; Out = ''; Err = 'An error occurred (ExpiredTokenException) when calling the GetFunction operation: expired' } }
        { Invoke-AwsLookup 'ResourceNotFoundException' lambda get-function --function-name secret-arg } |
            Should Throw 'aws lambda get-function failed (exit 255): An error occurred (ExpiredTokenException)'
        try { Invoke-AwsLookup 'ResourceNotFoundException' lambda get-function --function-name secret-arg } catch { $m = "$_" }
        $m | Should Not Match 'secret-arg'
    }
    It 'Get-StackStatus: status, or $null when the stack does not exist' {
        Mock Invoke-AwsCapture { @{ Code = 0; Out = 'UPDATE_ROLLBACK_COMPLETE'; Err = '' } }
        Get-StackStatus 'epl-asg' | Should Be 'UPDATE_ROLLBACK_COMPLETE'
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'An error occurred (ValidationError) when calling the DescribeStacks operation: Stack with id epl-alb does not exist' } }
        Get-StackStatus 'epl-alb' | Should Be $null
    }
    It 'Get-RuleState: state, $null when missing, throws on a strange answer' {
        Mock Invoke-AwsCapture { @{ Code = 0; Out = 'DISABLED'; Err = 'some CLI warning' } }
        Get-RuleState 'epl-load-to-rds' | Should Be 'DISABLED'
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'An error occurred (ResourceNotFoundException) when calling the DescribeRule operation: Rule x does not exist' } }
        Get-RuleState 'epl-load-to-rds' | Should Be $null
        Mock Invoke-AwsCapture { @{ Code = 0; Out = 'MAYBE'; Err = '' } }
        { Get-RuleState 'epl-load-to-rds' } | Should Throw 'unexpected state'
    }
}

Describe 'Error text never carries key-like values (Get-FirstLine)' {
    It 'hides access key ids and values after password / secret / token / key' {
        $line = Get-FirstLine "`n  An error occurred: bad ASIAABCDEFGHIJKLMNOP DbPassword=hunter2 aws_secret_access_key: abc/def ApiKey='x y'`nsecond"
        $line | Should Not Match 'ASIAABCDEFGHIJKLMNOP|hunter2|abc/def|x y|second'
        $line | Should Match 'DbPassword=\*\*\*'
    }
    It 'keeps ordinary AWS errors readable' {
        $t = 'An error occurred (ExpiredToken) when calling the GetCallerIdentity operation: The security token included in the request is expired'
        Get-FirstLine $t | Should Be $t
    }
    It 'cuts long lines to 200 characters' { (Get-FirstLine ('x' * 500)).Length | Should Be 200 }
    It 'Invoke-AwsLookup errors go through it' {
        Mock Invoke-AwsCapture { @{ Code = 255; Out = ''; Err = 'An error occurred (InvalidClientTokenId): token=ASIAABCDEFGHIJKLMNOP' } }
        try { Invoke-AwsLookup 'NotFound' sts get-caller-identity } catch { $m = "$_" }
        $m | Should Match 'aws sts get-caller-identity failed \(exit 255\)'
        $m | Should Not Match 'ASIAABCDEFGHIJKLMNOP'
    }
}

Describe 'Windows PowerShell 5.1: a missing resource does not stop the script (11-26 session-start step 5)' {
    # A fake aws.cmd first on PATH writes the error to stderr like the real CLI. Under 'Stop' the old
    # "& aws ... 2>$null" turned that stderr into a terminating NativeCommandError.
    $fake = Join-Path $env:TEMP "epl-pester-aws-$([guid]::NewGuid())"
    New-Item -ItemType Directory -Path $fake | Out-Null
    [IO.File]::WriteAllText((Join-Path $fake 'aws.cmd'), (@(
        '@echo off'
        'if "%EPL_FAKE_AWS%"=="expired" ('
        '  echo An error occurred ^(ExpiredTokenException^) when calling the GetFunction operation: token ASIAABCDEFGHIJKLMNOP expired 1>&2'
        '  exit /b 255'
        ')'
        'echo An error occurred ^(ResourceNotFoundException^) when calling the GetFunction operation: Function not found 1>&2'
        'exit /b 254'
    ) -join "`r`n"), [Text.Encoding]::ASCII)
    $savedPath = $env:PATH
    $env:PATH = "$fake;$env:PATH"
    try {
        It 'reads ResourceNotFoundException as "not deployed" under Stop' {
            $ErrorActionPreference = 'Stop'
            $env:EPL_FAKE_AWS = ''
            Test-LambdaExists 'epl-collect-news' | Should Be $false
        }
        It 'stops on other errors (expired credentials) without printing the key id' {
            $ErrorActionPreference = 'Stop'
            $env:EPL_FAKE_AWS = 'expired'
            try { Test-LambdaExists 'epl-collect-news'; $m = 'no error' } catch { $m = "$_" }
            $m | Should Match 'aws lambda get-function failed \(exit 255\): An error occurred \(ExpiredTokenException\)'
            $m | Should Not Match 'ASIAABCDEFGHIJKLMNOP'
        }
    } finally {
        $env:PATH = $savedPath
        Remove-Item Env:\EPL_FAKE_AWS -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $fake -Recurse -Force
    }
}

Describe 'Existence checks go through common.ps1 only' {
    $scripts = Get-ChildItem -LiteralPath $awsDir -Filter *.ps1
    function Get-CodeLines($File) { Get-Content -LiteralPath $File.FullName | Where-Object { $_.Trim() -notmatch '^#' } }
    It 'no script redirects aws stderr to $null' {
        @($scripts | Where-Object { @(Get-CodeLines $_) -match '2>\s*\$null' }).Count | Should Be 0
    }
    It 'only common.ps1 (and set-credentials.ps1, which checks a new file on its own) run aws directly' {
        $direct = @($scripts | Where-Object { $_.Name -notin 'common.ps1', 'set-credentials.ps1' -and
            @(Get-CodeLines $_) -match '&\s*aws\s' } | ForEach-Object { $_.Name })
        ($direct -join ',') | Should Be ''
    }
    It 'session-start asks for epl-collect-news with Test-LambdaExists and S3 keys with Test-S3Key' {
        $start = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'session-start.ps1')
        $start | Should Match "Test-LambdaExists 'epl-collect-news'"
        $start | Should Match 'Test-S3Key \$bucket'
        $start | Should Not Match 'function Test-LambdaExists'
    }
}

Describe 'ASG and target group readers' {
    It 'Get-TargetStates maps target id to state' {
        Mock Invoke-Aws { "i-1`thealthy`ni-2`tdraining`r`ni-3`tinitial" }
        $m = Get-TargetStates 'arn:tg'
        $m['i-1'] | Should Be 'healthy'
        $m['i-2'] | Should Be 'draining'
        $m['i-3'] | Should Be 'initial'
        $m.Count | Should Be 3
    }
    It 'Get-TargetStates is empty for an empty target group' {
        Mock Invoke-Aws { '' }
        (Get-TargetStates 'arn:tg').Count | Should Be 0
    }
    It 'Get-FailedLaunches keeps failed activities since the round started (one or many)' {
        Mock Invoke-AwsCapture { @{ Code = 0; Err = ''; Out = '[["2026-12-01T00:05:00+00:00","Failed","Launching a new EC2 instance failed: InsufficientInstanceCapacity"],["2026-12-01T00:01:00+00:00","Failed","old"],["2026-12-01T00:06:00+00:00","Successful","ok"]]' } }
        $f = @(Get-FailedLaunches ([datetime]'2026-12-01T00:02:00Z').ToUniversalTime())
        $f.Count | Should Be 1
        $f[0] | Should Match 'InsufficientInstanceCapacity'
        Mock Invoke-AwsCapture { @{ Code = 0; Err = ''; Out = '[["2026-12-01T00:05:00+00:00","Failed","only one"]]' } }
        @(Get-FailedLaunches ([datetime]'2026-12-01T00:02:00Z').ToUniversalTime()).Count | Should Be 1
    }
    It 'Get-FailedLaunches is empty when the call is not allowed' {
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'AccessDenied' } }
        @(Get-FailedLaunches (Get-Date)).Count | Should Be 0
    }
    It 'Remove-AsgInstance: $true, $false when not allowed, throws otherwise' {
        Mock Invoke-AwsCapture { @{ Code = 0; Out = ''; Err = '' } }
        Remove-AsgInstance 'i-1' | Should Be $true
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'An error occurred (AccessDenied) when calling the TerminateInstanceInAutoScalingGroup operation: User is not authorized' } }
        Remove-AsgInstance 'i-1' | Should Be $false
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'An error occurred (ValidationError): Instance Id not found' } }
        { Remove-AsgInstance 'i-1' } | Should Throw 'Instance Id not found'
    }
}

Describe 'Test-NoCarriageReturn' {
    $lf = Join-Path $env:TEMP "epl-pester-lf-$([guid]::NewGuid()).sh"
    $crlf = Join-Path $env:TEMP "epl-pester-crlf-$([guid]::NewGuid()).sh"
    [IO.File]::WriteAllText($lf, "a`nb`n")
    [IO.File]::WriteAllText($crlf, "a`r`nb`r`n")
    It 'accepts LF' { Test-NoCarriageReturn $lf | Should Be $true }
    It 'refuses CRLF' { Test-NoCarriageReturn $crlf | Should Be $false }
    It 'web-bootstrap.sh and epl-app.service are LF in the working copy' {
        Test-NoCarriageReturn (Join-Path $awsDir 'web-bootstrap.sh') | Should Be $true
        Test-NoCarriageReturn (Join-Path (Split-Path -Parent $awsDir) 'epl-app.service') | Should Be $true
    }
    Remove-Item -LiteralPath $lf, $crlf
}

Describe 'New-AsgStackParameters' {
    $sha = 'ab' * 32
    $base = @{ SubnetIds = 'subnet-a,subnet-b'; RdsSecurityGroupId = 'sg-rds'; BucketName = 'epl-bucket'; DbEndpoint = 'db.example' }
    $art = @{ Jar = @{ Key = 'artifacts/web/app-abababababab.jar'; Sha = $sha }; Bootstrap = @{ Key = 'artifacts/web/web-bootstrap-abababababab.sh'; Sha = $sha }
              Unit = @{ Key = 'artifacts/web/epl-app-abababababab.service'; Sha = $sha }; Ca = @{ Key = 'artifacts/web/global-bundle-abababababab.pem'; Sha = $sha } }
    $p = New-AsgStackParameters $base 'vpc-1' 'ami-1' $art 'xg-poisson-v1' 't3.micro' 50

    It 'fills every parameter of asg.yaml that has no default' {
        $template = Get-Content -LiteralPath (Join-Path $awsDir 'asg.yaml') -Raw
        $section = ($template -split "`nResources:")[0]
        $blocks = @{}; $name = $null
        foreach ($line in ($section -split "`r?`n")) {
            if ($line -match '^  ([A-Za-z0-9]+):\s*$') { $name = $Matches[1]; $blocks[$name] = '' }
            elseif ($name -and $line -match '^    ') { $blocks[$name] += $line + "`n" }
        }
        $blocks.Count | Should BeGreaterThan 15
        $required = @($blocks.Keys | Where-Object { $blocks[$_] -notmatch 'Default:' })
        @($required | Where-Object { -not $p.ContainsKey($_) }).Count | Should Be 0
        @($p.Keys | Where-Object { -not $blocks.ContainsKey($_) }).Count | Should Be 0
    }
    It 'passes only the secret name, never a password' {
        $p['DbSecretId'] | Should Be 'epl/web-db'
        @($p.Keys | Where-Object { $_ -match 'Password' }).Count | Should Be 0
    }
    It 'keeps the subnet list as one comma-separated value' { $p['SubnetIds'] | Should Be 'subnet-a,subnet-b' }
}

Describe 'Get-LeftoverFindings' {
    $clean = @{ LoadBalancers = ''; AlbStack = $null; RunningInstances = ''; PublicIps = ''; ElasticIps = ''
                NatGateways = ''; FreeVolumes = ''; RdsStatus = 'stopping'; AsgDesired = 0; AsgInstances = 0 }
    It 'finds nothing after a clean session end' { @(Get-LeftoverFindings $clean).Count | Should Be 0 }
    It 'treats the CLI text None as empty' {
        $d = $clean.Clone(); $d.LoadBalancers = 'None'
        @(Get-LeftoverFindings $d).Count | Should Be 0
    }
    It 'reports an ALB that is still there, with the delete command' {
        $d = $clean.Clone(); $d.LoadBalancers = 'epl-alb'; $d.AlbStack = 'CREATE_COMPLETE'
        $f = @(Get-LeftoverFindings $d)
        $f.Count | Should Be 2
        $f[0].Fix | Should Match 'delete-stack --stack-name epl-alb'
    }
    It 'reports ASG instances and running EC2' {
        $d = $clean.Clone(); $d.AsgDesired = 1; $d.AsgInstances = 1; $d.RunningInstances = "i-1`trunning"; $d.PublicIps = "eni-1`tinterface"
        $items = @(Get-LeftoverFindings $d) | ForEach-Object { $_.Item }
        ($items -join ',') | Should Be 'ASG epl-asg,EC2 not stopped,public IPv4 in use'
    }
    It 'reports an RDS that is still available' {
        $d = $clean.Clone(); $d.RdsStatus = 'available'
        (@(Get-LeftoverFindings $d))[0].Item | Should Be 'RDS not stopped'
    }
    It 'reports elastic IPs, NAT gateways and free volumes' {
        $d = $clean.Clone(); $d.ElasticIps = '1.2.3.4'; $d.NatGateways = 'nat-1'; $d.FreeVolumes = 'vol-1'
        @(Get-LeftoverFindings $d).Count | Should Be 3
    }
}
