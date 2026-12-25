#!/usr/bin/env bash
set -euo pipefail

mkdir -p /root/.config/saviaos
cat > /root/.config/saviaos/mesh.json <<EOF
{
  "share_compute": true,
  "model": "${SAVIAOS_MODEL:-qwen2.5:14b}",
  "manual_peers": [],
  "cluster_token": "${SAVIAOS_CLUSTER_TOKEN:-}"
}
EOF
chmod 600 /root/.config/saviaos/mesh.json

# TLS 1.3 (HTTPS) nativo com certificado ECDSA P-256 + fingerprint SHA-256 para pinning
if [ "${SAVIAOS_TLS:-1}" = "1" ]; then
  CERT_PATH="/root/.config/saviaos/mesh-tls.crt"
  KEY_PATH="/root/.config/saviaos/mesh-tls.key"
  if [ ! -f "$CERT_PATH" ] || [ ! -f "$KEY_PATH" ]; then
    SAN_EXT="DNS:aios-vps,DNS:localhost,IP:127.0.0.1"
    if [ -n "${SAVIAOS_TLS_SAN_IP:-}" ]; then
      SAN_EXT="${SAN_EXT},IP:${SAVIAOS_TLS_SAN_IP}"
    fi
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
      -keyout "$KEY_PATH" -out "$CERT_PATH" -days 825 -nodes \
      -subj "/CN=saviaos-mesh-node" \
      -addext "subjectAltName=${SAN_EXT}" >/dev/null 2>&1
    chmod 600 "$KEY_PATH"
    chmod 644 "$CERT_PATH"
  fi
  CERT_FP=$(openssl x509 -in "$CERT_PATH" -outform DER | sha256sum | awk '{print $1}')
  export SAVIAOS_TLS=1
  export SAVIAOS_TLS_CERT="$CERT_PATH"
  export SAVIAOS_TLS_KEY="$KEY_PATH"
  export SAVIAOS_TLS_SHA256="$CERT_FP"
  echo "==> AIOS Mesh TLS 1.3 ATIVO · SHA-256 pin: ${CERT_FP}"
fi

echo "==> Iniciando Ollama local no nó AIOS Mesh..."
if [ "${SAVIAOS_ZERO_LOG:-1}" = "1" ]; then
  ollama serve >/dev/null 2>&1 &
else
  ollama serve >/tmp/ollama.log 2>&1 &
fi
for _ in $(seq 1 30); do
  curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
  sleep 0.5
done

echo "==> Garantindo modelo padrão: ${SAVIAOS_MODEL:-qwen2.5:14b}..."
ollama pull "${SAVIAOS_MODEL:-qwen2.5:14b}"

echo "==> AIOS Mesh Node ativo na porta 7777 (TLS: $( [ "${SAVIAOS_TLS:-1}" = "1" ] && echo HTTPS || echo HTTP ) · token: $( [ -n "${SAVIAOS_CLUSTER_TOKEN:-}" ] && echo ATIVO || echo ABERTO ))"
exec python3 /usr/local/share/saviaos/savia-ui-server.py
