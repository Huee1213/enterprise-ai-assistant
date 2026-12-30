#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"

TUNNEL_CONTAINER="enterprise-cloudflared"
FRONTEND_CONTAINER="enterprise-frontend"
CF_IMAGE="${CF_IMAGE:-cloudflare/cloudflared:latest}"
CF_PROTOCOL="${CF_PROTOCOL:-http2}"
LOCAL_HEALTH_URL="${LOCAL_HEALTH_URL:-http://127.0.0.1:80/health}"

replace_in_file() {
  local expr="$1"
  local file="$2"
  local tmp
  tmp="$(mktemp)"
  sed "$expr" "$file" > "$tmp"
  mv "$tmp" "$file"
}

ensure_runtime_configs() {
  local env_file="${PROJECT_ROOT}/.env"
  local env_example="${PROJECT_ROOT}/.env.example"
  local searx_file="${PROJECT_ROOT}/searxng/settings.yml"
  local searx_example="${PROJECT_ROOT}/searxng/settings.yml.example"

  if [ ! -f "$env_file" ]; then
    if [ ! -f "$env_example" ]; then
      echo "ERROR: Missing template file: ${env_example}" >&2
      exit 1
    fi
    local jwt_secret
    jwt_secret="$(openssl rand -hex 32)"
    cp "$env_example" "$env_file"
    replace_in_file "s|^JWT_SECRET_KEY=.*|JWT_SECRET_KEY=${jwt_secret}|" "$env_file"
    replace_in_file "s|^LLM_API_KEY=.*|LLM_API_KEY=|" "$env_file"
    replace_in_file "s|^EMBEDDING_PROVIDER=.*|EMBEDDING_PROVIDER=local|" "$env_file"
    replace_in_file "s|^EMBEDDING_MODEL=.*|EMBEDDING_MODEL=local/BAAI/bge-small-en-v1.5|" "$env_file"
    chmod 600 "$env_file"
    echo "[init-config] Generated ${env_file} (local FastEmbed enabled, LLM_API_KEY left blank)."
  else
    echo "[init-config] Existing ${env_file} kept unchanged."
  fi

  if [ ! -f "$searx_file" ]; then
    if [ ! -f "$searx_example" ]; then
      echo "ERROR: Missing template file: ${searx_example}" >&2
      exit 1
    fi
    local searx_secret
    searx_secret="$(openssl rand -hex 32)"
    cp "$searx_example" "$searx_file"
    replace_in_file "s|change-this-to-a-random-secret-key|${searx_secret}|" "$searx_file"
    chmod 644 "$searx_file"
    echo "[init-config] Generated ${searx_file}."
  else
    echo "[init-config] Existing ${searx_file} kept unchanged."
  fi
}

container_running() {
  local name="$1"
  local state
  state="$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null || echo "false")"
  [ "$state" = "true" ]
}

is_named_tunnel() {
  local args
  args="$(docker inspect -f '{{join .Args " "}}' "${TUNNEL_CONTAINER}" 2>/dev/null || true)"
  case " $args " in
    *" run "*) return 0 ;;
    *) return 1 ;;
  esac
}

get_tunnel_url() {
  local url
  url="$(docker logs "${TUNNEL_CONTAINER}" 2>&1 | grep -Eo 'https://[a-z0-9-]+(\.[a-z0-9-]+)*\.trycloudflare\.com' | tail -n 1 || true)"
  printf '%s' "$url"
}

is_health_ready() {
  local url="$1"
  local require_worker="${2:-false}"
  local body normalized
  body="$(curl -sf --max-time 8 "$url" 2>/dev/null || true)"
  [ -n "$body" ] || return 1
  normalized="$(printf '%s' "$body" | tr -d ' \n\r\t')"
  case "$normalized" in
    *'"status":"healthy"'*) ;;
    *) return 1 ;;
  esac
  if [ "$require_worker" = "true" ]; then
    case "$normalized" in
      *'"worker_alive":true'*) ;;
      *) return 1 ;;
    esac
  fi
  return 0
}

wait_for_health() {
  local url="$1"
  local timeout_secs="$2"
  local require_worker="${3:-false}"
  local elapsed=0
  local interval=3

  while [ "$elapsed" -lt "$timeout_secs" ]; do
    if is_health_ready "$url" "$require_worker"; then
      return 0
    fi
    sleep "$interval"
    elapsed=$((elapsed + interval))
  done
  return 1
}

