"""infra/aws/app.yaml 구조 확인 (AWS를 부르지 않는다. cfn-lint는 따로 돌린다).

epl-lambda-errors 알람은 우리 함수 7개의 AWS/Lambda Errors 합만 본다: 계정 전체 지표(차원 없음)는 같은 Learner Lab
계정의 다른 Lambda 오류까지 세어 11-18에 4시간 ALARM이었다. 수식 알람은 ReturnData true가 정확히 하나여야 배포된다.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

from collect_lineups import handler as lineups

TEMPLATE = Path(__file__).resolve().parents[2] / "infra" / "aws" / "app.yaml"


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


@pytest.fixture(scope="module")
def resources():
    return yaml.load(TEMPLATE.read_text(encoding="utf-8"), Loader=CfnLoader)["Resources"]


def lambda_functions(resources):
    return {name for name, r in resources.items() if r["Type"] == "AWS::Lambda::Function"}


def test_the_errors_alarm_sums_exactly_our_functions(resources):
    alarm = resources["LambdaErrorsAlarm"]["Properties"]
    assert "MetricName" not in alarm and "Namespace" not in alarm  # 계정 전체 지표로 되돌리지 않는다
    metrics = alarm["Metrics"]
    returned = [m for m in metrics if m.get("ReturnData") is True]
    assert len(returned) == 1 and returned[0]["Expression"] == "SUM(METRICS())"
    stats = [m for m in metrics if "MetricStat" in m]
    # ReturnData를 빼면 기본값이 true라 배포가 거절된다: 명시한다
    assert all(m.get("ReturnData") is False for m in stats)
    refs = []
    for m in stats:
        metric = m["MetricStat"]["Metric"]
        assert (metric["Namespace"], metric["MetricName"]) == ("AWS/Lambda", "Errors")
        assert m["MetricStat"]["Stat"] == "Sum" and m["MetricStat"]["Period"] == 300
        dims = metric["Dimensions"]
        assert len(dims) == 1 and dims[0]["Name"] == "FunctionName"
        refs.append(dims[0]["Value"]["!Ref"])
    assert sorted(refs) == sorted(lambda_functions(resources)) and len(refs) == len(set(refs)) == 7
    assert len(metrics) <= 10  # 수식 알람의 지표 상한
    assert alarm["TreatMissingData"] == "notBreaching"
    assert alarm["Threshold"] == 1 and alarm["ComparisonOperator"] == "GreaterThanOrEqualToThreshold"


def test_the_failed_runs_alarm_still_counts_error_lines_of_every_function(resources):
    filters = [r["Properties"] for r in resources.values() if r["Type"] == "AWS::Logs::MetricFilter"]
    assert len(filters) == len(lambda_functions(resources))
    assert {f["FilterPattern"] for f in filters} == {'{ $.level = "ERROR" }'}
    assert resources["FailedRunsAlarm"]["Properties"]["MetricName"] == "FailedRuns"


# 예약 (6절, 11-23): 공식 선발 5분마다·창 35분, 적재는 같은 간격으로 3분 뒤

def every_minutes(expression):
    """cron(M/N * * * ? *) → (시작 분 M, 간격 N)."""
    match = re.fullmatch(r"cron\((\d+)/(\d+) \* \* \* \? \*\)", expression)
    assert match, expression
    return int(match[1]), int(match[2])


def test_lineups_run_every_5_minutes_within_the_handler_window(resources):
    rule = resources["RuleCollectLineups"]["Properties"]
    start, interval = every_minutes(rule["ScheduleExpression"])
    assert (start, interval) == (0, 5)
    assert rule["Targets"][0]["Input"] == "{}"                 # 창은 handler 기본값 (로컬·테스트·AWS가 같은 값)
    # 경기당 최대 확인 수 = 창 ÷ 간격 = 7 (킥오프 35·30·…·5분 전, runbook 2절 API-Football 예산이 쓰는 값)
    assert lineups.DEFAULT_WINDOW_MINUTES % interval == 0 and lineups.DEFAULT_WINDOW_MINUTES // interval == 7


def test_the_loader_runs_3_minutes_after_each_lineups_run(resources):
    start, interval = every_minutes(resources["RuleCollectLineups"]["Properties"]["ScheduleExpression"])
    rule = resources["RuleLoadToRds"]["Properties"]
    # 같은 간격이라 수집마다 적재가 한 번 따라오고, 3분 뒤라 지금(10분 간격·3분 뒤)보다 화면 반영이 늦어지는 경우가 없다
    assert every_minutes(rule["ScheduleExpression"]) == (start + 3, interval)
    assert json.loads(rule["Targets"][0]["Input"]) == {"mode": "pending", "days": 2, "entryPoint": "schedule"}
