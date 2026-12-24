#!/usr/bin/env bash
# Local Linux launcher for BambuScribe, GPL-3.0
set -eu
cd "$(dirname "$0")"
umask 077
if ! command -v python3 >/dev/null; then echo "Install Python 3 and its venv module first."; exit 1; fi
if ! test -x .venv/bin/python || ! .venv/bin/python -m pip --version >/dev/null; then
  python3 -m venv .venv || { echo "On Ubuntu or Debian install python3-venv and try again."; exit 1; }
fi
if ! .venv/bin/python -c 'import flask, cv2, numpy, PIL, HersheyFonts; from paho.mqtt.client import CallbackAPIVersion' 2>/dev/null; then
  .venv/bin/python -m pip install Flask 'paho-mqtt>=2.0.0' opencv-python-headless numpy Pillow Hershey-Fonts
fi
exec .venv/bin/python local_start.py "$@"
