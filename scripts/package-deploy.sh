#!/usr/bin/env bash
# Собирает исходники для Docker Compose без локальной базы и секретов.
set -euo pipefail
if [[ $# -ne 1 ]]; then
  printf 'Использование: bash scripts/package-deploy.sh /tmp/otmetka-source.tar.gz\n' >&2
  exit 2
fi

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
target="$(cd -- "$(dirname -- "$1")" && pwd)/$(basename -- "$1")"
if [[ -e "$target" || -L "$target" ]]; then
  printf 'Файл уже существует: %s\nВыберите новое имя архива.\n' "$target" >&2
  exit 1
fi

umask 077
stage="$(mktemp "${target}.XXXXXX")"
trap 'rm -f -- "$stage"' EXIT

COPYFILE_DISABLE=1 tar -C "$repo" \
  --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' \
  --exclude='.env' --exclude='.env.local' --exclude='.env.production' \
  --exclude='*.sqlite*' --exclude='*.db' --exclude='*.db-*' --exclude='*.csv' \
  --exclude='*.pem' --exclude='*.key' \
  -czf "$stage" \
  Dockerfile compose.yaml .dockerignore \
  backend/requirements.txt backend/.env.example backend/app \
  frontend/index.html frontend/package.json frontend/package-lock.json \
  frontend/tsconfig.json frontend/vite.config.ts frontend/public frontend/src

# ln создаёт файл только если имя ещё свободно; существующий архив не перезаписывается.
ln -- "$stage" "$target"
printf '%s\n' "$target"
