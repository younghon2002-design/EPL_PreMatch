#!/bin/bash
# infra/aws/web-bootstrap.sh test. Runs inside an Amazon Linux 2023 container with fake aws, dnf, systemctl, curl and
# journalctl (no AWS, no network). From the repo root:
#   docker run --rm -v "${PWD}:/repo:ro" amazonlinux:2023 bash /repo/infra/tests/test_web_bootstrap.sh
# Checks: env file contents and mode, the password never in output or command arguments, sha256 mismatch stops before
# the env file, odd secrets are refused without showing them, missing arguments, readiness timeout is not fatal.
set -uo pipefail

BOOTSTRAP=${BOOTSTRAP:-/repo/infra/aws/web-bootstrap.sh}
PASSWORD='S3cret-Pa55word-For-Test!'
FAILS=0
CASES=0

check() {  # check <description> <command...>
    CASES=$((CASES + 1))
    if "${@:2}"; then echo "ok   $1"; else echo "FAIL $1"; FAILS=$((FAILS + 1)); fi
}

sha() { sha256sum "$1" | cut -d' ' -f1; }

# setup: a fresh work dir with fake commands and fake S3 objects. Sets W and the sha variables.
setup() {
    W=$(mktemp -d)
    mkdir -p "$W/bin" "$W/s3/artifacts/web" "$W/app" "$W/env" "$W/unit"
    head -c 4096 /dev/urandom > "$W/s3/artifacts/web/app-111111111111.jar"
    printf -- '-----BEGIN CERTIFICATE-----\nfake\n-----END CERTIFICATE-----\n' > "$W/s3/artifacts/web/global-bundle-222222222222.pem"
    printf '[Service]\nExecStart=/usr/bin/java -jar /home/ec2-user/app/app.jar\n' > "$W/s3/artifacts/web/epl-app-333333333333.service"
    JAR_SHA=$(sha "$W/s3/artifacts/web/app-111111111111.jar")
    CA_SHA=$(sha "$W/s3/artifacts/web/global-bundle-222222222222.pem")
    UNIT_SHA=$(sha "$W/s3/artifacts/web/epl-app-333333333333.service")
    printf '{"username": "eplmaster", "password": "%s"}' "$PASSWORD" > "$W/secret.json"

    cat > "$W/bin/aws" <<'EOF'
#!/bin/bash
echo "aws $*" >> "$W/calls.log"
if [ "$1 $2" = "s3 cp" ]; then
    src=${@: -2:1}; dest=${@: -1}
    key=${src#s3://*/}
    [ -f "$W/s3/$key" ] || { echo "fatal error: Not Found" >&2; exit 1; }
    cp "$W/s3/$key" "$dest"
elif [ "$1 $2" = "secretsmanager get-secret-value" ]; then
    cat "$W/secret.json"; echo
else
    echo "unexpected aws call" >&2; exit 2
fi
EOF
    # The fake commands expand $* and $W when they run, not here
    for cmd in dnf systemctl; do
        # shellcheck disable=SC2016
        printf '#!/bin/bash\necho "%s $*" >> "$W/calls.log"\n' "$cmd" > "$W/bin/$cmd"
    done
    # shellcheck disable=SC2016
    printf '#!/bin/bash\n[ -z "${FAKE_NOT_READY:-}" ]\n' > "$W/bin/curl"
    printf '#!/bin/bash\necho "fake journal line"\n' > "$W/bin/journalctl"
    chmod +x "$W/bin/"*
    : > "$W/calls.log"
    export W
}

run_bootstrap() {  # run_bootstrap [extra args...]; output in $W/out.log, exit code in $RC
    PATH="$W/bin:$PATH" EPL_APP_DIR="$W/app" EPL_ENV_DIR="$W/env" EPL_UNIT_DIR="$W/unit" EPL_APP_USER=root \
        EPL_READY_TRIES=2 EPL_READY_SLEEP=0 \
        bash "$BOOTSTRAP" --bucket epl-test-bucket \
        --jar-key artifacts/web/app-111111111111.jar --jar-sha256 "$JAR_SHA" \
        --unit-key artifacts/web/epl-app-333333333333.service --unit-sha256 "$UNIT_SHA" \
        --ca-key artifacts/web/global-bundle-222222222222.pem --ca-sha256 "$CA_SHA" \
        --db-endpoint epl-prematch-db.abc123.us-east-1.rds.amazonaws.com --db-secret-id epl/web-db \
        --model-version xg-poisson-v1 --max-ram-percentage 50 "$@" > "$W/out.log" 2>&1
    RC=$?
}

no_password_anywhere() {
    ! grep -qF "$PASSWORD" "$W/out.log" && ! grep -qF "$PASSWORD" "$W/calls.log"
}

# ---------- 1 happy path ----------
setup
run_bootstrap
ENVF="$W/env/epl-app.env"
check "happy: exit 0" [ "$RC" -eq 0 ]
check "happy: done line" grep -q '6/6 done jar=' "$W/out.log"
check "happy: env file is root 600" [ "$(stat -c '%a %U' "$ENVF")" = "600 root" ]
check "happy: env dir is 700" [ "$(stat -c '%a' "$W/env")" = "700" ]
EXPECTED="DB_URL=jdbc:postgresql://epl-prematch-db.abc123.us-east-1.rds.amazonaws.com:5432/epl?sslmode=verify-full&sslrootcert=$W/app/certs/global-bundle.pem
DB_USER=eplmaster
DB_PASSWORD=$PASSWORD
PREDICTION_MODEL_VERSION=xg-poisson-v1
JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=50"
check "happy: env file contents" [ "$(cat "$ENVF")" = "$EXPECTED" ]
check "happy: password not in output or arguments" no_password_anywhere
check "happy: jar bytes" [ "$(sha "$W/app/app.jar")" = "$JAR_SHA" ]
check "happy: CA bundle placed" [ "$(sha "$W/app/certs/global-bundle.pem")" = "$CA_SHA" ]
check "happy: unit placed" [ "$(sha "$W/unit/epl-app.service")" = "$UNIT_SHA" ]
check "happy: java and psql installed" grep -q 'dnf install -y -q java-17-amazon-corretto-headless postgresql16' "$W/calls.log"
check "happy: systemd reload and enable" grep -q 'systemctl enable --now epl-app' "$W/calls.log"
check "happy: no temporary env file left" [ ! -e "$ENVF.tmp" ]

# ---------- 2 sha mismatch stops before the env file ----------
setup
JAR_SHA=$(printf '0%.0s' $(seq 1 64))
run_bootstrap
check "sha mismatch: fails" [ "$RC" -ne 0 ]
check "sha mismatch: says which key" grep -q 'FAILED: sha256 mismatch for artifacts/web/app-111111111111.jar' "$W/out.log"
check "sha mismatch: no jar installed" [ ! -e "$W/app/app.jar" ]
check "sha mismatch: no env file" [ ! -e "$W/env/epl-app.env" ]
check "sha mismatch: secret never read" bash -c "! grep -q secretsmanager '$W/calls.log'"
check "sha mismatch: app not started" bash -c "! grep -q 'enable --now' '$W/calls.log'"

# ---------- 3 a password the env file cannot hold is refused without being shown ----------
setup
printf '{"username": "eplmaster", "password": "has\\"quote%s"}' "$PASSWORD" > "$W/secret.json"
run_bootstrap
check "odd secret: fails" [ "$RC" -ne 0 ]
check "odd secret: names the field only" grep -q 'secret needs a plain non-empty password' "$W/out.log"
check "odd secret: value not shown" no_password_anywhere
check "odd secret: no env file" [ ! -e "$W/env/epl-app.env" ]

# ---------- 4 secret that is not JSON ----------
setup
echo "$PASSWORD" > "$W/secret.json"
run_bootstrap
check "plain-text secret: fails" [ "$RC" -ne 0 ]
check "plain-text secret: value not shown" no_password_anywhere

# ---------- 5 missing artifact ----------
setup
rm "$W/s3/artifacts/web/global-bundle-222222222222.pem"
run_bootstrap
check "missing CA: fails" [ "$RC" -ne 0 ]
check "missing CA: says which key" grep -q 'FAILED: download artifacts/web/global-bundle-222222222222.pem' "$W/out.log"

# ---------- 6 arguments ----------
setup
run_bootstrap --unexpected value
check "unknown argument: fails" [ "$RC" -ne 0 ]
setup
PATH="$W/bin:$PATH" bash "$BOOTSTRAP" --bucket b > "$W/out.log" 2>&1; RC=$?
check "missing arguments: fails" [ "$RC" -ne 0 ]
check "missing arguments: names one" grep -q 'is required' "$W/out.log"

# ---------- 7 readiness timeout is not fatal, shows the app log ----------
setup
FAKE_NOT_READY=1 run_bootstrap
check "not ready: exit 0 (systemd and the ALB take over)" [ "$RC" -eq 0 ]
check "not ready: says so" grep -q 'not ready after 0 s' "$W/out.log"
check "not ready: app log shown" grep -q 'epl-app: fake journal line' "$W/out.log"
check "not ready: env file still written" [ -e "$W/env/epl-app.env" ]

echo "$((CASES - FAILS))/$CASES passed"
[ "$FAILS" -eq 0 ]
