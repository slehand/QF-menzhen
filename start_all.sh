#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export QF_HOME="$PWD"
run="$PWD/.runtime"
mkdir -p "$run"
if [[ ! -s "$run/secrets.env" ]]; then
  umask 077
  printf 'QF_BRIDGE_SECRET=%s\nQF_TOKEN_SECRET=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > "$run/secrets.env"
fi
set -a
source "$run/secrets.env"
set +a
export QF_DB_HOST="${QF_DB_HOST:-127.0.0.1}"
export QF_DB_PORT="${QF_DB_PORT:-33306}"
export QF_DB_USER="${QF_DB_USER:-root}"
export QF_DB_NAME="${QF_DB_NAME:-qf_clinic}"
export QF_REDIS_PORT="${QF_REDIS_PORT:-36379}"
export QF_JAVA_PORT="${QF_JAVA_PORT:-38080}"
export QF_AGENT_PORT="${QF_AGENT_PORT:-38081}"
export QF_WEB_PORT="${QF_WEB_PORT:-35173}"
export QF_JAVA_URL="http://127.0.0.1:$QF_JAVA_PORT"
export QF_AI_URL="http://127.0.0.1:$QF_AGENT_PORT"
export QF_LOG_DIR="$run/ruoyi-logs"
export QF_AGENT_DATA="$run/agent"
[[ "$QF_DB_NAME" =~ ^[A-Za-z0-9_]+$ ]]
mysql="${QF_MYSQL:-mysql}"
db=(--protocol=tcp -h "$QF_DB_HOST" -P "$QF_DB_PORT" -u "$QF_DB_USER" --default-character-set=utf8mb4)
sql() { MYSQL_PWD="${QF_DB_PASSWORD:-}" "$mysql" "${db[@]}" "$@"; }
sql -e "CREATE DATABASE IF NOT EXISTS $QF_DB_NAME CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
if [[ "$(sql "$QF_DB_NAME" -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='sys_user'")" == 0 ]]; then
  sql "$QF_DB_NAME" < source/backend/sql/ry_20261117.sql
  sql "$QF_DB_NAME" < source/backend/sql/quartz.sql
fi
if [[ "$(sql "$QF_DB_NAME" -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='qf_confirmation'")" == 0 ]]; then
  sql "$QF_DB_NAME" < source/backend/sql/qf_clinic.sql
fi
sql "$QF_DB_NAME" < source/backend/sql/qf_patient_registration.sql
sql "$QF_DB_NAME" < source/backend/sql/qf_week3.sql
sql "$QF_DB_NAME" < source/backend/sql/qf_week4.sql
sql "$QF_DB_NAME" < source/backend/sql/qf_week5.sql
sql "$QF_DB_NAME" < source/backend/sql/qf_week5_map.sql
sql "$QF_DB_NAME" < source/backend/sql/qf_week6.sql
python="${QF_PYTHON:-python3.13}"
"$python" -c 'import sys; assert sys.version_info[:2] == (3,13)'
if [[ ! -x "$run/venv/bin/python" ]]; then "$python" -m venv "$run/venv"; fi
python="$run/venv/bin/python"
if ! "$python" -c 'import uvicorn, langgraph; from langgraph.checkpoint.sqlite import SqliteSaver'; then
  "$python" -m pip install -r source/agent/requirements.txt
fi
jar=source/backend/ruoyi-admin/target/ruoyi-admin.jar
if [[ ! -f "$jar" && -f deploy/ruoyi-admin.jar ]]; then jar=deploy/ruoyi-admin.jar; fi
if [[ ! -f "$jar" ]]; then mvn -f source/backend/pom.xml -DskipTests package; fi
if [[ ! -f deploy/web/index.html && ! -d source/frontend/node_modules ]]; then
  npm --prefix source/frontend ci --no-audit --no-fund --registry https://registry.npmjs.org
fi
pids=()
stop() { if (("${#pids[@]}")); then kill "${pids[@]}" 2>/dev/null || true; fi; }
trap stop EXIT
trap 'exit 130' INT TERM
"$python" -m uvicorn --app-dir source/agent main:app --host 127.0.0.1 --port "$QF_AGENT_PORT" > "$run/agent.log" 2>&1 &
pids+=("$!")
java -Duser.timezone=Asia/Shanghai -jar "$jar" --spring.profiles.active=druid,clinic > "$run/java.log" 2>&1 &
pids+=("$!")
if [[ -f deploy/web/index.html ]]; then
  "$python" scripts/serve_web.py > "$run/web.log" 2>&1 &
else
  (cd source/frontend; exec node node_modules/vite/bin/vite.js) > "$run/web.log" 2>&1 &
fi
pids+=("$!")
printf 'QF web http://127.0.0.1:%s/clinic/assistant\n' "$QF_WEB_PORT"
wait -n "${pids[@]}"
