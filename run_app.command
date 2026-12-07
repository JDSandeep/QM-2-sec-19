#!/bin/bash
# Double-click to run the app locally on macOS.
cd "$(dirname "$0")" || exit 1
echo "== Profitability DSS: local launcher =="

PY=""
for c in python3.13 python3.12 python3.11 /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 /opt/homebrew/bin/python3 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    v=$("$c" -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")' 2>/dev/null)
    case "$v" in 3.11|3.12|3.13) PY="$c"; break;; esac
  fi
done
if [ -z "$PY" ]; then
  echo "No Python 3.11-3.13 found. Install python-3.13 from python.org (the .pkg in Downloads), then run this again."
  read -r -p "Press Enter to close"; exit 1
fi
echo "Using $PY ($("$PY" --version))"

if [ ! -x .venv/bin/python ]; then
  echo "Creating project virtual environment .venv ..."
  "$PY" -m venv .venv || { read -r -p "venv failed. Press Enter"; exit 1; }
fi
echo "Installing/checking packages inside .venv ..."
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r requirements.txt || { read -r -p "Install failed. Press Enter"; exit 1; }
.venv/bin/python -c 'import sys; print("venv python:", sys.version.split()[0], "| isolated:", sys.prefix != sys.base_prefix)'

echo "Starting the app at http://localhost:8501  (close this window or press Ctrl+C to stop)"
(sleep 4; open "http://localhost:8501") &
.venv/bin/python -m streamlit run app.py --server.port 8501 --server.headless true --browser.gatherUsageStats false