wait_for_tunnel_log() {
  local pattern="$1"
  local timeout_secs="$2"
  local elapsed=0
  local interval=2

  while [ "$elapsed" -lt "$timeout_secs" ]; do
    if docker logs "${TUNNEL_CONTAINER}" 2>&1 | grep -q "$pattern"; then
      return 0
    fi
    sleep "$interval"
    elapsed=$((elapsed + interval))
  done
  return 1
}

cmd_up() {
  local no_build=false
  local recreate_tunnel=false

  while [ "$#" -gt 0 ]; do
    case "$1" in
      --no-build)
        no_build=true
        ;;
      --recreate-tunnel)
        recreate_tunnel=true
        ;;
      *)
        echo "ERROR: Unknown option for 'up': $1" >&2
        usage >&2
        exit 1
        ;;
    esac
    shift
  done

  ensure_runtime_configs

  echo "[up] Starting Docker Compose stack..."
  if [ "$no_build" = true ]; then
    (cd "${PROJECT_ROOT}" && docker compose up -d)
  else
    (cd "${PROJECT_ROOT}" && docker compose up -d --build)
  fi

  echo "[up] Waiting for local health endpoint (${LOCAL_HEALTH_URL})..."
  if ! wait_for_health "${LOCAL_HEALTH_URL}" 90 true; then
    echo "ERROR: Local service did not become healthy with worker_alive=true within 90s." >&2
    docker ps -a --filter "name=^enterprise-" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" >&2 || true
    exit 1
  fi
  echo "[up] Local stack is healthy."

  local net_name
  net_name="$(docker inspect "${FRONTEND_CONTAINER}" --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}' | head -n 1)"
  if [ -z "$net_name" ]; then
    echo "ERROR: Could not detect Docker network for ${FRONTEND_CONTAINER}." >&2
    exit 1
  fi

  local use_named=false
  if [ -n "${CLOUDFLARE_TUNNEL_TOKEN:-}" ]; then
    use_named=true
  fi

  if container_running "${TUNNEL_CONTAINER}" && [ "$recreate_tunnel" = false ] && [ "$use_named" = false ]; then
    echo "[up] Reusing running tunnel container ${TUNNEL_CONTAINER}."
  else
    docker rm -f "${TUNNEL_CONTAINER}" >/dev/null 2>&1 || true
    if [ "$use_named" = true ]; then
      echo "[up] Starting Cloudflare Named Tunnel on network ${net_name}..."
      docker run -d \
        --name "${TUNNEL_CONTAINER}" \
        --restart unless-stopped \
        --network "$net_name" \
        -e "TUNNEL_TOKEN=${CLOUDFLARE_TUNNEL_TOKEN}" \
        "${CF_IMAGE}" \
        tunnel --no-autoupdate --protocol "${CF_PROTOCOL}" run >/dev/null
    else
      echo "[up] Starting Cloudflare Quick Tunnel on network ${net_name}..."
      docker run -d \
        --name "${TUNNEL_CONTAINER}" \
        --restart unless-stopped \
        --network "$net_name" \
        "${CF_IMAGE}" \
        tunnel --no-autoupdate --protocol "${CF_PROTOCOL}" --url "http://frontend:80" >/dev/null
    fi
  fi

  if [ "$use_named" = true ] || is_named_tunnel; then
    echo "[up] Waiting for Named Tunnel connection registration..."
    if ! wait_for_tunnel_log "Registered tunnel connection" 30; then
      echo "ERROR: Named Tunnel did not register within 30s." >&2
      docker logs --tail 30 "${TUNNEL_CONTAINER}" >&2 || true
      exit 1
    fi
    echo "[up] Named Tunnel connected. Route your Cloudflare Zero Trust hostname to http://frontend:80."
    return 0
  fi

  echo "[up] Waiting for Quick Tunnel URL and connection registration..."
  local elapsed=0
  local public_url=""
  while [ "$elapsed" -lt 40 ]; do
    public_url="$(get_tunnel_url)"
    if [ -n "$public_url" ] && docker logs "${TUNNEL_CONTAINER}" 2>&1 | grep -q "Registered tunnel connection"; then
      break
    fi
    sleep 2
    elapsed=$((elapsed + 2))
  done

  if [ -z "$public_url" ]; then
    echo "ERROR: Could not extract trycloudflare.com URL from ${TUNNEL_CONTAINER} logs." >&2
    docker logs --tail 30 "${TUNNEL_CONTAINER}" >&2 || true
    exit 1
  fi

  echo "[up] Verifying public health endpoint (${public_url}/health)..."
  if ! wait_for_health "${public_url}/health" 60 false; then
    echo "ERROR: Public health check failed for ${public_url}/health within 60s." >&2
    exit 1
  fi

  echo ""
  echo "Public URL:  ${public_url}"
  echo "Health URL:  ${public_url}/health"
  echo "Default Admin: admin / Admin@123 (ADM-000001) — change password after first login."
  echo "Note: LLM_API_KEY defaults to blank; configure it in Settings if live LLM chat is needed."
  echo "Note: Quick Tunnel URLs are temporary and change if the tunnel container is recreated."
}

