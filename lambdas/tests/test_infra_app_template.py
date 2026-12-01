"""infra/aws/app.yaml 구조 확인 (AWS를 부르지 않는다. cfn-lint는 따로 돌린다).

epl-lambda-errors 알람은 우리 함수 8개(예측 배치가 있으면 9개)의 AWS/Lambda Errors 합만 본다: 계정 전체 지표(차원 없음)는 같은 Learner Lab
계정의 다른 Lambda 오류까지 세어 11-18에 4시간 ALARM이었다. 수식 알람은 ReturnData true가 정확히 하나여야 배포된다.
수식은 지표 10개까지라 그 뒤에 더한 함수(12-1 collect_player_info)는 epl-lambda-errors-2가 본다. 두 알람을 합치면 우리 함수 전부다.
"""

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest
import yaml

import build_zips
from collect_lineups import handler as lineups
from collect_player_info import handler as player_info
from collect_news import handler as news
from collect_news import rss, summarize
from predict_batch import handler as predict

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


def template():
    return yaml.load(TEMPLATE.read_text(encoding="utf-8"), Loader=CfnLoader)


def when_predict(node):
    """!If [HasPredictBatch, 있을 때, 없을 때] → (있을 때, 없을 때). 그 밖의 값은 (값, 값)."""
    if isinstance(node, dict) and "!If" in node:
        condition, present, absent = node["!If"]
        assert condition == "HasPredictBatch"
        return present, absent
    return node, node


PREDICT_RESOURCES = ("PredictBatch", "LogPredictBatch", "AsyncPredictBatch", "RulePredictBatch", "PermPredictBatch",
                     "FailPredictBatch")


ERRORS_ALARMS = {"LambdaErrorsAlarm": "epl-lambda-errors", "LambdaErrorsAlarm2": "epl-lambda-errors-2"}


def test_the_errors_alarms_together_sum_exactly_our_functions(resources):
    assert {n for n, r in resources.items() if r["Type"] == "AWS::CloudWatch::Alarm"} == {*ERRORS_ALARMS,
                                                                                          "FailedRunsAlarm"}
    refs, conditional = [], []
    for name, alarm_name in ERRORS_ALARMS.items():
        alarm = resources[name]["Properties"]
        assert alarm["AlarmName"] == alarm_name
        assert "MetricName" not in alarm and "Namespace" not in alarm  # 계정 전체 지표로 되돌리지 않는다
        metrics = alarm["Metrics"]
        conditional += [m for m in metrics if "!If" in m]
        metrics = [when_predict(m)[0] for m in metrics]
        returned = [m for m in metrics if m.get("ReturnData") is True]
        assert len(returned) == 1 and returned[0]["Expression"] == "SUM(METRICS())"
        stats = [m for m in metrics if "MetricStat" in m]
        # ReturnData를 빼면 기본값이 true라 배포가 거절된다: 명시한다
        assert all(m.get("ReturnData") is False for m in stats)
        for m in stats:
            metric = m["MetricStat"]["Metric"]
            assert (metric["Namespace"], metric["MetricName"]) == ("AWS/Lambda", "Errors")
            assert m["MetricStat"]["Stat"] == "Sum" and m["MetricStat"]["Period"] == 300
            dims = metric["Dimensions"]
            assert len(dims) == 1 and dims[0]["Name"] == "FunctionName"
            refs.append(dims[0]["Value"]["!Ref"])
        assert len(metrics) <= 10  # 수식 알람의 지표 상한
        assert alarm["TreatMissingData"] == "notBreaching" and alarm["EvaluationPeriods"] == 1
        assert alarm["Threshold"] == 1 and alarm["ComparisonOperator"] == "GreaterThanOrEqualToThreshold"
        assert alarm["AlarmActions"] == resources["FailedRunsAlarm"]["Properties"]["AlarmActions"]
    # 예측 배치 m9는 그 함수가 있을 때만 (없으면 AWS::NoValue로 빠진다)
    assert len(conditional) == 1 and when_predict(conditional[0])[1] == {"!Ref": "AWS::NoValue"}
    assert sorted(refs) == sorted(lambda_functions(resources)) and len(refs) == len(set(refs)) == 10


def test_the_failed_runs_alarm_still_counts_error_lines_of_every_function(resources):
    filters = [r["Properties"] for r in resources.values() if r["Type"] == "AWS::Logs::MetricFilter"]
    assert len(filters) == len(lambda_functions(resources))
    # 함수마다 자기 로그 그룹에 하나씩 (다른 함수의 그룹을 두 번 보면 개수는 같아도 한 함수의 ERROR를 못 센다)
    groups = [resources[n]["Properties"]["LoggingConfig"]["LogGroup"] for n in lambda_functions(resources)]
    assert sorted(f["LogGroupName"]["!Ref"] for f in filters) == sorted(g["!Ref"] for g in groups)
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


