# Creates or updates stack epl-base (S3, gateway endpoint, security groups, RDS). infra/runbook.md section 1.
# Reads RDS_MASTER_PASSWORD and BACKEND_INSTANCE_ID from .env.aws. Prints no secrets.
# The password reaches the AWS CLI as a process argument on this machine (not in shell history, not printed).
param(
    [string]$StackName = 'epl-base',
    [string[]]$AvoidAz = @('us-east-1e')  # db.t3.micro / t3 are not offered in every AZ
)
. (Join-Path $PSScriptRoot 'common.ps1')

$cfg = Read-EnvAws
$password = Get-Required $cfg 'RDS_MASTER_PASSWORD'
$instanceId = Get-Required $cfg 'BACKEND_INSTANCE_ID'

$vpc = Invoke-Aws ec2 describe-vpcs --filters 'Name=isDefault,Values=true' --query 'Vpcs[0].VpcId' --output text
if (-not $vpc -or $vpc -eq 'None') { throw 'No default VPC' }
$subnetRows = Invoke-Aws ec2 describe-subnets --filters "Name=vpc-id,Values=$vpc" 'Name=default-for-az,Values=true' `
    --query 'Subnets[].[AvailabilityZone,SubnetId]' --output text
$subnets = @($subnetRows -split "`r?`n" | ForEach-Object { , ($_ -split '\s+') } |
    Where-Object { $AvoidAz -notcontains $_[0] } | Sort-Object { $_[0] } | Select-Object -First 2)
if ($subnets.Count -lt 2) { throw 'Need two default subnets in different AZs' }
$subnetIds = ($subnets | ForEach-Object { $_[1] }) -join ','
$routeTable = Invoke-Aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$vpc" 'Name=association.main,Values=true' `
    --query 'RouteTables[0].RouteTableId' --output text
$prefixList = Invoke-Aws ec2 describe-prefix-lists --filters 'Name=prefix-list-name,Values=com.amazonaws.us-east-1.s3' `
    --query 'PrefixLists[0].PrefixListId' --output text
$backendSg = Invoke-Aws ec2 describe-instances --instance-ids $instanceId `
    --query 'Reservations[0].Instances[0].SecurityGroups[0].GroupId' --output text

Write-Host "VPC $vpc, subnets $subnetIds ($(($subnets | ForEach-Object { $_[0] }) -join ', ')), route table $routeTable"
Write-Host "S3 prefix list $prefixList, backend security group $backendSg"
Write-Host "Deploying $StackName (RDS creation takes 10-20 minutes)..."

Invoke-Aws cloudformation deploy --stack-name $StackName --template-file (Join-Path $PSScriptRoot 'base.yaml') `
    --no-fail-on-empty-changeset --parameter-overrides "VpcId=$vpc" "SubnetIds=$subnetIds" "RouteTableIds=$routeTable" `
    "S3PrefixListId=$prefixList" "BackendSecurityGroupId=$backendSg" "DbMasterPassword=$password" | Out-Null

$outputs = Get-StackOutputs $StackName
$outputs.GetEnumerator() | Sort-Object Name | ForEach-Object { Write-Host ("{0,-22} {1}" -f $_.Name, $_.Value) }
Write-Host 'Next: infra/ec2-deploy.md section "RDS" (CA file, env file, Flyway V1-V7), then infra/sql/loader-role.sql'
