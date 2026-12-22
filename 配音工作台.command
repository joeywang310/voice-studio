#!/bin/zsh
set -eu
cd "${0:A:h}"
# Finder often starts without nvm on PATH.
typeset -a installed
installed=("$HOME"/.nvm/versions/node/v*/bin/node(NOn))
for executable in "${installed[@]}"; do
  if "$executable" -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 22 ? 0 : 1)'; then
    export PATH="${executable:h}:$PATH"
    break
  fi
done
exec .venv/bin/python desk.py "$@"
