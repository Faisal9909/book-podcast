#!/usr/bin/env bash
# Tools a cloud session needs to read a book. Not for a personal computer.
set -euo pipefail
SUDO=""
if [ "$(id -u)" != 0 ]; then SUDO="sudo"; fi
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq poppler-utils tesseract-ocr tesseract-ocr-ara
pip install -q pillow==12.2.0
