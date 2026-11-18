# Learner Lab session end (infra/runbook.md section 3): loader schedule off, RDS and EC2 stopped, session SSH/8080
# rules removed. Then record the credits and press End Lab.
. (Join-Path $PSScriptRoot 'common.ps1')
$cfg = Read-EnvAws
$instanceId = Get-Required $cfg 'BACKEND_INSTANCE_ID'

if ($null -eq (Get-RuleState $LoaderRule)) {
    Write-Host '1. No loader rule (app stack not deployed yet); skipped'
} else {
    Invoke-Aws events disable-rule --name $LoaderRule | Out-Null
    Write-Host '1. Loader schedule disabled (the next session starts it after RDS is up)'
}

$dbState = Invoke-Aws rds describe-db-instances --db-instance-identifier $DbInstanceId --query 'DBInstances[0].DBInstanceStatus' --output text
if ($dbState -eq 'available') {
    Invoke-Aws rds stop-db-instance --db-instance-identifier $DbInstanceId | Out-Null
    Write-Host "2. RDS stopping. It starts again by itself after 7 days: open a session within 6 days or follow runbook section 4. Stopped on $(Get-Date -Format yyyy-MM-dd)"
} else {
    Write-Host "2. RDS is $dbState (not stopped by this script)"
}

$sg = Invoke-Aws ec2 describe-instances --instance-ids $instanceId --query 'Reservations[0].Instances[0].SecurityGroups[0].GroupId' --output text
$rules = Invoke-Aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$sg" --output json | ConvertFrom-Json
foreach ($rule in $rules.SecurityGroupRules) {
    if (-not $rule.IsEgress -and $rule.Description -eq $SessionRuleDescription) {
        Invoke-Aws ec2 revoke-security-group-ingress --group-id $sg --security-group-rule-ids $rule.SecurityGroupRuleId | Out-Null
    }
}
Invoke-Aws ec2 stop-instances --instance-ids $instanceId | Out-Null
Write-Host '3. EC2 stopping; session SSH/8080 rules removed'
Write-Host '4. Record the credit amount (runbook credit table), then End Lab.'
