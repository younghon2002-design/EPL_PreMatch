# Learner Lab session end (infra/runbook.md section 3). Order:
#   1 loader schedule off, predict batch schedule off (both need RDS; session-start turns them on again)
#   2 scale-in protection left by an interrupted deploy-asg.ps1 off (it would keep instances at 0), epl-asg to 0 and
#     wait until its instances are gone, remove the epl-asg-autostop action
#   3 delete epl-alb (billed by the hour, also while the lab is off) and wait
#   4 RDS stop (after 2: no web server may boot without the DB)
#   5 spare EC2 epl-web: session SSH/8080 rules removed, stopped, wait until stopped
#   6 billed leftovers check (ALB, EC2, public IPv4, elastic IP, NAT, free EBS, RDS); exit code 1 if something is left
# Then record the credits and press End Lab. Steps 2-3 are skipped when the 8-b stacks do not exist.
. (Join-Path $PSScriptRoot 'common.ps1')
$cfg = Read-EnvAws
$instanceId = Get-Required $cfg 'BACKEND_INSTANCE_ID'

# 1
if ($null -eq (Get-RuleState $LoaderRule)) {
    Write-Host '1. No loader rule (app stack not deployed yet); skipped'
} else {
    Invoke-Aws events disable-rule --name $LoaderRule | Out-Null
    Write-Host '1. Loader schedule disabled (the next session starts it after RDS is up)'
}
if ($null -ne (Get-RuleState $PredictRule)) {
    Invoke-Aws events disable-rule --name $PredictRule | Out-Null
    Write-Host '   Predict batch schedule disabled (the next session starts it after RDS is up)'
}

# 2
$asg = Get-AsgState
if ($null -eq $asg) {
    Write-Host "2. No $AsgName group (8-b not deployed); skipped"
} else {
    Clear-AsgProtection | Out-Null
    if ($asg.Min -gt 0 -or $asg.Desired -gt 0 -or $asg.Instances.Count -gt 0) {
        Set-AsgSize 0 0
        if (Wait-AsgEmpty 10) {
            Write-Host "2. $AsgName at 0 instances"
        } else {
            Write-Warning "$AsgName still has instances after 10 minutes (terminating); the check in step 6 shows them"
        }
    } else {
        Write-Host "2. $AsgName already at 0"
    }
    if (Remove-AsgAutoStop) { Write-Host "   $AsgAutoStopAction removed" }
}

# 3
$albStatus = Get-StackStatus $AlbStack
if ($null -eq $albStatus) {
    Write-Host "3. No $AlbStack stack"
} else {
    Invoke-Aws cloudformation delete-stack --stack-name $AlbStack | Out-Null
    $final = Wait-StackStable $AlbStack 15
    if ($final -eq 'DELETED') {
        Write-Host "3. $AlbStack deleted (ALB, listener, scaling policy, dashboard)"
    } else {
        Show-StackFailures $AlbStack
        Write-Warning "$AlbStack is $($final): delete it in the CloudFormation console before End Lab (the ALB bills by the hour)"
    }
}

# 4
$dbState = Invoke-Aws rds describe-db-instances --db-instance-identifier $DbInstanceId --query 'DBInstances[0].DBInstanceStatus' --output text
if ($dbState -eq 'available') {
    Invoke-Aws rds stop-db-instance --db-instance-identifier $DbInstanceId | Out-Null
    Write-Host "4. RDS stopping. It starts again by itself after 7 days: open a session within 6 days or follow runbook section 4. Stopped on $(Get-Date -Format yyyy-MM-dd)"
} else {
    Write-Host "4. RDS is $dbState (not stopped by this script)"
}

# 5
$sg = Invoke-Aws ec2 describe-instances --instance-ids $instanceId --query 'Reservations[0].Instances[0].SecurityGroups[0].GroupId' --output text
$rules = Invoke-Aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$sg" --output json | ConvertFrom-Json
foreach ($rule in $rules.SecurityGroupRules) {
    if (-not $rule.IsEgress -and $rule.Description -eq $SessionRuleDescription) {
        Invoke-Aws ec2 revoke-security-group-ingress --group-id $sg --security-group-rule-ids $rule.SecurityGroupRuleId | Out-Null
    }
}
Invoke-Aws ec2 stop-instances --instance-ids $instanceId | Out-Null
Invoke-Aws ec2 wait instance-stopped --instance-ids $instanceId | Out-Null
Write-Host '5. Spare EC2 epl-web stopped; session SSH/8080 rules removed'

# 6
Write-Host '6. Billed leftovers'
$clean = Test-BilledLeftovers
Write-Host '7. Record the credit amount (runbook credit table), then End Lab.'
if (-not $clean) { exit 1 }