# 7-1 뉴스 (11-25 결정): 1시간마다 :20, VPC 밖, 키는 다른 수집 함수와 같은 방식, 모델은 파라미터

def test_news_runs_hourly_outside_the_vpc(resources):
    rule = resources["RuleCollectNews"]["Properties"]
    assert rule["ScheduleExpression"] == "cron(20 * * * ? *)" and rule["Targets"][0]["Input"] == "{}"
    assert rule["State"] == {"!Ref": "CollectorScheduleState"}
    fn = resources["CollectNews"]["Properties"]
    assert fn["FunctionName"] == "epl-collect-news" and fn["Handler"] == "collect_news.handler.handler"
    assert "VpcConfig" not in fn and fn["Runtime"] == "python3.13"
    env = fn["Environment"]["Variables"]
    assert env["SECRET_ID"] == {"!If": ["UseSecrets", {"!Ref": "SecretId"}, {"!Ref": "AWS::NoValue"}]}
    assert env["GEMINI_API_KEY"] == {"!If": ["UseSecrets", {"!Ref": "AWS::NoValue"}, {"!Ref": "GeminiApiKey"}]}
    assert env["GEMINI_MODEL"] == {"!Ref": "GeminiModel"}
    for name in news.AI_SETTINGS:  # 요약 상한은 코드 기본값 (바꿀 때만 환경변수)
        assert name not in env
    params = yaml.load(TEMPLATE.read_text(encoding="utf-8"), Loader=CfnLoader)["Parameters"]
    assert params["GeminiModel"]["Default"] == summarize.DEFAULT_MODEL
    assert params["GeminiApiKey"]["NoEcho"] is True and params["GeminiApiKey"]["Default"] == ""


def test_the_loader_has_the_news_thumbnail_switch(resources):
    # 끄는 스위치 (load_to_rds/news.py NEWS_THUMBNAILS). 기본 on, deploy-app.ps1 -NewsThumbnails off
    env = resources["LoadToRds"]["Properties"]["Environment"]["Variables"]
    assert env["NEWS_THUMBNAILS"] == {"!Ref": "NewsThumbnails"}
    params = yaml.load(TEMPLATE.read_text(encoding="utf-8"), Loader=CfnLoader)["Parameters"]
    assert params["NewsThumbnails"]["AllowedValues"] == ["on", "off"] and params["NewsThumbnails"]["Default"] == "on"
    assert "NEWS_THUMBNAILS" not in resources["CollectNews"]["Properties"]["Environment"]["Variables"]


def test_news_timeout_covers_a_normal_run(resources):
    # 피드 62개 × (간격 1초 + 응답 1초) + 요청 12번 × (간격 5초 + 응답 10초) + 저장 여유 45초 < 제한 시간
    feeds = len(rss.load_table().feeds)
    settings = {name: bounds[0] for name, bounds in news.AI_SETTINGS.items()}
    needed = feeds * (news.FEED_INTERVAL_SECONDS + 1) + settings["NEWS_AI_MAX_REQUESTS"] * (
        settings["NEWS_AI_INTERVAL_SECONDS"] + 10) + 45
    assert needed < resources["CollectNews"]["Properties"]["Timeout"] <= 900


def test_news_runs_one_at_a_time_and_drops_a_throttled_schedule_event(resources):
    # 7-1 리뷰 M6: 두 실행이 같은 상태를 읽고 같은 기사를 요약하지 않게 (Gemini 요청 두 배, 분당 24번 > RPM 15)
    assert resources["CollectNews"]["Properties"]["ReservedConcurrentExecutions"] == 1
    news_async = resources["AsyncCollectNews"]["Properties"]
    assert news_async["MaximumRetryAttempts"] == 0 and news_async["MaximumEventAgeInSeconds"] == 60
    # 다른 함수는 그대로 (적재·선수 정보 수집만 예약 동시성 1, 나이 600초)
    for name, r in resources.items():
        if r["Type"] == "AWS::Lambda::Function" and name not in ("CollectNews", "LoadToRds", "CollectPlayerInfo"):
            assert "ReservedConcurrentExecutions" not in r["Properties"], name
        if r["Type"] == "AWS::Lambda::EventInvokeConfig" and name != "AsyncCollectNews":
            assert r["Properties"]["MaximumEventAgeInSeconds"] == 600, name


