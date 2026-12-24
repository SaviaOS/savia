#!/usr/bin/env bash
set -euo pipefail

mkdir -p /root/.config/aios
cat > /root/.config/aios/mesh.json <<EOF
{
  "share_compute": true,
  "model": "${AIOS_MODEL:-qwen2.5:1.5b}",
  "manual_peers": [],
  "cluster_token": "${AIOS_CLUSTER_TOKEN:-}"
}
EOF

echo "==> Iniciando Ollama local no nó AIOS Mesh..."
ollama serve >/tmp/ollama.log 2>&1 &
for _ in $(seq 1 30); do
  curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
  sleep 0.5
done

echo "==> Garantindo modelo padrão: ${AIOS_MODEL:-qwen2.5:1.5b}..."
ollama pull "${AIOS_MODEL:-qwen2.5:1.5b}"

echo "==> AIOS Mesh Node ativo na porta 7777 (token: $( [ -n "${AIOS_CLUSTER_TOKEN:-}" ] && echo ATIVO || echo ABERTO ))"
exec python3 /usr/local/share/aios/aios-ui-server.py
