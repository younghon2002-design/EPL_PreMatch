# What is still billed by the hour (infra/runbook.md section 3): load balancers, stack epl-alb, epl-asg instances,
# running EC2, public IPv4 addresses, elastic IPs, NAT gateways, unattached EBS volumes, RDS not stopped.
# Read-only. session-end.ps1 runs the same check as its last step. Exit code 1 when something is left.
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not (Test-BilledLeftovers)) { exit 1 }
