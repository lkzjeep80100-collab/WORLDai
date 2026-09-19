#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$ROOT/core-android/state"
PIDFILE="$STATE/runtime-v02.pid"
LOG="$STATE/runtime-v02.log"
mkdir -p "$STATE"

runtime_pid() {
  [[ -f "$PIDFILE" ]] || return 1
  local pid cmdline
  pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  [[ -r "/proc/$pid/cmdline" ]] || return 1
  cmdline="$(tr '\0' ' ' < "/proc/$pid/cmdline")"
  [[ "$cmdline" == *"core-android/runtime_daemon.py"* ]] || return 1
  printf '%s\n' "$pid"
}

alive() { runtime_pid >/dev/null; }

case "${1:-status}" in
  start)
    if pid="$(runtime_pid 2>/dev/null)"; then
      echo "CORE Android Runtime v0.2 already running (PID $pid)"
      exit 0
    fi
    rm -f "$PIDFILE"
    command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock || true
    cd "$ROOT"
    nohup python core-android/runtime_daemon.py >>"$LOG" 2>&1 &
    pid=$!
    echo "$pid" > "$PIDFILE"
    sleep 1
    if verified="$(runtime_pid 2>/dev/null)" && [[ "$verified" == "$pid" ]]; then
      echo "CORE Android Runtime v0.2 started (PID $pid)"
      echo "Log: $LOG"
    else
      rm -f "$PIDFILE"
      echo "Runtime failed to stay up; inspect $LOG" >&2
      exit 1
    fi
    ;;
  stop)
    if pid="$(runtime_pid 2>/dev/null)"; then
      kill "$pid"
      for _ in 1 2 3 4 5; do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.2
      done
      if kill -0 "$pid" 2>/dev/null; then
        echo "Runtime PID $pid did not stop cleanly" >&2
        exit 1
      fi
      rm -f "$PIDFILE"
      command -v termux-wake-unlock >/dev/null 2>&1 && termux-wake-unlock || true
      echo "CORE Android Runtime v0.2 stopped"
    else
      rm -f "$PIDFILE"
      echo "CORE Android Runtime v0.2 is not running"
    fi
    ;;
  status)
    if pid="$(runtime_pid 2>/dev/null)"; then
      echo "CORE Android Runtime v0.2 RUNNING (PID $pid)"
    else
      echo "CORE Android Runtime v0.2 STOPPED"
    fi
    [[ -f "$STATE/runtime-v02.json" ]] && cat "$STATE/runtime-v02.json"
    ;;
  restart)
    bash "$0" stop
    bash "$0" start
    ;;
  *)
    echo "Usage: $0 {start|stop|status|restart}" >&2
    exit 2
    ;;
esac
