# Pester 3.4 (built into Windows PowerShell 5.1): Invoke-Pester infra\tests
# No AWS calls: only the script files and the helpers in infra/aws/common.ps1 that take plain input.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$awsDir = Join-Path (Split-Path -Parent $here) 'aws'
. (Join-Path $awsDir 'common.ps1')
$ErrorActionPreference = 'Continue'
# Safety net: an aws.cmd first on PATH that always fails, so a helper a test forgot to mock can never reach AWS
# (the PowerShell 5.1 stderr test below puts its own fake in front of it). PATH comes back at the end of this file.
$EplSavedPath = $env:PATH
$EplNoAws = Join-Path $env:TEMP "epl-pester-no-aws-$([guid]::NewGuid())"
New-Item -ItemType Directory -Path $EplNoAws | Out-Null
[IO.File]::WriteAllText((Join-Path $EplNoAws 'aws.cmd'), "@echo off`r`necho fake aws (Pester): no AWS calls in tests 1>&2`r`nexit /b 255`r`n", [Text.Encoding]::ASCII)
$env:PATH = "$EplNoAws;$env:PATH"
# deploy-asg's state file goes to a temporary file, never to data/
$DeployStatePath = Join-Path $env:TEMP "epl-pester-deploy-state-$([guid]::NewGuid()).json"

