#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/../frontend"

if command -v npm >/dev/null 2>&1; then
  exec npm run dev
fi

# Node уже может быть установлен в локальном комплекте среды разработки.
node_bin="$(command -v node || true)"
if [[ -z "$node_bin" ]]; then
  bundled="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node"
  [[ ! -x "$bundled" ]] || node_bin="$bundled"
fi
if [[ -z "$node_bin" || ! -f node_modules/vite/bin/vite.js ]]; then
  printf '%s\n' 'Установите Node.js и выполните npm ci в папке frontend.' >&2
  exit 1
fi
exec "$node_bin" node_modules/vite/bin/vite.js --host 127.0.0.1
