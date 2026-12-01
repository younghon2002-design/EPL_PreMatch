"""Lambda 함수를 로컬에서 한 번 실행한다.

    python lambdas/run_local.py collect_football_data --event '{"season": 2026}'
    python lambdas/run_local.py load_to_rds --set source=fpl-bootstrap
    python lambdas/run_local.py load_to_rds --event-file event.json

--set KEY=VALUE는 따옴표 없이 event를 만든다(여러 번 쓸 수 있다). 값은 JSON으로 읽히면 그 값(2026, "all" 대신 all도 됨),
아니면 문자열이다. true·false는 대소문자와 관계없이 불리언이다(True·False처럼 쳐도 문자열 "False"가 참으로 읽히지 않게). --event·--event-file과 함께 쓰면 그 위에 덮어쓴다.

리포 루트 .env를 읽어 환경변수로 넣는다(이미 있는 환경변수는 덮어쓰지 않고, 값은 출력하지 않는다).
STORAGE를 지정하지 않으면 local(리포 루트 data/raw/...)을 쓴다.
결과의 status가 "failed"면(일부 받고 실패한 경우 포함) 결과를 출력한 뒤 종료 코드 1로 끝낸다.
결과는 UTF-8로 출력한다(Windows 콘솔 기본 cp949는 'é'·'ø' 같은 선수 이름에서 출력 단계 오류가 났다. 적재는 그 전에 끝난다).
"""

import argparse
import importlib
import json
import logging
import os
import sys
from pathlib import Path

LAMBDAS_DIR = Path(__file__).resolve().parent
REPO_ROOT = LAMBDAS_DIR.parent


def load_dotenv(path):
    """KEY=VALUE 줄만 읽는다. 읽은 변수 이름 개수만 돌려주고 값은 어디에도 남기지 않는다."""
    if not path.is_file():
        return 0
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name and name not in os.environ:
            os.environ[name] = value
            count += 1
    return count


def parse_set(items):
    event = {}
    for item in items or []:
        name, sep, raw = item.partition("=")
        if not sep or not name:
            raise SystemExit(f"--set needs KEY=VALUE, got {item!r}")
        if raw.lower() in ("true", "false"):
            # PowerShell·파이썬식 True·False도 불리언으로 (문자열 "False"는 참이라 refetch 같은 값이 거꾸로 켜진다)
            event[name] = raw.lower() == "true"
            continue
        try:
            event[name] = json.loads(raw)
        except json.JSONDecodeError:
            event[name] = raw
    return event


def utf8_stdout():
    """표준 출력을 UTF-8로 (파이프·리디렉션이어도). reconfigure가 없는 스트림은 그대로 둔다."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def available_functions():
    return sorted(p.parent.name for p in LAMBDAS_DIR.glob("*/handler.py"))


def exit_code(result):
    """수집 함수는 실패를 예외 대신 status로 돌려주므로, 셸·스크립트가 알 수 있게 종료 코드로 바꾼다."""
    return 1 if isinstance(result, dict) and result.get("status") == "failed" else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run a Lambda handler locally")
    parser.add_argument("function", choices=available_functions())
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--event", help="event as a JSON string")
    group.add_argument("--event-file", help="path to a JSON file with the event")
    parser.add_argument("--set", action="append", metavar="KEY=VALUE", help="event field without JSON quoting")
    args = parser.parse_args(argv)

    event = {}
    if args.event:
        event = json.loads(args.event)
    elif args.event_file:
        event = json.loads(Path(args.event_file).read_text(encoding="utf-8"))
    event.update(parse_set(args.set))

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    loaded = load_dotenv(REPO_ROOT / ".env")
    logging.getLogger("run_local").info("Loaded %d variable(s) from .env", loaded)
    os.environ.setdefault("STORAGE", "local")

    sys.path.insert(0, str(LAMBDAS_DIR))
    handler = importlib.import_module(f"{args.function}.handler").handler
    result = handler(event, None)
    utf8_stdout()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    code = exit_code(result)
    if code:
        logging.getLogger("run_local").error("%s finished with status failed (exit code %d)", args.function, code)
    return code


if __name__ == "__main__":
    sys.exit(main())
