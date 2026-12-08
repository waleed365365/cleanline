#!/usr/bin/env bash
# CleanLine: one command to run the demo.   ./run.sh        then open http://localhost:5050
# Optional: put ANTHROPIC_API_KEY=... in .env to turn on live Claude. Without it the offline engine runs.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then
  echo "Creating virtual environment…"
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
if [ ! -f data/mock_events.json ] || [ ! -f data/mock_numbers.json ]; then
  echo "Generating synthetic data…"
  .venv/bin/python -m guard.mock_data
fi
export PORT="${PORT:-5050}"     # not 5000: macOS AirPlay Receiver uses it
echo "CleanLine → http://localhost:${PORT}   (Ctrl+C to stop)"
exec .venv/bin/python app.py