def test_news_budget_window_covers_the_whole_run(resources):
    # 하루 예산은 원본 키 시각(실행 시작, 분 내림) 뒤 RUN_SPAN 동안 나간 요청까지 센다 (7-1 리뷰 L4)
    timeout = resources["CollectNews"]["Properties"]["Timeout"]
    assert news.RUN_SPAN >= timedelta(seconds=timeout + 60)


def test_news_has_the_same_companions_as_every_function(resources):
    refs = [r["Properties"]["FunctionName"] for r in resources.values()
            if r["Type"] in ("AWS::Lambda::EventInvokeConfig", "AWS::Lambda::Permission")]
    assert refs.count({"!Ref": "CollectNews"}) == 2
    present, absent = when_predict(resources["QueryErrors"]["Properties"]["LogGroupNames"])
    assert {"!Ref": "LogCollectNews"} in present and len(present) == len(lambda_functions(resources))
    assert absent == [g for g in present if g != {"!Ref": "LogPredictBatch"}] and len(absent) == len(present) - 1


# 9-b 예측 배치 (영훈 11-29: 동봉 zip, 06:00 UTC, 예약은 적재처럼 session-start가 켜고 session-end가 끈다)

# 12-1 선수 정보: VPC 밖 수집 함수, 키는 football-data·API-Football 둘 다(다른 수집 함수와 같은 방식)

def test_player_info_collector_runs_outside_the_vpc_with_both_keys(resources):
    fn = resources["CollectPlayerInfo"]["Properties"]
    assert fn["FunctionName"] == "epl-collect-player-info"
    assert fn["Handler"] == "collect_player_info.handler.handler" and "VpcConfig" not in fn
    assert fn["Code"] == {"S3Bucket": {"!Ref": "BucketName"}, "S3Key": {"!Ref": "CodeKeyCollectPlayerInfo"}}
    env = fn["Environment"]["Variables"]
    assert env["SECRET_ID"] == resources["CollectMatchStats"]["Properties"]["Environment"]["Variables"]["SECRET_ID"]
    assert env["FOOTBALL_DATA_TOKEN"] == {"!If": ["UseSecrets", {"!Ref": "AWS::NoValue"}, {"!Ref": "FootballDataToken"}]}
    assert env["APIFOOTBALL_KEY"] == {"!If": ["UseSecrets", {"!Ref": "AWS::NoValue"}, {"!Ref": "ApiFootballKey"}]}
    # 팀 명단 20회: 간격 6.5초 + 응답 2초 + 저장 여유 45초가 들어가야 한다 (느리면 handler가 멈추고 저장)
    assert 20 * (6.5 + 2) + 45 < fn["Timeout"] <= 900
    assert {"!Ref": "LogCollectPlayerInfo"} in resources["QueryQuota"]["Properties"]["LogGroupNames"]
    assert resources["AsyncCollectPlayerInfo"]["Properties"]["MaximumRetryAttempts"] == 0
    # af-squads 두 실행이 겹쳐 API-Football 하루 예산을 넘지 않게 한 번에 하나 (12-1 영훈)
    assert fn["ReservedConcurrentExecutions"] == 1
    assert "collect_player_info" in build_zips.COLLECTORS


def test_player_info_schedule_is_the_wikipedia_transfers_check(resources):
    # 2시간마다, handler가 이적 시장 기간·오늘 원본을 보고 하루 1회만 부른다. 다른 모드는 수동
    rule = resources["RuleCollectPlayerInfo"]["Properties"]
    assert rule["Name"] == "epl-collect-player-info" and rule["ScheduleExpression"] == "cron(35 0/2 * * ? *)"
    assert rule["State"] == {"!Ref": "CollectorScheduleState"}
    event = json.loads(rule["Targets"][0]["Input"])
    assert event == {"mode": "wiki-transfers"} and player_info.parse_event(event) == ("wiki-transfers",
                                                                                     {"windows": None})
    perm = resources["PermCollectPlayerInfo"]["Properties"]
    assert perm["SourceArn"] == {"!GetAtt": "RuleCollectPlayerInfo.Arn"} and perm["Principal"] == "events.amazonaws.com"


