#!/usr/bin/env bash
# Launch the HTTPS-fronted MediaPipe hand demo on all interfaces with a temporary cert.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CERT_DIR="${SCRIPT_DIR}/certs"
CERT_FILE="${CERT_DIR}/local.crt"
KEY_FILE="${CERT_DIR}/local.key"

if [[ ! -f "${CERT_FILE}" || ! -f "${KEY_FILE}" ]]; then
  mkdir -p "${CERT_DIR}"
  openssl req -x509 -nodes -newkey rsa:2048 \
    -keyout "${KEY_FILE}" \
    -out "${CERT_FILE}" \
    -days 1 \
    -subj "/CN=localhost"
fi

exec python3 "${SCRIPT_DIR}/run_https_proxy.py" \
  --directory "${SCRIPT_DIR}" \
  --backend-host 127.0.0.1 \
  --backend-port 8000 \
  --frontend-host 0.0.0.0 \
  --frontend-port 8443 \
  --cert "${CERT_FILE}" \
  --key "${KEY_FILE}"
