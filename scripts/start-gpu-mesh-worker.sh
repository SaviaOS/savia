#!/usr/bin/env bash
# SaviaOS GPU Mesh Worker — compartilha a GPU do seu Mac (Apple Silicon Metal) ou PC Linux (NVIDIA/AMD)
# como nó forte TLS 1.3 autenticado na malha SaviaOS (sem VPS, via LAN ou Tailscale/WireGuard!).
#
# Uso:
#   bash scripts/start-gpu-mesh-worker.sh [modelo] [porta]
# Exemplo (Mac Apple Silicon 16–32 GB):
#   bash scripts/start-gpu-mesh-worker.sh qwen2.5:14b-instruct-q4_K_S 7778
set -euo pipefail

MODEL="${1:-qwen2.5:14b-instruct-q4_K_S}"
PORT="${2:-7778}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
CFG_DIR="${HOME}/.config/saviaos"
mkdir -p "$CFG_DIR"
chmod 700 "$CFG_DIR"

if ! command -v ollama >/dev/null 2>&1; then
  echo "Erro: instale o Ollama primeiro (https://ollama.com/download)." >&2
  exit 1
fi

if ! curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  echo "==> Iniciando Ollama local com aceleração GPU + Flash Attention + KV Cache q8_0..."
  OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve >/tmp/savia-gpu-ollama.log 2>&1 &
  sleep 2
fi

echo "==> Garantindo modelo ${MODEL}..."
ollama pull "$MODEL"

CERT="${CFG_DIR}/mesh-tls.crt"
KEY="${CFG_DIR}/mesh-tls.key"
if [[ ! -f "$CERT" || ! -f "$KEY" ]]; then
  echo "==> Gerando certificado TLS 1.3 (ECDSA P-256) para nó SaviaOS Mesh..."
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
    -keyout "$KEY" -out "$CERT" -days 825 -nodes \
    -subj "/CN=saviaos-gpu-worker" 2>/dev/null
  chmod 600 "$KEY"
fi

# Garante cluster_token forte persistido com chmod 600 (nunca fail-open!)
MESH_JSON="${CFG_DIR}/mesh.json"
TOKEN="${SAVIAOS_CLUSTER_TOKEN:-}"
if [[ -z "$TOKEN" && -f "$MESH_JSON" ]]; then
  TOKEN="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print((d.get("cluster_token") or "").strip())' "$MESH_JSON" 2>/dev/null || true)"
fi
if [[ -z "$TOKEN" ]]; then
  TOKEN="$(openssl rand -hex 24)"
  python3 - "$MESH_JSON" "$TOKEN" "$MODEL" <<'PY'
import json, os, sys
from pathlib import Path
p = Path(sys.argv[1])
cur = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
cur["cluster_token"] = sys.argv[2]
cur["share_compute"] = True
cur["model"] = sys.argv[3]
p.write_text(json.dumps(cur, indent=2), encoding="utf-8")
os.chmod(p, 0o600)
PY
fi

PIN="$(openssl x509 -in "$CERT" -noout -fingerprint -sha256 | cut -d= -f2 | tr -d ':' | tr 'A-F' 'a-f')"
TS_IP="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}' || echo '127.0.0.1')"
PREF_HOST="${TS_IP:-$LAN_IP}"
INVITE_URI="savia-peer://${PREF_HOST}:${PORT}#sha256=${PIN}&token=${TOKEN}"

echo "=================================================================="
echo " SaviaOS GPU Mesh Worker PRONTO (TLS 1.3 + Token Obrigatório)"
echo " Endereço LAN    : ${LAN_IP}:${PORT}"
[[ -n "$TS_IP" ]] && echo " Endereço Overlay: ${TS_IP}:${PORT} (Tailscale — funciona fora de casa/CGNAT!)"
echo " Modelo ativo    : ${MODEL}"
echo " SHA-256 Pin     : ${PIN}"
echo " Convite 1-clique (cole em Ajustes -> Motores de IA -> Parear):"
echo " ${INVITE_URI}"
echo "=================================================================="

export SAVIAOS_NODE_ONLY=1
export SAVIAOS_TLS=1
export SAVIAOS_TLS_CERT="$CERT"
export SAVIAOS_TLS_KEY="$KEY"
export SAVIAOS_TLS_SHA256="$PIN"
export SAVIAOS_CLUSTER_TOKEN="$TOKEN"
export SAVIAOS_ZERO_LOG=1
export SAVIAOS_MODEL="$MODEL"
export SAVIAOS_HOST="::"
export SAVIAOS_PORT="$PORT"

exec python3 "${REPO_DIR}/os/installer/savia-ui-server.py"
