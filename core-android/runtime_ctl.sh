#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$ROOT/core-android/state"
PIDFILE="$STATE/runtime-v02.pid"
LOG="$STATE/runtime-v02.log"
mkdir -p "$STATE"

alive() {
  [[ -f "$PIDFILE" ]] || return 1
  local pid
  pid="$(cat "$PIDFILE")"
  kill -0 "$pid" 2>/dev/null
}

case "${1:-status}" in
  start)
    if alive; then
      echo "CORE Android Runtime v0.2 already running (PID $(cat "$PIDFILE"))"
      exit 0
    fi
    command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true
    cd "$ROOT"
    nohup python core-android/runtime_daemon.py >>"$LOG" 2>&1 &
    echo $! > "$PIDFILE"
    sleep 1
    if alive; then
      echo "CORE Android Runtime v0.2 started (PID $(cat "$PIDFILE"))"
      echo "Log: $LOG"
    else
      echo "Runtime failed to stay up; inspect $LOG" >&2
      exit 1
    fi
    ;;
  stop)
    if alive; then
      pid="$(cat "$PIDFILE")"
      kill "$pid"
      rm -f "$PIDFILE"
      command -v termux-wake-unlock >/dev/null 2>&1 && termux-wake-unlock || true
      echo "CORE Android Runtime v0.2 stopped"
    else
      rm -f "$PIDFILE"
      echo "CORE Android Runtime v0.2 is not running"
    fi
    ;;
  status)
    if alive; then
      echo "CORE Android Runtime v0.2 RUNNING (PID $(cat "$PIDFILE"))"
    else
      echo "CORE Android Runtime v0.2 STOPPED"
    fi
    if [[ -f "$STATE/runtime-v02.json" ]]; then
      cat "$STATE/runtime-v02.json"
    fi
    ;;
  restart)
    bash "$0" stop || true
    bash "$0" start
    ;;
  *)
    echo "Usage: $0 {start|stop|status|restart}" >&2
    exit 2
    ;;
esac
