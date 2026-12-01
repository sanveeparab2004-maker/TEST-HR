#!/usr/bin/env bash
set -e

# Add standard Python & Render venv paths to PATH
export PATH="/opt/render/project/src/.venv/bin:/usr/local/bin:/usr/bin:$PATH"

# Activate Render's virtual environment if present
if [ -f "/opt/render/project/src/.venv/bin/activate" ]; then
    source /opt/render/project/src/.venv/bin/activate
elif [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

# Locate python runtime
PYTHON_CMD="python"
if [ -f "/opt/render/project/src/.venv/bin/python" ]; then
    PYTHON_CMD="/opt/render/project/src/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_CMD="python3"
fi

# Locate and launch uvicorn IMMEDIATELY (strictly 1 worker for 512MB RAM)
echo "=== Starting Assessment Portal Server ==="
if [ -f "/opt/render/project/src/.venv/bin/uvicorn" ]; then
    exec /opt/render/project/src/.venv/bin/uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT" --workers 1
elif command -v uvicorn >/dev/null 2>&1; then
    exec uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT" --workers 1
elif command -v python3 >/dev/null 2>&1; then
    exec python3 -m uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT" --workers 1
elif command -v python >/dev/null 2>&1; then
    exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT" --workers 1
else
    echo "ERROR: Could not locate uvicorn or python runtime."
    exit 1
fi
