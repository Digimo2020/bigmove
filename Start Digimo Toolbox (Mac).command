#!/bin/bash
# Starts Digimo Toolbox on a Mac. Double-click it. First run sets things up.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Setting up Digimo Toolbox the first time, please wait..."
  python3 -m venv .venv
  .venv/bin/python -m pip --version >/dev/null 2>&1 || .venv/bin/python -m ensurepip --upgrade >/dev/null
  .venv/bin/python -m pip install --quiet --upgrade pip && .venv/bin/python -m pip install --quiet -r requirements.txt
fi
exec .venv/bin/python bigmove.py
