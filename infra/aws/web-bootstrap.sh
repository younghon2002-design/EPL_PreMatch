#!/bin/bash
# epl-asg web server setup. The launch template user data (infra/aws/asg.yaml) downloads this file from
# s3://<bucket>/artifacts/web/, checks its sha256 and runs it as root with the arguments below.
#
#   1 packages (Java 17, psql)  2 artifacts from S3, each checked against its sha256  3 env file from Secrets Manager
#   4 systemd unit (infra/epl-app.service, unchanged)  5 wait for /actuator/health/readiness  6 done
#
# Secrets: the DB password never becomes a shell variable, an argument or output. The Secrets Manager answer goes
# through a pipe into python3, which writes /etc/epl-app/epl-app.env (root 600) directly. Progress lines go to stdout,
# which cloud-init copies to the EC2 console output (aws ec2 get-console-output). No set -x.
#
# Test overrides (infra/tests/test_web_bootstrap.sh): EPL_APP_DIR, EPL_ENV_DIR, EPL_UNIT_DIR, EPL_APP_USER,
# EPL_READY_URL, EPL_READY_TRIES, EPL_READY_SLEEP.
set -euo pipefail
umask 022

APP_DIR=${EPL_APP_DIR:-/home/ec2-user/app}
ENV_DIR=${EPL_ENV_DIR:-/etc/epl-app}
UNIT_DIR=${EPL_UNIT_DIR:-/etc/systemd/system}
APP_USER=${EPL_APP_USER:-ec2-user}
READY_URL=${EPL_READY_URL:-http://localhost:8080/actuator/health/readiness}
READY_TRIES=${EPL_READY_TRIES:-60}
READY_SLEEP=${EPL_READY_SLEEP:-5}

log() { echo "epl-bootstrap $(date -u +%H:%M:%S) $*"; }
fail() { log "FAILED: $*"; exit 1; }

BUCKET='' JAR_KEY='' JAR_SHA='' UNIT_KEY='' UNIT_SHA='' CA_KEY='' CA_SHA=''
DB_ENDPOINT='' SECRET_ID='' MODEL_VERSION='' RAM_PERCENT=''
while [ $# -gt 0 ]; do
    [ $# -ge 2 ] || fail "missing value for $1"
    case "$1" in
        --bucket) BUCKET=$2 ;;
        --jar-key) JAR_KEY=$2 ;;
        --jar-sha256) JAR_SHA=$2 ;;
        --unit-key) UNIT_KEY=$2 ;;
        --unit-sha256) UNIT_SHA=$2 ;;
        --ca-key) CA_KEY=$2 ;;
        --ca-sha256) CA_SHA=$2 ;;
        --db-endpoint) DB_ENDPOINT=$2 ;;
        --db-secret-id) SECRET_ID=$2 ;;
        --model-version) MODEL_VERSION=$2 ;;
        --max-ram-percentage) RAM_PERCENT=$2 ;;
        *) fail "unknown argument $1" ;;
    esac
    shift 2
done
for pair in "bucket:$BUCKET" "jar-key:$JAR_KEY" "unit-key:$UNIT_KEY" "ca-key:$CA_KEY" "db-endpoint:$DB_ENDPOINT" \
            "db-secret-id:$SECRET_ID" "model-version:$MODEL_VERSION" "max-ram-percentage:$RAM_PERCENT"; do
    [ -n "${pair#*:}" ] || fail "--${pair%%:*} is required"
done
for pair in "jar:$JAR_SHA" "unit:$UNIT_SHA" "ca:$CA_SHA"; do
    [[ "${pair#*:}" =~ ^[0-9a-f]{64}$ ]] || fail "--${pair%%:*}-sha256 must be 64 hex characters"
done
[[ "$DB_ENDPOINT" =~ ^[a-z0-9.-]+$ ]] || fail "--db-endpoint has unexpected characters"
[[ "$MODEL_VERSION" =~ ^[a-z0-9.-]+$ ]] || fail "--model-version has unexpected characters"
[[ "$RAM_PERCENT" =~ ^[0-9]{2}$ ]] || fail "--max-ram-percentage must be a number"

log "start jar=${JAR_SHA:0:12} model=$MODEL_VERSION"