Describe 'infra/aws scripts' {
    $scripts = Get-ChildItem -LiteralPath $awsDir -Filter *.ps1
    It 'runs against a fake aws that always fails (no AWS calls)' {
        (Invoke-AwsCapture sts get-caller-identity).Err | Should Match 'fake aws \(Pester\)'
    }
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
    It 'session-start and session-end take leftover scale-in protection off before they size the group' {
        $start.IndexOf('Clear-AsgProtection') | Should BeGreaterThan 0
        $start.IndexOf('Clear-AsgProtection') | Should BeLessThan $start.IndexOf('Set-AsgSize $MinSize')
        $end.IndexOf('Clear-AsgProtection') | Should BeGreaterThan 0
        $end.IndexOf('Clear-AsgProtection') | Should BeLessThan $end.IndexOf('Set-AsgSize 0 0')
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

Describe 'session-start player info step (12-1)' {
    $start = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'session-start.ps1')
    It 'runs fd-squads and the wiki-transfers check through Invoke-FnUnlessBusy only when the function exists' {
        $start | Should Match "Test-LambdaExists 'epl-collect-player-info'"
        $start | Should Match "@\('fd-squads', 'wiki-transfers'\)"
        $start | Should Match "Invoke-FnUnlessBusy 'epl-collect-player-info'"
        $start | Should Not Match "Invoke-Fn 'epl-collect-player-info'"
    }
    It 'never runs the API-Football squads or Wikidata at session start (manual only)' {
        $start | Should Not Match 'af-squads'
        $start | Should Not Match '"mode": "wikidata"'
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
    It 'hides JSON-shaped values and unquoted values with spaces (11-27 review D12)' {
        $line = Get-FirstLine '{"username": "epl", "password": "pa ss word", "SecretString": "s3 cr3t"} DB_PASSWORD=two words, next'
        $line | Should Not Match 'pa ss word|two words|s3 cr3t'
        $line | Should Match '"password": \*\*\*'
        $line | Should Match 'DB_PASSWORD=\*\*\*, next'
        $line | Should Match '"username": "epl"'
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

Describe 'Add-EnvSecret and Copy-EnvSecret (runbook 1-g 2 and 4, 9-b review L1; fake values only)' {
    $utf8 = New-Object Text.UTF8Encoding $false
    It '(a) a file whose last line has no newline gets one first, and that last value stays as it was' {
        $f = Join-Path $TestDrive 'a.env'
        [IO.File]::WriteAllText($f, 'RDS_LOADER_PASSWORD=fakeLoaderValue1234', $utf8)
        $out = Add-EnvSecret $f 'RDS_PREDICT_PASSWORD' 6>&1 3>&1 | Out-String
        $v = Read-KeyValueFile $f
        $v['RDS_LOADER_PASSWORD'] | Should Be 'fakeLoaderValue1234'
        $v['RDS_PREDICT_PASSWORD'] | Should Match '^[A-Za-z0-9]{32}$'
        [IO.File]::ReadAllText($f) | Should Be ("RDS_LOADER_PASSWORD=fakeLoaderValue1234`nRDS_PREDICT_PASSWORD=" + $v['RDS_PREDICT_PASSWORD'] + "`n")
        $out | Should Match 'not shown'
        $out.Contains($v['RDS_PREDICT_PASSWORD']) | Should Be $false
    }
    It '(a) a CRLF file stays CRLF' {
        $f = Join-Path $TestDrive 'crlf.env'
        [IO.File]::WriteAllText($f, "BACKEND_INSTANCE_ID=i-0fake`r`nRDS_LOADER_PASSWORD=fakeLoaderValue1234", $utf8)
        Add-EnvSecret $f 'RDS_PREDICT_PASSWORD' 6>&1 | Out-Null
        $text = [IO.File]::ReadAllText($f)
        $text | Should Match "^BACKEND_INSTANCE_ID=i-0fake`r`nRDS_LOADER_PASSWORD=fakeLoaderValue1234`r`nRDS_PREDICT_PASSWORD=[A-Za-z0-9]{32}`r`n$"
    }
    It '(b) an empty RDS_PREDICT_PASSWORD= line (copied from env-aws.example) stops it and changes nothing' {
        $f = Join-Path $TestDrive 'b-empty.env'
        $before = "RDS_LOADER_PASSWORD=fakeLoaderValue1234`r`nRDS_PREDICT_PASSWORD=`r`n"
        [IO.File]::WriteAllText($f, $before, $utf8)
        { Add-EnvSecret $f 'RDS_PREDICT_PASSWORD' } | Should Throw 'RDS_PREDICT_PASSWORD is already in'
        [IO.File]::ReadAllText($f) | Should Be $before
    }
    It '(b) a line with a value stops it too (step 2 run twice), also with spaces around the key' {
        $f = Join-Path $TestDrive 'b-twice.env'
        $before = "RDS_LOADER_PASSWORD=fakeLoaderValue1234`n  RDS_PREDICT_PASSWORD = firstFakeValue000000`n"
        [IO.File]::WriteAllText($f, $before, $utf8)
        { Add-EnvSecret $f 'RDS_PREDICT_PASSWORD' } | Should Throw 'nothing added'
        [IO.File]::ReadAllText($f) | Should Be $before
    }
    It 'a commented-out line does not count, and a missing file stops it' {
        $f = Join-Path $TestDrive 'comment.env'
        [IO.File]::WriteAllText($f, "# RDS_PREDICT_PASSWORD=`n", $utf8)
        Add-EnvSecret $f 'RDS_PREDICT_PASSWORD' 6>&1 | Out-Null
        (Read-KeyValueFile $f)['RDS_PREDICT_PASSWORD'] | Should Match '^[A-Za-z0-9]{32}$'
        { Add-EnvSecret (Join-Path $TestDrive 'none.env') 'RDS_PREDICT_PASSWORD' } | Should Throw 'not found'
    }
    It 'Copy-EnvSecret copies what deploy-app.ps1 reads and never prints it' {
        Mock Set-Clipboard { $global:EplPesterClip = $Value }
        $f = Join-Path $TestDrive 'copy.env'
        [IO.File]::WriteAllText($f, "RDS_PREDICT_PASSWORD=fakePredictValue5678abcdefghijkl`n", $utf8)
        $out = Copy-EnvSecret $f 'RDS_PREDICT_PASSWORD' 6>&1 | Out-String
        $global:EplPesterClip | Should Be 'fakePredictValue5678abcdefghijkl'
        $global:EplPesterClip | Should Be (Read-KeyValueFile $f)['RDS_PREDICT_PASSWORD']
        $out | Should Not Match 'fakePredictValue5678'
        Remove-Variable -Name EplPesterClip -Scope Global
    }
    It 'Copy-EnvSecret copies nothing when the line is missing, doubled or empty' {
        Mock Set-Clipboard { }
        $two = Join-Path $TestDrive 'two.env'
        [IO.File]::WriteAllText($two, "RDS_PREDICT_PASSWORD=`nRDS_PREDICT_PASSWORD=fakePredictValue5678abcdefghijkl`n", $utf8)
        { Copy-EnvSecret $two 'RDS_PREDICT_PASSWORD' } | Should Throw 'has 2 RDS_PREDICT_PASSWORD lines'
        $empty = Join-Path $TestDrive 'empty.env'
        [IO.File]::WriteAllText($empty, "RDS_PREDICT_PASSWORD=`n", $utf8)
        { Copy-EnvSecret $empty 'RDS_PREDICT_PASSWORD' } | Should Throw 'is empty'
        $none = Join-Path $TestDrive 'nokey.env'
        [IO.File]::WriteAllText($none, "RDS_LOADER_PASSWORD=fakeLoaderValue1234`n", $utf8)
        { Copy-EnvSecret $none 'RDS_PREDICT_PASSWORD' } | Should Throw 'has 0 RDS_PREDICT_PASSWORD lines'
        Assert-MockCalled Set-Clipboard -Times 0 -Exactly -Scope It
    }
    It 'runbook 1-g steps 2 and 4 use them' {
        $book = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path (Split-Path -Parent $awsDir) 'runbook.md')
        $g = $book.Substring($book.IndexOf('## 1-g.'), $book.IndexOf('## 2.') - $book.IndexOf('## 1-g.'))
        $g | Should Match 'Add-EnvSecret \.env\.aws RDS_PREDICT_PASSWORD'
        $g | Should Match 'Copy-EnvSecret \.env\.aws RDS_PREDICT_PASSWORD'
        $g | Should Not Match 'Add-Content -LiteralPath \.env\.aws'
        $g | Should Not Match 'Select-String -LiteralPath \.env\.aws'
    }
}

Describe 'Get-ErrorSummary (9-b review L2: the 6c warning shows the exception line too)' {
    It 'joins the first line and the last line of a predict batch failure' {
        $m = "export failed, saved the predictions only (raw/model-predictions/2026-12-11/060012.csv); ratings, simulation and performance were not written`nexport failed (exit 1):`nTraceback (most recent call last):`n  File ""/var/task/model/step1_adjusted_xg.py"", line 109, in check_stints`nAssertionError: 2026: new stint teams [x] != teams not in the previous season [y]`n"
        $s = Get-ErrorSummary $m
        $s | Should Match '^export failed, saved the predictions only \(raw/model-predictions/2026-12-11/060012\.csv\)'
        $s | Should Match ' \.\.\. AssertionError: 2026: new stint teams \[x\] != teams not in the previous season \[y\]$'
    }
    It 'gives a one-line message once' { Get-ErrorSummary 'MODEL_SOURCE must be rds' | Should Be 'MODEL_SOURCE must be rds' }
    It 'hides key-like values and cuts long lines in the last line too' {
        $s = Get-ErrorSummary "first`nDB_PASSWORD=hunter2"
        $s | Should Not Match 'hunter2'
        (Get-LastLine ("a`n" + ('y' * 500))).Length | Should Be 200
    }
    It 'session-start 6c shows it and says when only the export failed' {
        $start = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'session-start.ps1')
        $start | Should Match 'Get-ErrorSummary \$p\.Body\.errorMessage'
        $start | Should Match "errorType -eq 'ExportFailed'"
        $start | Should Not Match 'Get-FirstLine \$p\.Body\.errorMessage'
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
    It 'Get-AsgState reads scale-in protection' {
        Mock Invoke-Aws { '{"AutoScalingGroups":[{"MinSize":1,"DesiredCapacity":2,"MaxSize":3,"LaunchTemplate":{"LaunchTemplateId":"lt-1","Version":"7"},"Instances":[{"InstanceId":"i-1","LifecycleState":"InService","HealthStatus":"Healthy","LaunchTemplate":{"Version":"7"},"AvailabilityZone":"us-east-1a","ProtectedFromScaleIn":true},{"InstanceId":"i-2","LifecycleState":"Pending","HealthStatus":"Healthy","LaunchTemplate":{"Version":"7"},"AvailabilityZone":"us-east-1b","ProtectedFromScaleIn":false}]}]}' }
        $s = Get-AsgState
        $s.Desired | Should Be 2
        $s.Instances[0].Protected | Should Be $true
        $s.Instances[1].Protected | Should Be $false
    }
    It 'Set-AsgProtection passes the ids and the flag, and calls nothing without ids' {
        Mock Invoke-Aws { $global:EplAwsCall = $args -join ' '; '' }
        Set-AsgProtection @('i-1', 'i-2') $true
        $global:EplAwsCall | Should Be 'autoscaling set-instance-protection --auto-scaling-group-name epl-asg --instance-ids i-1 i-2 --protected-from-scale-in'
        Set-AsgProtection @('i-1') $false
        $global:EplAwsCall | Should Match ' --instance-ids i-1 --no-protected-from-scale-in$'
        $global:EplAwsCall = 'none'
        Set-AsgProtection @() $true
        $global:EplAwsCall | Should Be 'none'
        Remove-Variable -Name EplAwsCall -Scope Global
    }
    It 'Set-AsgMin changes the minimum only' {
        Mock Invoke-Aws { $global:EplAwsCall = $args -join ' '; '' }
        Set-AsgMin 1
        $global:EplAwsCall | Should Be 'autoscaling update-auto-scaling-group --auto-scaling-group-name epl-asg --min-size 1'
        Remove-Variable -Name EplAwsCall -Scope Global
    }
    It 'Test-AsgProtectionAllowed: ValidationError = allowed, AccessDenied = not allowed, other errors throw' {
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'An error occurred (ValidationError) when calling the SetInstanceProtection operation: The instance i-0000000000000000f is not part of Auto Scaling group epl-asg.' } }
        Test-AsgProtectionAllowed | Should Be $true
        Mock Invoke-AwsCapture { @{ Code = 254; Out = ''; Err = 'An error occurred (AccessDenied) when calling the SetInstanceProtection operation: User: x is not authorized to perform: autoscaling:SetInstanceProtection' } }
        Test-AsgProtectionAllowed | Should Be $false
        Mock Invoke-AwsCapture { @{ Code = 255; Out = ''; Err = 'An error occurred (ExpiredToken) when calling the SetInstanceProtection operation: expired' } }
        { Test-AsgProtectionAllowed } | Should Throw 'permission check'
    }
}

# ---------- Invoke-AsgReplacement on a simulated group (no AWS) ----------
# The simulator keeps one group in $global:EplSim. Each Wait-Poll moves the clock and steps it: new instances become
# healthy after HealthyAfter polls (never when they run BadVersion), terminating ones drain for DrainPolls polls and
# then leave. Desired changes launch into the AZ with fewer instances and terminate like the real group: among the
# instances that are NOT protected from scale-in, the AZ with the most instances, then the termination policy, read one
# of two ways (Reading):
#   noncurrent     instances not on the group's current launch template version first, then the oldest (11-26 reading)
#   oldestVersion  the oldest launch template VERSION first, then the oldest instance (the AWS documentation wording
#                  "followed by instances that use the oldest version of the current launch template")
# When every live instance is protected, a lower desired size waits (nothing is terminated), like the real group.
# ScaleInAboveMin plays the target tracking scale-in alarm that is already in ALARM at low traffic (desired - 1 every
# poll while desired > min); ScaleInOnCalls lets it also act right after every changing call (between two API calls).
# GraceSeconds (600 as asg.yaml, 0 = off): an instance that is unhealthy in the target group that long after its launch is replaced by
# the group (health replacement: a new one first, protection does not stop it). The changing calls check the API rules
# (min <= desired <= max; a terminate that lowers desired below min is a ValidationError). FailOn = @{ <function> = n }
# makes the n-th call of that mocked function throw (network, throttling, expired credentials, Ctrl+C).
# FlapVersion: new instances of that version turn healthy and unhealthy on alternate polls. ScaleOutAtPoll = n: the
# target tracking policy adds one instance at the n-th poll (load during the deploy).

function New-AsgSim {
    param([object[]]$Instances = @(), [int]$Min = 1, [int]$Desired = -1, [int]$Max = 3, [string]$Version = '7',
          [int]$HealthyAfter = 4, [string]$BadVersion = '', [string]$FlapVersion = '', [switch]$ScaleInAboveMin,
          [switch]$ScaleInOnCalls, [int]$DrainPolls = 2, [ValidateSet('noncurrent', 'oldestVersion')][string]$Reading = 'noncurrent',
          [int]$GraceSeconds = 600, [switch]$DenyProtection, [hashtable]$FailOn = @{}, $AutoStop = $null, [int]$ScaleOutAtPoll = 0)
    $list = New-Object System.Collections.ArrayList
    $clock = [datetime]'2026-12-01T00:00:00'
    foreach ($i in $Instances) {
        [void]$list.Add(@{ Id = $i.Id; Version = $i.Version; State = 'InService'; Az = $i.Az; Tg = 'healthy'; Age = 99; Drain = 0
                           Protected = $false; Launched = $clock.AddHours(-1); Replacing = $false })
    }
    if ($Desired -lt 0) { $Desired = $list.Count }
    Remove-AsgDeployState
    $global:EplSim = @{ Min = $Min; Desired = $Desired; Max = $Max; Version = $Version; Instances = $list
        Clock = $clock; Next = 1; HealthyAfter = $HealthyAfter; BadVersion = $BadVersion; FlapVersion = $FlapVersion
        ScaleInAboveMin = [bool]$ScaleInAboveMin; ScaleInOnCalls = [bool]$ScaleInOnCalls; ScaleOutAtPoll = $ScaleOutAtPoll; Polls = 0
        DrainPolls = $DrainPolls; Reading = $Reading; GraceSeconds = $GraceSeconds; DenyProtection = [bool]$DenyProtection
        FailOn = $FailOn; Calls = @{}; AutoStop = $AutoStop; MaxDesired = $Desired; MinHealthy = @($list).Count; ScaleIns = 0
        Log = (New-Object System.Collections.ArrayList) }
}

function Get-SimLive { @($global:EplSim.Instances | Where-Object { $_.State -notmatch '^Terminat' }) }
function Get-SimHealthy { @(Get-SimLive | Where-Object { $_.Tg -eq 'healthy' }).Count }
function Get-SimProtected { @($global:EplSim.Instances | Where-Object { $_.Protected } | ForEach-Object { $_.Id }) }
function Get-SimLogIndex([string]$Line) { return $global:EplSim.Log.IndexOf($Line) }

# Counts the calls of a mocked function and throws on the one FailOn names
function Test-SimFail([string]$Name) {
    $sim = $global:EplSim
    $sim.Calls[$Name] = 1 + [int]$sim.Calls[$Name]
    if ($sim.FailOn.ContainsKey($Name) -and $sim.Calls[$Name] -eq $sim.FailOn[$Name]) {
        [void]$sim.Log.Add("fail $Name")
        throw "simulated failure in $Name (network, throttling or Ctrl+C)"
    }
}

function Update-SimStats {
    $sim = $global:EplSim
    $h = Get-SimHealthy
    if ($h -lt $sim.MinHealthy) { $sim.MinHealthy = $h }
    if ($sim.Desired -gt $sim.MaxDesired) { $sim.MaxDesired = $sim.Desired }
}

function Stop-SimInstance($i) {
    $i.State = 'Terminating'
    $i.Tg = 'draining'
    $i.Drain = 0
    [void]$global:EplSim.Log.Add("terminate $($i.Id)")
}

function Add-SimInstance {
    $sim = $global:EplSim
    $live = Get-SimLive
    $a = @($live | Where-Object { $_.Az -eq 'a' }).Count
    $b = @($live | Where-Object { $_.Az -eq 'b' }).Count
    $id = "i-new$($sim.Next)"
    $sim.Next++
    [void]$sim.Instances.Add(@{ Id = $id; Version = $sim.Version; State = 'InService'; Az = $(if ($b -lt $a) { 'b' } else { 'a' })
                                Tg = 'initial'; Age = 0; Drain = 0; Protected = $false; Launched = $sim.Clock; Replacing = $false })
    [void]$sim.Log.Add("launch $id v$($sim.Version)")
}

# The instance the group terminates when the desired size goes down, or $null when every live one is protected
function Select-SimVictim {
    $sim = $global:EplSim
    $live = Get-SimLive
    $free = @($live | Where-Object { -not $_.Protected })
    if ($free.Count -eq 0) { return $null }
    $perAz = @{}
    foreach ($i in $live) { $perAz[$i.Az] = 1 + [int]$perAz[$i.Az] }
    $top = ($free | ForEach-Object { [int]$perAz[$_.Az] } | Measure-Object -Maximum).Maximum
    $candidates = @($free | Where-Object { $perAz[$_.Az] -eq $top })
    if ($sim.Reading -eq 'oldestVersion') {
        $order = @{ Expression = { [int]$_.Version } }, @{ Expression = { -$_.Age } }
    } else {
        $order = @{ Expression = { [int]($_.Version -eq $sim.Version) } }, @{ Expression = { -$_.Age } }
    }
    return @($candidates | Sort-Object $order)[0]
}

function Sync-AsgSim {
    $sim = $global:EplSim
    while (@(Get-SimLive).Count -lt $sim.Desired) { Add-SimInstance }
    while (@(Get-SimLive).Count -gt $sim.Desired) {
        $victim = Select-SimVictim
        if ($null -eq $victim) { break }   # all protected: the lower desired size waits
        Stop-SimInstance $victim
    }
    Update-SimStats
}

function Invoke-SimAlarm {
    $sim = $global:EplSim
    if ($sim.ScaleInAboveMin -and $sim.Desired -gt $sim.Min) {
        $sim.Desired--
        $sim.ScaleIns++
        [void]$sim.Log.Add('scale-in')
        Sync-AsgSim
    }
}

# After a changing call: the alarm may act before the next call (ScaleInOnCalls)
function Complete-SimCall {
    Sync-AsgSim
    if ($global:EplSim.ScaleInOnCalls) { Invoke-SimAlarm }
    Update-SimStats
}

function Step-AsgSim {
    $sim = $global:EplSim
    foreach ($i in @($sim.Instances)) {
        $i.Age++
        if ($i.State -match '^Terminat') {
            $i.Drain++
            if ($i.Drain -ge $sim.DrainPolls) { $sim.Instances.Remove($i) }
        } elseif ($sim.FlapVersion -and $i.Version -eq $sim.FlapVersion -and @('healthy', 'unhealthy') -contains $i.Tg) {
            $i.Tg = $(if ($i.Tg -eq 'healthy') { 'unhealthy' } else { 'healthy' })
        } elseif ($i.Tg -eq 'initial' -and $i.Age -ge $sim.HealthyAfter) {
            if ($sim.BadVersion -and $i.Version -eq $sim.BadVersion) { $i.Tg = 'unhealthy' } else {
                $i.Tg = 'healthy'
                [void]$sim.Log.Add("healthy $($i.Id)")
            }
        }
    }
    foreach ($i in @(Get-SimLive)) {
        if ($sim.GraceSeconds -gt 0 -and $i.Tg -eq 'unhealthy' -and -not $i.Replacing -and
            ($sim.Clock - $i.Launched).TotalSeconds -ge $sim.GraceSeconds) {
            $i.Replacing = $true
            [void]$sim.Log.Add("health-replace $($i.Id)")
            Add-SimInstance
            Stop-SimInstance $i
        }
    }
    $sim.Polls++
    if ($sim.ScaleOutAtPoll -gt 0 -and $sim.Polls -eq $sim.ScaleOutAtPoll -and $sim.Desired -lt $sim.Max) {
        $sim.Desired++
        [void]$sim.Log.Add('scale-out')
        Sync-AsgSim
    }
    Invoke-SimAlarm
    Update-SimStats
}

function Assert-SimSize([int]$Min, [int]$Desired) {
    $sim = $global:EplSim
    if ($Min -gt $Desired -or $Desired -gt $sim.Max -or $Min -lt 0) {
        throw "An error occurred (ValidationError) when calling the UpdateAutoScalingGroup operation: min $Min, desired $Desired, max $($sim.Max)"
    }
}

# The mocks of every AWS-facing helper Invoke-AsgReplacement and Invoke-AsgDeploy use. Dot-source it inside a
# Describe (. $AsgSimMocks) so that the mocks belong to that Describe.
$AsgSimMocks = {
    Mock Get-UtcNow { $global:EplSim.Clock }
    Mock Wait-Poll { Test-SimFail 'Wait-Poll'; $global:EplSim.Clock = $global:EplSim.Clock.AddSeconds($Seconds); Step-AsgSim }
    Mock Get-AsgState {
        Test-SimFail 'Get-AsgState'
        $s = $global:EplSim
        @{ Min = $s.Min; Desired = $s.Desired; Max = $s.Max; LaunchTemplateId = 'lt-1'; LaunchTemplateVersion = $s.Version
           Instances = @($s.Instances | ForEach-Object { @{ Id = $_.Id; State = $_.State; Health = 'Healthy'; Version = $_.Version
                                                           Az = $_.Az; Protected = [bool]$_.Protected } }) }
    }
    Mock Get-TargetStates { Test-SimFail 'Get-TargetStates'; $m = @{}; foreach ($i in $global:EplSim.Instances) { $m[$i.Id] = $i.Tg }; $m }
    Mock Set-AsgSize {
        Test-SimFail 'Set-AsgSize'
        Assert-SimSize $Min $Desired
        $s = $global:EplSim
        $s.Min = $Min
        $s.Desired = $Desired
        [void]$s.Log.Add("size $Min/$Desired")
        Complete-SimCall
    }
    Mock Set-AsgMin {
        Test-SimFail 'Set-AsgMin'
        Assert-SimSize $Min $global:EplSim.Desired
        $global:EplSim.Min = $Min
        [void]$global:EplSim.Log.Add("min $Min")
        Complete-SimCall
    }
    Mock Set-AsgProtection {
        Test-SimFail 'Set-AsgProtection'
        $s = $global:EplSim
        if ($s.DenyProtection) { throw 'An error occurred (AccessDenied) when calling the SetInstanceProtection operation: not authorized' }
        foreach ($id in @($Ids | Where-Object { $_ })) {
            $i = @($s.Instances | Where-Object { $_.Id -eq $id })[0]
            if (-not $i) { throw "An error occurred (ValidationError): The instance $id is not part of Auto Scaling group epl-asg" }
            $i.Protected = [bool]$Protected
            [void]$s.Log.Add("$(if ($Protected) { 'protect' } else { 'unprotect' }) $id")
        }
        Complete-SimCall
    }
    Mock Test-AsgProtectionAllowed { -not $global:EplSim.DenyProtection }
    Mock Set-AsgLaunchTemplateVersion {
        Test-SimFail 'Set-AsgLaunchTemplateVersion'
        $global:EplSim.Version = $Version
        [void]$global:EplSim.Log.Add("version $Version")
    }
    Mock Get-FailedLaunches { @() }
    Mock Get-AsgAutoStopTime { $global:EplSim.AutoStop }
    Mock Write-Host {}
    Mock Write-Warning {}
}

Describe 'the group simulator itself (what the replacement tests rely on)' {
    . $AsgSimMocks
    It 'never terminates a protected instance; with all protected a lower desired size waits' {
        New-AsgSim -Instances @(@{ Id = 'i-a'; Version = '6'; Az = 'a' }, @{ Id = 'i-b'; Version = '6'; Az = 'b' }) -Min 0
        Set-AsgProtection @('i-a', 'i-b') $true
        Set-AsgSize 0 1
        @(Get-SimLive).Count | Should Be 2
        Set-AsgProtection @('i-b') $false
        @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-a'
    }
    It 'the two readings of OldestLaunchTemplate differ when the group went back to the old version' {
        foreach ($case in @(@{ Reading = 'noncurrent'; Left = 'i-old' }, @{ Reading = 'oldestVersion'; Left = 'i-new' })) {
            New-AsgSim -Instances @(@{ Id = 'i-old'; Version = '6'; Az = 'a' }, @{ Id = 'i-new'; Version = '7'; Az = 'b' }) -Min 0 -Version '6' -Reading $case.Reading
            Set-AsgSize 0 1
            @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be $case.Left
        }
    }
    It 'replaces an instance that stays unhealthy past the grace period, protected or not' {
        New-AsgSim -Instances @(@{ Id = 'i-old'; Version = '6'; Az = 'a' }) -Min 1 -BadVersion '7' -GraceSeconds 600
        Set-AsgSize 2 2
        Set-AsgProtection @('i-new1') $true
        for ($p = 0; $p -lt 41; $p++) { Wait-Poll 15 }
        $global:EplSim.Log -contains 'health-replace i-new1' | Should Be $true
        $global:EplSim.Log -contains 'launch i-new2 v7' | Should Be $true
    }
    It 'checks the API rules and fails the n-th call when asked' {
        New-AsgSim -Instances @(@{ Id = 'i-old'; Version = '6'; Az = 'a' }) -Min 1 -Max 2 -FailOn @{ 'Get-TargetStates' = 2 }
        { Set-AsgSize 1 3 } | Should Throw 'ValidationError'
        { Set-AsgSize 2 1 } | Should Throw 'ValidationError'
        (Get-TargetStates 'tg')['i-old'] | Should Be 'healthy'
        { Get-TargetStates 'tg' } | Should Throw 'simulated failure in Get-TargetStates'
    }
}

Describe 'Invoke-AsgReplacement (simulated group, no AWS)' {
    . $AsgSimMocks
    $readings = @('noncurrent', 'oldestVersion')

    It 'one instance: the new one first, the old one only after the new one is healthy, never without a healthy target' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $r.Replaced | Should Be 1
        $live = @(Get-SimLive)
        $live.Count | Should Be 1
        $live[0].Version | Should Be '7'
        $live[0].Tg | Should Be 'healthy'
        $global:EplSim.Desired | Should Be 1
        $global:EplSim.Min | Should Be 1
        $global:EplSim.MaxDesired | Should Be 2
        $global:EplSim.MinHealthy | Should Be 1
        (Get-SimLogIndex 'terminate i-old1') | Should BeGreaterThan (Get-SimLogIndex 'healthy i-new1')
        (Get-SimLogIndex 'healthy i-new1') | Should BeGreaterThan -1
        @(Get-SimProtected).Count | Should Be 0
    }

    It 'the old instance is protected before anything launches, the new one before the old one is let go' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1
        Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' | Out-Null
        (Get-SimLogIndex 'protect i-old1') | Should BeLessThan (Get-SimLogIndex 'launch i-new1 v7')
        (Get-SimLogIndex 'protect i-new1') | Should BeGreaterThan (Get-SimLogIndex 'healthy i-new1')
        (Get-SimLogIndex 'unprotect i-old1') | Should BeGreaterThan (Get-SimLogIndex 'protect i-new1')
        (Get-SimLogIndex 'terminate i-old1') | Should BeGreaterThan (Get-SimLogIndex 'unprotect i-old1')
    }

    foreach ($reading in $readings) {
        It "a new instance that never gets healthy ($reading): old untouched, group back on the old version, only new ones removed" {
            New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -BadVersion '7' -Reading $reading -ScaleInAboveMin -ScaleInOnCalls
            $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
            $r.Ok | Should Be $false
            $r.Reason | Should Match 'healthy within 9 min'
            $global:EplSim.Log -contains 'terminate i-old1' | Should Be $false
            $global:EplSim.Version | Should Be '6'
            $global:EplSim.Log -contains 'terminate i-new1' | Should Be $true
            @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-old1'
            $global:EplSim.Desired | Should Be 1
            $global:EplSim.Min | Should Be 1
            $global:EplSim.MinHealthy | Should Be 1
            @(Get-SimProtected).Count | Should Be 0
        }

        It "-ReplaceIds (same version) and the new one never gets healthy ($reading): the old one stays (11-27 review D2)" {
            New-AsgSim -Instances @(@{ Id = 'i-cur1'; Version = '7'; Az = 'a' }) -Min 1 -BadVersion '7' -Reading $reading -ScaleInAboveMin -ScaleInOnCalls
            $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' -ReplaceIds @('i-cur1')
            $r.Ok | Should Be $false
            $global:EplSim.Log -contains 'terminate i-cur1' | Should Be $false
            @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-cur1'
            $global:EplSim.MinHealthy | Should Be 1
            Assert-MockCalled Set-AsgLaunchTemplateVersion -Times 0 -Exactly -Scope It
        }

        It "a wait longer than the health check grace period ($reading): health replacements are removed too, the old one stays (D4)" {
            New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }, @{ Id = 'i-old2'; Version = '6'; Az = 'b' }) -Min 1 `
                -BadVersion '7' -Reading $reading -GraceSeconds 600
            $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' -HealthyMinutes 12
            $r.Ok | Should Be $false
            $global:EplSim.Log -contains 'health-replace i-new1' | Should Be $true
            @(Get-SimLive | ForEach-Object { $_.Id } | Sort-Object) -join ',' | Should Be 'i-old1,i-old2'
            $global:EplSim.MinHealthy | Should Be 2
            @(Get-SimProtected).Count | Should Be 0
        }

        It "the scale-in alarm acting between any two calls ($reading) never takes an old instance before a new one is healthy" {
            New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }, @{ Id = 'i-old2'; Version = '6'; Az = 'b' }) -Min 1 `
                -Reading $reading -ScaleInAboveMin -ScaleInOnCalls
            $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
            $r.Ok | Should Be $true
            $global:EplSim.MinHealthy | Should BeGreaterThan 0
            @(Get-SimLive | Where-Object { $_.Version -eq '6' }).Count | Should Be 0
            @(Get-SimProtected).Count | Should Be 0
        }
    }

    It 'scale-in protection not allowed: throws before any size change, the group goes back to the old version' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -DenyProtection
        { Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' } | Should Throw 'AccessDenied'
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        $global:EplSim.Version | Should Be '6'
        $global:EplSim.Desired | Should Be 1
    }

    foreach ($reading in $readings) {
        It "cut off while the new one boots ($reading): min stays raised, old protected, state kept; Restore-AsgDeploy undoes it (D1, D7)" {
            New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Reading $reading -ScaleInAboveMin -ScaleInOnCalls `
                -FailOn @{ 'Get-TargetStates' = 3 }
            { Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' } | Should Throw 'simulated failure in Get-TargetStates'
            $global:EplSim.Min | Should Be 2
            $global:EplSim.Desired | Should Be 2
            @(Get-SimProtected) -join ',' | Should Be 'i-old1'
            $global:EplSim.Version | Should Be '6'
            $st = Read-AsgDeployState
            $st.origMin | Should Be 1
            $st.raisedMin | Should Be 2
            Restore-AsgDeploy | Should Be $true
            @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-old1'
            $global:EplSim.Min | Should Be 1
            $global:EplSim.Desired | Should Be 1
            @(Get-SimProtected).Count | Should Be 0
            Read-AsgDeployState | Should Be $null
            $global:EplSim.Log -contains 'terminate i-old1' | Should Be $false
            $global:EplSim.MinHealthy | Should Be 1
        }
    }

    It 'a closed window (no finally) leaves the same state, and Restore-AsgDeploy also brings the old version back' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Version '7'
        Set-AsgProtection @('i-old1') $true
        Set-AsgSize 2 2
        Write-AsgDeployState ([ordered]@{ group = 'epl-asg'; origMin = 1; raisedMin = 2; startedAt = $global:EplSim.Clock.ToString('o'); revertVersion = '6'; protected = @('i-old1') })
        Restore-AsgDeploy | Should Be $true
        $global:EplSim.Version | Should Be '6'
        @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-old1'
        $global:EplSim.Min | Should Be 1
        @(Get-SimProtected).Count | Should Be 0
    }

    It 'cut off after the new one is healthy: protection off, min back, no state left' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -FailOn @{ 'Set-AsgProtection' = 3 }
        { Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' } | Should Throw 'simulated failure in Set-AsgProtection'
        @(Get-SimProtected).Count | Should Be 0
        $global:EplSim.Min | Should Be 1
        Read-AsgDeployState | Should Be $null
        $global:EplSim.MinHealthy | Should Be 1
    }

    It 'an error in the cleanup does not hide the error that stopped the replacement' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -FailOn @{ 'Get-TargetStates' = 2; 'Set-AsgLaunchTemplateVersion' = 1 }
        { Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' } | Should Throw 'simulated failure in Get-TargetStates'
        Assert-MockCalled Write-Warning -Scope It -ParameterFilter { $Message -match 'Cleanup after the replacement failed.*Restore-AsgDeploy' }
    }

    It 'Restore-AsgDeploy: nothing to undo gives $false; a state file that does not fit leaves min alone' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1
        Restore-AsgDeploy | Should Be $false
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        Set-AsgSize 2 2
        Write-AsgDeployState ([ordered]@{ group = 'epl-asg'; origMin = 1; raisedMin = 5; startedAt = $global:EplSim.Clock.ToString('o'); revertVersion = ''; protected = @() })
        Restore-AsgDeploy | Should Be $true
        $global:EplSim.Min | Should Be 2
        Read-AsgDeployState | Should Be $null
        Assert-MockCalled Write-Warning -Scope It -ParameterFilter { $Message -match 'does not fit' }
    }

    It 'the default wait is shorter than the health check grace period of asg.yaml (no health replacement while waiting)' {
        $param = (Get-Command Invoke-AsgReplacement).ScriptBlock.Ast.Body.ParamBlock.Parameters |
            Where-Object { $_.Name.VariablePath.UserPath -eq 'HealthyMinutes' }
        $minutes = [int]$param.DefaultValue.Value
        $yaml = Get-Content -LiteralPath (Join-Path $awsDir 'asg.yaml') -Raw
        $grace = [int]([regex]::Match($yaml, 'HealthCheckGracePeriod:\s*(\d+)').Groups[1].Value)
        $grace | Should BeGreaterThan 0
        ($minutes * 60) | Should BeLessThan $grace
    }

    It 'a launch that fails stops at once, the same way' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1
        Mock Get-FailedLaunches { @('Launching a new EC2 instance failed: InsufficientInstanceCapacity') }
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $false
        $r.Reason | Should Match 'launch failed: .*InsufficientInstanceCapacity'
        $global:EplSim.Clock | Should Be ([datetime]'2026-12-01T00:00:15')
        $global:EplSim.Version | Should Be '6'
        $global:EplSim.Log -contains 'terminate i-old1' | Should Be $false
        $global:EplSim.Desired | Should Be 1
        Mock Get-FailedLaunches { @() }
    }

    It 'healthy once is not enough: an instance that flaps is never taken for healthy (D11)' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -FlapVersion '7'
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $false
        $global:EplSim.Log -contains 'terminate i-old1' | Should Be $false
        $global:EplSim.MinHealthy | Should Be 1
    }

    It 'at the maximum (3 of 3, under load): changes no size and no protection, the group goes back to the old version' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }, @{ Id = 'i-old2'; Version = '6'; Az = 'b' },
                                @{ Id = 'i-old3'; Version = '6'; Az = 'a' }) -Min 1 -Max 3
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $false
        $r.Reason | Should Match 'maximum \(3 of 3\)'
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        Assert-MockCalled Set-AsgProtection -Times 0 -Exactly -Scope It
        $global:EplSim.Desired | Should Be 3
        $global:EplSim.Version | Should Be '6'
    }

    It 'epl-asg-autostop due before the round can end: nothing changes, the group goes back to the old version (D8)' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -AutoStop ([datetime]'2026-12-01T00:10:00')
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $false
        $r.Reason | Should Match 'epl-asg-autostop'
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        $global:EplSim.Version | Should Be '6'
    }

    It 'timeout in the second round: the old instance left is not touched, min back' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }, @{ Id = 'i-old2'; Version = '6'; Az = 'b' }) -Min 2 -HealthyAfter 8
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' -TimeoutMinutes 4
        $r.Ok | Should Be $false
        $r.Reason | Should Match 'timeout \(4 min\)'
        $r.Replaced | Should Be 1
        $global:EplSim.Log -contains 'terminate i-old2' | Should Be $false
        @(Get-SimLive | ForEach-Object { $_.Id }) -contains 'i-old2' | Should Be $true
        $global:EplSim.Version | Should Be '7'   # the first new instance got healthy: the version is not the problem
        $global:EplSim.Min | Should Be 2
        $global:EplSim.Desired | Should Be 2
        $global:EplSim.MinHealthy | Should Be 2
        @(Get-SimProtected).Count | Should Be 0
    }

    It 'the wait for the old one to leave stays inside the overall limit (D14)' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -DrainPolls 100
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' -TimeoutMinutes 4
        $r.Ok | Should Be $false
        $r.Reason | Should Match 'did not leave in time'
        $global:EplSim.Clock | Should BeLessThan ([datetime]'2026-12-01T00:04:20')
        $global:EplSim.MinHealthy | Should Be 1
    }

    It 'two instances: two rounds, never above the maximum, two healthy targets all the time' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }, @{ Id = 'i-old2'; Version = '6'; Az = 'b' }) -Min 2
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $r.Replaced | Should Be 2
        $global:EplSim.MaxDesired | Should Be 3
        $global:EplSim.MinHealthy | Should Be 2
        @(Get-SimLive | Where-Object { $_.Version -eq '7' }).Count | Should Be 2
        $global:EplSim.Desired | Should Be 2
        $global:EplSim.Min | Should Be 2
    }

    It 'a scale-out during the round is kept: desired goes down by one from what it is then, not from a stale value' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -ScaleOutAtPoll 2
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $global:EplSim.Log -contains 'scale-out' | Should Be $true
        $global:EplSim.Desired | Should Be 2
        @(Get-SimLive | Where-Object { $_.Version -eq '6' }).Count | Should Be 0
        $global:EplSim.MinHealthy | Should Be 1
    }

    It 'the scale-in alarm (already in ALARM at low traffic) cannot take the old instance while the new one boots' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -ScaleInAboveMin
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $global:EplSim.ScaleIns | Should Be 0
        $global:EplSim.MinHealthy | Should Be 1
        (Get-SimLogIndex 'terminate i-old1') | Should BeGreaterThan (Get-SimLogIndex 'healthy i-new1')
    }

    It 'two instances in AZs a/b: the group can only remove the one old instance left unprotected (no AZ-balance surprise)' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }, @{ Id = 'i-old2'; Version = '6'; Az = 'b' }) -Min 1 -Reading 'oldestVersion'
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $r.Replaced | Should Be 2
        @($global:EplSim.Log | Where-Object { $_ -match '^terminate i-new' }).Count | Should Be 0
    }

    It 'already on the version: nothing to do' {
        New-AsgSim -Instances @(@{ Id = 'i-cur1'; Version = '7'; Az = 'a' }) -Min 1
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $r.Replaced | Should Be 0
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        Assert-MockCalled Set-AsgProtection -Times 0 -Exactly -Scope It
    }

    It '0 instances (session ended): nothing to do, also with -ReplaceIds' {
        New-AsgSim -Instances @() -Min 0 -Desired 0
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7'
        $r.Ok | Should Be $true
        $r.Replaced | Should Be 0
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' -ReplaceIds @()
        $r.Ok | Should Be $true
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        Assert-MockCalled Set-AsgLaunchTemplateVersion -Times 0 -Exactly -Scope It
        Assert-MockCalled Set-AsgProtection -Times 0 -Exactly -Scope It
    }

    It '-ReplaceIds replaces instances on the same version (zero-downtime test, new secret)' {
        New-AsgSim -Instances @(@{ Id = 'i-cur1'; Version = '7'; Az = 'a' }) -Min 1
        $r = Invoke-AsgReplacement -TargetGroupArn 'tg' -Version '7' -ReplaceIds @('i-cur1')
        $r.Ok | Should Be $true
        $r.Replaced | Should Be 1
        @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-new1'
        Assert-MockCalled Set-AsgLaunchTemplateVersion -Times 0 -Exactly -Scope It
        $global:EplSim.MinHealthy | Should Be 1
    }

    It 'Select-AsgOldInstance takes an old one the target group does not see as healthy first, then the fuller AZ' {
        $all = @(@{ Id = 'i-1'; Az = 'a'; State = 'InService' }, @{ Id = 'i-2'; Az = 'b'; State = 'InService' }, @{ Id = 'i-3'; Az = 'b'; State = 'InService' })
        (Select-AsgOldInstance @($all[0], $all[1]) $all @{ 'i-1' = 'unhealthy'; 'i-2' = 'healthy' }).Id | Should Be 'i-1'
        (Select-AsgOldInstance @($all[0], $all[1]) $all @{ 'i-1' = 'healthy'; 'i-2' = 'healthy' }).Id | Should Be 'i-2'
    }
}

Describe 'deploy-asg.ps1 without instance refresh' {
    $deploy = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'deploy-asg.ps1')
    $steps = (Get-Command Invoke-AsgDeploy).ScriptBlock.ToString()   # steps 5-8 (common.ps1)
    It 'never asks for an instance refresh' { ($deploy + $steps) | Should Not Match 'instance-refresh' }
    It 'runs steps 5-8 through Invoke-AsgDeploy' { $deploy | Should Match '\$target = Invoke-AsgDeploy -StackStatus \$stackStatus' }
    It 'updates the stack, puts the group on the stack version, then replaces' {
        $stack = $steps.IndexOf('Start-StackChange $AsgStack $TemplatePath $Parameters)')
        $version = $steps.IndexOf('Set-AsgLaunchTemplateVersion $asgOut')
        $replace = $steps.IndexOf('$r = Invoke-AsgReplacement')
        $stack | Should BeGreaterThan 0
        $version | Should BeGreaterThan $stack
        $replace | Should BeGreaterThan $version
    }
    It 'with 0 instances it stops after the version (no replacement call)' {
        $steps | Should Match 'if \(\$live\.Count -eq 0\) \{\s+Write-Host "7\. 0 instances: nothing to replace'
    }
    It 'undoes an interrupted replacement first, then checks what must hold, before the secret and the uploads' {
        $deploy.IndexOf('(Restore-AsgDeploy)') | Should BeGreaterThan 0
        $deploy.IndexOf('Assert-AsgDeployReady -Strategy') | Should BeGreaterThan $deploy.IndexOf('(Restore-AsgDeploy)')
        $deploy.IndexOf('secretsmanager describe-secret') | Should BeGreaterThan $deploy.IndexOf('Assert-AsgDeployReady -Strategy')
    }
    It 'stops on UPDATE_ROLLBACK_FAILED with the recovery commands' {
        $deploy | Should Match "stackStatus -eq 'UPDATE_ROLLBACK_FAILED'\) \{ Show-RollbackFailedHelp"
        $steps | Should Match "final -eq 'UPDATE_ROLLBACK_FAILED'"
    }
}

Describe 'deploy-asg steps 1 and 5-8 on the simulator (Assert-AsgDeployReady, Invoke-AsgDeploy)' {
    . $AsgSimMocks
    # The stack: Start-StackChange answers $global:EplStack.Changed; Wait-StackStable gives $global:EplStack.Final and plays
    # what CloudFormation does to the group: UPDATE_COMPLETE moves it to version 7, OnWait runs during the wait
    Mock Get-StackStatus { 'CREATE_COMPLETE' }
    Mock Start-StackChange { [void]$global:EplSim.Log.Add('stack change'); $global:EplStack.Changed }
    Mock Wait-StackStable {
        if ($global:EplStack.OnWait) { & $global:EplStack.OnWait }
        if ($global:EplStack.Final -eq 'UPDATE_COMPLETE') { $global:EplSim.Version = '7' }
        [void]$global:EplSim.Log.Add("stack $($global:EplStack.Final)")
        $global:EplStack.Final
    }
    Mock Get-StackOutputs { @{ LaunchTemplateVersion = '7'; LaunchTemplateId = 'lt-1'; TargetGroupArn = 'tg'; DnsName = 'alb.example' } }
    Mock Show-StackFailures {}
    Mock Show-RollbackFailedHelp {}
    Mock Wait-TargetsHealthy { $global:EplStack.WaitedFor = $Count; $true }
    Mock Invoke-WebRequest { @{ StatusCode = 200 } }
    Mock Wait-AsgEmpty { $true }
    Mock Invoke-Aws { throw "unexpected aws call: $($args -join ' ')" }
    function New-Stack($Final = 'UPDATE_COMPLETE', $Changed = $true, $OnWait = $null) {
        $global:EplStack = @{ Final = $Final; Changed = $Changed; OnWait = $OnWait; WaitedFor = -1 }
    }
    $deployArgs = @{ StackStatus = 'UPDATE_COMPLETE'; TemplatePath = 'asg.yaml'; Parameters = @{} }

    It 'rolling: stack, the group on the new version, replacement, checks against the desired size then' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Version '6'
        New-Stack
        Invoke-AsgDeploy @deployArgs | Should Be '7'
        @(Get-SimLive | ForEach-Object { "$($_.Id) v$($_.Version)" }) -join ',' | Should Be 'i-new1 v7'
        $global:EplStack.WaitedFor | Should Be 1
        $global:EplSim.MinHealthy | Should Be 1
        @(Get-SimProtected).Count | Should Be 0
    }

    It 'rolling: a scale-out during the stack update is kept (no size put back), and step 8 waits for that many (D6)' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Max 3 -Version '6'
        New-Stack -OnWait { Set-AsgSize 1 2 }
        Invoke-AsgDeploy @deployArgs | Should Be '7'
        $global:EplSim.Desired | Should Be 2
        @(Get-SimLive | Where-Object { $_.Version -ne '7' }).Count | Should Be 0
        $global:EplStack.WaitedFor | Should Be 2
        @($global:EplSim.Log | Where-Object { $_ -eq 'size 1/1' }).Count | Should Be 0
    }

    It 'recreate: the group goes to 0 first and its sizes come back after the stack' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Version '6'
        New-Stack
        Invoke-AsgDeploy @deployArgs -Strategy recreate | Should Be '7'
        (Get-SimLogIndex 'size 0/0') | Should BeLessThan (Get-SimLogIndex 'stack change')
        (Get-SimLogIndex 'size 1/1') | Should BeGreaterThan (Get-SimLogIndex 'stack UPDATE_COMPLETE')
        $global:EplSim.Desired | Should Be 1
    }

    It 'UPDATE_ROLLBACK_FAILED with the group left on the new version: version back, nothing replaced, exit with the help' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Version '6'
        New-Stack -Final 'UPDATE_ROLLBACK_FAILED' -OnWait { $global:EplSim.Version = '7' }
        { Invoke-AsgDeploy @deployArgs } | Should Throw 'UPDATE_ROLLBACK_FAILED'
        $global:EplSim.Version | Should Be '6'
        Assert-MockCalled Show-RollbackFailedHelp -Times 1 -Exactly -Scope It
        Assert-MockCalled Set-AsgProtection -Times 0 -Exactly -Scope It
        @(Get-SimLive | ForEach-Object { $_.Id }) -join ',' | Should Be 'i-old1'
    }

    It 'a rollback that reset MinSize to the template 0: sizes put back (D13)' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Version '6'
        New-Stack -Final 'UPDATE_ROLLBACK_COMPLETE' -OnWait { $global:EplSim.Min = 0 }
        { Invoke-AsgDeploy @deployArgs } | Should Throw 'rolled back'
        $global:EplSim.Min | Should Be 1
        $global:EplSim.Desired | Should Be 1
    }

    It 'step 1: scale-in protection not allowed: throws before anything changes' {
        New-AsgSim -Instances @(@{ Id = 'i-old1'; Version = '6'; Az = 'a' }) -Min 1 -Version '6' -DenyProtection
        { Assert-AsgDeployReady -Strategy rolling } | Should Throw 'SetInstanceProtection is not allowed'
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
        Assert-MockCalled Set-AsgProtection -Times 0 -Exactly -Scope It
        Assert-MockCalled Set-AsgLaunchTemplateVersion -Times 0 -Exactly -Scope It
        { Assert-AsgDeployReady -Strategy recreate } | Should Not Throw
    }

    It 'step 1: at the maximum, or epl-asg-autostop within the deploy: throws, nothing changed (D5, D8)' {
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '6'; Az = 'a' }, @{ Id = 'i-2'; Version = '6'; Az = 'b' }, @{ Id = 'i-3'; Version = '6'; Az = 'a' }) -Max 3
        { Assert-AsgDeployReady } | Should Throw 'maximum (3 of 3)'
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '6'; Az = 'a' }) -AutoStop ([datetime]'2026-12-01T00:40:00')
        { Assert-AsgDeployReady -TimeoutMinutes 30 } | Should Throw 'epl-asg-autostop sets the group to 0'
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '6'; Az = 'a' }) -AutoStop ([datetime]'2026-12-01T00:51:00')
        { Assert-AsgDeployReady -TimeoutMinutes 30 } | Should Not Throw
        Assert-MockCalled Set-AsgSize -Times 0 -Exactly -Scope It
    }

    It 'step 1: 0 instances needs nothing (no permission question); epl-alb missing with instances stops' {
        New-AsgSim -Instances @() -Min 0 -Desired 0 -DenyProtection
        { Assert-AsgDeployReady } | Should Not Throw
        Assert-MockCalled Test-AsgProtectionAllowed -Times 0 -Exactly -Scope It
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '6'; Az = 'a' })
        Mock Get-StackStatus { $null }
        { Assert-AsgDeployReady } | Should Throw 'epl-alb is missing'
        Mock Get-StackStatus { 'CREATE_COMPLETE' }
    }
}

Describe 'Clear-AsgProtection (session-start/end after an interrupted deploy)' {
    . $AsgSimMocks
    It 'a protected instance survives desired 0 unless the protection comes off first (why the session scripts call it)' {
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '7'; Az = 'a' }) -Min 1
        Set-AsgProtection @('i-1') $true
        Set-AsgSize 0 0
        @(Get-SimLive).Count | Should Be 1
        Clear-AsgProtection | Should Be $true
        @(Get-SimLive).Count | Should Be 0
    }
    It 'session-end order: protection off, then 0 instances; the state file is gone' {
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '7'; Az = 'a' }, @{ Id = 'i-2'; Version = '7'; Az = 'b' }) -Min 1
        Set-AsgProtection @('i-1', 'i-2') $true
        Write-AsgDeployState ([ordered]@{ group = 'epl-asg'; origMin = 1; raisedMin = 3 })
        Clear-AsgProtection | Should Be $true
        Set-AsgSize 0 0
        @(Get-SimLive).Count | Should Be 0
        Read-AsgDeployState | Should Be $null
    }
    It 'nothing protected: no protection call at all (works where SetInstanceProtection is not allowed)' {
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '7'; Az = 'a' }) -Min 1 -DenyProtection
        Clear-AsgProtection | Should Be $true
        Assert-MockCalled Set-AsgProtection -Times 0 -Exactly -Scope It
    }
    It 'cannot take it off: a loud warning with the command to run by hand, no error' {
        New-AsgSim -Instances @(@{ Id = 'i-1'; Version = '7'; Az = 'a' }) -Min 1
        $global:EplSim.Instances[0].Protected = $true
        $global:EplSim.DenyProtection = $true
        Clear-AsgProtection | Should Be $false
        Assert-MockCalled Write-Warning -Scope It -ParameterFilter { $Message -match '^!!! .*set-instance-protection --auto-scaling-group-name epl-asg --instance-ids i-1 --no-protected-from-scale-in' }
    }
}

Describe 'deploy-app.ps1 news thumbnail switch' {
    $app = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'deploy-app.ps1')
    It 'passes NewsThumbnails only when -NewsThumbnails is given (otherwise the stack keeps its value)' {
        $app | Should Match "\[ValidateSet\('on', 'off'\)\]\[string\]\`$NewsThumbnails"
        $app | Should Match 'if \(\$NewsThumbnails\) \{ \$overrides \+= "NewsThumbnails=\$NewsThumbnails" \}'
        @([regex]::Matches($app, 'NewsThumbnails=')).Count | Should Be 1
    }
}

Describe '9-b predict batch in the session and deploy scripts' {
    $start = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'session-start.ps1')
    $end = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'session-end.ps1')
    $app = Get-Content -Raw -LiteralPath (Join-Path $awsDir 'deploy-app.ps1')
    It 'session-start runs the predict batch after RDS and 6b, then turns its schedule on in step 7' {
        $rds = $start.IndexOf('wait db-instance-available')
        $b6 = $start.IndexOf('# 6b')
        $c6 = $start.IndexOf('# 6c')
        $run = $start.IndexOf('Invoke-Fn $PredictFunction')
        $s7 = $start.IndexOf("# 7`n")
        if ($s7 -lt 0) { $s7 = $start.IndexOf("# 7`r`n") }
        $enable = $start.IndexOf('enable-rule --name $PredictRule')
        @($rds, $b6, $c6, $run, $s7, $enable) | ForEach-Object { $_ | Should BeGreaterThan 0 }
        ($rds -lt $b6 -and $b6 -lt $c6 -and $c6 -lt $run -and $run -lt $s7 -and $s7 -lt $enable) | Should Be $true
    }
    It 'session-start asks whether the function exists and has -SkipPredict, which does not turn the schedule on' {
        $start | Should Match 'Test-LambdaExists \$PredictFunction'
        $start | Should Match '\[switch\]\$SkipPredict'
        $guard = $start.LastIndexOf('if ($predictDeployed -and -not $SkipPredict) {', $start.IndexOf('enable-rule --name $PredictRule'))
        $guard | Should BeGreaterThan $start.IndexOf("Write-Host '7. Loader schedule enabled")
    }
    It 'a failed existence check in 6c only warns: nothing is invoked and step 7 will not turn the schedule on (L10)' {
        # Runs the real 6c block (from '# 6c' to '# 7') with fakes: Test-LambdaExists fails with a non-NotFound error
        $from = $start.IndexOf('# 6c')
        $to = $start.IndexOf("# 7`n")
        if ($to -lt 0) { $to = $start.IndexOf("# 7`r`n") }
        $block = [ScriptBlock]::Create($start.Substring($from, $to - $from))
        $script:invoked = 0
        function Test-LambdaExists { throw 'aws lambda get-function failed (exit 255): AccessDenied' }
        function Invoke-Fn { $script:invoked++ }
        $appDeployed = $true
        $SkipPredict = $false
        $predictDeployed = 'unset'
        $ErrorActionPreference = 'Stop'
        $out = . $block 3>&1 6>&1 | Out-String
        $ErrorActionPreference = 'Continue'
        $predictDeployed | Should Be $false
        $script:invoked | Should Be 0
        $out | Should Match 'could not check whether epl-predict-batch exists \(aws lambda get-function failed \(exit 255\): AccessDenied\); skipped'
    }
    It 'session-start never stops on a predict failure (warning only, like 6b)' {
        $c6 = $start.Substring($start.IndexOf('# 6c'), $start.IndexOf('enable-rule --name $LoaderRule') - $start.IndexOf('# 6c'))
        $c6 | Should Match 'try \{'
        $c6 | Should Match '\} catch \{'
        $c6 | Should Not Match 'throw'
    }
    It 'session-end turns the predict schedule off before it stops RDS' {
        $off = $end.IndexOf('disable-rule --name $PredictRule')
        $off | Should BeGreaterThan 0
        $off | Should BeLessThan $end.IndexOf('stop-db-instance')
    }
    It 'deploy-app passes the predict code key and password only with a pinned zip, and keeps the schedule state' {
        @([regex]::Matches($app, 'CodeKeyPredictBatch=')).Count | Should Be 1
        @([regex]::Matches($app, 'DbPredictPassword=')).Count | Should Be 1
        $inside = $app.IndexOf('if ($predict) {')
        $inside | Should BeGreaterThan 0
        $app.IndexOf('inputsPinned') | Should BeGreaterThan $inside
        $app.IndexOf('inputsPinned') | Should BeLessThan $app.IndexOf('CodeKeyPredictBatch=')
        $app.IndexOf("Get-Required `$cfg 'RDS_PREDICT_PASSWORD'") | Should BeGreaterThan $inside
        $app.IndexOf('} else {', $inside) | Should BeGreaterThan $app.IndexOf('DbPredictPassword=')
        $app | Should Match 'PredictScheduleState=\$predictState'
        $app | Should Match '\$predictState = Get-RuleState \$PredictRule'
    }
    It 'common.ps1 names the predict function and rule' {
        $PredictRule | Should Be 'epl-predict-batch'
        $PredictFunction | Should Be 'epl-predict-batch'
        ($ModelSources | ConvertFrom-Json).Count | Should Be 4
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

$env:PATH = $EplSavedPath
Remove-Item -LiteralPath $EplNoAws -Recurse -Force
Remove-Item -LiteralPath $DeployStatePath -ErrorAction SilentlyContinue
