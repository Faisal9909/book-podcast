#!/usr/bin/env bash
# Tools a cloud session needs to read a book, and the books themselves beside this folder. Not for a personal computer.
set -euo pipefail
SUDO=""
if [ "$(id -u)" != 0 ]; then SUDO="sudo"; fi
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq poppler-utils tesseract-ocr tesseract-ocr-ara
git fetch -q origin +books:refs/remotes/origin/books
[ -d ../book-podcast-data ] || git worktree add -q -B books ../book-podcast-data origin/books
pip install -q pillow==12.2.0