# 1 ---------- packages (AL2023 repositories are S3, reached through the gateway endpoint) ----------
log "1/6 packages"
installed=0
for attempt in 1 2 3; do
    if dnf install -y -q java-17-amazon-corretto-headless postgresql16; then installed=1; break; fi
    log "dnf attempt $attempt failed; retrying in 10 s"
    sleep 10
done
[ "$installed" -eq 1 ] || fail "dnf install"

# 2 ---------- artifacts ----------
# fetch <key> <sha256> <destination> <mode> <owner>: download to a temporary file, check, then move into place
fetch() {
    local key=$1 sha=$2 dest=$3 mode=$4 owner=$5 tmp
    tmp=$(mktemp)
    aws s3 cp --only-show-errors "s3://$BUCKET/$key" "$tmp" || { rm -f "$tmp"; fail "download $key"; }
    if ! echo "$sha  $tmp" | sha256sum -c --quiet - >/dev/null 2>&1; then
        rm -f "$tmp"
        fail "sha256 mismatch for $key"
    fi
    install -D -m "$mode" -o "$owner" -g "$owner" "$tmp" "$dest"
    rm -f "$tmp"
}
log "2/6 artifacts"
install -d -m 755 -o "$APP_USER" -g "$APP_USER" "$APP_DIR" "$APP_DIR/certs"
fetch "$JAR_KEY" "$JAR_SHA" "$APP_DIR/app.jar" 644 "$APP_USER"
fetch "$CA_KEY" "$CA_SHA" "$APP_DIR/certs/global-bundle.pem" 644 "$APP_USER"
fetch "$UNIT_KEY" "$UNIT_SHA" "$UNIT_DIR/epl-app.service" 644 root

# 3 ---------- env file (the only place the password is written) ----------
log "3/6 env file"
install -d -m 700 -o root -g root "$ENV_DIR"
DB_URL="jdbc:postgresql://$DB_ENDPOINT:5432/epl?sslmode=verify-full&sslrootcert=$APP_DIR/certs/global-bundle.pem"
aws secretsmanager get-secret-value --secret-id "$SECRET_ID" --query SecretString --output text |
python3 -c '
import json, os, sys
path, db_url, model, ram = sys.argv[1:5]
try:
    secret = json.loads(sys.stdin.read())
except ValueError:
    sys.exit("secret is not JSON")
user, password = secret.get("username"), secret.get("password")
for name, value in (("username", user), ("password", password)):
    # systemd EnvironmentFile treats quotes, backslashes and line breaks specially; such values are refused unseen
    if not isinstance(value, str) or not value or value != value.strip() or any(c in value for c in "\"\x27\\\r\n"):
        sys.exit("secret needs a plain non-empty " + name)
lines = [
    "DB_URL=" + db_url,
    "DB_USER=" + user,
    "DB_PASSWORD=" + password,
    "PREDICTION_MODEL_VERSION=" + model,
    "JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=" + ram,
]
tmp = path + ".tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="ascii") as f:
    f.write("\n".join(lines) + "\n")
os.replace(tmp, path)
' "$ENV_DIR/epl-app.env" "$DB_URL" "$MODEL_VERSION" "$RAM_PERCENT" || fail "env file from $SECRET_ID"
chmod 600 "$ENV_DIR/epl-app.env"
chown root:root "$ENV_DIR/epl-app.env"

# 4 ---------- systemd ----------
log "4/6 systemd"
systemctl daemon-reload
systemctl enable --now epl-app

# 5 ---------- readiness (the ALB health check path; it does not include the database) ----------
log "5/6 waiting for readiness"
ready=0
for _ in $(seq 1 "$READY_TRIES"); do
    if curl -fsS -o /dev/null --max-time 3 "$READY_URL"; then ready=1; break; fi
    sleep "$READY_SLEEP"
done
if [ "$ready" -ne 1 ]; then
    # Not fatal: systemd keeps restarting the app (e.g. RDS still starting) and the ALB decides. Show why.
    log "not ready after $((READY_TRIES * READY_SLEEP)) s; last app log lines:"
    journalctl -u epl-app -n 30 --no-pager 2>/dev/null | sed 's/^/epl-app: /' || true
    exit 0
fi

log "6/6 done jar=${JAR_SHA:0:12}"
