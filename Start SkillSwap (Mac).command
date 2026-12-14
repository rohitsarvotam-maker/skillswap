#!/bin/bash
# Double-click to run SkillSwap on a Mac.
cd "$(dirname "$0")" || exit 1
echo "== SkillSwap =="
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is not installed. Install it from https://www.python.org/downloads/ and run this again."
  read -n 1 -s -r -p "Press any key to close"; exit 1
fi
python3 -c "import flask" 2>/dev/null || python3 -m pip install -q flask || python3 -m pip install -q --user --break-system-packages flask
echo "Opening http://localhost:5001 ..."
(sleep 3; open "http://localhost:5001") &
PORT=5001 python3 app.py
echo
read -n 1 -s -r -p "Server stopped. Press any key to close"