def test_every_predict_resource_exists_only_with_its_code_key(resources):
    t = template()
    assert t["Conditions"]["HasPredictBatch"] == {"!Not": [{"!Equals": [{"!Ref": "CodeKeyPredictBatch"}, ""]}]}
    assert {n for n, r in resources.items() if r.get("Condition") == "HasPredictBatch"} == set(PREDICT_RESOURCES)
    assert {n for n, o in t["Outputs"].items() if o.get("Condition") == "HasPredictBatch"} == {"PredictFunction",
                                                                                               "PredictRule"}
    params = t["Parameters"]
    assert params["CodeKeyPredictBatch"]["Default"] == ""                  # 없으면 예측 배치 없이 배포된다
    password = params["DbPredictPassword"]
    assert password["NoEcho"] is True and password["Default"] == "" and password["AllowedPattern"] == "^$|^.{16,}$"
    rule = t["Rules"]["PredictBatchNeedsItsPassword"]
    assert rule["RuleCondition"] == t["Conditions"]["HasPredictBatch"]
    assert rule["Assertions"][0]["Assert"] == {"!Not": [{"!Equals": [{"!Ref": "DbPredictPassword"}, ""]}]}


def test_the_predict_function_runs_inside_the_vpc_as_the_read_only_user(resources):
    fn, loader = resources["PredictBatch"]["Properties"], resources["LoadToRds"]["Properties"]
    assert fn["FunctionName"] == "epl-predict-batch" and fn["Handler"] == "predict_batch.handler.handler"
    assert fn["Runtime"] == "python3.13" and fn["Architectures"] == ["x86_64"] and fn["Role"] == {"!Ref": "LabRoleArn"}
    assert fn["VpcConfig"] == loader["VpcConfig"]                          # 같은 서브넷·보안 그룹 (S3 게이트웨이 + RDS만)
    assert fn["Code"] == {"S3Bucket": {"!Ref": "BucketName"}, "S3Key": {"!Ref": "CodeKeyPredictBatch"}}
    assert fn["LoggingConfig"]["LogFormat"] == "JSON" and fn["LoggingConfig"]["LogGroup"] == {"!Ref": "LogPredictBatch"}
    # 9-b 리뷰 M1: 이 함수만 시스템 로그 INFO라 성공한 실행의 REPORT(Duration·Max Memory Used)가 남는다(runbook 1-g 6)
    assert fn["LoggingConfig"]["SystemLogLevel"] == "INFO"
    others = {n: resources[n]["Properties"]["LoggingConfig"]["SystemLogLevel"] for n in lambda_functions(resources)
              if n != "PredictBatch"}
    assert len(others) == 9 and set(others.values()) == {"WARN"}
    env = fn["Environment"]["Variables"]
    assert env["DB_USER"] == {"!Ref": "DbPredictUser"} and env["DB_PASSWORD"] == {"!Ref": "DbPredictPassword"}
    assert {k: env[k] for k in ("STORAGE", "DB_URL", "DB_SSLMODE", "DB_SSLROOTCERT")} == \
           {k: loader["Environment"]["Variables"][k] for k in ("STORAGE", "DB_URL", "DB_SSLMODE", "DB_SSLROOTCERT")}
    assert env["DB_SSLROOTCERT"] == build_zips.CA_PATH_IN_LAMBDA and env["MODEL_SOURCE"] == "rds"
    # 실행 폴더·입력은 핸들러가 정한다 (실행마다 새 /tmp 폴더, zip 안 입력)
    assert not {"MODEL_DATA_DIR", "MODEL_HISTORY_CSV", "MODEL_INPUT_DIR", "PREDICT_WORK_DIR"} & set(env)
    assert fn["MemorySize"] == 1769 and "ReservedConcurrentExecutions" not in fn
    # 리허설(Lambda 이미지, 1 CPU, 합성 전체 크기) 35~40초 + 자식 단계 여유(STEP_MARGIN) < 제한 시간
    assert 40 * 5 + predict.STEP_MARGIN_SECONDS < fn["Timeout"] <= 900


def test_the_predict_schedule_is_daily_and_switched_like_the_loader(resources):
    rule = resources["RulePredictBatch"]["Properties"]
    assert rule["Name"] == "epl-predict-batch" and rule["ScheduleExpression"] == "cron(0 6 * * ? *)"   # 15:00 KST
    assert rule["State"] == {"!Ref": "PredictScheduleState"}
    event = json.loads(rule["Targets"][0]["Input"])
    assert event == {"entryPoint": "schedule"} and predict.check_event(event) == "schedule"
    params = template()["Parameters"]
    assert params["PredictScheduleState"]["Default"] == "DISABLED" == params["LoaderScheduleState"]["Default"]
    assert params["PredictScheduleState"]["AllowedValues"] == ["ENABLED", "DISABLED"]
    perm = resources["PermPredictBatch"]["Properties"]
    assert perm["SourceArn"] == {"!GetAtt": "RulePredictBatch.Arn"} and perm["Principal"] == "events.amazonaws.com"
