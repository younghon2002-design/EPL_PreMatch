"""infra/aws/asg.yaml·alb.yaml 구조 확인 (8-b, AWS를 부르지 않는다. cfn-lint는 따로 돌린다: infra/runbook.md 1-c).

지키는 것: 공개 범위(ALB 80만 0.0.0.0/0, 웹 서버 8080은 ALB 보안 그룹에서만, RDS는 규칙 하나만 추가),
Learner Lab 한도(ASG 최대 3), RDS가 잠깐 안 될 때 교체가 반복되지 않는 헬스 체크, 배포 실패 시 되돌림,
템플릿·user data에 비밀이 없음, 만들면 안 되는 리소스(IAM·NAT·CloudFront·탄력적 IP)가 없음.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

AWS_DIR = Path(__file__).resolve().parents[2] / "infra" / "aws"


class CfnLoader(yaml.SafeLoader):
    pass


def _tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {"!" + suffix: value}


CfnLoader.add_multi_constructor("!", _tag)


def load(name):
    return yaml.load((AWS_DIR / name).read_text(encoding="utf-8"), Loader=CfnLoader)


@pytest.fixture(scope="module")
def asg():
    return load("asg.yaml")


@pytest.fixture(scope="module")
def alb():
    return load("alb.yaml")


def of_type(template, resource_type):
    return {name: r for name, r in template["Resources"].items() if r["Type"] == resource_type}


def ingress_rules(template):
    """(그룹 참조, 규칙) 목록: 보안 그룹 안의 인그레스와 따로 둔 SecurityGroupIngress 모두."""
    rules = []
    for name, r in of_type(template, "AWS::EC2::SecurityGroup").items():
        for rule in r["Properties"].get("SecurityGroupIngress", []):
            rules.append(({"!Ref": name}, rule))
    for r in of_type(template, "AWS::EC2::SecurityGroupIngress").values():
        props = dict(r["Properties"])
        rules.append((props.pop("GroupId"), props))
    return rules


# ---------- 공개 범위 ----------

def test_only_the_alb_is_open_to_the_internet_and_only_on_80(asg):
    open_rules = [(group, rule) for group, rule in ingress_rules(asg) if rule.get("CidrIp") or rule.get("CidrIpv6")]
    assert open_rules == [({"!Ref": "AlbSecurityGroup"},
                           {"Description": "HTTP from the internet", "IpProtocol": "tcp", "FromPort": 80,
                            "ToPort": 80, "CidrIp": "0.0.0.0/0"})]


def test_web_servers_take_8080_from_the_alb_security_group_only(asg):
    web = [rule for group, rule in ingress_rules(asg) if group == {"!Ref": "WebSecurityGroup"}]
    assert len(web) == 1
    assert (web[0]["FromPort"], web[0]["ToPort"], web[0]["IpProtocol"]) == (8080, 8080, "tcp")
    assert web[0]["SourceSecurityGroupId"] == {"!Ref": "AlbSecurityGroup"}
    # SSH 없음 (Q3: Session Manager와 콘솔 출력으로 본다)
    assert all(rule.get("FromPort") != 22 for _, rule in ingress_rules(asg))
    assert "KeyName" not in asg["Resources"]["LaunchTemplate"]["Properties"]["LaunchTemplateData"]


def test_rds_gets_exactly_one_new_rule_from_the_web_servers(asg):
    rds = [rule for group, rule in ingress_rules(asg) if group == {"!Ref": "RdsSecurityGroupId"}]
    assert len(rds) == 1
    assert (rds[0]["FromPort"], rds[0]["ToPort"]) == (5432, 5432)
    assert rds[0]["SourceSecurityGroupId"] == {"!Ref": "WebSecurityGroup"}


def test_the_alb_can_only_talk_to_the_web_servers_on_8080(asg):
    alb_sg = asg["Resources"]["AlbSecurityGroup"]["Properties"]
    # 기본 '전체 허용' 아웃바운드를 지운다
    assert alb_sg["SecurityGroupEgress"] == [{"Description": "no other outbound", "IpProtocol": "-1",
                                              "CidrIp": "127.0.0.1/32"}]
    egress = [r["Properties"] for r in of_type(asg, "AWS::EC2::SecurityGroupEgress").values()
              if r["Properties"]["GroupId"] == {"!Ref": "AlbSecurityGroup"}]
    assert len(egress) == 1 and egress[0]["FromPort"] == 8080
    assert egress[0]["DestinationSecurityGroupId"] == {"!Ref": "WebSecurityGroup"}


def test_web_servers_go_out_on_443_and_to_rds_only(asg):
    web_sg = asg["Resources"]["WebSecurityGroup"]["Properties"]
    assert [(r["FromPort"], r["CidrIp"]) for r in web_sg["SecurityGroupEgress"]] == [(443, "0.0.0.0/0")]
    egress = [r["Properties"] for r in of_type(asg, "AWS::EC2::SecurityGroupEgress").values()
              if r["Properties"]["GroupId"] == {"!Ref": "WebSecurityGroup"}]
    assert [(e["FromPort"], e["DestinationSecurityGroupId"]) for e in egress] == [(5432, {"!Ref": "RdsSecurityGroupId"})]


def test_the_listener_is_plain_http_80_to_the_target_group(alb):
    listener = alb["Resources"]["Listener"]["Properties"]
    assert (listener["Port"], listener["Protocol"]) == (80, "HTTP")
    assert listener["DefaultActions"] == [{"Type": "forward", "TargetGroupArn": {"!Ref": "TargetGroupArn"}}]
    lb = alb["Resources"]["LoadBalancer"]["Properties"]
    assert lb["Scheme"] == "internet-facing" and lb["SecurityGroups"] == [{"!Ref": "AlbSecurityGroupId"}]


# ---------- 같은 서브넷 (다르면 한쪽 AZ의 대상이 영원히 unused) ----------

def test_the_asg_and_the_alb_take_the_same_subnet_list(asg, alb):
    for template in (asg, alb):
        assert template["Parameters"]["SubnetIds"]["Type"] == "List<AWS::EC2::Subnet::Id>"
    assert asg["Resources"]["AutoScalingGroup"]["Properties"]["VPCZoneIdentifier"] == {"!Ref": "SubnetIds"}
    assert alb["Resources"]["LoadBalancer"]["Properties"]["Subnets"] == {"!Ref": "SubnetIds"}


# ---------- ASG 대수·헬스·배포 ----------

def test_the_group_is_capped_at_3_and_starts_empty(asg):
    max_size = asg["Parameters"]["MaxSize"]
    assert max_size["MaxValue"] == 3 and max_size["Default"] <= 3       # Learner Lab 동시 9대, 20대 시도 시 정지
    props = asg["Resources"]["AutoScalingGroup"]["Properties"]
    assert props["MinSize"] == "0" and props["MaxSize"] == {"!Ref": "MaxSize"}
    # 원하는 대수는 세션 스크립트가 정한다. 템플릿에 두면 배포할 때마다 그 값으로 되돌아간다
    assert "DesiredCapacity" not in props


def test_health_check_does_not_depend_on_the_database(asg):
    tg = asg["Resources"]["TargetGroup"]["Properties"]
    assert tg["HealthCheckPath"] == "/actuator/health/readiness"    # db 지표 없음 (backend 테스트가 못 박는다)
    assert tg["Matcher"] == {"HttpCode": "200"} and tg["Port"] == 8080
    assert (tg["HealthCheckIntervalSeconds"], tg["HealthyThresholdCount"], tg["UnhealthyThresholdCount"]) == (15, 2, 3)
    assert {"Key": "deregistration_delay.timeout_seconds", "Value": "30"} in tg["TargetGroupAttributes"]
    props = asg["Resources"]["AutoScalingGroup"]["Properties"]
    assert props["HealthCheckType"] == "ELB" and props["HealthCheckGracePeriod"] >= 600
    assert props["TargetGroupARNs"] == [{"!Ref": "TargetGroup"}]


def test_the_stack_never_replaces_instances_itself(asg):
    group = asg["Resources"]["AutoScalingGroup"]
    # 11-26: Learner Lab이 autoscaling:StartInstanceRefresh를 거부해 업데이트와 롤백이 모두 실패했다.
    # 스택은 Launch Template 버전만 바꾸고, 교체는 deploy-asg.ps1이 한다(새 것 먼저, common.ps1 Invoke-AsgReplacement)
    assert set(group["UpdatePolicy"]) == {"AutoScalingScheduledAction"}
    # 배포가 세션 스크립트의 최소·원하는 대수를 0으로 되돌리지 않게
    assert group["UpdatePolicy"]["AutoScalingScheduledAction"] == {"IgnoreUnmodifiedGroupSizeProperties": True}
    assert "CreationPolicy" not in group
    # 헬스 실패 교체도 새 것을 먼저 (1대일 때 끊김 없음)
    assert group["Properties"]["InstanceMaintenancePolicy"] == {"MinHealthyPercentage": 100, "MaxHealthyPercentage": 200}
    # 축소와 deploy-asg.ps1의 대체 경로(지정 종료가 막힐 때 desired 줄이기)는 현재 버전이 아닌 것부터 지운다
    assert group["Properties"]["TerminationPolicies"] == ["OldestLaunchTemplate", "OldestInstance"]
    # Launch Template 버전을 따라간다 ($Latest가 아니라 숫자: 되돌림이 옛 버전으로 돌아갈 수 있게)
    assert group["Properties"]["LaunchTemplate"]["Version"] == {"!GetAtt": "LaunchTemplate.LatestVersionNumber"}
    text = (AWS_DIR / "asg.yaml").read_text(encoding="utf-8")
    assert "AutoScalingInstanceRefresh" not in text and "AutoScalingRollingUpdate" not in text
    assert "AutoScalingReplacingUpdate" not in text


def test_launch_template_uses_lab_profile_imdsv2_and_a_pinned_ami(asg):
    data = asg["Resources"]["LaunchTemplate"]["Properties"]["LaunchTemplateData"]
    assert data["IamInstanceProfile"] == {"Name": "LabInstanceProfile"}
    assert data["MetadataOptions"]["HttpTokens"] == "required"
    assert data["MetadataOptions"]["HttpPutResponseHopLimit"] == 1
    assert data["ImageId"] == {"!Ref": "ImageId"}
    assert asg["Parameters"]["ImageId"]["Type"] == "AWS::EC2::Image::Id"   # SSM 별칭이 아니라 고정 ID
    nic = data["NetworkInterfaces"][0]
    assert nic["AssociatePublicIpAddress"] is True and nic["Groups"] == [{"!Ref": "WebSecurityGroup"}]
    assert "SecurityGroupIds" not in data                                   # NetworkInterfaces와 함께 못 씀


# ---------- 비밀 ----------

def user_data(asg):
    return asg["Resources"]["LaunchTemplate"]["Properties"]["LaunchTemplateData"]["UserData"]["Fn::Base64"]["!Sub"]


def test_user_data_has_no_secrets_and_carries_the_jar_identity(asg):
    text = user_data(asg)
    assert not re.search(r"password|secretstring|token", text, re.IGNORECASE)
    assert "--db-secret-id \"${DbSecretId}\"" in text                       # 이름만 넘기고 값은 인스턴스가 읽는다
    # jar가 바뀌면 user data가 바뀌어 새 버전이 생긴다 (deploy-asg.ps1이 다른 버전의 인스턴스를 교체하게)
    assert "${JarKey}" in text and "${JarSha256}" in text
    assert "sha256sum -c" in text and "set -euo pipefail" in text and "set -x" not in text


@pytest.mark.parametrize("name", ["asg.yaml", "alb.yaml"])
def test_no_noecho_parameters(name):
    params = load(name)["Parameters"]
    assert not [p for p, spec in params.items() if spec.get("NoEcho")]


# ---------- 만들지 않는 리소스 (네 템플릿 모두) ----------

FORBIDDEN = re.compile(r"^AWS::(IAM::|EC2::NatGateway|EC2::EIP|CloudFront::)")


@pytest.mark.parametrize("name", ["base.yaml", "app.yaml", "asg.yaml", "alb.yaml"])
def test_no_iam_nat_cloudfront_or_elastic_ip(name):
    types = {r["Type"] for r in load(name)["Resources"].values()}
    assert not [t for t in types if FORBIDDEN.match(t)]


def test_new_stacks_leave_vpc_subnets_and_route_tables_alone(asg, alb):
    for template in (asg, alb):
        types = {r["Type"] for r in template["Resources"].values()}
        assert not [t for t in types if re.match(r"^AWS::EC2::(VPC|Subnet|RouteTable|Route|InternetGateway|VPCEndpoint)", t)]


# ---------- 확장 정책·대시보드 ----------

def test_scaling_follows_alb_requests_per_target_of_this_group(alb):
    policy = alb["Resources"]["RequestsPerTargetPolicy"]
    assert policy["DependsOn"] == "Listener"                                # 대상 그룹이 ALB에 붙은 뒤
    config = policy["Properties"]["TargetTrackingConfiguration"]
    spec = config["PredefinedMetricSpecification"]
    assert spec["PredefinedMetricType"] == "ALBRequestCountPerTarget"
    assert spec["ResourceLabel"] == {"!Sub": "${LoadBalancer.LoadBalancerFullName}/${TargetGroupFullName}"}
    assert config["TargetValue"] == {"!Ref": "RequestsPerTarget"} and config["DisableScaleIn"] is False
    assert alb["Parameters"]["RequestsPerTarget"]["Default"] == 600


def dashboard(alb):
    body = alb["Resources"]["Dashboard"]["Properties"]["DashboardBody"]["!Sub"]
    values = {"AWS::Region": "us-east-1", "AsgName": "epl-asg", "TargetGroupFullName": "targetgroup/epl-asg/abc",
              "LoadBalancer.LoadBalancerFullName": "app/epl-alb/def", "RequestsPerTarget": "600",
              "DbInstanceId": "epl-prematch-db"}
    filled = re.sub(r"\$\{([^}]+)\}", lambda m: values[m[1]], body)
    return json.loads(filled)


def test_dashboard_is_valid_json_with_the_five_demo_panels(alb):
    widgets = dashboard(alb)["widgets"]
    titles = [w["properties"]["title"] for w in widgets]
    for wanted in ("ASG instances", "Healthy targets", "Requests", "Response time", "CPU (%) per instance"):
        assert any(t.startswith(wanted) for t in titles), wanted
    assert all(w["properties"]["period"] == 60 for w in widgets)
    requests = next(w for w in widgets if w["properties"]["title"].startswith("Requests"))
    assert requests["properties"]["annotations"]["horizontal"][0]["value"] == 600
