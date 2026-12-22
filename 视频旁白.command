#!/bin/zsh
set -eu
cd "${0:A:h}"
unset VOLC_TTS_API_KEY
exec .venv/bin/python studio.py --video
