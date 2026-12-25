#!/usr/bin/env bash
# Cria uma nova Release SemVer do SaviaOS com 1 comando:
#   bash scripts/release.sh 0.1.1
# Atualiza VERSION + Cargo.toml, valida os testes, cria a tag vX.Y.Z e faz push
# para o GitHub Actions gerar os pacotes OTA + ISOs + SHA256SUMS.txt automaticamente.
set -euo pipefail

RAW_VER="${1:-}"
VER="${RAW_VER#v}"

if [[ ! "$VER" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
  echo "Uso: bash scripts/release.sh <X.Y.Z[-beta.N]>  (ex: bash scripts/release.sh 0.2.0-beta.1)" >&2
  exit 1
fi

TAG="v${VER}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Erro: existem alterações não commitadas no repositório. Faça commit antes de gerar a release." >&2
  exit 1
fi

if git rev-parse "$TAG" >/dev/null 2>&1; then
  echo "Erro: a tag ${TAG} já existe." >&2
  exit 1
fi

printf '%s\n' "$VER" > VERSION
python3 - "$VER" <<'PY'
import re, sys
from pathlib import Path
ver = sys.argv[1]
p = Path("Cargo.toml")
txt = p.read_text(encoding="utf-8")
new_txt, count = re.subn(r'(?m)^version\s*=\s*"[^"]+"$', f'version = "{ver}"', txt, count=1)
if count != 1:
    raise SystemExit("Não foi possível atualizar version em Cargo.toml")
p.write_text(new_txt, encoding="utf-8")
PY

echo "==> Rodando cargo test e suíte P2P..."
cargo test --quiet
python3 scripts/test-p2p-desktop-security.py

echo "==> Criando commit e tag ${TAG}..."
git add VERSION Cargo.toml Cargo.lock
git commit -m "chore(release): ${TAG}"
git tag -a "$TAG" -m "SaviaOS ${TAG}"

echo "==> Enviando branch main e tag ${TAG} para o GitHub..."
git -c http.postBuffer=524288000 -c http.version=HTTP/1.1 push origin main "$TAG"

echo "==> Release ${TAG} disparada! Acompanhe em: https://github.com/SaviaOS/saviaOS/actions"