cmd_url() {
  if ! container_running "${TUNNEL_CONTAINER}"; then
    echo "ERROR: Tunnel container ${TUNNEL_CONTAINER} is not running." >&2
    exit 1
  fi
  if is_named_tunnel; then
    echo "Named Tunnel is running (CLOUDFLARE_TUNNEL_TOKEN mode); use your configured Cloudflare Zero Trust hostname."
    return 0
  fi
  local public_url
  public_url="$(get_tunnel_url)"
  if [ -z "$public_url" ]; then
    echo "ERROR: No trycloudflare.com URL found in ${TUNNEL_CONTAINER} logs." >&2
    exit 1
  fi
  echo "${public_url}"
}

cmd_status() {
  echo "=== Containers ==="
  docker ps -a --filter "name=^enterprise-" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"

  echo ""
  echo "=== Tunnel ==="
  if container_running "${TUNNEL_CONTAINER}"; then
    if is_named_tunnel; then
      echo "Named Tunnel running (CLOUDFLARE_TUNNEL_TOKEN mode)"
    else
      local public_url
      public_url="$(get_tunnel_url)"
      if [ -n "$public_url" ]; then
        echo "${public_url}"
      else
        echo "Running (URL not yet available in logs)"
      fi
    fi
  else
    echo "Not running"
  fi

  echo ""
  echo "=== Local Health (${LOCAL_HEALTH_URL}) ==="
  local body
  if body="$(curl -sf --max-time 8 "${LOCAL_HEALTH_URL}" 2>/dev/null)"; then
    if command -v jq >/dev/null 2>&1; then
      printf '%s\n' "$body" | jq .
    else
      printf '%s\n' "$body"
    fi
  else
    echo "Unavailable"
  fi
}

cmd_tunnel_down() {
  docker rm -f "${TUNNEL_CONTAINER}" >/dev/null 2>&1 || true
  echo "[tunnel-down] Stopped and removed ${TUNNEL_CONTAINER} (app containers kept running)."
}

cmd_down() {
  docker rm -f "${TUNNEL_CONTAINER}" >/dev/null 2>&1 || true
  (cd "${PROJECT_ROOT}" && docker compose down)
  echo "[down] Stopped tunnel and Docker Compose stack (data volumes preserved)."
}

usage() {
  cat <<'EOF'
Usage: ./scripts/public-preview.sh <command> [options]

Commands:
  init-config                       Generate missing .env and searxng/settings.yml with random secrets
  up [--no-build] [--recreate-tunnel]
                                    Start Docker Compose stack and Cloudflare Tunnel, then verify health
  url                               Print current Cloudflare Quick Tunnel public URL
  status                            Show enterprise-* containers, tunnel URL, and local /health
  tunnel-down                       Stop and remove only the Cloudflare Tunnel container
  down                              Stop tunnel and Docker Compose stack (keeps data volumes)
  help, -h, --help                  Show this help message

Environment overrides:
  CLOUDFLARE_TUNNEL_TOKEN           If set with 'up', runs a Named Tunnel instead of a Quick Tunnel
  CF_IMAGE                          Tunnel image (default: cloudflare/cloudflared:latest)
  CF_PROTOCOL                       Tunnel protocol (default: http2)
  LOCAL_HEALTH_URL                  Local health check URL (default: http://127.0.0.1:80/health)
  PROJECT_ROOT                      Project directory override (default: repo root)
EOF
}

main() {
  local cmd="${1:-help}"
  if [ "$#" -gt 0 ]; then
    shift
  fi

  case "$cmd" in
    init-config)
      ensure_runtime_configs
      ;;
    up)
      cmd_up "$@"
      ;;
    url)
      cmd_url
      ;;
    status)
      cmd_status
      ;;
    tunnel-down)
      cmd_tunnel_down
      ;;
    down)
      cmd_down
      ;;
    help|-h|--help)
      usage
      ;;
    *)
      echo "ERROR: Unknown command: ${cmd}" >&2
      usage >&2
      exit 1
      ;;
  esac
}

main "$@"
