#!/usr/bin/env bash
# Stable headless launch for 叠词评测 demo.
# Skips Streamlit email prompt; kills stale listeners; double-fork daemon on 127.0.0.1:8501
# so the process survives the launching Cursor/shell session.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
PORT="${PORT:-8501}"
LOG="${ROOT}/.streamlit_demo.log"
PIDFILE="${ROOT}/.streamlit_demo.pid"

mkdir -p "$HOME/.streamlit"
# Empty email → no first-run email prompt (was hanging 8501).
cat > "$HOME/.streamlit/credentials.toml" <<'EOF'
[general]
email = ""
EOF

# Project config: headless + no usage stats (also under .streamlit/config.toml).
mkdir -p "$ROOT/.streamlit"
if [[ ! -f "$ROOT/.streamlit/config.toml" ]]; then
  cat > "$ROOT/.streamlit/config.toml" <<'EOF'
[browser]
gatherUsageStats = false

[server]
headless = true
address = "127.0.0.1"
port = 8501
EOF
fi

if [[ ! -d "$ROOT/.venv" ]]; then
  python3 -m venv "$ROOT/.venv"
fi
# Prefer python -m so relocated OneDrive paths don't break shebang scripts in .venv/bin.
PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  python3 -m venv --clear "$ROOT/.venv"
  PY="$ROOT/.venv/bin/python"
fi
"$PY" -m pip install -q -r requirements.txt

# Kill previous demo Streamlit (PID file + any listener on PORT + matching app.py).
if [[ -f "$PIDFILE" ]]; then
  OLD="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [[ -n "${OLD}" ]]; then
    kill "$OLD" 2>/dev/null || true
    sleep 0.5
    kill -9 "$OLD" 2>/dev/null || true
  fi
  rm -f "$PIDFILE"
fi

if command -v lsof >/dev/null 2>&1; then
  OLD_PIDS=$(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
  if [[ -n "${OLD_PIDS}" ]]; then
    # shellcheck disable=SC2086
    kill $OLD_PIDS 2>/dev/null || true
    sleep 1
    # shellcheck disable=SC2086
    kill -9 $OLD_PIDS 2>/dev/null || true
  fi
fi

# Also stop stray streamlit run of this app.py
pkill -f "streamlit run ${ROOT}/app.py" 2>/dev/null || true
pkill -f "streamlit run .*叠词评测demo/app.py" 2>/dev/null || true
sleep 0.5

: >"$LOG"
# Double-fork daemon so the process survives the launching shell/session.
/usr/bin/python3 - "$ROOT" "$PORT" "$LOG" "$PIDFILE" <<'PY'
import os, sys, subprocess
from pathlib import Path

root = Path(sys.argv[1])
port = sys.argv[2]
log = Path(sys.argv[3])
pidfile = Path(sys.argv[4])
py = root / ".venv" / "bin" / "python"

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
            str(py),
            "-m",
            "streamlit",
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
  [[ -f "$PIDFILE" ]] && [[ -n "$(cat "$PIDFILE" 2>/dev/null || true)" ]] && break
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
  # Bail early if process died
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
