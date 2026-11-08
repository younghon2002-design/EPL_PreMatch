"""Lambda 함수를 로컬에서 한 번 실행한다.

    python lambdas/run_local.py collect_football_data --event '{"season": 2026}'
    python lambdas/run_local.py load_to_rds --event-file event.json

리포 루트 .env를 읽어 환경변수로 넣는다(이미 있는 환경변수는 덮어쓰지 않고, 값은 출력하지 않는다).
STORAGE를 지정하지 않으면 local(리포 루트 data/raw/...)을 쓴다.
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


def available_functions():
    return sorted(p.parent.name for p in LAMBDAS_DIR.glob("*/handler.py"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run a Lambda handler locally")
    parser.add_argument("function", choices=available_functions())
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--event", help="event as a JSON string")
    group.add_argument("--event-file", help="path to a JSON file with the event")
    args = parser.parse_args(argv)

    event = {}
    if args.event:
        event = json.loads(args.event)
    elif args.event_file:
        event = json.loads(Path(args.event_file).read_text(encoding="utf-8"))

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    loaded = load_dotenv(REPO_ROOT / ".env")
    logging.getLogger("run_local").info("Loaded %d variable(s) from .env", loaded)
    os.environ.setdefault("STORAGE", "local")

    sys.path.insert(0, str(LAMBDAS_DIR))
    handler = importlib.import_module(f"{args.function}.handler").handler
    result = handler(event, None)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
