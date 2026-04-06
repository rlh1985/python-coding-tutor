#!/usr/bin/env bash
set -e

TUTOR_DIR="$(cd "$(dirname "$0")" && pwd)"

# Activate venv if one exists alongside this project
if [ -f "$TUTOR_DIR/../bin/activate" ]; then
  source "$TUTOR_DIR/../bin/activate"
fi

echo "Starting backend on :8001..."
cd "$TUTOR_DIR"
python3 -m uvicorn server:app --host 0.0.0.0 --port 8001 &
BACKEND=$!

echo "Starting frontend (production build) on :8001..."
echo ""
echo "  App:        http://localhost:8001"
echo "  Backend:    http://localhost:8001"
echo ""
echo "To run the frontend in dev mode instead:"
echo "  cd web && npm install && npm run dev"
echo ""
echo "Press Ctrl+C to stop."

trap "echo 'Stopping...'; kill $BACKEND 2>/dev/null; wait" INT TERM
wait
