#!/usr/bin/env bash
# Stable headless launch for 叠词评测 demo (no email prompt; kill-old + daemonized nohup).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PORT="${PORT:-8501}"
LOG="${ROOT}/.streamlit_demo.log"
PIDFILE="${ROOT}/.streamlit_demo.pid"

mkdir -p "$HOME/.streamlit"
cat > "$HOME/.streamlit/credentials.toml" <<'EOF'
[general]
email = ""
EOF

mkdir -p "$ROOT/.streamlit"
cat > "$ROOT/.streamlit/config.toml" <<'EOF'
[browser]
gatherUsageStats = false

[server]
headless = true
address = "127.0.0.1"
port = 8501

[theme]
base = "light"
primaryColor = "#1F4E79"
backgroundColor = "#FFFFFF"
secondaryBackgroundColor = "#F5F7FA"
textColor = "#1A1A1A"
EOF

if [[ ! -d "$ROOT/.venv" ]]; then
  python3 -m venv "$ROOT/.venv"
fi
# shellcheck disable=SC1091
source "$ROOT/.venv/bin/activate"
pip install -q -r requirements.txt

# Kill previous demo (pidfile) then any stale listener on PORT
if [[ -f "$PIDFILE" ]]; then
  OLD_PID="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [[ -n "${OLD_PID}" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    kill "$OLD_PID" 2>/dev/null || true
    sleep 1
    kill -9 "$OLD_PID" 2>/dev/null || true
  fi
  rm -f "$PIDFILE"
fi
if command -v lsof >/dev/null 2>&1; then
  OLD_PIDS=$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
  if [[ -n "${OLD_PIDS}" ]]; then
    kill $OLD_PIDS 2>/dev/null || true
    sleep 1
    kill -9 $OLD_PIDS 2>/dev/null || true
  fi
fi

: >"$LOG"
# Double-fork daemon so the process survives the launching shell/session.
/usr/bin/python3 - "$ROOT" "$PORT" "$LOG" "$PIDFILE" <<'PY'
import os, sys, subprocess
from pathlib import Path

root = Path(sys.argv[1])
port = sys.argv[2]
log = Path(sys.argv[3])
pidfile = Path(sys.argv[4])
streamlit = root / ".venv" / "bin" / "streamlit"

if os.fork() > 0:
    raise SystemExit(0)
os.setsid()
if os.fork() > 0:
    raise SystemExit(0)

os.chdir(root)
os.environ["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
with open(log, "ab", buffering=0) as lf:
    proc = subprocess.Popen(
        [
            str(streamlit),
            "run",
            str(root / "app.py"),
            "--server.headless=true",
            "--server.address=127.0.0.1",
            f"--server.port={port}",
            "--browser.gatherUsageStats=false",
        ],
        stdout=lf,
        stderr=lf,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
pidfile.write_text(str(proc.pid) + "\n")
PY

# Parent continues after first fork exits; wait briefly for pidfile
for _ in $(seq 1 20); do
  [[ -f "$PIDFILE" ]] && break
  sleep 0.1
done
echo "started pid=$(cat "$PIDFILE" 2>/dev/null || echo '?') log=$LOG"
echo "url=http://127.0.0.1:${PORT}"

for i in $(seq 1 45); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "http://127.0.0.1:${PORT}/" 2>/dev/null || echo 000)"
  if [[ "$code" == "200" ]]; then
    echo "curl_ok HTTP ${code} after ${i}s"
    exit 0
  fi
  if [[ -f "$PIDFILE" ]] && ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    echo "process exited early; see $LOG" >&2
    tail -n 40 "$LOG" >&2 || true
    exit 1
  fi
  sleep 1
done
echo "curl_failed; see $LOG" >&2
tail -n 40 "$LOG" >&2 || true
exit 1
