#!/usr/bin/env bash
set -euo pipefail

mkdir -p /root/.config/saviaos
cat > /root/.config/saviaos/mesh.json <<EOF
{
  "share_compute": true,
  "model": "${SAVIAOS_MODEL:-qwen2.5:1.5b}",
  "manual_peers": [],
  "cluster_token": "${SAVIAOS_CLUSTER_TOKEN:-}"
}
EOF

echo "==> Iniciando Ollama local no nó SaviaOS Mesh..."
ollama serve >/tmp/ollama.log 2>&1 &
for _ in $(seq 1 30); do
  curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
  sleep 0.5
done

echo "==> Garantindo modelo padrão: ${SAVIAOS_MODEL:-qwen2.5:1.5b}..."
ollama pull "${SAVIAOS_MODEL:-qwen2.5:1.5b}"

echo "==> SaviaOS Mesh Node ativo na porta 7777 (token: $( [ -n "${SAVIAOS_CLUSTER_TOKEN:-}" ] && echo ATIVO || echo ABERTO ))"
exec python3 /usr/local/share/saviaos/savia-ui-server.py
