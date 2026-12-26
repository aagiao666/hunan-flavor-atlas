#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
echo "HUNAN FLAVOR ATLAS - starting local server at http://127.0.0.1:8000"
python app.py
